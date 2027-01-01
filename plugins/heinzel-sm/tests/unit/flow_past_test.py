"""The numbers over time as data: sm's history beside the flow, checked, with today's number as its last point."""

import json
import runpy
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sm_fakes import FakeRun

from heinzel_sm import TOLD, SmService, _flow_page, _flow_wire, _measures, _performance
from heinzel_sm._flow_page import build as page
from heinzel_sm._flow_past import DAYS, HOURS, build
from heinzel_sm._models import Problem, SmSettings
from heinzel_sm._sm import Answer, SmClient, allowed

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)
MADE_UP = runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "flow_fixture.py"))
SHOWN = [
    "lead_time",
    "ask_to_candidate",
    "candidates_per_hour",
    "first_try_green",
    "bugs_open",
    "bugs_found_by_owner",
    "agents_busy",
    "vms_busy",
]


def answer(data):
    return Answer(data, None, NOW)


def past(days=90, scene="busy", **changes):
    return answer(MADE_UP["history"](scene, NOW, days) | changes)


def flow(scene="busy", at=NOW):
    found = page(answer(MADE_UP["flow"](scene, at)), at, 15).flow
    assert found is not None
    return found


NONE = Answer(None, Problem(kind="outdated", message="Needs sm."), NOW)


@pytest.mark.parametrize("name", MADE_UP["SCENES"])
def test_the_last_point_of_every_number_is_the_number_of_now(name):
    now = flow(name)
    found = build(past(1, name), past(90, name), now)
    assert found is not None
    assert found.hours is not None
    assert found.days is not None
    for part, size in ((found.hours, 25), (found.days, 91)):
        assert len(part.slots) == size
        assert part.slots[-1].until == now.as_of
        assert list(part.measures) == SHOWN
        for key, series in part.measures.items():
            assert (series.values[-1], series.cases[-1]) == (now.measures[key].now, now.measures[key].cases)
            assert len(series.values) == len(series.cases) == size
        for station in now.stations:
            stays = part.stations[station.id]
            assert (stays.counts[-1], stays.minutes[-1], stays.left[-1]) == (
                station.count,
                station.median_minutes,
                station.left,
            )


def test_a_flow_read_a_minute_later_sets_the_last_point():
    """The flow is read every minute, its history every few: the curve must not end beside the card."""
    data = MADE_UP["history"]("busy", NOW, 90)
    now = flow("quiet", NOW + timedelta(minutes=2))
    found = build(NONE, answer(data), now)
    assert found is not None
    assert found.days is not None
    series = found.days.measures["lead_time"]
    assert series.values[-1] == now.measures["lead_time"].now != data["measures"]["lead_time"]["values"][-1]
    assert series.values[:-1] == data["measures"]["lead_time"]["values"][:-1]
    assert found.days.slots[-1].until == now.as_of


def test_a_time_without_a_record_stays_unknown():
    found = build(NONE, past(), flow())
    assert found is not None
    assert found.hours is None  # sm did not tell the hours
    assert found.days is not None
    values = found.days.measures["lead_time"].values
    assert values[0] is None
    assert values[-1 - MADE_UP["_LOST"]] is None
    assert None not in values[-MADE_UP["_LOST"] :]


def test_a_series_that_does_not_fit_is_left_out_and_the_others_stay():
    data = MADE_UP["history"]("busy", NOW, 90)
    data["measures"] |= {
        "lead_time": data["measures"]["lead_time"] | {"values": [1, 2]},
        "bugs_open": data["measures"]["bugs_open"] | {"values": ["many"] * 91},
        "moon_phase": data["measures"]["vms_busy"],
        "vms_busy": None,
    }
    first, second, *rest = data["stations"]
    data["stations"] = [first | {"counts": [1]}, second | {"id": "moon"}, "nobody", *rest]
    found = build(NONE, answer(data), flow())
    assert found is not None
    assert found.days is not None
    assert sorted(found.days.measures) == sorted(set(SHOWN) - {"lead_time", "bugs_open", "vms_busy"})
    assert list(found.days.stations) == ["review", "checks", "queue", "main", "candidate", "released"]


@pytest.mark.parametrize(
    "changes",
    [
        {"format": 2},
        {"slots": []},
        {"slots": "none"},
        {"slots": [{"since": "2026-01-14T10:05:00Z", "until": "soon"}] * 3},
        {"slots": [{"since": "2026-01-14T10:05:00Z", "until": "2026-01-15T10:05:00Z"}] * 101},
    ],
)
def test_a_history_of_another_shape_is_none(changes):
    assert build(NONE, past(90, **changes), flow()) is None


def test_measures_and_stations_of_another_shape_are_empty():
    found = build(NONE, past(90, measures=[], stations={}), flow())
    assert found is not None
    assert found.days is not None
    assert (found.days.measures, found.days.stations) == ({}, {})


def test_a_history_hours_older_than_the_flow_is_not_shown():
    old = Answer(MADE_UP["history"]("busy", NOW - timedelta(hours=4), 90), None, NOW)
    assert build(old, old, flow()) is None


def service(tmp_path, run):
    settings = SmSettings(read_from="sm", snapshot_dir=str(tmp_path))
    made = SmService(settings)
    made.client = SmClient(settings, run=run, background=False)
    return made


def test_the_page_reads_the_flow_its_past_and_what_other_tabs_know_and_each_only_once(tmp_path):
    run = FakeRun()
    seen = service(tmp_path, run).flow()
    assert seen.history is not None
    assert seen.history.hours is not None
    assert seen.history.days is not None
    assert sorted(run.sm_calls()) == sorted(
        [
            ["flow"],
            list(HOURS),
            list(DAYS),
            # Today and the footer use the same release evidence, even on the flow page.
            ["release"],
            ["status", "--metrics"],
            # main is red here: who is on it, and since when
            *map(list, (*TOLD, _flow_wire.CLAIMS, _flow_wire.WORK)),
            *map(list, (_flow_page.WEEK, _performance.ARGS, _measures.ARGS)),
        ]
    )
    assert allowed(HOURS)
    assert allowed(DAYS)
    assert not allowed(("flow", "--history"))


@pytest.mark.parametrize("said", ["No such option: --history", "No such option: --history Did you mean --help?"])
def test_an_sm_without_a_history_shows_now_as_before(tmp_path, said):
    refused = (2, json.dumps({"error": said, "code": 2}), "")
    seen = service(tmp_path, FakeRun({HOURS: refused, DAYS: refused})).flow()
    assert seen.history is None
    assert (seen.problem, seen.overview) == (None, None)
    assert seen.flow is not None
    assert seen.flow.measures


def test_without_a_flow_there_is_no_history(tmp_path):
    seen = service(tmp_path, FakeRun({("flow",): (1, "", "disk full")})).flow()
    assert (seen.flow, seen.history) == (None, None)
