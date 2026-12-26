"""The first page below the sentence: what is worked on, what was finished since the last look."""

import json
import runpy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from flow_sample import ready
from view_harness import VIEW, run_view_script

from heinzel_sm import _today
from heinzel_sm._models import ChannelNow, Problem
from heinzel_sm._performance import PerformanceHost

pytestmark = pytest.mark.unit
MADE_UP = runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "flow_fixture.py"))
NOW = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)


def at(clock, day=15):
    return f"2026-01-{day:02d}T{clock}:00Z"


def train(number, state="accepted", ended="09:00"):
    known = {"began": at("08:00"), "published": at("08:30"), "at": at(ended)}
    return known | {"version": f"1.5.0rc{number}", "state": state, "holds": []}


def change(key, station, since="09:00", **more):
    trail = [{"station": "building", "at": at("07:00")}, {"station": station, "at": at(since)}]
    row = {"key": key, "title": f"fix: change {key}", "kind": "bug", "repo": "core", "station": station}
    return row | {"since": at(since), "trail": trail, "stuck": None, "version": None, "asked_by": "agent"} | more


def flow(*items, trains=(), **more):
    names = ("asked", "building", "review", "checks", "queue", "main", "candidate", "released")
    count = {name: sum(item["station"] == name for item in items) for name in names}
    stations = [{"id": name, "title": name, "count": count[name], "median_minutes": 10} for name in names]
    data = {"as_of": at("10:00"), "since": at("10:00", 14), "stations": stations, "items": list(items)}
    data |= {"candidates": list(trains), "workers": [], "measures": {}, "hours": [], "gaps": []} | more
    return data | {"items": ready(data)}


def run(tmp_path, steps, data):
    """Run steps in Node with the page; `out` is what they set. The reader's clock stands at UTC."""
    folder = (VIEW.parent / "flow").as_uri()
    source = f"""
process.env.TZ = "UTC";
const today = await import("{folder}/today.js"), view = await import("{folder}/flow.js");
const now = Date.parse({json.dumps(data["as_of"])}), flow = {{...{json.dumps(data)}, now}};
let out;
{steps}
console.log(JSON.stringify(out));
"""
    return json.loads(run_view_script(tmp_path, source))


def test_the_macs_and_the_stable_version_are_named_for_a_person():
    macs = [PerformanceHost(host="mini", version="1.5.0rc1", sampled_at=NOW), PerformanceHost(host="air")]
    channels = [ChannelNow(name="Dev", version="1.5.0rc1"), ChannelNow(name="Stable", version="1.4.2")]
    gone = Problem(kind="signed-out", message="gh is signed out on Mini.", fix="Sign in on Mini.")
    found = _today.build([gone], _today.macs(macs), channels)
    assert [mac.name for mac in found.macs] == ["Mini"]  # of the other nobody knows the version
    assert found.stable is not None
    assert found.stable.version == "1.4.2"
    assert [need.says for need in found.needs] == ["gh is signed out on Mini."]


def test_the_work_says_what_is_stuck_and_leaves_out_what_got_in(tmp_path):
    items = [
        change("a", "checks", "09:30", stuck="a test failed: Lint"),
        change("b", "building", asked_by="owner", says="Pages open faster"),
        change("c", "main"),
        change("d", "asked"),
    ]
    found = run(tmp_path, "out = today.working(flow);", flow(*items))
    assert (found["count"], found["idle"]) == (2, [])
    assert [(row["title"], row["said"], row["when"]) for row in found["rows"]] == [
        ("Pages open faster", "Being built.", "since 09:00"),
        ("fix: change a", "Stuck: a test failed: Lint. Nobody is on it.", "since 09:30"),
    ]


