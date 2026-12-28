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
const createElement = (type, props, ...children) => ({{type, props: props || {{}}, children: children.flat(9)}});
const React = {{createElement, Fragment: "f"}};
const made = (node) => (typeof node?.type === "function"
  ? made(node.type({{...node.props, children: node.children}})) : node);
const flat = (node) => [made(node)].filter((one) => one && typeof one === "object")
  .flatMap((one) => [one, ...one.children.flatMap(flat)]);
const said = (node) => [made(node)].filter((one) => one || one === 0)
  .map((one) => (typeof one === "object" ? one.children.map(said).join("") : String(one))).join("");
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


@pytest.mark.parametrize("size", [(1040, 576), (696, 755), (1130, 800), (1900, 900), (610, 430)])
def test_who_works_under_a_step_is_named_inside_the_picture_also_in_two_rows(tmp_path, size):
    """On a wide window "6 AI agents" had lost its lower edge: the foot had room for one row and one name."""
    items = [change(f"n{index}", ("checks", at(f"09:{index:02d}"))) for index in range(3)]
    people = [
        {"key": f"{kind}{index}", "kind": kind, "title": "", "place": None, "state": "busy", "doing": "n1"}
        for kind in ("agent", "vm")
        for index in range(6)
    ]
    steps = f"""
const plan = layout.wide(flow, {{width: {size[0]}, height: {size[1]}}});
out = {{height: plan.height, groups: plan.groups.map((group) => [group.y, group.names])}};"""
    plan = run(tmp_path, steps, flow(*items, workers=people))
    [[y, names]] = plan["groups"]
    assert [name[:2] for name in names] == [["AI agent", 6], ["test machine", 6]]
    assert y + names[-1][2] + 4 <= plan["height"]  # the letters that go below the line, too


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
  Object.fromEntries(flow.items.map((item) => [item.key, item.station])), flow.stations.at(-1).id,
  steps.seven({...known, done: 12}).stations.at(-1).count];"""
    counts, where, last, week = run(tmp_path, steps, flow(BUG, queued, aboard, candidates=[train]))
    assert counts == [["checks", 2], ["main", 1]]
    assert where == {"bug": "checks", "q": "checks", "a": "main"}
    assert (last, week) == ("candidate", 12)  # nothing is out for everybody, so there is no step for it


@pytest.mark.parametrize("make", ["wide", "tall"])
def test_a_version_that_failed_leaves_the_picture_once_a_later_one_passed(tmp_path, make):
    begun = {"began": at("08:00"), "holds": []}
    passed = begun | {"version": "1.5.0rc7", "state": "accepted", "at": at("08:40")}
    failed = begun | {"version": "1.5.0rc8", "state": "rejected", "at": at("09:00")}
    later = begun | {"version": "1.5.0rc9", "state": "accepted", "at": at("09:30")}
    aboard = change("a", ("candidate", at("08:10")), version="1.5.0rc7")
    steps = f"""
const plan = layout.{make}(flow, {{width: {1040 if make == "wide" else 366}, height: 430}});
out = plan.wagons.map((one) => [one.train.version, plan.columns[one.column].id]);"""
    assert ["1.5.0rc8", "main"] in run(tmp_path, steps, flow(aboard, candidates=[passed, failed]))
    drawn = run(tmp_path, steps, flow(aboard, candidates=[passed, failed, later]))
    assert "1.5.0rc8" not in [version for version, _ in drawn]


# The few words under each number


def notes(tmp_path, data, **more):
    page = {"week": None, "truth": {"next": None}, "today": {"macs": [], "stable": None}} | more
    steps = f"""const page = {{...{json.dumps(page)}, flow: known}};
