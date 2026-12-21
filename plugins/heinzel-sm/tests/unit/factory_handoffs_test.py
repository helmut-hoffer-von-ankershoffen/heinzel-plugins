"""Observed handoffs use only their own clocks and never disclose private join keys."""

from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest

import heinzel_sm as sm
from heinzel_sm import _connections, _flow_wire, _handoffs
from heinzel_sm._facts import Reading
from heinzel_sm._models import FactoryFlow, FactoryItem, FactoryStage
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, tzinfo=UTC)
REPO = "example/heinzel"
KEY = "a" * 64
OTHER = "b" * 64


def ago(minutes):
    return NOW - timedelta(minutes=minutes)


def stamp(minutes):
    return ago(minutes).isoformat().replace("+00:00", "Z")


def reading(data, age=0):
    return Reading("Report", "sm", Answer(data, None, ago(age)), NOW, 15)


ASSIGNED = {"bead": "abc01", "created_at": stamp(60), "assigned_at": stamp(48), "branch_key": KEY}
OPEN = {"repo": REPO, "number": 7, "opened_at": stamp(20), "branch_key": KEY}
MERGED = {**OPEN, "merged_at": stamp(6)}
QUEUED = {"repo": REPO, "pr": "7", "status": "merged", "added": ago(15).timestamp(), "bead": "abc01"}
VERSION = "1.2.3rc4"
RELEASE = {"repo": REPO, "tag": "v" + VERSION, "published_at": stamp(30)}
UPLOAD = {"name": "PyPI", "at": stamp(27), "done": True}


def links(*, assignments=(ASSIGNED,), prs=None, entries=(), work_age=0, activity_age=0):
    work = reading({"assignments": list(assignments)}, work_age)
    activity = reading({"prs": prs or {"open_list": [OPEN]}}, activity_age)
    queue = reading({"entries": list(entries)}, 4)
    return _connections.build(FactoryFlow(), activity, queue, reading({}), {}, work=work)[:2]


def test_closed_assignments_and_open_prs_have_independent_history_and_receipts():
    other = {"bead": "abc02", "created_at": stamp(82), "assigned_at": stamp(55), "branch_key": OTHER}
    prs = {"open_list": [{**OPEN, "number": 9, "opened_at": stamp(26), "branch_key": OTHER}], "merged_list": [MERGED]}
    first, second = links(assignments=[ASSIGNED, other], prs=prs, entries=[QUEUED], work_age=1, activity_age=2)
    assert first.label == "Ticket created → worktree assigned (backlog wait)"
    assert first.read_at == ago(1)
    assert [(s.label, s.minutes, s.at) for s in first.samples] == [("abc02", 27, ago(55)), ("abc01", 12, ago(48))]
    assert [(s.bead, s.repo, s.pr) for s in first.samples] == [("abc02", "", None), ("abc01", "", None)]
    assert [s.started_at for s in first.samples] == [ago(82), ago(60)]
    assert [s.started_at for s in second.samples] == [ago(55), ago(48)]
    assert first.median_minutes is None  # under MIN_SAMPLES: the samples, no median
    assert second.label == "Worktree assigned → PR opened"
    assert second.read_at == ago(2)
    assert [(s.label, s.minutes, s.at) for s in second.samples] == [("Core #9", 29, ago(26)), ("Core #7", 28, ago(20))]
    assert [(s.bead, s.repo, s.pr) for s in second.samples] == [("abc02", REPO, 9), ("abc01", REPO, 7)]
    assert second.median_minutes is None  # under MIN_SAMPLES: the samples, no median
    assert second.secondary.label == "Queued → merged"
    assert second.secondary.read_at == ago(4)
    assert second.secondary.median_minutes is None  # under MIN_SAMPLES: the samples, no median
    assert second.secondary.samples[0].at == ago(6)
    queued = second.secondary.samples[0]
    assert queued.started_at == ago(15)
    assert (queued.bead, queued.repo, queued.pr) == ("", REPO, 7)


@pytest.mark.parametrize("key", ["", None, "A" * 64, "a" * 63, "a" * 65, "g" * 64, "fix/abc01", [], {}])
def test_optional_or_invalid_keys_never_join_even_when_equal(key):
    first, second = links(
        assignments=[{**ASSIGNED, "branch_key": key}], prs={"open_list": [{**OPEN, "branch_key": key}]}
    )
    assert [s.minutes for s in first.samples] == [12]
    assert first.median_minutes is None  # under MIN_SAMPLES: the samples, no median
    assert second.samples == []
    assert second.secondary is None


