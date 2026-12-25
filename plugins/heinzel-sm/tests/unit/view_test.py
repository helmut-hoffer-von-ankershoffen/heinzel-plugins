"""Render the SM view and exercise its controls using a small React stand-in."""

import json
from pathlib import Path

import pytest
from view_harness import TREE_HELPERS, VIEW, run_view_script

from heinzel_sm._routes import RENAMED

pytestmark = pytest.mark.unit


# A React stand-in: elements are plain objects; `useState` answers a preset value per call, `useRef` the fake strip
# to the card, and the layout effects are collected so the test runs them like the browser would after the render.
HARNESS = """
import createView from %(view)s;
%(helpers)s
const scenario = %(scenario)s;
const effects = [], set = [];
let calls = 0;
const slides = scenario.heights.map((offsetHeight) => ({offsetHeight}));
const React = {
  createElement: element,
  Fragment: "fragment",
  useState: (initial) => {
    const index = calls++;
    const first = typeof initial === "function" ? initial() : initial;
    return [index in scenario.state ? scenario.state[index] : first, (value) => set.push([index, value])];
  },
  useRef: (initial) => ({current: initial === null ? {children: slides, clientWidth: 300} : initial}),
  useEffect: () => {},
  useLayoutEffect: (run) => effects.push(run),
};
globalThis.ResizeObserver = class { observe(slide) { this.slide = slide; } disconnect() {} };
const expand = (node) => {
  if (!node || typeof node !== "object") return node;
  if (typeof node.type === "function") return expand(node.type(node.props));
  return {...node, children: (node.children || []).map(expand)};
};
const slide = (name, lines) => ({name, value: name, state: "known", bars: [], meters: [], marks: [], lines});
const tile = {key: "quality", title: "Quality", definition: "Bugs", views: [{label: "7 d",
  slides: [slide("Bugs", ["one line"]), slide("History", Array.from({length: 40}, (_, i) => `day ${i}`))]}]};
tile.views[0].slides[0].meters.push({label: "RC", value: 41, tone: "bad", target: 30, stretch: 20,
  text: "41 min · target 30 min"});
const where = () => ({pathname: "/plugins/sm/issues", search: ""});
const sdk = {abi: 1, React, PaneTitle: "h2", router: {useLocation: where, useNavigate: () => () => {}}};
const Page = createView(sdk);
const tree = expand(Page({data: {tone: "ok", headline: "fine", lines: {}, sections: [], tiles: [tile]}}));
const strip = all(tree, (node) => String(node.props["aria-label"]).endsWith("views, swipe or use the dots"))[0];
for (const run of effects) run();
const dots = all(tree, (node) => node.props["aria-label"] === "Quality views")[0];
const row = all(strip, (node) => node.props.role === "listitem")[0];
const track = row.children.find((part) => part.props["aria-hidden"] === "true");
const turn = (name) => all(dots, (node) => node.props["aria-label"] === name)[0];
const names = all(dots, (node) => node.type === "button").map(({props}) =>
  [props["aria-label"], props.style.width, props.style.height, Boolean(props["aria-disabled"])]);
if (scenario.turn) turn(scenario.turn).props.onClick();
console.log(JSON.stringify({style: strip.props.style, dots: dots.props.style, set, names, track: track.props.style,
  ticks: track.children.slice(1).map((mark) => mark.props.style.left)}));
"""


SLIDE, HEIGHT = 2, 3
"""The `useState` calls of a gallery in the order they are drawn, after the clock and its (i)."""


def render(tmp_path: Path, heights: list[int], state: dict[int, object] | None = None, turn: str = "") -> dict:
    scenario = {"heights": heights, "state": state or {}, "turn": turn}
    source = HARNESS % {"view": json.dumps(VIEW.as_uri()), "helpers": TREE_HELPERS, "scenario": json.dumps(scenario)}
    return json.loads(run_view_script(tmp_path, source))


def test_the_strip_neither_grows_nor_stretches_its_slides(tmp_path):
    style = render(tmp_path, [120, 900])["style"]
    assert style["flex"] == "0 0 auto"  # the dots follow the content, no blank area above them
    assert style["alignItems"] == "flex-start"  # a short slide is not stretched to the tallest one
    assert style["overflowY"] == "hidden"
    assert style["height"] == "auto"  # before the first measurement