out = Object.fromEntries(Object.entries(steps.notes(page, "day", known.now))
  .map(([key, rows]) => [key, rows.map((row) => (row.isBad ? "x " : row.isWarning ? "! " : "") + row.words)]));"""
    return run(tmp_path, steps, data)


def test_each_number_says_why_in_a_few_words(tmp_path):
    left = change("left", ("building", at("07:00")), is_left=True)
    aboard = change("a", ("candidate", at("09:30")), version="1.5.0rc9")
    train = {"version": "1.5.0rc9", "state": "published", "began": at("09:20"), "at": at("09:40"), "holds": ["a"]}
    due = {"version": "1.5.0rc9", "began": at("09:20"), "due": at("10:21"), "usual_minutes": 41, "changes": 1}
    data = flow(BUG, IDEA, left, aboard, change("w", ("main", at("09:50"))), candidates=[train])
    assert notes(tmp_path, data, truth={"next": due}) == {
        "asked": [],
        "building": ["1 without an agent on this Mac", "usually 40 min"],  # no alarm: elsewhere may be one
        "review": ["nothing waits"],
        "checks": ["! 1 stuck, nobody is on it", "takes longest: about 90 min"],
        "main": ["1 is in it, ready about 10:21", "1 for the one after"],
        "candidate": ["in the last 24 hours"],
    }
    helper = {"key": "x", "kind": "agent", "title": "Builder", "state": "busy", "doing": "bug", "since": None}
    told = notes(tmp_path, data | {"workers": [helper]}, truth={"next": due})
    assert told["checks"][0] == "! 1 stuck, an agent looks at it"


def test_while_hz_fails_its_tests_the_place_where_all_stands_still_says_so(tmp_path):
    due = {"version": "1.5.0rc9", "began": at("09:20"), "due": at("10:21"), "usual_minutes": 41, "changes": 1}
    items = [
        change("a", ("checks", at("09:30"))),
        change("b", ("building", at("09:30"))),
        change("w", ("main", at("09:50"))),
    ]
    told = notes(tmp_path, flow(*items) | {"isHeld": True}, truth={"next": due})
    assert told["checks"][0] == "x it stands still: nothing gets in"
    assert told["building"] == ["usually 40 min"]  # what is built goes on
    assert told["main"] == ["begun before, ready about 10:21"]
    assert notes(tmp_path, flow(*items[1:]) | {"isHeld": True})["checks"][0] == "x nothing gets in"
    assert notes(tmp_path, flow(*items))["checks"] == ["takes longest: about 90 min"]


@pytest.mark.parametrize("make", ["wide", "tall"])
def test_a_barrier_stands_before_the_next_test_version_only_while_hz_fails_its_tests(tmp_path, make):
    steps = f"""
const now = known.now, plan = layout.{make}(flow, {{width: {1040 if make == "wide" else 366}, height: 430}});
const useRef = (current) => ({{current}}), useState = (value) => [value, () => {{}}], none = () => {{}};
const Picture = picture.default({{React: {{...React, useLayoutEffect: none, useRef, useState}}}});
const props = {{plan, options: {{filter: "all"}}, onChoose: none}};
const drawn = (isHeld) => flat(createElement(Picture, {{...props, flow: {{...flow, now, isHeld}}}}))
  .filter((node) => node.props["data-gate"]).map((node) => node.props.transform);
