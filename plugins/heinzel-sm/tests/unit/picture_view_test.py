"""The living picture: where every mark, train and worker stands, how it moves, and the few words under each number."""

import json
import runpy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from flow_sample import BUG, IDEA, MOVED, TRAINS, at, change, flow
from view_harness import VIEW, run_view_script

pytestmark = pytest.mark.unit
MADE_UP = runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "flow_fixture.py"))
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)


def run(tmp_path, steps, data=None):
    """Run steps in Node; `flow` is what the picture draws: seven steps, every change at the one that counts it."""
    folder = (VIEW.parent / "flow").as_uri()
    source = f"""
process.env.TZ = "UTC";
const model = await import("{folder}/model.js"), steps = await import("{folder}/steps.js");
const layout = await import("{folder}/layout.js"), picture = await import("{folder}/picture.js");
const around = await import("{folder}/around.js");
const known = model.at({json.dumps(data or flow(BUG, MOVED, IDEA, candidates=TRAINS), default=str)}, null);
const flow = steps.seven(known);
let out;
{{
{steps}
}}
console.log(JSON.stringify(out));
"""
    return json.loads(run_view_script(tmp_path, source))


# Filters


@pytest.mark.parametrize(
    ("kind", "words", "hits"),
    [
        ("all", "", ["bug", "moved", "idea"]),
        ("mine", "", ["bug"]),
        ("bugs", "", ["bug"]),
        ("stuck", "", ["bug"]),
        ("all", "TRAY icon", ["bug"]),
        ("all", "#41", ["bug"]),
        ("all", "demo-1", ["bug"]),
        ("all", "rc8", ["moved"]),
        ("mine", "rc8", []),
    ],
)
def test_filters_and_search(tmp_path, kind, words, hits):
    chosen = json.dumps({"filter": kind, "search": words})
    steps = f"""out = flow.items.filter((entry) => layout.matches(entry, {chosen}))
  .map((entry) => entry.key);"""
    assert run(tmp_path, steps) == hits


# Places


@pytest.mark.parametrize("name", MADE_UP["SCENES"])
@pytest.mark.parametrize(
    ("make", "size"),
    [
        ("wide", (1040, 576)),
        ("wide", (696, 755)),
        ("wide", (776, 576)),
        ("wide", (610, 430)),
        ("wide", (1900, 900)),
        ("tall", (366, 0)),
    ],
)
def test_every_mark_has_a_place_inside_the_picture_and_no_two_share_one(tmp_path, name, make, size):
    steps = f"""
const plan = layout.{make}(flow, {{width: {size[0]}, height: {size[1]}}});
out = {{width: plan.width, height: plan.height, dots: plan.dots.map((dot) => [dot.item.key, dot.x, dot.y, dot.scale]),
  stacks: plan.stacks.map((stack) => [stack.id, stack.count, stack.x, stack.y]),
  wagons: plan.wagons.map((one) => [one.x - one.w / 2, one.y - one.h / 2, one.x + one.w / 2, one.y + one.h / 2]),
  crew: plan.crewed.map((one) => [one.x, one.y]), lost: {{}}}};
for (const station of flow.stations) {{
  const drawn = plan.dots.filter((dot) => dot.item.station === station.id).length;
  const stacked = plan.stacks.filter((stack) => stack.id === station.id).reduce((sum, stack) => sum + stack.count, 0);
  const seated = plan.wagons.filter((one) => plan.columns[one.column].id === station.id)
    .reduce((sum, one) => sum + one.more, 0);
  if (station.id !== "released" && drawn + stacked + seated < station.count) out.lost[station.id] = station.count;
}}"""
    data = MADE_UP["flow"](name, NOW)
    plan = run(tmp_path, steps, data)
    spots = [(round(x), round(y)) for _, x, y, _ in plan["dots"]] + [(round(x), round(y)) for x, y in plan["crew"]]
    assert len(set(spots)) == len(spots)
    edge = 11
    assert all(edge <= x <= plan["width"] - edge and edge <= y <= plan["height"] - edge for x, y in spots)
    assert all(
        x0 >= 0 and y0 >= 0 and x1 <= plan["width"] and y1 <= plan["height"] for x0, y0, x1, y1 in plan["wagons"]
    )
    assert all(0 <= x <= plan["width"] and 0 <= y <= plan["height"] for _, _, x, y in plan["stacks"])
    assert plan["lost"] == {}  # what is drawn, in its train or in a stack adds up to the number of its step


def test_a_crowded_step_shows_a_stack_with_the_rest(tmp_path):
    many = [change(f"n{index:02d}", ("checks", at(f"09:{index:02d}"))) for index in range(30)]
    many[29] |= {"stuck": "a test failed twice"}
    many[28] |= {"asked_by": "owner"}
    steps = """
const settled = layout.settle(flow.items, {along: 200, across: 200, pitch: 30}, () => false);
out = [settled.dots.map((dot) => dot.item.key), settled.stack.items.length];"""
    front, rest = run(tmp_path, steps, flow(*many))
    assert len(front) == 17
    assert rest == 13
    assert {"n29", "n28", "n00"} <= set(front)  # what is stuck, his own and what waits longest stay in front


