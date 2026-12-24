"""The Runners chart: the CPU line breaks at gaps, the pressure strip stacks, the legend names the source."""

import json
from pathlib import Path

import pytest
from nodejs_wheel import node
from view_harness import machines_page

pytestmark = pytest.mark.unit
VIEW = Path(__file__).resolve().parents[2] / "src" / "heinzel_sm" / "views" / "index.js"
END = "2026-01-15T10:00:00Z"

HARNESS = """
import createView from %(view)s;
const page = %(page)s;
const React = {
  createElement: (type, props, ...children) => {
    const kids = children.flat(Infinity);
    return {type, props: {...(props || {}), children: kids}, children: kids};
  },
  Fragment: "fragment",
  useState: (initial) => [initial, () => {}],
  useRef: (initial) => ({current: initial}),
  useEffect: () => {},
  useLayoutEffect: () => {},
};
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
const text = (node) => typeof node === "string" ? node
  : !node || typeof node !== "object" ? "" : (node.children || []).map(text).join("");
const where = () => ({pathname: "/plugins/sm/machines", search: ""});
const sdk = {abi: 1, React, PaneTitle: "h2", router: {useLocation: where, useNavigate: () => () => {}}};
const tree = expand(createView(sdk)({data: page}));
const figure = all(tree, (node) => node.type === "figure")[0];
const cpu = all(figure, (node) => node.type === "path" && node.props.stroke === "var(--color-foreground)")
  .map((node) => node.props.d);
const pressure = (node) => node.type === "rect" && /--color-(warn|bad)/.test(String(node.props.fill));
const strip = all(figure, pressure).map((node) => [node.props.x, node.props.y, node.props.height, node.props.fill]);
const titles = all(figure, (node) => node.type === "title").map(text);
console.log(JSON.stringify({cpu, strip, legend: text(figure), titles}));
"""


def point(quarter: int, **extra) -> dict:
    at = f"2026-01-15T{(quarter * 15) // 60:02d}:{(quarter * 15) % 60:02d}:00Z"
    return {"at": at, "slots": 2, "available": 2, "used": 1, "busy": 1, **extra}


def render(tmp_path: Path, history: list[dict], load: str = "") -> dict:
    host = {
        "name": "mini",
        "role": "CI",
        "word": "idle",
        "tone": "ok",
        "reason": "",
        "cores": [],
        "memory": [],
        "memory_total": "",
        "vms": [],
        "history": history,
        "sizes": "unknown",
        "image": "",
        "behind": False,
        "summary": "mini",
        "load": load,
        "hint": "",
    }
    page = {
        "tone": "ok",
        "headline": "fine",
        "sections": [],
        "read_at": END,
        "runners": {"line": "", "caption": "", "hosts": [host]},
    }
    script = tmp_path / "harness.mjs"
    script.write_text(HARNESS % {"view": json.dumps(VIEW.as_uri()), "page": json.dumps(machines_page(runners=page))})
    done = node([str(script)], return_completed_process=True, capture_output=True, text=True, timeout=30, check=True)
    return json.loads(done.stdout)


def test_the_cpu_line_breaks_at_a_missing_quarter_hour_and_at_a_point_without_cpu(tmp_path):
    # The chart spans the 96 quarter hours before 15 Jan 10:00: quarter q of 15 Jan sits at x = 56 + q.
    history = [
        point(10, cpu_busy=50.0, cpu_from="idle"),
        point(11, cpu_busy=100.0, cpu_from="idle"),
        point(13, cpu_busy=0.0, cpu_from="idle"),  # quarter 12 has no point: the Mac slept
        point(14),
        point(15, cpu_busy=25.0, cpu_from="idle"),
    ]  # 14 has no CPU
    line = render(tmp_path, history)["cpu"]
    assert len(line) == 1
    assert line[0].count("M") == 3  # three runs: 10-11, 13, 15
    assert "L67.45 0.000" in line[0]  # quarter 11 at 100 %: the top
    assert "M69.1 2.000L69.45 2.000" in line[0]  # quarter 13 alone, at 0 %, drawn as a short stub
    assert line[0].count("L") == 4


def test_the_pressure_strip_stacks_critical_under_warn_and_the_legend_names_the_source(tmp_path):
    history = [
        point(10, cpu_busy=40.0, cpu_from="load", pressure_warn=0.5, pressure_critical=0.25),
        point(11, cpu_busy=60.0, cpu_from="idle", pressure_warn=0.0, pressure_critical=0.0),
    ]
    seen = render(tmp_path, history, load="Host CPU busy: 50 % on average.")
    assert seen["strip"] == [[66, 0.25, 0.5, "var(--color-warn)"], [66, 0.75, 0.25, "var(--color-bad)"]]
    assert "Host CPU busy, 0 to 100 % (partly from load)" in seen["legend"]
    assert "memory pressure warn" in seen["legend"]
    assert "Host CPU busy: 50 % on average." in seen["legend"]
    assert any(title.endswith("CPU 40 % (load); pressure warn 50 %, critical 25 %") for title in seen["titles"])
    only_load = render(
        tmp_path, [point(10, cpu_busy=40.0, cpu_from="load"), point(11, cpu_busy=30.0, cpu_from="mixed")]
    )
    assert "(partly from load)" in only_load["legend"]
    assert "(from load)" in render(tmp_path, [point(10, cpu_busy=40.0, cpu_from="load")])["legend"]


def test_an_old_sm_draws_no_overlay_and_sm_figures_need_bars_in_the_window(tmp_path):
    bare = render(tmp_path, [point(10)])
    assert (bare["cpu"], bare["strip"]) == ([], [])
    assert "Host CPU busy" not in bare["legend"]
    stale = render(
        tmp_path, [{**point(10), "at": "2026-01-10T10:00:00Z", "cpu_busy": 50.0}], load="Host CPU busy: 50 %"
    )
    assert "Host CPU busy: 50 %" not in stale["legend"]
