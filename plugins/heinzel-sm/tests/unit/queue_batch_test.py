"""Batch members merge together, even if an individual PR's own branch has fallen behind."""

from datetime import UTC, datetime, timedelta

import pytest

import heinzel_sm as sm
from heinzel_sm import _forecast, _present, _read
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 20, 10, tzinfo=UTC)
REPO = "example/heinzel"
MEMBER = {"key": "7", "status": "queued", "repo": REPO, "pr": "7", "detail": "in batch #19"}


class Reports:
    def __init__(self, entries):
        forecasts = [{"key": item["key"], "minutes": index * 10} for index, item in enumerate(entries, start=1)]
        self.docs = {
            ("queue", "list"): {
                "entries": entries,
                "eta": {"estimate": True, "basis": "past week", "total_minutes": 40, "items": forecasts},
            },
            ("why",): {"queue": {"stalls": ["item 7: merge rule: #7 is diverged against main"]}},
            ("why", "main"): {"runs": [{"status": "completed", "conclusion": "success"}]},
            ("status", "--activity"): {
                "prs": {
                    "open_list": [
                        {"repo": REPO, "number": 7, "title": "Keep focus", "why": "merge state BEHIND"},
                        {"repo": REPO, "number": 8, "why": "CI red: tests"},
                        {"repo": "example/other", "number": 7, "why": "merge state BEHIND"},
                    ]
                }
            },
        }

    def read(self, *args):
        return Answer(self.docs.get(args, {}), None, NOW)


def test_batch_members_have_one_card_row_but_individual_links_and_no_solo_eta_or_action(monkeypatch):
    entries = [
        MEMBER,
        {**MEMBER, "pr": "8", "key": "8", "wait_reason": "checks pending: Lint"},
        {**MEMBER, "pr": "9", "key": "9", "detail": "not armed: waits for batch #19, then joins the next batch"},
        {**MEMBER, "pr": "19", "key": "19", "detail": ""},
    ]
    monkeypatch.setattr(sm, "now", lambda: NOW)
    service = sm.SmService(sm.SmSettings())
    service.client = Reports(entries)
    queue = service.queue()
    assert [item.batch_pr for item in queue.items] == [19, 19, None]  # the group itself is no change that waits
    assert not _forecast.eligible(queue.items[0])
    assert queue.items[2].unarmed
    assert [row.key for row in queue.eta.items] == ["9", "19"]
    assert queue.eta.total_minutes is None
    rows = sm.queue_page(service).more.sections[0].rows
    assert [row.value for row in rows] == [
        "In batch #19",
        "In batch #19",
        "Auto-merge off",
    ]
    assert rows[0].detail == "Keep focus"
    assert [row.href for row in rows] == [f"https://github.com/{REPO}/pull/{number}" for number in [7, 8, 9]]
    card = _present.queue_widget(queue)
    assert card.items[1].text == "Next merge in about 40 min"
    assert card.items[2].text == "2 PRs in batch #19"
    assert card.items[2].effect.path == "/plugins/sm/pull-requests"
    assert card.items[3].detail == "Waiting for next batch"
    assert card.items[3].effect.url == f"https://github.com/{REPO}/pull/9"
    report = sm.factory(service)
    first, second, unrelated = report.flow.prs.items
    for member in [first, second]:
        assert member.eta is None
        assert member.state == member.timing == "In batch #19"
        assert not member.action
        assert not member.inspect_command
    assert unrelated.action == "Update branch"
    assert report.next[-1].eta == NOW + timedelta(minutes=40)


def test_a_single_batch_member_keeps_its_pr_link_and_cannot_announce_a_merge():
    queue = _read.queue(Reports([MEMBER]), as_of=NOW)
    assert queue.eta is None
    card = _present.queue_widget(queue)
    assert len(card.items) == 2
    assert card.items[1].detail == "In batch #19"
    assert card.items[1].effect.url == f"https://github.com/{REPO}/pull/7"
    assert "Queue estimate" not in _present.queue_page(queue).model_dump_json()


def test_same_number_in_another_repository_never_combines_unrelated_groups():
    other = {**MEMBER, "repo": "example/other", "key": "other #7"}
    queue = _read.queue(Reports([MEMBER, other]), as_of=NOW)
    card = _present.queue_widget(queue)
    assert [item.detail for item in card.items[1:]] == ["In batch #19", "In batch #19"]
    assert [item.effect.url for item in card.items[1:]] == [
        "https://github.com/example/heinzel/pull/7",
        "https://github.com/example/other/pull/7",
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"detail": "in batch #19 earlier"},
        {"detail": "not armed: waits for batch #19"},
        {"detail": "in batch #19\n"},
        {"detail": "in batch #0"},
        {"detail": "in batch #7"},
        {"detail": "", "wait_reason": "in batch #19"},
        {"status": "needs work"},
        {"status": "merged"},
    ],
)
def test_only_an_exact_current_membership_marker_identifies_a_batch(changes):
    assert _read.batch_pr({**MEMBER, **changes}) is None
