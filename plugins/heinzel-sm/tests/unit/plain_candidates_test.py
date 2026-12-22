"""Both ways of counting side by side: 0.9.99rc33 as before, and 0.9.100, a plain number, on Beta and then promoted."""

from datetime import UTC, datetime, timedelta

import pytest

import heinzel_sm as sm
from heinzel_sm import _candidates, _connections, _flow, _overview, _pace, _snapshot, _stage
from heinzel_sm._facts import Reading
from heinzel_sm._models import FactoryFlow, SmSettings
from heinzel_sm._read import releases
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 27, 10, tzinfo=UTC)
CORE = "example/heinzel"
RC, PLAIN, NEWER, FINAL = "0.9.99rc33", "0.9.100", "0.9.101", "0.9.99"


def ago(hours):
    return NOW - timedelta(hours=hours)


def row(version, hours, **more):
    return {"repo": CORE, "tag": f"v{version}", "published_at": ago(hours).isoformat(), **more}


OLD = [row(RC, 3), row(FINAL, 40)]  # an sm that names no stage: nothing but the text says what they are
ON_BETA = [
    row(PLAIN, 5, stage="candidate", promoted_at=""),
    row(RC, 3, stage="candidate"),
    row(FINAL, 40, stage="release"),
]
PROMOTED = [
    row(NEWER, 0.5, stage="candidate"),
    row(PLAIN, 30, stage="release", promoted_at=ago(2).isoformat()),
    row(RC, 3, stage="candidate"),
    row(FINAL, 40, stage="release"),
]


def reading(rows, **more):
    return Reading("Issues", "sm", Answer({"releases": rows, "releases_cut": [], **more}, None, NOW), NOW, 15)


def newest(version, hours, /, **changes):
    published = ago(hours)
    proof = {
        "version": version, "tag": f"v{version}", "published": True, "published_at": published.isoformat(),
        "start_kind": "request", "start": (published - timedelta(minutes=25)).isoformat(),
        "accepted": True, "rejected": False, "stages": [], **changes,
    }  # fmt: skip
    return Answer({"newest": proof}, None, NOW)


def test_the_stage_comes_from_sm_and_an_older_sm_knows_no_plain_candidate():
    assert _stage.promotions({"releases": OLD}) == {} == _stage.promotions({})
    assert _stage.promotions({"releases": ON_BETA}) == {PLAIN: None}
    elsewhere = {**row("1.2.3", 1, stage="candidate"), "repo": "example/chart"}
    known = _stage.promotions({"releases": [*PROMOTED, elsewhere]})
    assert known == {NEWER: None, PLAIN: ago(2)}
    assert [v for v in (RC, PLAIN, NEWER, FINAL) if _stage.was_candidate(v, known)] == [RC, PLAIN, NEWER]
    assert [v for v in (RC, PLAIN, NEWER, FINAL) if _stage.is_candidate(v, known)] == [RC, NEWER]


@pytest.mark.parametrize(
    ("rows", "candidates", "stable"),
    [(OLD, {3}, set()), (ON_BETA, {5, 3}, set()), (PROMOTED, {0, 3}, {2})],
)
def test_the_hourly_trend_counts_the_candidate_and_later_its_promotion_as_a_release(rows, candidates, stable):
    trends = {line.key: line.values for line in _pace.trends(reading(rows))}
    assert {23 - i for i, n in enumerate(trends["rcs"]) if n} == candidates  # hours ago
    assert {23 - i for i, n in enumerate(trends["releases"]) if n} == stable


def flow(rows):
    empty = Reading("Report", "sm", Answer({}, None, NOW), NOW, 15)
    return _flow._versions(reading(rows), empty, None, None, FactoryFlow().prs)


def test_the_flow_shows_a_plain_candidate_among_the_candidates_until_it_is_promoted():
    rcs, finals = flow(OLD)
    assert ([i.id for i in rcs.items], [i.id for i in finals.items]) == ([RC], [])
    rcs, finals = flow(ON_BETA)
    assert ([i.id for i in rcs.items], [i.id for i in finals.items]) == ([RC, PLAIN], [])
    rcs, finals = flow(PROMOTED)  # published 30 hours ago, released two hours ago
    assert ([i.id for i in rcs.items], [i.id for i in finals.items]) == ([NEWER, RC], [PLAIN])


def test_the_clocks_run_from_the_request_to_beta_and_from_beta_to_the_promotion():
    stages = {
        RC: newest(RC, 3),
        NEWER: newest(NEWER, 0.5),
        PLAIN: newest(PLAIN, 30, promoted_at="2026-12-27T08:00:00Z"),
    }
    requests, finals, delivery = _connections._publications(reading(PROMOTED), stages, ago(1))
    assert {(s.label, s.minutes) for s in requests} == {(RC, 25), (NEWER, 25), (PLAIN, 25)}
    assert [(s.label, s.minutes) for s in finals] == [(PLAIN, 28 * 60)]
    assert delivery is None  # only an rc reaches PyPI before its release
    uploaded = [{"name": "PyPI", "done": True, "at": ago(2.9).isoformat()}]
    _, _, delivery = _connections._publications(reading(PROMOTED), {RC: newest(RC, 3, stages=uploaded)}, ago(1))
    assert delivery is not None
    assert [s.label for s in delivery.samples] == [RC]