def test_what_is_drawn_adds_up_to_the_number_over_the_step(tmp_path):
    many = [change(f"n{index:02d}", ("asked", at(f"09:{index:02d}"))) for index in range(30)]
    data = flow(*many, BUG, cut=200)
    data["stations"][0]["count"], data["stations"][3]["count"] = 229, 4
    steps = """
const total = (plan, id) => plan.dots.filter((dot) => dot.item.station === id).length
  + plan.stacks.filter((stack) => stack.id === id).reduce((sum, stack) => sum + stack.count, 0);
out = [layout.wide(flow, {width: 1040, height: 576}), layout.tall(flow, {width: 366})]
  .map((plan) => [total(plan, "asked"), total(plan, "checks")]);"""
    assert run(tmp_path, steps, data) == [[229, 4], [229, 4]]


def test_a_search_hit_comes_out_of_the_stack(tmp_path):
    many = [change(f"n{index:02d}", ("checks", at(f"09:{index:02d}"))) for index in range(30)]
    many[25] |= {"title": "Needle"}
    steps = """out = layout.wide(flow, {width: 1040, height: 576}, {filter: "all", search: "needle"}).dots
  .map((dot) => dot.item.title);"""
    assert "Needle" in run(tmp_path, steps, flow(*many))


def test_the_river_is_as_wide_as_what_stands_in_it(tmp_path):
    tested = [change(f"c{index}", ("checks", at("09:50"))) for index in range(20)]
    asked = [change(f"a{index}", ("asked", at("09:50"))) for index in range(6)]
    data = flow(*tested, *asked, change("r", ("review", at("09:50"))))
    steps = """out = Object.fromEntries(layout.wide(flow, {width: 1040, height: 576}).columns
  .map((column) => [column.id, Math.round(column.wide)]));"""
    wide = run(tmp_path, steps, data)
    assert wide["checks"] == max(wide.values())
    assert wide["checks"] > wide["asked"] > wide["review"] > wide["main"] == wide["building"]


def test_a_mark_travels_along_the_river_and_never_across_the_land(tmp_path):
    steps = """
const necks = [0, 100, 200, 300].map((x) => ({x, y: 50}));
const frames = (from, to) => picture.way({x: from * 100 + 50, y: 10, scale: 2, column: from},
  {x: to * 100 + 50, y: 90, scale: 1, column: to}, necks).map((frame) => [frame.x, frame.y]);
out = [frames(0, 2), frames(2, 1), frames(1, 1)];"""
    assert run(tmp_path, steps) == [
        [[50, 10], [100, 50], [200, 50], [250, 90]],
        [[250, 10], [200, 50], [150, 90]],
        [[150, 10], [150, 90]],
    ]


def test_only_a_check_that_ended_well_sends_a_pulse(tmp_path):
    steps = """
const dots = (stations) => Object.entries(stations).map(([key, station]) => ({item: {key, station}}));
const before = {dots: dots({a: "checks", b: "checks", c: "review"}), threads: [{item: "a"}, {item: "b"}, {item: "c"}]};
out = picture.finished(before, {dots: dots({a: "main", b: "building", c: "checks"})}).map((line) => line.item);"""
    assert run(tmp_path, steps) == ["a"]


def test_vm_slots_nobody_told_are_unknown(tmp_path):
    host = {"kind": "machine", "title": "Alpha", "state": "busy", "doing": None, "since": None, "note": None}
    vm = {"key": "vm", "kind": "vm", "title": "VM 1", "place": "Alpha", "state": "busy", "doing": "bug"}
    people = [host | {"key": "a", "place": "Alpha", "places": 3}, host | {"key": "b", "place": "Beta"}, vm]
    steps = "out = layout.hosts(flow).map((host) => [host.places, host.busy.length]);"
    assert run(tmp_path, steps, flow(BUG, workers=people)) == [[3, 1], [None, 0]]


def test_a_vm_without_a_place_stands_on_no_host(tmp_path):
    host = {"kind": "machine", "title": "Alpha", "state": "busy", "places": 3}
    vm = {"key": "vm", "kind": "vm", "title": "VM 1", "place": None, "state": "busy", "doing": "bug"}
    people = [host | {"key": "a", "place": None}, host | {"key": "b", "place": "Beta"}, vm]
    steps = "out = layout.hosts(flow).map((one) => [one.places, one.busy.length]);"
    assert run(tmp_path, steps, flow(BUG, workers=people)) == [[None, 0], [3, 0]]


