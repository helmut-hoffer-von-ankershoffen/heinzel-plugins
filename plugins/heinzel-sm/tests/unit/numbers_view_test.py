"""The cards below the lists: the numbers over time, the words of each point, the curve, and the switch."""

import json
import runpy
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from view_harness import TREE_HELPERS, VIEW, run_view_script

pytestmark = pytest.mark.unit
FOLDER = VIEW.parent / "flow"
MADE_UP = runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "flow_fixture.py"))
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)


def days(*counts, station=None, **measures):
    """So many days up to 15 January: each begins at midnight in Berlin, 23:00 in UTC; the last one is now."""
    size = len(next(iter(measures.values()))[1])
    first = datetime(2026, 1, 14, 23, tzinfo=UTC) - timedelta(days=size - 1)
    slots = [
        {"since": (first + timedelta(days=n)).isoformat(), "until": (first + timedelta(days=n + 1)).isoformat()}
        for n in range(size - 1)
    ]
    slots.append({"since": (NOW - timedelta(days=1)).isoformat(), "until": NOW.isoformat()})
    return {
        "since": None,
        "slots": slots,
        "measures": {
            name: {"unit": unit, "target": target, "since": None, "values": values, "cases": list(counts) or [9] * size}
            for name, (unit, values, target) in measures.items()
        },
        "stations": station or {},
    }


def run(tmp_path, steps, history=None):
    """Run steps in Node; the reader's clock stands in Berlin."""
    source = f"""
process.env.TZ = "Europe/Berlin";
const past = await import({json.dumps((FOLDER / "past.js").as_uri())});
const history = {json.dumps(history)};
let out;
{steps}
console.log(JSON.stringify(out));
"""
    return json.loads(run_view_script(tmp_path, source))


LEAD = "const [row] = past.measuresPast(history, {days: 7});"
TARGETLESS = ("min", [None, 300, 240, None, 180, 170, 160, 120], None)


def test_a_day_is_the_one_of_berlin_and_a_gap_is_a_gap(tmp_path):
    history = {"days": days(None, 5, 4, 0, 6, 7, 8, 9, lead_time=TARGETLESS)}
    steps = f"""{LEAD}
const points = row.points.map((point) => [point.long, point.text, point.note]);
out = [points, row.first, row.better, row.gap, row.says];"""
    points, first, better, gap, says = run(tmp_path, steps, history)
    assert points == [
        ["Fri 9 Jan", "5 h", "of 5 changes"],  # the first day nobody recorded is not offered at all
        ["Sat 10 Jan", "4 h", "of 4 changes"],
        ["Sun 11 Jan", "none known", ""],
        ["Mon 12 Jan", "3 h", "of 6 changes"],
        ["Tue 13 Jan", "2 h 50 min", "of 7 changes"],
        ["Wed 14 Jan", "2 h 40 min", "of 8 changes"],
        ["the last 24 hours", "2 h", "of 9 changes"],
    ]
    assert (first, better, gap) == ("on 9 Jan it was 5 h.", True, "")
    assert says == "For each day: the usual time of the changes that came out."


def test_records_that_begin_later_say_since_when(tmp_path):
    history = {
        "days": days(
            lead_time=("min", [60] * 8, None), agents_busy=("agents", [None, None, None, None, None, 4.4, 0.3, 5], None)
        )
    }
    steps = """
const rows = past.measuresPast(history, {days: 7});
out = rows.map((row) => [row.key, row.points.slice(-4).map((point) => point.text), row.first, row.gap]);"""
    assert run(tmp_path, steps, history) == [
        ["lead_time", ["60 min"] * 4, "on 8 Jan it was about the same.", ""],
        [
            "agents_busy",
            ["not recorded", "about 4 agents", "less than 1 agent", "5 agents"],
            "on 13 Jan there were about 4 agents.",
            "No records before 13 Jan.",
        ],
    ]