def test_what_somebody_works_on_comes_first_and_what_lies_still_stands_apart(tmp_path):
    items = [
        change("a", "building", "07:00", stuck="no agent on this Mac works on it", asked_by="owner"),
        change("b", "building", asked_by="owner"),
        change("c", "building"),
        change("d", "checks", stuck="a test failed: Lint"),
        change("e", "checks", stuck="a test failed: Lint"),
    ]
    agent = {"kind": "agent", "title": "Builder", "state": "busy", "since": None}
    agents = [agent | {"key": key, "doing": key} for key in ("c", "e")]
    found = run(tmp_path, "out = today.working(flow);", flow(*items) | {"workers": agents})
    assert found["count"] == 5
    assert [(row["key"], row["said"]) for row in found["rows"]] == [
        ("e", "Stuck: a test failed: Lint. An agent looks at it."),
        ("c", "An agent builds it now."),
        ("b", "Being built."),
        ("d", "Stuck: a test failed: Lint. Nobody is on it."),
    ]
    assert [(row["key"], row["said"], row["when"]) for row in found["idle"]] == [("a", "", "since 07:00")]


def test_finished_says_one_time_the_one_from_which_it_can_be_used(tmp_path):
    items = [
        change("a", "candidate", "08:20", version="1.5.0rc1"),
        change("b", "candidate", "09:20", version="1.5.0rc2", kind="feature"),
        change("c", "candidate", "09:40", version="1.5.0rc3"),
        change("e", "main", "09:50"),
        change("f", "released", "09:10", version="2.1.0", repo="plugins", says="The clock keeps its place"),
        change("g", "released", "09:05", version="2.1.0", repo="plugins", kind="chore"),
    ]
    trains = [train(1), train(2, ended="09:45"), train(3, "rejected", ended="09:50")]
    steps = """out = today.finished(flow, Date.parse("2026-01-15T09:25:00Z"))
  .map((row) => [row.key, row.title, row.when, row.isNew, row.isUpkeep]);"""
    assert run(tmp_path, steps, flow(*items, trains=trains)) == [
        [
            "b",
            "fix: change b",
            "since 09:45",
            True,
            False,
        ],  # aboard at 09:20, before the last look; its version passed after it
        ["f", "The clock keeps its place", "since 09:10", False, False],
        ["g", "fix: change g", "since 09:05", False, True],  # only a builder notices it
        ["a", "Mended: fix: change a", "since 09:00", False, False],
    ]


def test_what_is_new_is_told_in_words_for_him_and_features_first(tmp_path):
    fast = "Pages open faster"
    says = {"a": fast, "b": "The tray keeps its icon", "c": fast, "d": None, "e": "Hear a mail"}
    kinds = {"a": "chore", "b": "bug", "c": "chore", "d": "feature", "e": "feature"}
    items = [
        change(key, "released", f"09:0{index}", version="0.8.1", repo="plugins", kind=kinds[key], says=says[key])
        for index, key in enumerate(says)
    ]
    found = run(tmp_path, "out = today.news(today.finished(flow)).map((row) => row.title);", flow(*items))
    assert found == ["Hear a mail", "The tray keeps its icon", "Pages open faster"]


NEXT = {"version": "1.5.0rc9", "began": at("09:50"), "due": at("10:21"), "usual_minutes": 40, "changes": 1}


def wishes(tmp_path, data, comes=NEXT):
    steps = f"""const {{rows, ever, begun}} = today.wishes(flow, {json.dumps(comes)});
out = [rows.map((row) => [row.title, row.said, row.when]), ever, begun];"""
    return run(tmp_path, steps, data)


