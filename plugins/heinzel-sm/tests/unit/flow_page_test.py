"""The Flow tab's data: every row of `sm flow` is checked, an odd one becomes a gap, an unknown stays unknown."""

import json
import runpy
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console
from sm_fakes import FIXTURES, FakeRun

from heinzel_sm import SmService, render_flow
from heinzel_sm._flow_page import MOST, STATIONS, build
from heinzel_sm._models import Problem, SmSettings
from heinzel_sm._sm import Answer, SmClient

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)
MADE_UP = runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "flow_fixture.py"))


def scene(name, **changes):
    return MADE_UP["flow"](name, NOW) | changes


def page(data, at=NOW):
    return build(Answer(data, None, at), at, 15)


@pytest.mark.parametrize("name", MADE_UP["SCENES"])
def test_every_made_up_day_fits_the_contract(name):
    data = scene(name)
    assert data == scene(name)  # the same day every time, or the gallery would change by itself
    seen = page(json.loads(json.dumps(data)))
    assert seen.problem is None
    assert seen.flow is not None
    assert [station.id for station in seen.flow.stations] == list(STATIONS)
    assert len(seen.flow.items) == len(data["items"]) <= MOST
    assert seen.flow.gaps == data["gaps"]  # nothing was dropped
    known = {item.key for item in seen.flow.items}
    assert all(worker.doing in known for worker in seen.flow.workers if worker.doing)


def test_an_odd_row_is_a_gap_and_never_takes_the_picture_away():
    good, bad = scene("quiet")["items"][:2]
    data = scene(
        "quiet", items=[good, bad | {"station": "moon"}, {"key": "x"}], workers=["nobody"], gaps=["No GitHub."]
    )
    flow = page(data).flow
    assert [item.key for item in flow.items] == [good["key"]]
    assert flow.gaps == ["No GitHub.", "2 changes could not be read.", "1 worker could not be read."]


def test_an_odd_optional_field_is_unknown_and_its_row_stays():
    row = scene("quiet")["items"][0]
    odd = {
        "says": 7,
        "kind": "epic",
        "pr": -3,
        "sha": "main; rm",
        "version": "../../x",
        "repo": "elsewhere",
        "priority": 9,
    }
    item = page(scene("quiet", items=[row | odd])).flow.items[0]
    assert item.model_dump(include=set(odd)) == dict.fromkeys(odd)
    assert item.title == row["title"]


def test_a_title_is_one_visible_line():
    row = scene("quiet")["items"][0] | {"title": "Two\nlines\u202e and\u200b  gaps\x07"}
    assert page(scene("quiet", items=[row])).flow.items[0].title == "Two lines and gaps"


def test_a_station_sm_leaves_out_is_there_with_its_time_unknown():
    flow = page(scene("quiet", stations=[])).flow
    assert [station.title for station in flow.stations] == list(STATIONS.values())
    assert {(station.median_minutes, station.count, station.left) for station in flow.stations} == {(None, None, None)}


def test_a_change_named_twice_is_drawn_once():
    row = scene("quiet")["items"][0]
    assert len(page(scene("quiet", items=[row, row])).flow.items) == 1


@pytest.mark.parametrize(
    ("data", "kind", "fix"),
    [
        ({"format": 2}, "outdated", "Update the Steuermaschine plugin."),
        ({}, "failed", "Try `sm flow` in a terminal."),
        ({"format": 1}, "failed", "Try `sm flow` in a terminal."),
    ],
)
def test_an_answer_of_another_shape_says_what_to_do(data, kind, fix):
    seen = page(data)
    assert seen.flow is None
    assert (seen.problem.kind, seen.problem.fix) == (kind, fix)


def test_age_counts_from_the_moment_sm_wrote_not_from_the_copy():
    data = scene("quiet")
    late = NOW + timedelta(minutes=47)
    seen = build(Answer(data, None, late), late, 15)
    assert (seen.age_minutes, seen.is_stale) == (47, True)
    assert not page(data).is_stale


def service(tmp_path, run):
    settings = SmSettings(read_from="sm", snapshot_dir=str(tmp_path))
    made = SmService(settings)
    made.client = SmClient(settings, run=run, background=False)
    return made


def test_an_sm_without_the_command_is_no_error_and_the_old_overview_stays(tmp_path):
    said = '{"error":"No such command \'flow\'.","code":2,"hint":"sm --help"}'  # what sm 0.72.3 answers
    seen = service(tmp_path, FakeRun({("flow",): (2, said, "")})).flow()
    assert seen.flow is None
    assert seen.problem.kind == "outdated"
    assert seen.problem.message == "The sm on this Mac does not record the flow yet."
    assert seen.overview is not None
    assert seen.overview.verdict.sentence