const neck = plan.necks[flow.stations.findIndex((one) => one.id === "main")];
out = [drawn(false), drawn(true), `translate(${{neck.x}} ${{neck.y}})`];"""
    free, held, place = run(tmp_path, steps)
    assert (free, held) == ([], [place])


def test_automatic_updates_stand_together_without_alarm(tmp_path):
    updates = [change(key, ("review", at("08:00")), is_update=True) for key in ("u", "v")]
    assert notes(tmp_path, flow(*updates))["review"] == ["2 automatic updates, taken in together"]
    beside = notes(tmp_path, flow(updates[0], change("r", ("review", at("09:30")))))["review"]
    assert beside == ["1 automatic update, taken in with others", "another agent reads them"]


NEWEST = {"version": "1.5.0rc10", "state": "accepted", "began": at("09:00"), "at": at("09:30"), "holds": []}


def macs(**versions):
    """Each Mac with its version, when sm looked, and whether hz there updates itself."""
    found = [(name, *row) for name, row in versions.items()]
    return [
        {"name": name, "version": v, "channel": "dev", "at": at(clock), "updates": own} for name, v, clock, own in found
    ]


@pytest.mark.parametrize(
    ("air", "note", "away"),
    [
        (("1.5.0rc10", "09:40", True), None, "it has the newest version"),
        (("1.5.0rc11", "09:40", True), None, "it has the newest version"),  # and a newer one that is still tested
        (("1.5.0rc9", "09:40", True), "all on 2 of your 3 Macs", "it gets the newest version when it wakes"),
        (("1.5.0rc9", "09:40", False), "all on 2 of your 3 Macs", "it does not have the newest version"),
        # sm looked before that version was there: nobody knows what the Mac has now
        (("1.5.0rc9", "09:10", None), "all seen on 2 of your 3 Macs", "nobody knows whether it has the newest version"),
    ],
)
def test_on_your_macs_says_on_how_many_as_far_as_sm_has_looked(tmp_path, air, note, away):
    today = {"stable": None, "macs": macs(Mini=("1.5.0rc10", "09:40", True), Pro=("1.5.0rc10", "09:40", True), Air=air)}
    data = flow(change("a", ("candidate", at("09:00")), version="1.5.0rc10"), candidates=[NEWEST])
    assert notes(tmp_path, data, today=today)["candidate"] == ["in the last 24 hours", *([note] if note else [])]
    steps = f"out = ['Air', 'Else'].map((name) => steps.awayWords({{flow: known, today: {json.dumps(today)}}}, name));"
    assert run(tmp_path, steps, data) == [away, ""]


def test_a_mac_that_waits_has_no_line_on_a_good_day_and_one_that_is_away_says_what_it_has(tmp_path):
    machine = {"kind": "machine", "state": "idle", "places": 2, "doing": None}
    crew = [
        machine | {"key": f"m:{name}", "title": name, "place": name, "note": note}
        for name, note in (("Mini", "waits for memory"), ("Air", "not reached, it may be asleep"))
    ]
    steps = """
const {Crew} = around.default({React}), away = (name) => (name === "Air" ? "it has the newest version" : "");
out = [true, false].map((isGood) => flat({type: Crew, children: [], props: {flow, isGood, away, onChoose: () => {}}})
  .filter((node) => node.type === "button").map(said));"""
    asleep = "Air not reached, it may be asleep; it has the newest version"
    assert run(tmp_path, steps, flow(BUG, workers=crew)) == [
        [asleep],
        ["Mini waits for memory, goes on by itself", asleep],
    ]


def test_one_line_says_what_the_signs_on_the_picture_mean(tmp_path):
    steps = (
        "const {Signs} = around.default({React}); out = said({type: Signs, children: [], props: {items: flow.items}});"
    )
    assert run(tmp_path, steps, flow(BUG, MOVED, IDEA, candidates=TRAINS)) == "a bugsomething newupkeep"
    assert run(tmp_path, steps, flow(BUG)) == "a bug"
    assert run(tmp_path, steps, flow()) == ""


def test_the_bar_of_the_day_begins_yesterday_and_says_so(tmp_path):
    steps = "out = [known.since, '2026-01-15T07:00:00Z'].map((from) => model.fromWords(Date.parse(from), known.now));"
    assert run(tmp_path, steps) == ["yesterday 10:00", "07:00"]


def test_a_plugin_waits_for_no_test_version_of_hz(tmp_path):
    due = {"version": "1.5.0rc9", "began": at("09:20"), "due": at("10:21"), "usual_minutes": 41, "changes": 1}
    train = {"version": "1.5.0rc9", "state": "published", "began": at("09:20"), "at": at("09:40"), "holds": ["a"]}
    own, aboard = (
        change("own", ("main", at("09:55")), repo="plugins"),
        change("a", ("candidate", at("09:30")), version="1.5.0rc9"),
    )
    assert notes(tmp_path, flow(own), truth={"next": {"began": None}})["main"] == ["in a version of its own"]
    assert notes(tmp_path, flow(own, aboard, candidates=[train]), truth={"next": due})["main"] == ["ready about 10:21"]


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
