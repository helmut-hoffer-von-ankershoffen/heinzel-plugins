"""One recorded request, one absolute deadline on the workflow, CLI, MCP and Releases views."""

from datetime import UTC, datetime, timedelta

import pytest

import heinzel_sm as sm
from heinzel_sm._models import SmSettings
from heinzel_sm._sm import Answer, SmClient

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 20, 10, tzinfo=UTC)
CORE = "example/heinzel"
VERSION = "0.9.99rc15"
RELEASE = {
    "candidate": VERSION,
    "candidate_pr": 1390,
    "candidate_requested_at": "2026-12-20T09:56:36Z",
    "candidate_pr_opened_at": "2026-12-20T09:59:04Z",
}
DUE = datetime(2026, 12, 20, 10, 36, 36, tzinfo=UTC)


class Reports:
    def __init__(self):
        self.now = NOW
        self.flight = {"active": False, "version": ""}
        self.release = RELEASE.copy()
        self.pr = {"repo": CORE, "number": 1390, "state": "pending", "why": "checks still run"}
        self.history = {}
        self.tags = []
        self.stale = set()
        for i, minutes in enumerate((32, 38, 42, 48)):
            version = f"0.9.99rc{11 + i}"
            published = NOW - timedelta(hours=4 - i)
            self.tags.append({"repo": CORE, "tag": "v" + version, "published_at": published.isoformat()})
            self.history["why", version] = {
                "newest": {
                    "version": version,
                    "start_kind": "request",
                    "start": (published - timedelta(minutes=minutes)).isoformat(),
                    "published_at": published.isoformat(),
                }
            }

    def read(self, *args):
        data = {
            ("why",): {"release": self.flight, "queue": {}},
            ("release",): self.release,
            ("status", "--activity"): {"releases": self.tags, "prs": {"open_list": [self.pr]}, "unknown": []},
            **self.history,
        }
        stamp = NOW - timedelta(hours=3) if args in self.stale else self.now
        return Answer(data.get(args, {}), None, stamp)

    saved = read


def service(monkeypatch):
    subject = sm.SmService(SmSettings())
    reports = Reports()
    subject.client = reports
    monkeypatch.setattr(sm, "now", lambda: reports.now)
    return subject, reports


def test_factory_deadline_is_fixed_to_request_even_before_why_knows_the_pr(monkeypatch):
    subject, reports = service(monkeypatch)
    for minutes in (0, 20, 41):
        reports.now = NOW + timedelta(minutes=minutes)
        factory = sm.factory(subject)
        row = factory.next[0]
        item = factory.flow.rcs.items[0]
        assert item.id == VERSION
        assert item.pr == 1390
        assert item.repo == CORE
        assert item.eta == row.eta == (DUE if minutes < 40 else None)
        assert item.timing_detail == row.detail
        assert "40 min median over 4 RCs" in row.detail
        assert ("past" in row.detail) == (minutes > 40)
        candidate = subject.releases().candidates[0]
        assert candidate.elapsed_from == "request"
        assert candidate.median_minutes == 40
        assert candidate.eta_minutes == (pytest.approx(36.6 - minutes) if minutes < 40 else None)


@pytest.mark.parametrize(
    "problem",
    ["wrong version", "wrong PR", "blocked", "red", "published", "too few", "stale", "future", "order", "unverified"],
)
def test_missing_or_conflicting_evidence_removes_deadline(monkeypatch, problem):
    subject, reports = service(monkeypatch)
    if problem == "wrong version":
        reports.flight.update(active=True, version="0.9.99rc16")
    if problem == "wrong PR":
        reports.flight.update(active=True, version=VERSION, pull_request=12)
    if problem == "blocked":
        reports.flight.update(active=True, version=VERSION, blockers=["waiting"])
    if problem == "red":
        reports.pr["why"] = "CI red: smoke"
    if problem == "published":
        reports.tags.append({"repo": CORE, "tag": "v" + VERSION, "published_at": NOW.isoformat()})
    if problem == "too few":
        reports.tags = reports.tags[-2:]
    if problem == "stale":
        reports.stale.add(("why",))
    changes = {
        "future": {"candidate_requested_at": (NOW + timedelta(minutes=1)).isoformat()},
        "order": {"candidate_pr_opened_at": "2026-12-20T09:56:00Z"},
        "unverified": {"candidate_requested_at": ""},
    }
    reports.release.update(changes.get(problem, {}))
    factory = sm.factory(subject)
    assert factory.next[0].eta is None
    assert all(item.eta is None for item in factory.flow.rcs.items)
    assert all(c.eta_minutes is None for c in subject.releases().candidates)


def test_saved_answer_does_not_run_or_refresh_a_command():
    client = SmClient(SmSettings(), run=lambda *a, **k: pytest.fail("unexpected SM process"))
    assert client.saved("why", VERSION) is None
    with pytest.raises(ValueError, match="read-only"):
        client.saved("release", "drive", VERSION)


def handoff(state):
    return {
        "version": VERSION,
        "state": state,
        "pr": 1390,
        "pr_opened_at": RELEASE["candidate_pr_opened_at"],
        "requested_at": RELEASE["candidate_requested_at"],
        "handed_off_at": "2026-12-20T09:59:51Z",
    }


@pytest.mark.parametrize("state", ["tagged", "published", "accepted", "rejected"])
def test_handoff_supersedes_a_lagging_pr_forecast_in_every_view(monkeypatch, state):
    subject, reports = service(monkeypatch)
    reports.release["rc_handoffs"] = [handoff(state)]
    factory = sm.factory(subject)
    item = next(item for item in factory.flow.rcs.items if item.id == VERSION)
    assert item.eta is None
    assert factory.next[0].eta is None
    assert "09:59" in item.timing_detail
    assert "median" not in item.timing_detail
    current = subject.releases()
    assert all(c.eta_minutes is None for c in current.candidates)
    assert current.active is (state in ("tagged", "published"))
    if state == "accepted":
        assert current.accepted_rc == VERSION
        assert not current.candidates
    else:
        expected = "tail running" if state == "published" else state
        assert [(c.version, c.stage) for c in current.candidates] == [(VERSION, expected)]


def test_a_handed_off_rc_stays_visible_during_overlap_and_cannot_take_the_other_eta(monkeypatch):
    subject, reports = service(monkeypatch)
    reports.release = {"rc_handoffs": [handoff("published")]}
    after = subject.releases()
    assert after.active
    assert after.version == VERSION
    assert after.phase == "tail running"
    assert after.candidates[0].elapsed_from == "request"
    reports.release.update(RELEASE, candidate="0.9.99rc16", candidate_pr=1394)
    newest, previous = subject.releases().candidates[:2]
    assert newest.version == "0.9.99rc16"
    assert newest.eta_minutes == pytest.approx(36.6)
    assert previous.version == VERSION
    assert previous.eta_minutes is None
    assert subject.releases().version == newest.version
