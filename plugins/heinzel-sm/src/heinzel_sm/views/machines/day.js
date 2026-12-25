// The last 24 hours of every Mac on one time axis: how many of its places for test machines were in use. The pointer
// reads one quarter hour of all Macs; the processor and the memory stand in words behind "Details".
import createAbout from "../about.js";
import {clock, when} from "../flow/model.js";
import {mix, MUTED, SMALL, WATER} from "../flow/marks.js";
import {area, averages, moment, nameOf, QUARTERS, quarters, startOf} from "./model.js";

const PLACE = 26; // px for one place, the same for every Mac, so the areas compare
const LAYERS = [["available", mix(MUTED, 20), "open, but empty"], ["busy", WATER, "in use"]];
const about = (end) => ({source: `What sm reads from each Mac every few minutes, last ${when(end, end)}.`, counted: "Places for test machines: a Mac has as many as fit into its memory. Grey ones were open and nothing had to be tested.",
  worked: "Each step is a quarter of an hour, its height the average of that time: half a place means one test machine for half of it.", missing: "Times at which a Mac was asleep or away: they stay empty, that is not nothing in use."});

export default function createDay(React) {
  const h = React.createElement;
  const {useMemo, useRef, useState} = React;
  const About = createAbout(React);

  function Band({mac, end}) {
    const points = useMemo(() => quarters(mac, end), [mac, end]), top = Math.max(1, ...points.map((point) => point?.slots || 0));
    return h("svg", {viewBox: `0 0 ${QUARTERS} ${top}`, preserveAspectRatio: "none", role: "img", "aria-label": `${nameOf(mac)}, the last 24 hours. ${averages(mac).join(" ")}`, style: {width: "100%", minWidth: 0, display: "block", height: top * PLACE, borderBottom: "1px solid var(--color-border)"}},
      Array.from({length: top}, (_, index) => h("path", {key: index, d: `M0 ${index}H${QUARTERS}`, stroke: "var(--color-border)", strokeWidth: 1, vectorEffect: "non-scaling-stroke"})),
      LAYERS.map(([key, fill]) => h("path", {key, d: area(points, key, top), style: {fill}})));
  }

  const Legend = () => h("div", {"aria-hidden": "true", style: {display: "flex", flexWrap: "wrap", gap: "0.125rem 0.75rem", fontSize: 12, color: MUTED}},
    [...LAYERS].reverse().map(([key, fill, words]) => h("span", {key, style: {display: "inline-flex", alignItems: "center", gap: 6, whiteSpace: "nowrap"}}, h("span", {style: {flex: "none", width: 12, height: 12, borderRadius: 3, background: fill}}), words)));

  return function Day({macs, end, isNarrow, column}) {
    const [at, setAt] = useState(null), plot = useRef(null);
    const drawn = macs.filter((mac) => mac.history.length);
    if (!drawn.length) return null;
    const read = (event) => {
      const box = plot.current?.getBoundingClientRect();
      if (!box?.width || event.clientX < box.left || event.clientX > box.right) { setAt(null); return; }
      setAt(Math.min(QUARTERS - 1, Math.floor(((event.clientX - box.left) / box.width) * QUARTERS)));
    };
    const ticks = [0, 24, 48, 72, QUARTERS], grid = {display: "grid", gridTemplateColumns: isNarrow ? "minmax(0, 1fr)" : `${column} minmax(0, 1fr)`, gap: isNarrow ? "0.125rem" : "0 1rem"};
    return h("section", {"aria-label": "Test machines at work in the last 24 hours", style: {position: "relative", display: "grid", gap: "0.625rem", scrollMarginBlock: "1rem"}},
      h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", gap: "0.25rem 1.5rem", paddingRight: "2.75rem"}},
        h("h3", {style: {margin: 0, fontSize: "1rem", fontWeight: 620}}, "Test machines at work on each Mac, the last 24 hours", at === null ? null : h("span", {style: {color: MUTED, fontWeight: 400}}, `, ${when(startOf(at, end), end)}`)), h(Legend)),
      h(About, {about: about(end), of: "Test machines at work on each Mac", style: {top: "-0.75rem"}}),
      h("div", {onPointerMove: read, onPointerDown: read, onPointerLeave: () => setAt(null), style: {position: "relative", display: "grid", gap: isNarrow ? "0.75rem" : "0.875rem", touchAction: "pan-y"}},
        drawn.map((mac) => h("div", {key: mac.name, style: grid},
          h("div", {style: {fontSize: SMALL, lineHeight: 1.35, minWidth: 0, ...(isNarrow ? {display: "flex", gap: "0.5rem", flexWrap: "wrap", minHeight: "1.2rem"} : {})}}, h("strong", {style: {fontWeight: 600}}, nameOf(mac)),
            h("div", {style: {color: MUTED}}, at === null ? "" : moment(quarters(mac, end)[at]))),
          h(Band, {mac, end}))),
        h("div", {"aria-hidden": "true", style: {...grid, position: "absolute", inset: 0, pointerEvents: "none"}}, isNarrow ? null : h("span"),
          h("div", {ref: plot, style: {position: "relative"}}, ticks.slice(1, -1).map((tick) => h("span", {key: tick, style: {position: "absolute", left: `${(tick / QUARTERS) * 100}%`, top: 0, bottom: 0, borderLeft: `1px dashed ${mix(MUTED, 32)}`}})),
            at === null ? null : h("span", {style: {position: "absolute", left: `${((at + 0.5) / QUARTERS) * 100}%`, top: 0, bottom: 0, width: 2, marginLeft: -1, background: "var(--color-foreground)"}})))),
      h("div", {"aria-hidden": "true", style: {...grid, fontSize: 12, color: MUTED, marginTop: "-0.375rem"}}, isNarrow ? null : h("span"),
        h("div", {style: {display: "flex", justifyContent: "space-between", fontVariantNumeric: "tabular-nums"}}, ticks.map((tick) => h("span", {key: tick}, tick === QUARTERS ? clock(end) : clock(startOf(tick, end)))))),
      h("details", null, h("summary", {className: "sm-flow-more"}, "Details"), h("div", {style: {display: "grid", gap: "0.5rem", fontSize: SMALL, lineHeight: 1.45}},
        drawn.map((mac) => h("p", {key: mac.name, style: {margin: 0}}, h("strong", null, `${nameOf(mac)}: `), averages(mac).join(" "))))));
  };
}
