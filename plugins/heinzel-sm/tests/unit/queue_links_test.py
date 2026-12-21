"""Keep every PR reachable and separate observed waits from supported estimates."""

from datetime import UTC, datetime

import pytest

from heinzel_sm._models import MainCi, Queue, QueueEta, QueueItem
from heinzel_sm._present import queue_page, queue_widget
from heinzel_sm._read import _queue_forecast, _queue_stalls, queue
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit
REPO = "example/heinzel"


def test_actionable_review_precedes_queued_work_without_changing_merge_order():
    class Source:
        def read(self, *args):
            queued = ["7", "4", "5", "2", "6", "3"]
            stalls = [
                f"item {key}: green checks and unmerged for 12 min: not armed: main's CI run 91 "
                "on main's tip abc has not completed; arming waits for it"
                for key in queued
            ]
            stalls.append("item 7: merge rule: #7 is diverged against main abc: update the branch")
            entries = [{"key": key, "pr": key, "repo": REPO, "status": "queued"} for key in queued]
            entries.append({"key": "1", "pr": "1", "repo": REPO, "status": "needs work", "detail": "merge conflicts"})
            reports = {
                ("why",): {"queue": {"queued": queued, "stalls": stalls}},
                ("queue", "list"): {"entries": entries},
                ("why", "main"): {"runs": [{"status": "in_progress", "run": 91}]},
                ("status", "--activity"): {"prs": {"open_list": [{"repo": REPO, "number": 7, "title": "Keep focus"}]}},
            }
            return Answer(reports[args], None, datetime.now(UTC))

    value = queue(Source())
    page = queue_page(value)
    section = page.sections[0]
    assert section.rows[: section.preview][0].value == "Resolve conflicts"
    assert [row.href for row in section.rows] == [f"https://github.com/{REPO}/pull/{n}" for n in [1, 7, 4, 5, 2, 6, 3]]
    assert section.rows[1].value == "Update branch · auto-merge off"
    assert section.rows[1].detail == "Keep focus · checks green · waited 12 min"
    assert page.summary == "Auto-merge waits for main CI on 6 PRs."
    assert "arming waits for it" not in page.model_dump_json()
    assert page.model_dump_json().count("main CI running") == 1
    assert page.sections[-1].rows[0].href == f"https://github.com/{REPO}/actions/runs/91"


def test_today_groups_check_waits_and_keeps_distinct_pr_actions_and_history():
    items = [
        QueueItem(key=str(number), state="queued", reason=reason, url=f"https://github.com/{REPO}/pull/{number}")
        for number, reason in enumerate(
            [
                "required checks not green: CI OK",
                "checks pending",
                "required checks not green: build",
                "required checks not green: lint",
            ],
            1,
        )
    ]
    value = Queue(items=items, main=MainCi(state="green"))
    card = queue_widget(value)
    assert card.items[1].text == "3 PRs awaiting green checks"
    assert card.items[1].effect.path == "/plugins/sm/pull-requests"
    assert card.items[2].detail == "Waiting for CI"
    assert card.items[2].effect.url == items[1].url
    rows = queue_page(value).sections[0].rows
    assert [row.href for row in rows] == [item.url for item in items]
    assert "lint" in rows[-1].detail


@pytest.mark.parametrize(
    "changes", [{}, {"estimate": False}, {"estimate": True, "basis": "  "}, {"estimate": True, "after_blockers": True}]
)
def test_unconfirmed_forecasts_do_not_become_merge_times(changes):
    eta = QueueEta.model_validate(
        {"basis": "past week", "total_minutes": 14, "items": [{"key": "7", "minutes": 14}], **changes}
    )
    item = QueueItem(key="7", state="queued")
    value = Queue(items=[item], main=MainCi(state="green"), eta=eta)
    assert "ETA" not in queue_page(value).model_dump_json()
    assert "Queue estimate" not in queue_page(value).model_dump_json()
    assert "Next merge" not in queue_widget(value).model_dump_json()


def test_unarmed_and_diverged_entries_cannot_announce_merge_times():
    eta = QueueEta(estimate=True, basis="past week", total_minutes=14, items=[{"key": "7", "minutes": 14}])
    for changes in (
        {"unarmed": True},
        {"reason": "branch is diverged against main"},
        {"reason": "not armed: checks pending"},
    ):
        item = QueueItem(key="7", state="queued", **changes)
        value = Queue(items=[item], main=MainCi(state="green"), eta=eta)
        assert "ETA" not in queue_page(value).model_dump_json()
        assert "Queue estimate" not in queue_page(value).model_dump_json()
        assert "Next merge" not in queue_widget(value).model_dump_json()


def test_a_non_boolean_estimate_or_hold_never_authorizes_a_forecast():
    eta = {"estimate": True, "basis": "past week"}
    assert _queue_forecast({"eta": eta}, {}).estimate
    assert not _queue_forecast({"eta": {**eta, "estimate": "true"}}, {}).estimate
    assert not _queue_forecast({"eta": eta, "blocked": "held"}, {}).estimate
    assert not _queue_forecast({"eta": eta}, {"held": "main"}).estimate


def test_a_wait_time_stays_distinct_from_an_unsupported_merge_estimate():
    item = QueueItem(key="1", state="queued", unarmed=True, reason="waiting 5 min: checks pending: Lint, Test")
    value = Queue(items=[item], main=MainCi(state="green"))
    assert queue_widget(value).items[1].detail == "Waiting for CI · 5 min"
    assert "Lint, Test" in queue_page(value).sections[0].rows[0].detail


def test_unrelated_stalls_never_hide_override_advice():
    note = "OVERRIDE main-red: allowed only after review"
    assert _queue_stalls({"stalls": ["unknown", note]}) == ({}, [note])


@pytest.mark.parametrize("samples", [[], [3, 5], [0], [-1], [float("inf")]])
def test_an_item_needs_one_positive_finite_estimate(samples):
    eta = QueueEta(estimate=True, basis="last week", items=[{"key": "1", "minutes": n} for n in samples])
    value = Queue(items=[QueueItem(key="1", state="queued")], main=MainCi(state="green"), eta=eta)
    assert "Next merge" not in queue_widget(value).model_dump_json()
    assert "ETA" not in queue_page(value).sections[0].rows[0].value


def test_today_keeps_short_distinct_reasons_and_reserves_long_detail_for_the_page():
    items = [
        QueueItem(key="1", state="queued", reason="Review required"),
        QueueItem(key="2", state="queued", reason="A very long and very specific reason to check"),
    ]
    value = Queue(items=items, main=MainCi(state="green"))
    assert [row.detail for row in queue_widget(value).items[1:]] == ["Review required", "See queue for details"]
    assert queue_page(value).sections[0].rows[-1].detail == items[1].reason


def test_today_shows_the_earliest_eligible_forecast_across_parallel_repositories():
    eta = QueueEta(
        estimate=True,
        basis="last week",
        items=[{"key": "4", "minutes": 45}, {"key": "plugins #7", "minutes": 7}, {"key": "5", "minutes": 2}],
    )
    items = [
        QueueItem(key="4", repo="org/heinzel", number=4, state="queued"),
        QueueItem(key="plugins #7", repo="org/heinzel-plugins", number=7, state="queued"),
        QueueItem(key="5", repo="org/heinzel", number=5, state="queued", unarmed=True),
    ]
    value = Queue(items=items, main=MainCi(state="green"), eta=eta)
    assert "Next merge in about 7 min" in queue_widget(value).model_dump_json()