@pytest.mark.parametrize(
    "change",
    [
        {"created_at": stamp(47)},
        {"assigned_at": stamp(-1)},
        {"created_at": "2026-01-15T08:30:00"},
        {"assigned_at": None},
        {"bead": "/private/path"},
        {"created_at": "2026-30-10T09:10:00Z"},
    ],
)
def test_invalid_assignment_withdraws_both_times(change):
    first, second = links(assignments=[{**ASSIGNED, **change}])
    assert first.samples == second.samples == []


@pytest.mark.parametrize(
    "change",
    [
        {"opened_at": ""},
        {"opened_at": stamp(-1)},
        {"opened_at": stamp(49)},
        {"opened_at": stamp(5)},
        {"branch_key": OTHER},
        {"number": False},
        {"repo": ""},
        {"bead": "abc02"},
        {"bead": "/private/claimed-bead"},
        {"opened_at": "2026-01-15T09:46:00"},
    ],
)
def test_no_opening_never_borrows_a_queue_or_merge_timestamp(change):
    _, second = links(prs={"merged_list": [{**MERGED, **change}]}, entries=[QUEUED])
    assert second.label == "Queued → merged"
    assert second.secondary is None


@pytest.mark.parametrize(
    "changes",
    [
        {"assignments": [ASSIGNED, {**ASSIGNED, "bead": "abc02", "assigned_at": ""}]},
        {"assignments": [ASSIGNED, {**ASSIGNED, "branch_key": OTHER}]},
        {"prs": {"open_list": [OPEN], "merged_list": [{**MERGED, "number": 8, "opened_at": ""}]}},
        {"prs": {"open_list": [OPEN], "merged_list": [{**MERGED, "branch_key": OTHER}]}},
        {"entries": [QUEUED, {**QUEUED, "bead": "abc02"}]},
        {"entries": [{**QUEUED, "bead": "/private"}]},
        {"activity_age": 16},
        {"work_age": 16},
        {"prs": {"open_list": [{**OPEN, "opened_at": stamp(1)}]}, "activity_age": 2},
    ],
)
def test_ambiguous_stale_or_future_reports_do_not_prove_a_match(changes):
    _, second = links(**changes)
    assert second.samples == []


def test_queue_claims_use_full_repository_and_number():
    other = {**QUEUED, "bead": "abc02"}
    _, second = links(entries=[{**other, "repo": "other/heinzel"}, {**other, "pr": 8}, {**QUEUED, "bead": ""}])
    assert [s.minutes for s in second.samples] == [28]
    assert second.median_minutes is None  # under MIN_SAMPLES: the samples, no median
    assert second.secondary is None


def test_related_prs_adds_a_bead_to_the_exact_pr_without_a_public_branch():
    work = reading({"assignments": [ASSIGNED]})
    activity = reading({"prs": {"open_list": [OPEN]}})
    _, matches = _handoffs.intervals(work, activity, reading({}))
    pull = FactoryItem(id="#7", repo=REPO, pr=7, state="open")
    other_repo = pull.model_copy(update={"repo": "other/heinzel"})
    other_pr = pull.model_copy(update={"id": "#8", "pr": 8})
    tree = FactoryItem(id="checkout", bead="abc01")
    pulls = FactoryStage(items=[pull, other_repo, other_pr])
    result = _handoffs.related_prs(pulls, FactoryStage(items=[tree]), matches)
    assert result.items == [pull.model_copy(update={"bead": "abc01"}), other_repo, other_pr]


@pytest.mark.parametrize(
    ("pull_change", "tree_changes"),
    [
        ({"bead": "abc02"}, [{}]),
        ({}, []),
        ({}, [{}, {"id": "duplicate-checkout"}]),
        ({}, [{"bead": "abc02"}]),
        ({}, [{"repo": "other/heinzel"}]),
        ({}, [{"pr": 8}]),
        ({"branch": "fix/pull"}, [{"branch": "fix/tree"}]),
    ],
)
def test_related_prs_preserves_items_when_visible_work_disagrees(pull_change, tree_changes):
    pull = FactoryItem(**{"id": "#7", "repo": REPO, "pr": 7, **pull_change})
    trees = [FactoryItem(**{"id": "checkout", "bead": "abc01", **change}) for change in tree_changes]
    matches = [_handoffs.Opening((REPO, 7), "abc01", ("Core #7", ago(48), ago(20)))]
    stage = FactoryStage(count=1, items=[pull])
    assert _handoffs.related_prs(stage, FactoryStage(items=trees), matches) == stage


def test_latest_24_assignments_do_not_depend_on_current_building_rows():
    rows = [{"bead": f"abc{i}", "created_at": stamp(2 * i), "assigned_at": stamp(i)} for i in range(1, 30)]
    first, _ = links(assignments=rows)
    assert [s.minutes for s in first.samples] == list(range(24, 0, -1))
    assert first.median_minutes == 12.5