def test_a_few_marks_are_no_curve_and_the_card_says_so(tmp_path):
    history = {
        "days": days(
            lead_time=("min", [60] * 8, None),
            agents_busy=("agents", [None] * 7 + [5], None),
            vms_busy=("VMs", [None] * 8, None),
            bugs_open=("bugs", [None, 9, None, None, None, None, None, 5], None),
            candidates_per_hour=("an hour", [4, 5, None, None, None, None, 6, 5], None),
            bugs_found_by_owner=("bugs", [4, 5, None, None, 3, 2, 6, 4], None),
        )
    }
    steps = """
const rows = past.measuresPast(history, {days: 7});
out = Object.fromEntries(rows.map((row) => [row.key, [row.isShort, row.gap, row.first, row.better]]));"""
    assert run(tmp_path, steps, history) == {
        "lead_time": [False, "", "on 8 Jan it was about the same.", None],
        "candidates_per_hour": [True, "Too few days for a curve yet.", "", None],
        "bugs_found_by_owner": [False, "", "on 8 Jan it was about the same.", None],
        "bugs_open": [True, "Too few days for a curve yet.", "", None],
        "agents_busy": [True, "Too few days for a curve yet.", "", None],
        "vms_busy": [True, "Nothing is recorded for it yet.", "", None],
    }


@pytest.mark.parametrize(
    ("known", "offered"),
    [
        (0, []),
        (3, [[7, "Since 12 Jan"]]),
        (7, [[7, "7 days"]]),
        (12, [[7, "7 days"], [30, "Since 3 Jan"]]),
        (30, [[7, "7 days"], [30, "30 days"]]),
        (48, [[7, "7 days"], [30, "30 days"], [90, "Since 28 Nov"]]),
        (90, [[7, "7 days"], [30, "30 days"], [90, "90 days"]]),
    ],
)
def test_a_period_longer_than_the_records_goes_as_far_back_as_they_do(tmp_path, known, offered):
    history = {"days": days(bugs_open=("bugs", [None] * (90 - known) + [3] * (known + 1), None)), "hours": None}
    steps = "out = past.periods(history).map((period) => [period.days, period.label]);"
    assert run(tmp_path, steps, history) == offered
    if offered:
        steps = """
const offered = past.periods(history), longest = past.chosen(offered, 90);
out = [past.measuresPast(history, longest)[0].points.length, past.chosen(offered, 1).days];"""
        assert run(tmp_path, steps, history) == [min(known, offered[-1][0]) + 1, 7]


def test_without_a_history_there_is_nothing_to_choose(tmp_path):
    assert run(tmp_path, "out = [past.periods(null), past.periods({}), past.chosen([], 7)];") == [[], [], None]


def test_the_hours_say_the_time_each_point_speaks_of(tmp_path):
    history = {"hours": MADE_UP["history"]("busy", NOW, 1), "days": None}
    steps = """
const rows = past.measuresPast(history, {days: 1}), of = (key) => rows.find((row) => row.key === key);
const say = (key) => [of(key).points.at(-3).long, of(key).points.at(-1).long, of(key).says];
out = [past.periods(history), ...["lead_time", "bugs_open", "agents_busy"].map(say),
  of("bugs_found_by_owner").says, of("first_try_green").gap, of("first_try_green").points.at(-1).long];"""
    assert run(tmp_path, steps, history) == [
        [{"days": 1, "label": "24 hours"}],
        [
            "the 24 hours until 10:00",
            "the last 24 hours",
            "For the 24 hours before each point: the usual time of the changes that came out.",
        ],
        ["10:00", "right now", "Known and not yet repaired at the end of each hour."],
        ["09:00 to 10:00", "right now", "AI agents at work at the same time, the average of each hour."],
        "Reported by you, in the 24 hours before each point.",
        "This is counted by the day: choose 7 days to see its curve.",
        "yesterday and today",
    ]