def test_the_dots_sit_at_the_bottom_edge_of_the_card(tmp_path):
    # The card is a column flex box stretched to its grid row: an auto top margin puts the dots at its bottom, level
    # across the cards of a row (tp5v7); the strip itself never grows.
    assert render(tmp_path, [120, 900])["dots"]["marginTop"] == "auto"


def test_the_strip_can_be_grabbed_and_turned_by_buttons_a_finger_wide(tmp_path):
    first = render(tmp_path, [120, 900], turn="Next view")
    assert first["style"]["cursor"] == "grab"
    assert [(name, off) for name, _, _, off in first["names"]] == [
        ("Previous view", True),
        ("Bugs", False),
        ("History", False),
        ("Next view", False),
    ]
    assert all(float(side.removesuffix("rem")) * 16 >= 24 for _, *size, _ in first["names"] for side in size)
    assert [SLIDE, 1] in first["set"]  # on to the second view
    last = render(tmp_path, [120, 900], {SLIDE: 1}, turn="Next view")
    assert [off for *_, off in last["names"]] == [False, False, False, True]
    assert not [index for index, _ in last["set"] if index == SLIDE]  # at the end it does nothing
    assert [SLIDE, 0] in render(tmp_path, [120, 900], {SLIDE: 1}, turn="Previous view")["set"]


def test_the_card_takes_the_height_of_the_slide_in_view(tmp_path):
    first = render(tmp_path, [120, 900])
    assert [HEIGHT, 120] in first["set"]  # the visible slide, not the 900 px hidden one
    second = render(tmp_path, [120, 900], {SLIDE: 1})
    assert [HEIGHT, 900] in second["set"]  # swiping to the tall slide makes the card taller
    measured = render(tmp_path, [120, 900], {HEIGHT: 120})
    assert measured["style"]["height"] == 120


def test_long_target_labels_cannot_squeeze_the_plot_on_a_phone(tmp_path):
    result = render(tmp_path, [140, 320])
    assert result["track"]["gridColumn"] == "1 / -1"
    assert [round(float(tick.rstrip("%"))) for tick in result["ticks"]] == [73, 49]


# Keep state for mounted components across redraws so assertions follow actual event handlers.
WORKFLOW_HARNESS = """
import assert from "node:assert/strict";
import createView from %(view)s;
%(helpers)s
let mounted = new Map(), nextMounted, hooks, hookIndex;
const React = {
  createElement: element,
  Fragment: "fragment",
  useState: (initial) => {
    const state = hooks, index = hookIndex++;
    if (!(index in state)) state[index] = initial;
    return [state[index], (value) => { state[index] = value; }];
  },
  useRef: (initial) => ({current: initial}),
  useEffect: () => {},
  useLayoutEffect: () => {},
};
const expand = (node, path = "page") => {
  if (!node || typeof node !== "object") return node;
  if (typeof node.type === "function") {
    const key = path + "/" + node.type.name + ":" + (node.props.key ?? "");
    hooks = mounted.get(key) || [];
    hookIndex = 0;
    nextMounted.set(key, hooks);
    return expand(node.type(node.props), key);
  }
  return {...node, children: node.children.map((child, index) => expand(child, path + "/" + index))};
};
const navigations = [];
const Page = createView({abi: 1, React, PaneTitle: "h2", router: {
  useLocation: () => ({pathname: "/plugins/sm/flow", search: ""}),
  useNavigate: () => (href) => navigations.push(href),
}});
const page = {verdict: {tone: "ok", sentence: "Fine", details: []}, sources: [], next: [], delivery: [], events: []};
let tree;
const draw = () => {
  nextMounted = new Map();
  // An sm without `sm flow` still gets the older Overview, below the sentence that says so.
  const problem = {message: "sm is too old", fix: "Update sm."};
  tree = expand(React.createElement(Page, {data: {problem, overview: page}}));
  mounted = nextMounted;
};
const find = (test) => all(tree, test)[0];
const labelled = (label) => find((node) => node.props["aria-label"] === label);
const content = (node) => node && typeof node === "object" ? node.children.map(content).join("") : node ?? "";
const button = (label) => find((node) => node.type === "button" && content(node) === label);
const click = (node) => { node.props.onClick(); draw(); };
%(steps)s
"""


