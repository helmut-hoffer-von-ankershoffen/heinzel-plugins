"""The first page below the sentence: what is worked on, what was finished since the last look."""

import json
import runpy
from datetime import UTC, datetime
from pathlib import Path

import pytest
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
    return data | {"candidates": list(trains), "workers": [], "measures": {}} | more


def run(tmp_path, steps, data):
    """Run steps in Node with the page; `out` is what they set. The reader's clock stands at UTC."""
    folder = (VIEW.parent / "flow").as_uri()
    source = f"""
process.env.TZ = "UTC";
const today = await import("{folder}/today.js"), view = await import("{folder}/flow.js");
const flow = {json.dumps(data)}, now = Date.parse(flow.as_of);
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


def test_the_work_shows_what_you_asked_for_first_and_leaves_out_what_got_in(tmp_path):
    items = [
        change("a", "checks", "09:30", stuck="a test failed: Lint"),
        change("b", "building", asked_by="owner", says="Pages open faster"),
        change("c", "main"),
        change("d", "asked"),
    ]
    found = run(tmp_path, "out = today.working(flow);", flow(*items))
    assert (found["count"], found["idle"]) == (2, [])
    assert [(row["title"], row["builder"], row["said"], row["when"]) for row in found["rows"]] == [
        ("Pages open faster", "fix: change b", "Being built.", "since 09:00"),
        ("fix: change a", "", "A test failed: Lint. Its builder has to look.", "since 09:30"),
    ]


def test_what_somebody_works_on_comes_first_and_what_lies_still_stands_apart(tmp_path):
    items = [
        change("a", "building", "07:00", stuck="no agent on this Mac works on it", asked_by="owner"),
        change("b", "building", asked_by="owner"),
        change("c", "building"),
        change("d", "checks", stuck="a test failed: Lint"),
    ]
    agent = {"key": "x", "kind": "agent", "title": "Builder", "state": "busy", "doing": "c", "since": None}
    found = run(tmp_path, "out = today.working(flow);", flow(*items) | {"workers": [agent]})
    assert found["count"] == 4
    assert [(row["key"], row["said"]) for row in found["rows"]] == [
        ("c", "An agent builds it now."),
        ("b", "Being built."),
        ("d", "A test failed: Lint. Its builder has to look."),
    ]
    assert [(row["key"], row["said"], row["when"]) for row in found["idle"]] == [("a", "", "since 07:00")]


def test_finished_is_what_can_be_used_and_only_since_the_last_look(tmp_path):
    items = [
        change("a", "candidate", "08:20", version="1.5.0rc1"),
        change("b", "candidate", "09:20", version="1.5.0rc2"),
        change("c", "candidate", "09:40", version="1.5.0rc3"),
        change("d", "released", "09:30", version="1.4.3"),
        change("e", "main", "09:50"),
        change("f", "released", "09:10", version="2.1.0", repo="plugins"),
    ]
    trains = [train(1), train(2, ended="09:45"), train(3, "rejected", ended="09:50")]
    steps = """
const since = (clock) => today.finished(flow, Date.parse(`2026-01-15T${clock}:00Z`)).rows
  .map((row) => [row.key, row.said, row.when]);
out = [since("07:00"), since("09:25")];"""
    every, late = run(tmp_path, steps, flow(*items, trains=trains))
    assert every == [
        ["b", "For your Macs, in the test version of 08:30.", "09:45"],
        ["d", "Out for everybody, in 1.4.3.", "09:30"],
        ["f", "In version 2.1.0 of its plugin.", "09:10"],
        ["a", "For your Macs, in the test version of 08:30.", "09:00"],  # aboard at 08:20, its version passed at 09:00
    ]
    assert late == every[:2]  # b was aboard and published before the look, but could be had only after it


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