def test_a_step_has_how_many_were_there_and_how_long_they_stayed(tmp_path):
    stays = {
        "checks": {"counts": [9.4] * 7 + [3], "minutes": [40, None] + [50] * 6, "left": [12, 0] + [20] * 6},
        "released": {"counts": [14] * 7 + [15], "minutes": [None] * 8, "left": [0] * 8},
    }
    history = {"days": days(station=stays, lead_time=("min", [60] * 8, None))}
    steps = """
const names = [{id: "asked", title: "Asked"}, {id: "checks", title: "Checks", count: 3},
  {id: "released", title: "Released", count: 99}];
out = past.stationsPast(history, {days: 7}, names).map((station) => [station.title, station.rows.map((row) =>
  [row.label, row.says, row.points[1].text, row.points.at(-1).text, row.first, row.better])]);"""
    assert run(tmp_path, steps, history) == [
        [
            "Checks",
            [
                [
                    "How many were there", "the average of each day", "about 9 changes", "3 changes",
                    "on 8 Jan there were about 9 changes.", None,
                ],
                [
                    "How long they usually stayed", "of those that left on that day", "none known",
                    "50 min", "on 8 Jan it was 40 min.", False,
                ],
            ],
        ],
        [
            "Released",
            [
                [
                    "How many were released", "on each day", "14 changes", "15 changes",
                    "on 8 Jan there were 14 changes.", None,
                ]
            ],
        ],
    ]  # fmt: skip


def test_a_step_over_time_ends_with_the_number_of_the_picture(tmp_path):
    """Tests and the line before the program are one step to a reader; what a tested version holds still waits."""
    blank = {"minutes": [None] * 8, "left": [0] * 8}
    stays = {
        "checks": blank | {"counts": [4, None] + [2] * 5 + [1]},
        "queue": blank | {"counts": [1, 1] + [3] * 5 + [1]},
        "main": blank | {"counts": [6] * 7 + [4]},
    }
    history = {"days": days(station=stays, lead_time=("min", [60] * 8, None))}
    steps = """
const names = [{id: "checks", title: "Tested", count: 2}, {id: "main", title: "Next", count: 5}];
out = past.stationsPast(history, {days: 7}, names).map((step) => [step.rows[0].says,
  step.rows[0].points.map((point) => point.value)]);"""
    assert run(tmp_path, steps, history) == [
        ["the average of each day", [5, None, 5, 5, 5, 5, 5, 2]],
        [
            "the average of each day; now with those in a version that is still being tested",
            [6, 6, 6, 6, 6, 6, 6, 5],
        ],
    ]


def test_the_curve_breaks_at_a_gap_and_keeps_a_point_of_its_own(tmp_path):
    steps = """
const points = [4, null, 2, 4, null].map((value) => ({value}));
const drawn = past.curve(points, 8), bare = past.curve([{value: 0}, {value: 0}], null);
const under = [0, 0.13, 0.5, 2, -1].map((share) => past.nearest(share, 5));
out = [drawn.lines, drawn.single, drawn.target, bare.lines, under];"""
    assert run(tmp_path, steps) == [["M50 76.9L75 53.7"], [0], 7.4, ["M0 100L100 100"], [0, 1, 2, 4, 0]]