def test_a_finished_plain_candidate_is_not_read_again_for_an_upload_it_will_not_have():
    assert _connections.complete_rc(newest(PLAIN, 5), PLAIN, ago(5), NOW)
    assert not _connections.complete_rc(newest(PLAIN, 5, accepted=False), PLAIN, ago(5), NOW)
    assert not _connections.complete_rc(newest(RC, 5), RC, ago(5), NOW)  # an rc without its upload is not finished


def test_a_promoted_version_is_finished_with_its_proofs_and_its_health_check():
    stages = [
        {"name": "acceptance", "result": "success", "end": ago(29).isoformat()},
        {"name": "on Beta", "result": "promoted", "start": ago(30).isoformat(), "end": ago(2).isoformat()},
        {"name": "Mini follow", "result": "LIVE-OK", "end": ago(1).isoformat()},
    ]

    def finished(rows):
        return _overview.published_stage(Answer({"version": PLAIN, "stages": rows}, None, NOW), PLAIN, ago(30), NOW)

    assert finished(stages)
    assert not finished(stages[:2])


def test_the_events_tell_beta_and_the_release_apart():
    empty = Reading("Releases", "sm", Answer({}, None, NOW), NOW, 15)
    assert {event.text: event.at for event in _overview._releases_out(empty, reading(PROMOTED))} == {
        f"Core v{PLAIN} on Beta": ago(30),
        f"Core v{PLAIN} released": ago(2),
        f"Core v{NEWER} on Beta": ago(0.5),
        f"Core v{RC} released": ago(3),
        f"Core v{FINAL} released": ago(40),
    }


@pytest.mark.parametrize(
    ("proof", "final", "accepted"),
    [
        (newest(PLAIN, 5), FINAL, PLAIN),
        (newest(PLAIN, 5, promoted_at=ago(2).isoformat()), FINAL, None),  # the release now
        (newest(PLAIN, 5), PLAIN, None),
        (newest(RC, 5), "0.9.98", RC),
        (newest(RC, 5), FINAL, None),
    ],
)
def test_the_newest_accepted_candidate_under_either_number(proof, final, accepted):
    assert _candidates.accepted_rc({"rc": proof.data}, final) == accepted


@pytest.mark.parametrize(("promoted", "shown"), [("", [PLAIN]), ("2026-12-27T08:00:00Z", [])])
def test_a_plain_candidate_that_waits_for_its_verdict_is_in_flight(promoted, shown):
    metrics = {"rc": newest(PLAIN, 1, accepted=False, promoted_at=promoted).data}
    found = _candidates.build(final=FINAL, release={}, why={}, queue={}, metrics=metrics, now=NOW)
    assert [(c.version, c.stage) for c in found] == [(version, "tail running") for version in shown]


class Client:
    def __init__(self, **answers):
        self.answers, self.asked = answers, []

    def read(self, *command):
        self.asked.append(command)
        return self.answers.get("_".join(command).replace("--", "").replace(".", "_"), Answer({}, None, NOW))


def test_the_releases_view_knows_latest_and_reads_the_receipt_of_a_plain_candidate():
    metrics = Answer({"rc": newest(PLAIN, 5, accepted=False).data}, None, NOW)
    receipt = Answer(newest(PLAIN, 5).data, None, NOW + timedelta(seconds=5))
    client = Client(status_metrics=metrics, release=Answer({"published": FINAL}, None, NOW), why_0_9_100=receipt)
    assert releases(client, recent_versions=[FINAL, PLAIN]).accepted_rc == PLAIN  # the newer receipt settled it
    assert ("why", PLAIN) in client.asked
    client.answers["release"] = Answer({"published": PLAIN}, None, NOW)
    assert releases(client, recent_versions=[FINAL, PLAIN]).accepted_rc is None  # Latest has it: released


def test_the_producer_does_not_read_a_judged_plain_candidate_again_while_its_receipt_is_fresh(tmp_path, monkeypatch):
    asked = []

    class Reader:
        def read(self, *command):
            if command != ("status", "--activity"):
                asked.append(command)
            return Answer({"releases": ON_BETA}, None, NOW)

    monkeypatch.setattr(sm, "now", lambda: NOW)
    settings = SmSettings(snapshot_dir=str(tmp_path))
    _snapshot.save(tmp_path, ("why", PLAIN), newest(PLAIN, 5).data, None, NOW)
    sm._read_release_stages(Reader(), _snapshot.Snapshots(settings), settings)
    assert sorted(asked) == [("why", FINAL), ("why", RC)]