def run_workflow(tmp_path: Path, steps: str) -> None:
    run_view_script(
        tmp_path, WORKFLOW_HARNESS % {"view": json.dumps(VIEW.as_uri()), "helpers": TREE_HELPERS, "steps": steps}
    )


def test_workflow_arrow_opens_timing_history_and_returns_to_stage(tmp_path):
    run_workflow(
        tmp_path,
        r"""
const route = "Worktrees → PRs";
const arrow = () => labelled("Inspect " + route);
const history = () => labelled("Worktree to PR history");
const at = "2026-12-19T10:00:00Z";
page.flow = {worktrees: {count: 1, items: [{id: "worktree-a"}]}, prs: {count: 1, items: [{id: "#42"}]}};
page.connections = [{source: "worktrees", destination: "prs", label: "Worktree to PR", note: "Matched PRs",
  samples: [{label: "#41", at, minutes: 5}, {label: "#42", at, minutes: 15}], median_minutes: 10, read_at: at}];
draw();
assert.equal(arrow().props["aria-pressed"], false);
assert.equal(history(), undefined);
click(arrow());
assert.equal(arrow().props["aria-pressed"], true);
assert.match(content(labelled(route)), /10 min\s*sample median/);
assert.equal(history().props["aria-valuenow"], 1);
assert.match(history().props["aria-valuetext"], /^#42 .*15 min$/);
let prevented = false;
history().props.onKeyDown({key: "ArrowLeft", preventDefault: () => { prevented = true; }});
draw();
assert.equal(prevented, true);
assert.equal(history().props["aria-valuenow"], 0);
assert.match(history().props["aria-valuetext"], /^#41 .*5 min$/);
click(button("Latest"));
assert.equal(history().props["aria-valuenow"], 1);
click(button("Open merge queue ↗"));
assert.deepEqual(navigations, ["/plugins/sm/pull-requests"]);
click(button("PRs →"));
assert.equal(arrow().props["aria-pressed"], false);
assert.equal(history(), undefined);
assert.equal(labelled("PRs 1").props["aria-pressed"], true);
assert.ok(find((node) => node.type === "strong" && content(node) === "#42"));
""",
    )


def test_follow_the_selected_measurement_and_read_waits_in_human_units(tmp_path):
    run_workflow(
        tmp_path,
        """
const repo = "example/heinzel", at = "2026-12-19T10:00:00Z", bead = "abc01";
page.flow = {
  beads: {count: 1, items: [{id: bead, bead}]},
  worktrees: {count: 1, items: [{id: "tree", bead}]},
  prs: {count: 2, items: [{id: "#42 elsewhere", repo: "example/other", pr: 42}, {id: "#42", repo, pr: 42, bead}]},
  rcs: {count: 1, items: [{id: "1.0rc1"}]},
};
page.connections = [
  {source:"beads", destination:"worktrees", label:"Wait", median_minutes:16480.03,
   samples:[{label:bead, bead, at, minutes:16480.03}]},
  {source:"worktrees", destination:"prs", label:"Open", samples:[
    {label:"Core #41", repo, pr:41, at, minutes:60},
    {label:"Core #42", repo, pr:42, started_at:"2026-12-19T08:27:36Z", at, minutes:92.4}]},
  {source:"prs", destination:"rcs", label:"Publish", samples:[{label:"1.0rc1", at, minutes:59.99}]},
];
draw();
click(labelled("Inspect Issues → Worktrees"));
assert.equal(labelled("Wait history"), undefined);
assert.match(content(labelled("Issues → Worktrees")), /11 d 10 h1 sample/);
assert.doesNotMatch(content(labelled("Issues → Worktrees")), /median/);
click(labelled("Inspect abc01"));
assert.ok(button("Worktrees · tree"));
click(labelled("Inspect Worktrees → PRs"));
const history = () => labelled("Open history");
assert.match(history().props["aria-valuetext"], /1 h 32 min$/);
const clock = () => find(node=>node.type==="summary" && node.props["aria-label"]?.includes("start and finish"));
assert.ok(clock());
assert.match(content(labelled("Open")), /2026-12-19 08:27:36 UTCFinish2026-12-19 10:00:00 UTC/);
history().props.onKeyDown({key:"Home", preventDefault(){}});
draw();
assert.equal(clock(), undefined);
assert.equal(find(node=>node.type==="a" && content(node).includes("Core #41")).props.href, "https://github.com/example/heinzel/pull/41");
assert.equal(labelled("Inspect Core #42"), undefined);
click(button("Latest"));
click(labelled("Inspect Core #42"));
assert.equal(find(node=>node.props["aria-expanded"] && content(node).includes("#42 elsewhere"))?.type, undefined);
click(button("Worktrees · tree"));
assert.ok(button("Issues · abc01"));
click(labelled("Inspect PRs → RCs"));
assert.match(content(labelled("Publish")), /1 h1 sample/);
click(labelled("Inspect 1.0rc1"));
assert.ok(find(node=>node.props["aria-expanded"] && content(node).includes("1.0rc1")));
""",
    )