HARNESS = """
import assert from "node:assert/strict";
process.env.TZ = "Europe/Berlin";
%(helpers)s
const kept = new Map(%(kept)s);
const storage = {getItem: (key) => kept.get(key) ?? null, setItem: (key, value) => kept.set(key, value)};
Object.defineProperty(globalThis, "localStorage", {configurable: true, value: storage});
let mounted = new Map(), next, hooks, index;
const React = {
  createElement: element, Fragment: "fragment",
  useState: (initial) => {
    const state = hooks, at = index++;
    if (!(at in state)) state[at] = typeof initial === "function" ? initial() : initial;
    return [state[at], (value) => { state[at] = value; }];
  },
  useRef: () => ({current: {getBoundingClientRect: () => ({left: 100, width: 700})}}),
  useEffect: () => {}, useLayoutEffect: () => {}, useMemo: (make) => make(), useCallback: (run) => run,
};
const {default: createNumbers, remembered} = await import(%(view)s);
const Numbers = createNumbers({React});
const {seven} = await import(%(steps_of)s);
const flow = %(flow)s, history = %(history)s, chosen = [];
let clock = "day";
const expand = (node, path = "page") => {
  if (!node || typeof node !== "object") return node;
  if (typeof node.type === "function") {
    const key = `${path}/${node.props.key ?? node.props.name ?? ""}`;
    hooks = mounted.get(key) || []; index = 0; next.set(key, hooks);
    return expand(node.type({...node.props, children: node.children}), `${key}>`);
  }
  const inside = (child, at) => expand(child, `${path}/${child?.props?.key ?? at}`);
  return {...node, children: (node.children || []).map(inside)};
};
let tree;
const draw = () => { next = new Map(); tree = expand(React.createElement(Numbers, {flow, history, clock,
  stations: seven(flow).stations, onClock: (next) => { clock = next; chosen.push(next); }})); mounted = next; };
const content = (node) => (node && typeof node === "object" ? node.children.map(content).join("") : node ?? "");
const labelled = (label) => all(tree, (node) => node.props["aria-label"] === label)[0];
const radios = (label) => all(labelled(label), (node) => node.props.role === "radio");
const pick = (label, words) => { radios(label).find((node) => content(node) === words).props.onClick(); draw(); };
const card = (key) => all(tree, (node) => node.props["data-measure"] === key)[0];
draw();
%(steps)s
"""


def numbers(tmp_path, steps, *, history=True, kept=()):
    flow = MADE_UP["flow"]("busy", NOW)
    told = {"hours": MADE_UP["history"]("busy", NOW, 1), "days": MADE_UP["history"]("busy", NOW, 90)}
    run_view_script(
        tmp_path,
        HARNESS
        % {
            "helpers": TREE_HELPERS,
            "kept": json.dumps(list(kept)),
            "view": json.dumps((FOLDER / "numbers.js").as_uri()),
            "steps_of": json.dumps((FOLDER / "steps.js").as_uri()),
            "flow": json.dumps(flow),
            "history": json.dumps(
                {**told, "days": _named(told["days"]), "hours": _named(told["hours"])} if history else None
            ),
            "steps": steps,
        },
    )


def _named(told):
    """As the page's data has it: the stations by their name."""
    return told | {"stations": {row["id"]: row for row in told["stations"]}}


def test_an_sm_without_a_history_has_no_switch(tmp_path):
    steps = """
assert.equal(labelled("Show the numbers"), undefined);
assert.equal(labelled("How far back"), undefined);
assert.equal(all(tree, (node) => node.props["data-measure"]).length, 8);
assert.equal(card("reruns_per_merge"), undefined);
"""
    numbers(tmp_path, steps, history=False)
    numbers(
        tmp_path, steps, history=False, kept=[["heinzel-sm.flow.view", "past:30"]]
    )  # the choice waits for an sm with one


def test_one_switch_changes_all_numbers_and_is_remembered(tmp_path):
    steps = """
const shown = (label) => radios(label).map((node) => [content(node), node.props["aria-checked"]]);
const periods = (at) => ["24 hours", "7 days", "30 days", "Since 28 Nov"].map((name, index) => [name, index === at]);
assert.deepEqual(shown("Show the numbers"), [["Now", true], ["Over time", false]]);
assert.deepEqual(shown("How far back"), periods(0));
assert.equal(all(tree, (node) => node.props.role === "slider").length, 0);
assert.match(content(card("lead_time")), /The usual time of the \\d+ changes that came out in the last 24 hours[.]/);
pick("Show the numbers", "Over time");
assert.equal(kept.get("heinzel-sm.flow.view"), "past:0");
assert.deepEqual(shown("How far back"), periods(0));
assert.equal(all(tree, (node) => node.props["data-measure"]).length, 8);
assert.equal(all(tree, (node) => node.props["data-station-past"]).length, 7);
// The first tries are counted by the day; of what is out nobody asks how long it stayed.
assert.equal(all(tree, (node) => node.props.role === "slider").length, 7 + 6 * 2 + 1);
pick("How far back", "30 days");
assert.equal(kept.get("heinzel-sm.flow.view"), "past:30");
assert.deepEqual(shown("How far back"), periods(2));
pick("Show the numbers", "Now");
assert.equal(kept.get("heinzel-sm.flow.view"), "now:30");
assert.deepEqual(shown("How far back"), periods(0));
"""
    numbers(tmp_path, steps)


