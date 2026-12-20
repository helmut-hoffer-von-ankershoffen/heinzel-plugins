"""The Overview cards: a card is as tall as the slide in view, never as its tallest hidden slide."""

import json
from pathlib import Path

import pytest
from nodejs_wheel import node

pytestmark = pytest.mark.unit
VIEW = Path(__file__).resolve().parents[2] / "src" / "heinzel_sm" / "views" / "index.js"

# A React stand-in: elements are plain objects; `useState` answers a preset value per call, `useRef` the fake strip
# to the card, and the layout effects are collected so the test runs them like the browser would after the render.
HARNESS = """
import createView from %(view)s;
const scenario = %(scenario)s;
const effects = [], set = [];
let calls = 0;
const slides = scenario.heights.map((offsetHeight) => ({offsetHeight}));
const React = {
  createElement: (type, props, ...children) => ({type, props: props || {}, children: children.flat()}),
  Fragment: "fragment",
  useState: (initial) => {
    const index = calls++;
    return [index in scenario.state ? scenario.state[index] : initial, (value) => set.push([index, value])];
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
const all = (node, test, found = []) => {
  if (!node || typeof node !== "object") return found;
  if (test(node)) found.push(node);
  for (const child of node.children || []) all(child, test, found);
  return found;
};
const slide = (name, lines) => ({name, value: name, state: "known", bars: [], meters: [], marks: [], lines});
const tile = {key: "quality", title: "Quality", definition: "Bugs", views: [{label: "7 d",
  slides: [slide("Bugs", ["one line"]), slide("History", Array.from({length: 40}, (_, i) => `day ${i}`))]}]};
tile.views[0].slides[0].meters.push({label: "RC", value: 41, tone: "bad", target: 30, stretch: 20,
  text: "41 min · target 30 min"});
const where = () => ({pathname: "/plugins/sm/activity", search: ""});
const sdk = {abi: 1, React, PaneTitle: "h2", router: {useLocation: where, useNavigate: () => () => {}}};
const Page = createView(sdk);
const tree = expand(Page({data: {tone: "ok", headline: "fine", sections: [], tiles: [tile]}}));
const strip = all(tree, (node) => String(node.props["aria-label"]).endsWith("views, swipe or use the dots"))[0];
for (const run of effects) run();
const dots = all(tree, (node) => node.props["aria-label"] === "Quality views")[0];
const row = all(strip, (node) => node.props.role === "listitem")[0];
const track = row.children.find((part) => part.props["aria-hidden"] === "true");
console.log(JSON.stringify({style: strip.props.style, dots: dots.props.style, set, track: track.props.style,
  ticks: track.children.slice(1).map((mark) => mark.props.style.left)}));
"""


def render(tmp_path: Path, heights: list[int], state: dict[int, object] | None = None) -> dict:
    script = tmp_path / "harness.mjs"
    scenario = {"heights": heights, "state": state or {}}
    script.write_text(HARNESS % {"view": json.dumps(VIEW.as_uri()), "scenario": json.dumps(scenario)})
    # The Node.js that pyright[nodejs] brings into every test environment, so this never depends on the machine.
    done = node([str(script)], return_completed_process=True, capture_output=True, text=True, timeout=30, check=True)
    return json.loads(done.stdout)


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


def test_the_card_takes_the_height_of_the_slide_in_view(tmp_path):
    # useState calls in render order: Galleries range, Gallery slide index, Gallery strip height.
    first = render(tmp_path, [120, 900])
    assert [2, 120] in first["set"]  # the visible slide, not the 900 px hidden one
    second = render(tmp_path, [120, 900], {1: 1})
    assert [2, 900] in second["set"]  # swiping to the tall slide makes the card taller
    measured = render(tmp_path, [120, 900], {2: 120})
    assert measured["style"]["height"] == 120


def test_long_target_labels_cannot_squeeze_the_plot_on_a_phone(tmp_path):
    result = render(tmp_path, [140, 320])
    assert result["track"]["gridColumn"] == "1 / -1"
    assert [round(float(tick.rstrip("%"))) for tick in result["ticks"]] == [73, 49]