def test_workflow_follows_a_recorded_pr_without_linking_a_reused_branch(tmp_path):
    run_workflow(
        tmp_path,
        """
const repo = "example/core", branch = "work/shared";
page.flow = {
  worktrees: {count: 1, items: [{id: "worktree-a", repo, branch, pr: 42}]},
  prs: {count: 3, items: [
    {id: "#41", repo, branch, pr: 41}, {id: "#42", repo, branch, pr: 42},
    {id: "#42 elsewhere", repo: "example/other", pr: 42},
  ]},
};
const item = (id) => find((node) => node.type === "button" && node.props["aria-expanded"] !== undefined &&
  all(node, (child) => child.type === "strong" && content(child) === id).length);
draw();
click(labelled("Worktrees 1"));
click(item("worktree-a"));
assert.ok(labelled("PRs 3, 1 linked"));
assert.equal(button("PRs · #41"), undefined);
assert.equal(button("PRs · #42 elsewhere"), undefined);
click(button("PRs · #42"));
assert.equal(item("#42").props["aria-expanded"], true);
assert.equal(item("#41").props["aria-expanded"], false);
""",
    )


def test_handoff_charts_keep_the_selected_observation_and_do_not_mix_clocks(tmp_path):
    run_workflow(
        tmp_path,
        r"""
const at = "2026-12-19T10:00:00Z";
const route = "PRs → RCs";
const sample = (label, minutes) => ({label, at, minutes});
const history = () => labelled("Request → GitHub history");
const edge = {source: "prs", destination: "rcs", label: "Request → GitHub", note: "Request clock",
  samples: [sample("rc11", 5), sample("rc12", 8), sample("rc13", 6)], median_minutes: 6, read_at: at,
  secondary: {label: "GitHub → PyPI", note: "Distribution clock", samples: [sample("rc12", 0.04)],
    median_minutes: 0.04, read_at: at}};
page.flow = {prs: {count: 0, items: []}, rcs: {count: 3, items: []}};
page.connections = [edge];
draw();
click(labelled("Inspect " + route));
history().props.onKeyDown({key: "ArrowLeft", preventDefault() {}});
draw();
edge.samples = [sample("rc12", 8), sample("rc13", 6), sample("rc14", 10)];
draw();
assert.equal(history().props["aria-valuenow"], 0);
assert.match(history().props["aria-valuetext"], /^rc12 .*8 min$/);
click(button("GitHub → PyPI"));
assert.equal(history(), undefined);
assert.equal(button("GitHub → PyPI").props["aria-pressed"], true);
assert.match(content(labelled(route)), /0.04 min\s*1 sample/);
assert.doesNotMatch(content(labelled(route)), /median/);
assert.match(content(labelled(route)), /Distribution clock/);
assert.doesNotMatch(content(labelled(route)), /Request clock|1 samples/);
const saved = edge.samples;
edge.samples = [];
draw();
assert.equal(labelled("Timing interval"), undefined);
assert.equal(labelled("GitHub → PyPI history"), undefined);
assert.match(content(labelled("GitHub → PyPI")), /0.04 min1 samplerc12/);
edge.samples = saved;
edge.secondary = null;
draw();
assert.equal(labelled("Timing interval"), undefined);
assert.match(history().props["aria-valuetext"], /^rc12 .*8 min$/);
edge.samples.shift();
draw();
assert.match(history().props["aria-valuetext"], /^rc14 .*10 min$/);
""",
    )