def test_a_day_and_a_week_are_the_clock_of_the_page_and_a_month_opens_the_curves(tmp_path):
    steps = """
const chosenNow = () => content(radios("How far back").find((node) => node.props["aria-checked"]));
pick("How far back", "7 days");
assert.deepEqual([chosen, chosenNow(), kept.get("heinzel-sm.flow.view")], [["week"], "7 days", "now:0"]);
pick("How far back", "30 days");
assert.deepEqual([chosen, chosenNow(), kept.get("heinzel-sm.flow.view")], [["week"], "30 days", "past:30"]);
pick("How far back", "24 hours");
assert.deepEqual([chosen, chosenNow(), kept.get("heinzel-sm.flow.view")], [["week", "day"], "24 hours", "past:0"]);
"""
    numbers(tmp_path, steps)


def test_the_choice_of_the_last_visit_is_there_again(tmp_path):
    numbers(
        tmp_path,
        """
assert.equal(radios("How far back").find((node) => node.props["aria-checked"]).children[0], "30 days");
assert.deepEqual(["", "past:90", "now:0", "past:7", "<b>"].map(remembered),
  [[false, 0], [true, 90], [false, 0], [false, 0], [false, 0]].map(([isPast, beyond]) => ({isPast, beyond})));
""",
        kept=[["heinzel-sm.flow.view", "past:30"]],
    )


def test_a_curve_says_its_value_and_its_day_to_the_pointer_a_finger_and_the_keyboard(tmp_path):
    steps = """
clock = "week"; draw();
const name = "From first work to ready for your Macs";
const slider = () => labelled(`${name}, over time`);
const press = (key) => {
  let prevented = false;
  slider().props.onKeyDown({key, preventDefault: () => { prevented = true; }, stopPropagation: () => {}});
  draw();
  return prevented;
};
const says = () => slider().props["aria-valuetext"];
assert.match(says(), /^the last 24 hours: 5 h 16 min, of 101 changes$/);
assert.equal(slider().props.tabIndex, 0);
assert.equal(press("ArrowLeft"), true);
assert.match(says(), /^Wed 14 Jan: /);
assert.ok(content(card("lead_time")).includes("Wed 14 Jan, of "));
press("ArrowDown");
assert.match(says(), /^Tue 13 Jan: /);
press("ArrowUp"); press("Home");
assert.match(says(), /^Thu 8 Jan: /);
press("ArrowRight");
assert.match(says(), /^Fri 9 Jan: not recorded$/); // the gap says so
press("End");
assert.equal(slider().props["aria-valuenow"], 7);
assert.equal(press("a"), false);
press("Home"); press("Escape");
assert.match(says(), /^the last 24 hours: /);
slider().props.onPointerMove({pointerType: "mouse", clientX: 100 + 700 * 5 / 7}); draw();
assert.match(says(), /^Tue 13 Jan: /);
slider().props.onPointerLeave({pointerType: "mouse"}); draw();
assert.match(says(), /^the last 24 hours: /);
slider().props.onPointerDown({pointerType: "touch", clientX: 100}); draw();
slider().props.onPointerLeave({pointerType: "touch"}); draw();
assert.match(says(), /^Thu 8 Jan: /); // what a finger chose stays to be read
slider().props.onPointerMove({pointerType: "touch", buttons: 0, clientX: 400}); draw();
assert.match(says(), /^Thu 8 Jan: /);
slider().props.onBlur(); draw();
assert.match(says(), /^the last 24 hours: /);
assert.match(content(card("first_try_green")), /▼ worse: on 8 Jan it was 95.%/); // a mark and a word, not only a colour
assert.ok(content(card("first_try_green")).includes("Target: at least 90"));
"""
    numbers(tmp_path, steps, kept=[["heinzel-sm.flow.view", "past:0"]])