def test_another_failure_says_so_without_the_old_overview(tmp_path):
    seen = service(tmp_path, FakeRun({("flow",): (1, "", "disk full")})).flow()
    assert isinstance(seen.problem, Problem)
    assert "disk full" in seen.problem.message
    assert seen.overview is None


def test_the_terminal_shows_one_row_per_station(tmp_path):
    seen = service(tmp_path, FakeRun()).flow()
    assert seen.flow is not None
    assert seen.flow.as_of == datetime.fromisoformat(json.loads((FIXTURES / "flow.json").read_text())["as_of"])
    assert render_flow(seen).row_count >= len(STATIONS)


HOSTILE = {
    "parser chokes on [/] tags": "a test failed [bold",
    "see [link=http://evil.example]the fix[/link]": "[red]nothing[/red]",
}


def test_the_terminal_shows_every_word_of_sm_as_it_is():
    items = [
        row | {"key": f"b:{index}", "title": title, "stuck": stuck, "station": "checks"}
        for index, (title, stuck) in enumerate(HOSTILE.items())
        for row in scene("busy")["items"][:1]
    ]
    data = scene("busy", items=items, gaps=["[/] is missing"])
    data["stations"][3]["title"] = "Checks [/x]"
    told = StringIO()
    Console(file=told, width=200, force_terminal=True).print(render_flow(page(data)))
    shown = told.getvalue()
    # Rich can wrap a cell between the title and its reason even on a wide console.
    details = " ".join(line.split("│")[2].strip() for line in shown.splitlines() if line.startswith("│"))
    for title, stuck in HOSTILE.items():
        assert f"{title}: {stuck}" in details
    assert "Being tested" in shown
    assert "Checks" not in shown  # one name for a step on every tab, not the one sm sends
    assert "[/] is missing" in shown
    assert "\x1b]8;" not in shown  # no link of the terminal's own
    refused = page(scene("busy")).model_copy(
        update={"flow": None, "problem": Problem(kind="failed", message="no [/] answer", fix="[/] again")}
    )
    told = StringIO()
    Console(file=told, width=200).print(render_flow(refused))
    assert "no [/] answer" in told.getvalue()
    assert "[/] again" in told.getvalue()


def test_a_list_that_is_too_long_keeps_what_is_open_and_counts_the_rest():
    row = scene("busy")["items"][0]
    released = [row | {"key": f"r:{index}", "station": "released"} for index in range(200)]
    under_way = [row | {"key": f"b:{index}", "station": "checks"} for index in range(60)]
    flow = page(scene("busy", items=[*released, *under_way])).flow
    assert flow is not None
    assert (len(flow.items), flow.cut) == (MOST, 60)
    assert sum(item.station == "checks" for item in flow.items) == 60
    assert flow.gaps == []  # nobody can do anything about it: the sentence and the lists count them


@pytest.mark.parametrize(
    "told",
    [
        {"unlisted": 30},  # sm from the version with the history on
        {"gaps": ["30 more changes are counted at their station but not listed.", "No GitHub."]},  # sm before it
    ],
)
def test_what_sm_counts_but_does_not_name_is_a_number_and_no_warning(told):
    data = scene("quiet", gaps=["No GitHub."])
    del data["unlisted"]
    flow = page(data | told).flow
    assert flow is not None
    assert (flow.cut, flow.gaps) == (30, ["No GitHub."])


def test_of_too_many_candidates_the_newest_stay_and_of_the_workers_those_at_work():
    train = scene("busy")["candidates"][0]
    trains = [
        train | {"version": f"1.5.{index}", "at": (NOW - timedelta(minutes=300 - index)).isoformat()}
        for index in range(MOST + 1)
    ]
    worker = {"kind": "vm", "title": "VM", "place": "Pro"}
    idle = [worker | {"key": f"i:{index}", "state": "idle"} for index in range(MOST)]
    flow = page(scene("busy", candidates=trains, workers=[*idle, worker | {"key": "b", "state": "busy"}])).flow
    assert flow is not None
    assert flow.candidates[0].version == f"1.5.{MOST}"
    assert "1.5.0" not in {one.version for one in flow.candidates}
    assert flow.workers[0].key == "b"
    assert flow.gaps == ["1 more worker is not shown.", "1 more release candidate is not shown."]