def test_current_rc_has_one_deadline_and_preserves_utc_when_switching_stage(tmp_path):
    run_workflow(
        tmp_path,
        r"""
Date.now = () => Date.parse("2026-12-20T10:00:00Z");
const eta = "2026-12-20T10:36:33Z";
const id = "0.9.99rc15";
const timing_detail = "Requested 09:56 UTC · 40 min median over 4 RCs";
page.flow = {rcs: {count: 1, items: [{id, eta, timing: "Publication", timing_detail}]}, prs: {count: 1, items: []}};
page.next = [{label: "Core release", value: id + ", in flight", tone: "neutral", detail: timing_detail, eta}];
draw();
assert.equal(labelled("Upcoming"), undefined);
assert.match(content(tree), /10:36 UTC/);
assert.ok(!content(tree).includes(timing_detail));
click(find((node) => node.type === "button" && content(node).includes(id)));
assert.ok(content(tree).includes(timing_detail));
click(find((node) => node.props["data-flow-stage"] === "prs"));
assert.match(content(labelled("Upcoming")), /10:36 UTC/);
Date.now = () => Date.parse("2026-12-20T10:38:00Z");
draw();
assert.equal(labelled("Upcoming"), undefined);
""",
    )


def test_workflow_drills_into_phases_and_keeps_pr_evidence_after_merge(tmp_path):
    run_workflow(
        tmp_path,
        r"""
const at = "2026-12-19T10:00:00Z";
const series = (label, minutes) => ({label, samples: [{label: "1.0.0rc2", at, minutes}]});
page.connections = [{source:"prs", destination:"rcs", ...series("RC request", 30),
  intervals: [series("PR opened → tag", 20), series("Tag → GitHub", 6)]}];
const repo = "example-org/heinzel";
page.flow = {agents: {count: 7, running: null, items: []}, subagents: {count: 4, running: 2, items: []},
  rcs: {count:1, items:[{id:"1.0.0rc2", target:"1.0.0rc2", repo, pr:42}]},
  releases: {count:1, items:[{id:"1.0.0", target:"1.0.0", previous_rc:"1.0.0rc2"}]},
  prs: {count:1, items:[{id:"#43", pr:43, repo, action:"Fix failing checks"}]}};
draw();
assert.ok(labelled("Subagents 2 running"));
assert.ok(labelled("Agents unknown unverified"));
assert.doesNotMatch(content(labelled("Agents unknown unverified")), /7|reported/);
click(labelled("Inspect PRs → RCs"));
labelled("Timing interval").props.onChange({target:{value:"Tag → GitHub"}});
draw();
assert.match(content(labelled("Tag → GitHub")), /6 min1 sample/);
click(button("RCs →"));
click(find((node) => node.type === "button" && content(node).includes("1.0.0rc2")));
assert.ok(find((node) => node.type === "a" && node.props.href === "https://github.com/" + repo + "/pull/42"));
click(button("Stable · 1.0.0"));
click(button("Last RC · 1.0.0rc2"));
click(find((node) => node.props["data-flow-stage"] === "prs"));
click(find((node) => node.type === "button" && node.props["aria-expanded"] !== undefined
  && content(node).includes("#43")));
assert.ok(find((node) => node.type === "a" && node.props.href === "https://github.com/" + repo + "/pull/43/checks"));
""",
    )