def test_work_projection_only_keeps_bounded_fields_and_factory_reads_once(monkeypatch):
    bad = {"bead": "/home/person", "assigned_at": "secret", "branch_key": "private/branch"}
    work = {
        "open": 2,
        "building": [{"bead": "abc01", "repo": REPO, "worktree": "/private/worktree/checkout"}],
        "assignments": [{**ASSIGNED, "path": "/private/file", "title": "secret"}, bad],
    }
    projected = _flow_wire.project(_flow_wire.WORK, work)
    assert projected["assignments"] == [ASSIGNED, dict.fromkeys(ASSIGNED, "")]
    assert _flow_wire.project(_flow_wire.WORK, projected) == projected
    calls = Counter()
    reports = {
        _flow_wire.WORK: work,
        ("status", "--activity"): {"prs": {"open_list": [{**OPEN, "branch": "/private/branch"}]}},
    }

    class Client:
        def read(self, *args):
            calls[args] += 1
            return Answer(reports.get(args, {}), None, NOW)

    monkeypatch.setattr(sm, "now", lambda: NOW)
    service = sm.SmService(sm.SmSettings())
    service.client = Client()
    report = sm.factory(service)
    assert calls[_flow_wire.WORK] == calls["status", "--activity"] == 1
    assert [s.minutes for s in report.connections[1].samples] == [28]
    assert report.connections[1].median_minutes is None  # under MIN_SAMPLES: the samples, no median
    flow = report.flow.model_copy(
        update={
            "agents": report.flow.agents.model_copy(update={"count": 7, "running": None}),
            "subagents": report.flow.subagents.model_copy(update={"count": 4, "running": 0}),
        }
    )
    table = sm.render_factory(report.model_copy(update={"flow": flow}))
    rows = dict(zip(table.columns[0].cells, table.columns[1].cells, strict=True))
    assert "Open tickets" in rows
    assert rows["Assigned worktrees"].startswith("1 ·")
    assert rows["Agents"].startswith("7 reported, running not verified ·")  # the count is said, not hidden
    assert rows["Subagents"].startswith("0 running ·")
    (pull,) = report.flow.prs.items
    (tree,) = report.flow.worktrees.items
    (bead,) = report.flow.beads.items
    assert (pull.repo, pull.pr, pull.branch, pull.bead) == (REPO, 7, "", bead.id)
    assert (tree.id, tree.repo, tree.bead) == ("checkout", REPO, bead.id)
    (opening,) = report.connections[1].samples
    assert (opening.repo, opening.pr, opening.bead) == (pull.repo, pull.pr, bead.id)
    assert all(value not in report.model_dump_json() for value in (KEY, "branch_key", "/private", "secret"))


def publication(*, rows=(UPLOAD,), age=2, releases=(RELEASE,), **changes):
    rc = {
        "version": VERSION,
        "published_at": stamp(30),
        "start_kind": "request",
        "start": stamp(55),
        "stages": list(rows),
        **changes,
    }
    stages = {VERSION: Answer({"newest": rc}, None, ago(age))}
    return _connections.build(FactoryFlow(), reading({"releases": list(releases)}), reading({}), reading({}), stages)[2]


def test_distribution_uses_only_github_and_the_confirmed_upload_of_the_same_rc():
    row = publication()
    assert [s.minutes for s in row.samples] == [25]
    assert row.median_minutes is None  # under MIN_SAMPLES: the samples, no median
    delivery = row.secondary
    assert delivery.label == "GitHub → PyPI"
    assert delivery.read_at == ago(2)
    assert delivery.median_minutes is None  # under MIN_SAMPLES: the samples, no median
    assert [(s.label, s.at, s.minutes) for s in delivery.samples] == [(VERSION, ago(27), 3)]
    missing_request = publication(start_kind="created", published=False)
    assert missing_request.samples == []
    assert missing_request.secondary == delivery


@pytest.mark.parametrize(
    "changes",
    [
        {"rows": []},
        {"rows": [UPLOAD, UPLOAD]},
        {"rows": [{**UPLOAD, "name": "PyPI upload"}]},
        {"rows": [{**UPLOAD, "done": 1}]},
        {"rows": [{**UPLOAD, "done": False}]},
        {"rows": [{**UPLOAD, "at": stamp(31)}]},
        {"rows": [{**UPLOAD, "at": stamp(1)}]},
        {"rows": [{**UPLOAD, "at": stamp(-1)}], "age": -2},
        {"rows": [{**UPLOAD, "at": ""}]},
        {"version": "1.2.3rc5"},
        {"published_at": stamp(31)},
        {"age": 16},
        {"releases": [RELEASE, RELEASE]},
    ],
)
def test_unconfirmed_uploads_stay_unknown(changes):
    assert publication(**changes).secondary is None