def test_what_you_asked_for_says_where_it_is_and_about_when_it_is_there(tmp_path):
    items = [
        change("a", "asked", asked_by="owner"),
        change("b", "building", "09:55", asked_by="owner"),
        change("c", "checks", "09:55", asked_by="owner"),
        change("d", "candidate", "09:50", version="1.5.0rc9", asked_by="owner"),
        change("e", "candidate", "08:20", version="1.5.0rc1", asked_by="owner"),  # it can be used: no wish any more
        change("f", "checks", "09:40", asked_by="owner", stuck="a test failed: Lint"),
        change("g", "building", "09:55"),  # an agent's own
        change("h", "checks", "07:00", asked_by="owner"),  # far longer than usual: nobody can say when
        change("i", "main", "09:55", asked_by="owner"),  # it got in too late for the one that is being made
        change("j", "main", "09:40", asked_by="owner", repo="plugins"),
    ]
    begun = train(9, "building", ended="09:50") | {"holds": ["d"]}
    data = flow(*items, trains=[train(1), begun])
    rows, ever, count = wishes(tmp_path, data)
    assert rows == [
        ["fix: change d", "In the test version that comes next.", "about 10:21"],
        ["fix: change i", "Its tests passed, it waits for the next test version.", "about 11:10"],
        ["fix: change j", "Its tests passed, its own version comes next.", ""],
        ["fix: change c", "Being tested.", "about 11:10"],  # 25 minutes to get in and 40 for a test version
        ["fix: change h", "Being tested since 07:00, longer than usual.", ""],
        ["fix: change b", "Being built.", "about 11:30"],
        ["fix: change f", "Stuck: a test failed: Lint. Nobody is on it.", ""],
        ["fix: change a", "Nobody has begun it yet.", ""],
    ]
    assert ever == "; from then on it takes about 90 min"
    assert count == 7
    rows, _, _ = wishes(tmp_path, flow(items[8]), NEXT | {"version": "", "began": None, "due": None})
    waits = "Its tests passed, it waits for the next test version. Nobody has begun that one yet."
    assert rows == [["fix: change i", waits, ""]]


def test_while_hz_fails_its_own_tests_no_wish_has_a_time(tmp_path):
    begun = train(9, "building", ended="09:50") | {"holds": ["d"]}
    items = [
        change("c", "checks", "09:55", asked_by="owner"),
        change("d", "candidate", "09:50", version="1.5.0rc9", asked_by="owner"),
    ]
    rows, ever, _ = wishes(tmp_path, flow(*items, trains=[begun]) | {"isHeld": True})
    assert rows == [
        ["fix: change d", "In the test version that comes next.", "about 10:21"],  # it was begun before
        ["fix: change c", "Being tested. Then it waits until hz passes its tests again.", ""],
    ]
    assert ever == ""


def test_what_goes_on_after_it_came_is_called_a_second_part(tmp_path):
    items = [
        change("a", "candidate", "08:20", version="1.5.0rc1", says="Pages open faster", bead="demo-1"),
        change("b", "building", asked_by="owner", says="Pages open faster."),
        change("c", "checks", bead="demo-1", title="feat: the loader"),
        change("d", "checks", bead="demo-2"),
    ]
    found = run(tmp_path, "out = today.working(flow).rows.map((row) => row.title);", flow(*items, trains=[train(1)]))
    assert sorted(found) == ["Second part: Pages open faster.", "Second part: feat: the loader", "fix: change d"]


def test_a_short_break_is_the_same_look(tmp_path):
    steps = """
const ago = (minutes) => now - minutes * 60000;
out = [[ago(180), ago(900)], [ago(5), ago(180)], [ago(5)], []].map((looks) => {
  const found = view.lastLook(looks, now);
  return found === null || found === undefined ? null : Math.round((now - found) / 60000);
});"""
    assert run(tmp_path, steps, flow()) == [180, 180, None, None]


# About these numbers


def test_about_says_at_most_four_lines_in_one_order(tmp_path):
    source = f"""
const {{linesOf}} = await import({json.dumps((VIEW.parent / "about.js").as_uri())});
const about = {{missing: "4", worked: "3", counted: "2", source: "1", more: "never"}};
console.log(JSON.stringify([linesOf(about), linesOf({{counted: "2", missing: ""}}), linesOf(null)]));
"""
    assert json.loads(run_view_script(tmp_path, source)) == [
        [["From", "1"], ["Counted", "2"], ["How", "3"], ["Missing", "4"]],
        [["Counted", "2"]],
        [],
    ]
