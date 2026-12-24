// The last 24 hours of every Mac on one time axis with one legend: how many VM slots were open, how many worked, the
// processor as a line, and a strip below where memory was short. The pointer reads one quarter hour of all Macs.
import {clock, when} from "../flow/model.js";
import {mix, MUTED, SMALL, WATER} from "../flow/marks.js";
import {area, averages, line, moment, nameOf, noReadings, QUARTERS, quarters, startOf} from "./model.js";

const SLOT = 26; // px for one VM slot, the same for every Mac, so the areas compare
const LAYERS = [["available", mix(MUTED, 20), "slot open"], ["used", mix(WATER, 42), "VM without a job"], ["busy", WATER, "at work"]];
const SHORT = [["pressure_warn", "var(--color-warn)", "memory short"], ["pressure_critical", "var(--color-bad)", "nearly used up"]];
const has = (points, key) => points.some((point) => point && point[key] !== null && point[key] !== undefined);

export default function createDay(React) {
  const h = React.createElement;
  const {useMemo, useRef, useState} = React;

  function Band({mac, end, isNarrow}) {
    const points = useMemo(() => quarters(mac, end), [mac, end]), top = Math.max(1, ...points.map((point) => point?.slots || 0)), high = top * SLOT;
    const drawn = {width: "100%", display: "block"}, frame = {viewBox: `0 0 ${QUARTERS} ${top}`, preserveAspectRatio: "none", "aria-hidden": "true"};
    const cpu = line(points, "cpu_busy", top), pen = {d: cpu, fill: "none", vectorEffect: "non-scaling-stroke", strokeLinejoin: "round"};
    return h("div", {role: "img", "aria-label": `${nameOf(mac)}, the last 24 hours. ${averages(mac).join(" ")}`, style: {minWidth: 0}},
      h("svg", {...frame, style: {...drawn, height: high, borderBottom: "1px solid var(--color-border)"}},
        Array.from({length: top}, (_, index) => h("path", {key: index, d: `M0 ${index}H${QUARTERS}`, stroke: "var(--color-border)", strokeWidth: 1, vectorEffect: "non-scaling-stroke"})),
        LAYERS.map(([key, fill]) => h("path", {key, d: area(points, key, top), style: {fill}})),
        cpu ? h("path", {...pen, stroke: "var(--color-background)", strokeWidth: isNarrow ? 3 : 4, opacity: 0.75}) : null, cpu ? h("path", {...pen, stroke: "var(--color-foreground)", strokeWidth: 1.5}) : null),
      has(points, "pressure_warn") ? h("svg", {...frame, viewBox: `0 0 ${QUARTERS} 1`, style: {...drawn, height: 6, marginTop: 2}}, points.map((point, index) => {
        const warn = point?.pressure_warn || 0, critical = point?.pressure_critical || 0;
        return point ? h(React.Fragment, {key: index}, h("rect", {x: index, width: 1.02, height: 1, style: {fill: mix(MUTED, 14)}}),
          warn + critical ? h("rect", {x: index, width: 1.02, y: 1 - warn - critical, height: warn + critical, style: {fill: SHORT[0][1]}}) : null, critical ? h("rect", {x: index, width: 1.02, y: 1 - critical, height: critical, style: {fill: SHORT[1][1]}}) : null) : null;
      })) : null);
  }

  function Legend({macs}) {
    const entry = (words, swatch) => h("span", {key: words, style: {display: "inline-flex", alignItems: "center", gap: 6, whiteSpace: "nowrap"}}, h("span", {style: {flex: "none", ...swatch}}), words);
    const seen = (key) => macs.some((mac) => has(mac.history, key));
    return h("div", {"aria-hidden": "true", style: {display: "flex", flexWrap: "wrap", gap: "0.125rem 0.75rem", fontSize: 12, color: MUTED}},
      [...LAYERS].reverse().map(([, fill, words]) => entry(words, {width: 12, height: 12, borderRadius: 3, background: fill})),
      seen("cpu_busy") ? entry("processor in %", {width: 16, borderTop: "2px solid var(--color-foreground)"}) : null,
      seen("pressure_warn") ? SHORT.map(([, fill, words]) => entry(words, {width: 14, height: 6, background: fill})) : null);
  }

  return function Day({macs, end, isNarrow, column}) {
    const [at, setAt] = useState(null), plot = useRef(null);
    const drawn = macs.filter((mac) => mac.history.length), silent = macs.filter((mac) => !mac.history.length);
    if (!drawn.length) return null;
    const read = (event) => {
      const box = plot.current?.getBoundingClientRect();
      if (!box?.width || event.clientX < box.left || event.clientX > box.right) { setAt(null); return; }
      setAt(Math.min(QUARTERS - 1, Math.floor(((event.clientX - box.left) / box.width) * QUARTERS)));
    };
    const ticks = [0, 24, 48, 72, QUARTERS], grid = {display: "grid", gridTemplateColumns: isNarrow ? "minmax(0, 1fr)" : `${column} minmax(0, 1fr)`, gap: isNarrow ? "0.125rem" : "0 1rem"};
    return h("section", {"aria-label": "The last 24 hours", style: {display: "grid", gap: "0.625rem", scrollMarginBlock: "1rem"}},
      h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", gap: "0.25rem 1.5rem"}},
        h("h3", {style: {margin: 0, fontSize: "1rem", fontWeight: 620}}, "The last 24 hours", at === null ? null : h("span", {style: {color: MUTED, fontWeight: 400}}, `, ${when(startOf(at, end), end)}`)), h(Legend, {macs: drawn})),
      h("div", {onPointerMove: read, onPointerDown: read, onPointerLeave: () => setAt(null), style: {position: "relative", display: "grid", gap: isNarrow ? "0.75rem" : "0.875rem", touchAction: "pan-y"}},
        drawn.map((mac) => h("div", {key: mac.name, style: grid},
          h("div", {style: {fontSize: SMALL, lineHeight: 1.35, minWidth: 0, ...(isNarrow ? {display: "flex", gap: "0.5rem", flexWrap: "wrap", minHeight: "1.2rem"} : {})}}, h("strong", {style: {fontWeight: 600}}, nameOf(mac)),
            h("div", {style: {color: MUTED}}, at === null ? "" : moment(quarters(mac, end)[at]))),
          h(Band, {mac, end, isNarrow}))),
        h("div", {"aria-hidden": "true", style: {...grid, position: "absolute", inset: 0, pointerEvents: "none"}}, isNarrow ? null : h("span"),
          h("div", {ref: plot, style: {position: "relative"}}, ticks.slice(1, -1).map((tick) => h("span", {key: tick, style: {position: "absolute", left: `${(tick / QUARTERS) * 100}%`, top: 0, bottom: 0, borderLeft: `1px dashed ${mix(MUTED, 32)}`}})),
            at === null ? null : h("span", {style: {position: "absolute", left: `${((at + 0.5) / QUARTERS) * 100}%`, top: 0, bottom: 0, width: 2, marginLeft: -1, background: "var(--color-foreground)"}})))),
      h("div", {"aria-hidden": "true", style: {...grid, fontSize: 12, color: MUTED, marginTop: "-0.375rem"}}, isNarrow ? null : h("span"),
        h("div", {style: {display: "flex", justifyContent: "space-between", fontVariantNumeric: "tabular-nums"}}, ticks.map((tick) => h("span", {key: tick}, tick === QUARTERS ? clock(end) : clock(startOf(tick, end)))))),
      silent.length ? h("p", {style: {margin: 0, color: MUTED, fontSize: SMALL}}, silent.map(noReadings).join(" ")) : null,
      h("details", null, h("summary", {className: "sm-flow-more"}, "Details"), h("div", {style: {display: "grid", gap: "0.5rem", fontSize: SMALL, lineHeight: 1.45}},
        drawn.map((mac) => h("p", {key: mac.name, style: {margin: 0}}, h("strong", null, `${nameOf(mac)}: `), averages(mac).join(" "))),
        h("p", {style: {margin: 0, color: MUTED}}, "Each step is a quarter of an hour, and its height is a mean: half a slot at work means one VM worked for half of that time. Much blue with the processor near the top or memory short means the VMs are too big for this Mac; much grey and a low processor line means it could do more."))));
  };
}
