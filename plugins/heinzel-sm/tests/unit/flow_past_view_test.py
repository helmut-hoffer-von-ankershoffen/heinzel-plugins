"""One clock for the whole page: the chosen time, the curves beside the numbers, and the days as columns."""

import json
import runpy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from view_harness import TREE_HELPERS, VIEW, run_view_script

pytestmark = pytest.mark.unit
MADE_UP = runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "flow_fixture.py"))
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)
HARNESS = """
import assert from "node:assert/strict";
process.env.TZ = "Europe/Berlin";
%(helpers)s
const kept = new Map(%(kept)s), views = %(views)s;
const storage = {getItem: (key) => kept.get(key) ?? null, setItem: (key, value) => kept.set(key, value)};
Object.defineProperty(globalThis, "localStorage", {configurable: true, value: storage});
let hooks = [], index = 0;
const React = {
  createElement: element, Fragment: "fragment",
  useState: (initial) => {
    const state = hooks, at = index++;
    if (!(at in state)) state[at] = typeof initial === "function" ? initial() : initial;
    return [state[at], (value) => { state[at] = value; }];
  },
  useEffect: (run) => { index++; run(); }, useRef: () => ({current: null}),
  useMemo: (make) => make(), useCallback: (run) => run,
};
const expand = (node) => {
  if (!node || typeof node !== "object") return node;
  if (typeof node.type !== "function") return {...node, children: (node.children || []).map(expand)};
  [hooks, index] = [[], 0];
  return expand(node.type({...node.props, children: node.children.length ? node.children : undefined}));
};
const content = (node) => (node && typeof node === "object" ? node.children.map(content).join("") : node ?? "");
const labelled = (tree, label) => all(tree, (node) => node.props["aria-label"] === label)[0];
const page = %(page)s;
page.flow.now = Date.parse(page.flow.as_of);
%(steps)s
"""


def run(tmp_path, steps, *, week=True, kept=()):
    told = {
        "flow": MADE_UP["flow"]("busy", NOW),
        "week": MADE_UP["week"]("busy", NOW) if week else None,
        "history": {"hours": MADE_UP["history"]("busy", NOW, 1), "days": MADE_UP["history"]("busy", NOW, 90)},
    }
    known = {"views": VIEW.parent.as_uri(), "page": told, "kept": list(kept)}
    known = {name: json.dumps(value, default=str) for name, value in known.items()}
    run_view_script(tmp_path, HARNESS % (known | {"helpers": TREE_HELPERS, "steps": steps}))


CLOCK = """
const {default: createFirst, SPANS, lastWords} = await import(`${views}/first.js`);
"""
SPEED = """
const {default: createNumbers} = await import(`${views}/flow/numbers.js`);
const {Speed} = createNumbers(React);
const drawn = (chosen) => expand(React.createElement(Speed, {page, chosen}));
const rows = (tree) => all(tree, (node) => node.props["data-measure"]);
"""


def test_the_chosen_time_is_kept_and_every_tab_hears_of_it(tmp_path):
    run(
        tmp_path,
        CLOCK
        + """
const heard = [];
globalThis.addEventListener = (name, run) => heard.push([name, run]);
globalThis.dispatchEvent = (event) => heard.filter(([name]) => name === event.type).forEach(([, run]) => run());
const {useSpan} = createFirst(React);
const tab = () => { const own = []; return () => { [hooks, index] = [own, 0]; return useSpan(); }; };
const one = tab(), other = tab();
assert.equal(one()[0], "day");
assert.equal(other()[0], "day");
one()[1]("week");
assert.equal(kept.get("heinzel-sm.span"), "week");
assert.equal(one()[0], "week");
assert.equal(other()[0], "week");
assert.deepEqual(SPANS.map(([key, label]) => [key, label, lastWords(key)]),
  [["day", "24 hours", "last 24 hours"], ["week", "7 days", "last 7 days"]]);
""",
    )


def test_the_choice_of_the_last_visit_is_there_again_and_nonsense_is_not(tmp_path):
    steps = CLOCK + "assert.equal(createFirst(React).useSpan()[0], %s);"
    run(tmp_path, steps % '"week"', kept=[["heinzel-sm.span", "week"]])
    run(tmp_path, steps % '"day"', kept=[["heinzel-sm.span", "<b>"]])


def test_every_measure_follows_the_clock_with_its_value_and_its_curve(tmp_path):
    run(
        tmp_path,
        SPEED
        + """
const [day, week] = ["day", "week"].map(drawn);
assert.equal(rows(day).length, 6);
assert.equal(rows(week).length, 6);
assert.match(content(day), /last 24 hours/);
assert.match(content(week), /last 7 days/);
const texts = (tree) => rows(tree).map((row) => all(row, (node) => node.type === "strong").map(content).join());
assert.notDeepEqual(texts(day), texts(week));
const open = (tree) => texts(tree)[rows(tree).findIndex((row) => row.props["data-measure"] === "bugs_open")];
assert.equal(open(day), open(week)); // how many bugs are open now does not depend on the chosen time
const isDrawn = (row) => all(row, (node) => node.type === "path").length > 0;
assert.ok([...rows(day), ...rows(week)].every(isDrawn));
""",
    )


def test_an_sm_that_has_not_told_the_week_says_so(tmp_path):
    steps = SPEED + 'assert.match(content(drawn("week")), /The 7 days are not there yet[.] Choose 24 hours/);'
    run(tmp_path, steps, week=False)


def test_the_curve_breaks_at_a_gap_and_a_level_one_stands_in_the_middle(tmp_path):
    run(
        tmp_path,
        """
const {curve, points} = await import(`${views}/flow/past.js`);
const of = (...values) => curve(values.map((value) => ({value}))).lines;
assert.deepEqual(of(4, null, 2, 4), ["M66.7 100L100 0"]);
assert.deepEqual(of(3, 3), ["M0 50L100 50"]);
assert.deepEqual(of(null, 3), []);
assert.deepEqual(points(null, "week", "lead_time"), []);
assert.equal(points(page.history, "week", "lead_time").length, 8);
assert.ok(points(page.history, "day", "lead_time").length >= 24);
""",
    )


def test_a_day_nobody_counted_is_a_dash_and_never_a_zero(tmp_path):
    run(
        tmp_path,
        """
const {default: createDays} = await import(`${views}/flow/days.js`);
const Days = createDays(React), of = (day, passed, failed) => ({day, passed, failed, merged: null});
const days = [of("2026-01-13", null, null), of("2026-01-14", 3, 1), of("2026-01-15", 0, 0)];
const parts = [["passed", "green", (count) => `${count} passed`], ["failed", "red", (count) => `${count} failed`]];
const tree = expand(React.createElement(Days, {title: "Test versions", days, parts, about: {source: "sm"}}));
const said = all(labelled(tree, "Day by day"), (node) => node.type === "li").map((node) => node.props["aria-label"]);
assert.deepEqual(said, [
  "Tuesday 13 January: nobody counted.", "Wednesday 14 January: 3 passed, 1 failed.", "Today: none.",
]);
assert.match(content(labelled(tree, "Day by day")), /^\\u2013.*4.*0/);
""",
    )