@pytest.mark.parametrize("make", ["wide", "tall"])
def test_the_next_test_version_stands_before_the_ones_that_have_ended(tmp_path, make):
    versions = [f"1.5.0rc{number}" for number in range(1, 10)]
    riders = [change(name, ("candidate", at("08:00")), version=name) for name in versions]
    late = change("late", ("main", at("09:50")))
    trains = [
        {"version": name, "state": "published" if name.endswith("9") else "accepted", "began": at(f"08:{number}0"),
         "at": at(f"08:{number}5"), "holds": [name]}
        for number, name in enumerate(versions, -3) if number >= 0
    ]  # fmt: skip
    steps = f"""
const plan = layout.{make}(flow, {{width: {1040 if make == "wide" else 366}, height: 430}});
out = {{drawn: plan.wagons.map((one) => [one.train.version, plan.columns[one.column].id]),
  waits: plan.waits.map((one) => one.count),
  rest: plan.stacks.map((stack) => [stack.id, stack.count, stack.items.length])}};"""
    found = run(tmp_path, steps, flow(*riders, late, candidates=trains))
    assert found["drawn"][0] == ["1.5.0rc9", "main"]
    assert {step for _, step in found["drawn"][1:]} == {"candidate"}
    assert found["drawn"][1][0] == "1.5.0rc8"  # the newest that has ended is on top
    assert found["waits"] == [1]  # it got in too late for the one that is being tested
    [[step, count, named]] = found["rest"]
    assert (step, count, named) == ("candidate", count, count)
    assert count + len(found["drawn"]) - 1 == 8


def test_the_seven_steps_hold_what_sm_has_at_eight_stations(tmp_path):
    queued, aboard = change("q", ("queue", at("09:55"))), change("a", ("candidate", at("09:30")), version="1.5.0rc9")
    train = {"version": "1.5.0rc9", "state": "published", "began": at("09:20"), "at": at("09:40"), "holds": ["a"]}
    steps = """out = [flow.stations.map((one) => [one.id, one.count]).filter(([, count]) => count),
  Object.fromEntries(flow.items.map((item) => [item.key, item.station])), steps.seven(known, 12).stations[6].count];"""
    counts, where, week = run(tmp_path, steps, flow(BUG, queued, aboard, candidates=[train]))
    assert counts == [["checks", 2], ["main", 1]]
    assert where == {"bug": "checks", "q": "checks", "a": "main"}
    assert week == 12


# The few words under each number


def notes(tmp_path, data, **more):
    page = {"week": None, "truth": {"next": None}, "today": {"macs": [], "stable": None}} | more
    steps = f"""const page = {{...{json.dumps(page)}, flow: known}};
out = Object.fromEntries(Object.entries(steps.notes(page, "day", known.now))
  .map(([key, rows]) => [key, rows.map((row) => (row.isWarning ? "! " : "") + row.words)]));"""
    return run(tmp_path, steps, data)


def test_each_number_says_why_in_a_few_words(tmp_path):
    left = change("left", ("building", at("07:00")), stuck="no agent on this Mac works on it")
    aboard = change("a", ("candidate", at("09:30")), version="1.5.0rc9")
    train = {"version": "1.5.0rc9", "state": "published", "began": at("09:20"), "at": at("09:40"), "holds": ["a"]}
    due = {"version": "1.5.0rc9", "began": at("09:20"), "due": at("10:21"), "usual_minutes": 41, "changes": 1}
    data = flow(BUG, IDEA, left, aboard, change("w", ("main", at("09:50"))), candidates=[train])
    assert notes(tmp_path, data, truth={"next": due}) == {
        "asked": ["not begun yet"],
        "building": ["! 1 needs somebody", "usually 40 min"],
        "review": ["nothing waits"],
        "checks": ["! 1 needs somebody", "takes longest: about 90 min"],
        "main": ["1 is in it, ready about 10:21", "1 for the one after"],
        "candidate": ["not yet for everybody"],
        "released": ["in the last 24 hours"],
    }


def test_a_time_that_is_over_never_stands_for_the_next_version(tmp_path):
    due = {"version": "1.5.0rc9", "began": at("09:20"), "due": at("09:59"), "usual_minutes": 41, "changes": 1}
    waiting = change("w", ("main", at("09:50")))
    assert notes(tmp_path, flow(waiting), truth={"next": due})["main"] == ["ready later than planned"]
    steps = f"out = model.dueWords({json.dumps(due)}, Date.parse('2026-01-15T09:58:00Z'));"
    assert run(tmp_path, steps) == "about 09:59"


def test_agents_without_a_change_in_the_picture_are_counted_apart(tmp_path):
    people = [
        {"key": f"a{n}", "kind": "agent", "title": "Agent", "state": state, "doing": doing}
        for n, (state, doing) in enumerate([("busy", "bug"), ("busy", None), ("busy", "gone"), ("idle", None)])
    ]
    steps = "const found = around.agents(flow); out = [found.all, found.lost.map((one) => one.key)];"
    assert run(tmp_path, steps, flow(BUG, workers=people)) == [3, ["a1", "a2"]]