REDIRECT_HARNESS = """
import createView from %(view)s;
%(helpers)s
const Navigate = (props) => props;
const React = {createElement: element, Fragment: "fragment", useMemo: (make) => make(),
  useState: (v) => [typeof v === "function" ? v() : v, () => {}],
  useRef: (v) => ({current: v}), useEffect: () => {}, useLayoutEffect: () => {}};
const expand = (node) => {
  if (!node || typeof node !== "object") return node;
  if (typeof node.type === "function" && node.type !== Navigate)
    return expand(node.type({...node.props, children: node.children}));
  return {...node, children: (node.children || []).map(expand)};
};
const shown = {};
for (const path of %(paths)s) {
  const [pathname, search = "since=7d"] = path.split("?");
  const Page = createView({abi: 1, React, PaneTitle: "h2", router: {Navigate,
    useLocation: () => ({pathname, search: `?${search}`}), useNavigate: () => () => {}}});
  const tree = expand(Page({data: %(data)s}));
  shown[path] = %(what)s ?? (tree.type === Navigate ? tree.props
    : all(tree, (node) => node.type === "a" && node.props["aria-current"] === "page").map((a) => a.children.join("")));
}
console.log(JSON.stringify(shown));
"""


def drawn(tmp_path, names, data, what="null"):
    """What the page shows for each tab: its redirect or its current tab, or what the script `what` finds in `tree`."""
    source = REDIRECT_HARNESS % {
        "view": json.dumps(VIEW.as_uri()),
        "helpers": TREE_HELPERS,
        "paths": json.dumps([f"/plugins/sm/{name}" for name in names]),
        "data": json.dumps(data),
        "what": what,
    }
    return json.loads(run_view_script(tmp_path, source))


def test_an_old_path_lands_on_its_new_tab(tmp_path):
    moved = {
        "overview": "flow?since=7d",
        "queue": "pull-requests?since=7d",
        "activity": "issues?since=7d",
        "runners": "machines?since=7d",
        "fleet": "machines?part=coordination&since=7d",
        "control": "machines?part=coordination&since=7d",
        "deployments": "machines?part=deployments&since=7d",
        "events": "machines?part=deployments&since=7d",
        "performance": "machines?part=performance&since=7d",
    }
    tabs = ["flow", "issues", "pull-requests", "releases", "machines"]
    shown = drawn(tmp_path, (*moved, *tabs), {"tone": "ok", "headline": "fine", "lines": {}, "sections": []})
    assert set(moved) == set(RENAMED)
    for before, after in moved.items():  # replaced in the history, the query kept
        assert shown[f"/plugins/sm/{before}"] == {"to": f"/plugins/sm/{after}", "replace": True}
    titles = ["Flow", "Issues", "Pull requests", "Releases", "Machines"]
    assert [shown[f"/plugins/sm/{name}"] for name in tabs] == [[title] for title in titles]


def test_the_urgencies_of_open_bugs_are_one_ladder_that_can_be_told_apart(tmp_path):
    names = {"At once": "warn", "Next": "neutral", "Later": "neutral", "Some day": "neutral"}
    layers = [{"label": label, "values": [1.0, 2.0], "tone": tone} for label, tone in names.items()]
    history = {"name": "Bug history", "value": "8", "state": "known", "lines": [], "meters": [], "marks": []}
    history |= {"bars": [4.0, 8.0], "bar_labels": ["01-14", "01-15"], "layers": layers}
    tile = {
        "key": "quality",
        "title": "Quality",
        "definition": "Bugs",
        "views": [{"label": "7 d", "slides": [history]}],
    }
    data = {"tone": "ok", "headline": "fine", "lines": {}, "sections": [], "tiles": [tile]}
    what = 'all(tree, (node) => node.props["data-layer"]).map((node) => node.props.style.background)'
    fills = drawn(tmp_path, ["issues"], data, what)["/plugins/sm/issues"]
    assert len(fills) == 8
    assert len(set(fills[:4])) == 4
    assert not [fill for fill in fills if "bad" in fill]


def test_no_kind_of_change_looks_like_a_failure(tmp_path):
    marks = (VIEW.parent / "flow" / "marks.js").as_uri()
    source = f"import {{KIND_COLORS, trainColor}} from {json.dumps(marks)};\n"
    source += 'console.log(JSON.stringify({kinds: Object.values(KIND_COLORS), failed: trainColor("rejected")}));'
    seen = json.loads(run_view_script(tmp_path, source))
    assert len(set(seen["kinds"])) == len(seen["kinds"]) == 4
    assert not {seen["failed"], "var(--color-series-1)"} & set(seen["kinds"])  # the first series is as good as red
