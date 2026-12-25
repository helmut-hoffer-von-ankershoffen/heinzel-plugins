"""One measured clock across presentation, the factory, the CLI and MCP."""

from datetime import UTC, datetime, timedelta

import pytest

from heinzel_sm import _connections, _control, _forecast, _overview, _read
from heinzel_sm._facts import Reading
from heinzel_sm._models import FactoryFlow, FactoryItem, FactoryStage, Host
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit
START = datetime(2026, 12, 20, 10, tzinfo=UTC)
REPO = "org/heinzel"
ITEM = {"key": "7", "status": "queued", "repo": REPO, "pr": "7", "added": START.timestamp()}
FORECAST = {"basis": "past week", "estimate": True, "items": [{"key": "7", "minutes": 12}], "total_minutes": 12}
GREEN = {"runs": [{"status": "completed", "conclusion": "success"}]}


def view(now, *, report=None, ci=GREEN, item=ITEM, state=None):
    def source(data):
        return Reading("Source", "test", Answer(data, None, START), now, 15)

    why = source({"queue": state or {}})
    queue = source({"entries": [item], "eta": FORECAST if report is None else report})
    main = source(ci)
    rows, by_pr = _overview._next_rows(why, queue, main, None, now)
    raw = _read.queue_snapshot(why.answer, queue.answer, main.answer, {})
    projected = _forecast.project(raw, START, now)
    flow = FactoryFlow(prs=FactoryStage(items=[FactoryItem(id="#7", repo=r, pr=7) for r in (REPO, "other/heinzel")]))
    return rows, projected, _connections.timed(flow, queue, rows[0], by_pr)


def test_refresh_does_not_move_a_merge_and_the_number_alone_is_never_a_join():
    for age in (0, 4, 8, 12, 14):
        rows, queue, flow = view(START + timedelta(minutes=age))
        expected = START + timedelta(minutes=12) if age < 12 else None
        first, other = flow.prs.items
        assert first.eta == rows[1].eta == expected
        assert first.queued_at == START
        assert other.eta is None
        assert other.queued_at is None
        assert queue.eta.items[0].minutes == queue.eta.total_minutes == (12 - age if age < 12 else None)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"state": {"merge_freeze": True}},
        {"state": {"held": "main red"}},
        {"state": {"stalls": ["item 7: merge rule: #7 is diverged against main"]}},
        {"item": {**ITEM, "detail": "not armed: main is red"}},
        {"report": {**FORECAST, "after_blockers": True}},
        {"report": {**FORECAST, "items": 2 * FORECAST["items"]}},
        {"report": {**FORECAST, "items": [{"key": "7", "minutes": 2, "at": "invalid"}]}},
        {"ci": {"runs": [{"status": "queued"}, *GREEN["runs"]]}},
        {"ci": {}},
    ],
)
def test_blocked_unarmed_or_ambiguous_never_get_an_eta(kwargs):
    rows, _, flow = view(START, **kwargs)
    assert rows[1].eta is None
    assert all(item.eta is None for item in flow.prs.items)


def test_freshness_and_absolute_deadlines():
    deadline = START + timedelta(minutes=9)
    rows, _, flow = view(START, report={**FORECAST, "items": [{"key": "7", "at": deadline.isoformat()}]})
    assert rows[1].eta == flow.prs.items[0].eta == deadline
    rows, _, flow = view(START + timedelta(minutes=16))
    assert len(rows) == 1
    assert flow.prs.items[0].eta is None


def test_vm_limits_do_not_imply_free_capacity():
    full = _control._offer(Host(name="pro", availability="busy", slots=2, busy_slots=2))
    missing = _control._offer(Host(name="mini", error="timeout", slots=2))
    assert (full.usable, full.busy, full.free, missing.free) == (2, 2, 0, None)
    assert _control._consequence([full, missing]) == "0 free · 2 busy · 1 of 2 hosts measured"
    for state in ("busy", "online", ""):
        assert _control._offer(Host(name="air", availability=state, slots=2)).free is None


def test_a_successful_run_is_not_credited_at_start():
    run = {**GREEN["runs"][0], "created": START.isoformat()}
    completed = START + timedelta(minutes=10)
    (event,) = _overview._green_runs(Answer({"runs": [run]}, None, completed))
    assert event.at == START
    assert "started" in event.text
    (event,) = _overview._green_runs(
        Answer({"runs": [{**run, "completed_at": completed.isoformat()}]}, None, completed)
    )
    assert event.at == completed
    assert event.text == "main CI passed"


@pytest.mark.parametrize("old", [("why",), ("queue", "list"), ("why", "main")])
def test_one_stale_answer_withdraws_all_queue_forecasts(monkeypatch, old):
    import heinzel_sm as sm

    stamp = START + timedelta(minutes=16)
    monkeypatch.setattr(sm, "now", lambda: stamp)
    documents = {
        ("queue", "list"): {
            "entries": [ITEM],
            "eta": {**FORECAST, "total_minutes": 45, "items": [{"key": "7", "minutes": 45}]},
            "stats": {"queued": 1, "merged_24h": 18},
        },
        ("why", "main"): GREEN,
        ("why",): {"queue": {}},
    }

    class Client:
        def read(self, *args):
            return Answer(documents.get(args, {}), None, START if args == old else stamp)

    service = sm.SmService(sm.SmSettings(stale_minutes=15))
    service.client = Client()
    queue = service.queue()
    assert queue.eta is None
    assert queue.stats.merged_24h == 18
    assert queue.items[0].number == 7
    assert "Next merge" not in sm.queue_page(service).model_dump_json()
    assert "ETA" not in sm.queue_page(service).model_dump_json()
