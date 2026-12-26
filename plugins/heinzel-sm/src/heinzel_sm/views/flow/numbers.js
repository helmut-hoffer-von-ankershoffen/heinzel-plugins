// The numbers under the lists: what they are now, or how they went. They follow the clock of the page; over time they go
// further back than it does. The choice is remembered in this browser. An sm that cannot tell the past leaves it away.
import createAbout from "../about.js";
import {aboutMeasure, measures} from "./measures.js";
import {chosen, curve, measuresPast, nearest, periods, stationsPast} from "./past.js";
import createFrame, {stepTo} from "./frame.js";
import {tie} from "./panel.js";
import {MUTED, SMALL, WATER} from "./marks.js";

const KEPT = "heinzel-sm.flow.view";
const store = {
  read() { try { return globalThis.localStorage?.getItem(KEPT) || ""; } catch { return ""; } },
  write(view) { try { globalThis.localStorage?.setItem(KEPT, view); } catch { /* a private window keeps nothing */ } },
};
/** "past:30" as [is over time, days beyond the clock of the page]; anything else is now. */
export function remembered(text) {
  const found = /^(now|past):(0|30|90)$/.exec(text || "");
  return found ? {isPast: found[1] === "past", beyond: Number(found[2])} : {isPast: false, beyond: 0};
}

export default function createNumbers(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useRef, useState} = React;
  const {Segments} = createFrame(React), About = createAbout(React);
  const small = {color: MUTED, fontSize: 12, lineHeight: 1.4}, card = {position: "relative", background: "var(--color-card)", border: "1px solid var(--color-border)", borderRadius: "var(--radius-xl, 0.75rem)", padding: "0.75rem 0.875rem", minWidth: 0};
  // Title, explanation, number and notes stand at the same height in all cards of a row.
  const lined = (rows) => ({...card, display: "grid", gridTemplateRows: "subgrid", gridRow: `span ${rows}`, rowGap: 4, alignContent: "start"});
  // Without a curve a card is as high as its words, and stands behind those with one.
  const low = (rows) => ({...card, alignSelf: "start", display: "grid", gridRow: `span ${rows}`, rowGap: 4});
  const grid = (least) => ({listStyle: "none", margin: 0, padding: 0, display: "grid", gridTemplateColumns: `repeat(auto-fill, minmax(min(${least}, 100%), 1fr))`, gap: "0.75rem"});

  /** Better or worse, said by an arrow and a word before the colour says it. */
  function Verdict({better, isMore, short}) {
    if (better === null) return null;
    return h("span", {style: {color: !better ? "var(--color-warn)" : short ? "inherit" : "var(--color-ok)", fontSize: SMALL, fontWeight: 600}}, h("span", {"aria-hidden": "true"}, isMore ? "▲ " : "▼ "), better ? `better${short}` : "worse");
  }
  const Value = ({text, isKnown}) => h("strong", {style: {fontSize: isKnown ? "1.375rem" : "1rem", fontWeight: 620, color: isKnown ? "inherit" : MUTED, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums"}}, text);
  // The marks of the bar stand again before the words they mean.
  const Before = ({style}) => h("span", {"aria-hidden": "true", style: {display: "inline-block", width: 10, height: 10, borderRadius: 5, border: "2px solid var(--color-foreground)", background: "var(--color-card)", boxSizing: "border-box", ...style}});
  const Target = ({style}) => h("span", {"aria-hidden": "true", style: {display: "inline-block", width: 2, height: 12, background: "var(--color-ok)", ...style}});
  const Note = ({mark, children}) => h("div", {style: {display: "grid", gridTemplateColumns: "10px 1fr", gap: 6, alignItems: "baseline"}}, h("span", {style: {display: "grid", justifyItems: "center"}}, mark), h("span", null, children));

  function Now({flow}) {
    return h("ul", {role: "list", style: grid("15.5rem")}, measures(flow).map((row) => {
      const most = Math.max(row.now || 0, row.before || 0, row.target || 0) * 1.08 || 1, share = (value) => `${Math.min(100, (value / most) * 100)}%`;
      const hasBar = row.now !== null && (row.before !== null || row.target !== null);
      return h("li", {key: row.key, "data-measure": row.key, style: lined(5)},
        h("h3", {style: {margin: "0 2rem 0 0", fontSize: SMALL, fontWeight: 600, lineHeight: 1.3}}, row.label),
        h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "baseline", gap: "0 8px"}}, h(Value, {text: row.text, isKnown: row.now !== null}), h(Verdict, row)),
        h("p", {style: {...small, margin: 0}}, row.says),
        hasBar ? h("div", {"aria-hidden": "true", style: {position: "relative", height: 8, margin: "6px 0 4px", borderRadius: 4, background: "var(--color-muted)"}},
          h("div", {style: {width: share(row.now), height: "100%", borderRadius: 4, background: row.reached ? "var(--color-ok)" : WATER}}),
          row.before === null ? null : h(Before, {style: {position: "absolute", left: share(row.before), top: -1, marginLeft: -5}}),
          row.target === null ? null : h(Target, {style: {position: "absolute", left: share(row.target), top: -4, bottom: -4, height: "auto"}})) : h("div"),
        h("div", {style: {display: "grid", gap: 2, alignContent: "start", ...small}}, row.against ? h(Note, {mark: h(Before)}, tie(row.against)) : null, row.targetText ? h(Note, {mark: h(Target)}, tie(`${row.targetText}${row.reached ? ", reached" : ""}.`)) : null), h(About, {about: row.about, of: row.label}));
    }));
  }

  /** One number over time: the curve, and in words the point that is looked at; without one the last. */
  function Curve({row, name, isQuiet = false}) {
    const [near, setNear] = useState(null), box = useRef(null);
    const {points} = row, end = points.length - 1, at = near === null ? end : Math.min(near, end);
    // Without a curve the number stands alone: the last one that is known.
    const drawn = curve(points, row.target), isFlat = row.isShort, point = isFlat ? points.findLast((one) => one.value !== null) ?? points[end] : points[at];
    const find = (event) => {
      const place = box.current.getBoundingClientRect();
      setNear(nearest((event.clientX - place.left) / Math.max(1, place.width), points.length));
    };
    const onKeyDown = (event) => {
      if (event.key === "Escape" && near !== null) { event.stopPropagation(); setNear(null); return; }
      const next = stepTo(event.key === "ArrowUp" ? "ArrowRight" : event.key === "ArrowDown" ? "ArrowLeft" : event.key, at, points.length);
      if (next !== null) { event.preventDefault(); setNear(next); }
    };
    const highest = points.reduce((most, one) => (one.value !== null && (most.value === null || one.value > most.value) ? one : most), points[0]);
    const dot = (index, size, more = {}) => h("span", {key: `${index}-${size}`, style: {position: "absolute", left: `${drawn.at(index)}%`, top: `${drawn.height(points[index].value)}%`, width: size, height: size, margin: -size / 2, borderRadius: size, background: WATER, ...more}});
    return h(React.Fragment, null,
      h("div", null, isQuiet ? h("strong", {style: {fontSize: "1.0625rem", fontWeight: 620, color: point.value === null ? MUTED : "inherit", whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums"}}, point.text) : h(Value, {text: point.text, isKnown: point.value !== null}),
        h("div", {style: {...small, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis"}}, [point.long, point.note].filter(Boolean).join(", "))),
      h("div", {style: small}, isFlat ? row.gap : h("div", {role: "slider", tabIndex: 0, className: "sm-flow-curve", "aria-label": `${name}, over time`, "aria-valuemin": 0, "aria-valuemax": end, "aria-valuenow": at, "aria-valuetext": `${point.long}: ${[point.text, point.note].filter(Boolean).join(", ")}`,
        onKeyDown, onBlur: () => setNear(null), onPointerDown: find, onPointerMove: (event) => { if (event.pointerType === "mouse" || event.buttons) find(event); }, onPointerLeave: (event) => { if (event.pointerType === "mouse") setNear(null); }},
        h("div", {ref: box, "aria-hidden": "true", style: {position: "relative", height: "100%"}},
          h("svg", {viewBox: "0 0 100 100", preserveAspectRatio: "none", style: {position: "absolute", inset: 0, width: "100%", height: "100%", overflow: "visible"}},
            drawn.target === null ? null : h("path", {d: `M0 ${drawn.target}H100`, stroke: "var(--color-ok)", strokeWidth: 1.5, strokeDasharray: "5 4", vectorEffect: "non-scaling-stroke", fill: "none"}),
            drawn.lines.map((d) => h("path", {key: d, d, stroke: WATER, strokeWidth: 2.25, strokeLinejoin: "round", strokeLinecap: "round", vectorEffect: "non-scaling-stroke", fill: "none"}))),
          drawn.single.filter((index) => index !== end).map((index) => dot(index, 5)), points[end].value === null ? null : dot(end, 8),
          near === null ? null : h("span", {style: {position: "absolute", left: `${drawn.at(at)}%`, top: -4, bottom: 0, width: 1, background: "var(--color-foreground)"}}),
          near === null || point.value === null ? null : dot(at, 10, {background: "var(--color-card)", border: "2px solid var(--color-foreground)", boxSizing: "border-box"}))),
      isFlat ? null : h("div", {"aria-hidden": "true", style: {...small, display: "flex", justifyContent: "space-between"}}, h("span", null, points[0].short), h("span", {style: {whiteSpace: "nowrap"}}, `highest: ${highest.text.replace(/ changes?$/, "")}`), h("span", null, points[end].short))),
      h("div", {style: {...small, display: "grid", gap: 2, alignContent: "start"}},
        row.first ? h("div", null, h(Verdict, row), tie(row.better === null ? row.first.replace(/^./, (letter) => letter.toUpperCase()) : `: ${row.first}`)) : null, row.gap && !isFlat ? h("div", null, row.gap) : null,
        row.targetText && !isFlat ? h("div", null, h("span", {"aria-hidden": "true", style: {display: "inline-block", width: 16, borderTop: "1.5px dashed var(--color-ok)", verticalAlign: "middle", marginRight: 6}}), `${row.targetText}.`) : null));
  }

  function Past({flow, stations: steps, history, period}) {
    const stations = stationsPast(history, period, steps), title = {margin: "0 2rem 0 0", fontSize: SMALL, fontWeight: 600, lineHeight: 1.3};
    return h(React.Fragment, null,
      h("ul", {role: "list", style: grid("15.5rem")}, measuresPast(history, period).sort((a, b) => a.isShort - b.isShort).map((row) => h("li", {key: row.key, "data-measure": row.key, style: (row.isShort ? low : lined)(5)},
        h("h3", {style: title}, row.label), h("p", {style: {...small, margin: 0}}, row.says), h(Curve, {row, name: row.label}), h(About, {about: aboutMeasure(row, flow), of: row.label})))),
      stations.length ? h("h2", {style: {margin: "0.5rem 0 0", fontSize: "1.0625rem", fontWeight: 620}}, "The steps of the picture") : null,
      stations.length ? h("ul", {role: "list", style: grid("15.5rem")}, stations.map((station) => h("li", {key: station.id, "data-station-past": station.id, style: lined(9)},
        h("h3", {style: {...title, fontSize: "0.9375rem"}}, station.title),
        station.rows.map((row, index) => h(React.Fragment, {key: row.key}, h("p", {style: {...small, margin: index ? "0.5rem 0 0" : 0}}, h("span", {style: {color: "var(--color-foreground)", fontWeight: 600}}, row.label), `, ${row.says}`), h(Curve, {row, name: `${station.title}: ${row.label}`, isQuiet: true})))))) : null);
  }

  /** `clock`: the time chosen for the whole page, "day" or "week"; 24 hours and 7 days here choose it there too. */
  return function Numbers({flow, stations, history, clock, onClock}) {
    const [view, setView] = useState(() => remembered(store.read()));
    const offered = periods(history), period = chosen(offered, view.beyond || (clock === "week" ? 7 : 1)), isPast = view.isPast && period !== null;
    const change = (next) => { const now = {...view, ...next}; setView(now); store.write(`${now.isPast ? "past" : "now"}:${now.beyond}`); };
    const go = (days) => { change(days > 7 ? {beyond: days, isPast: true} : {beyond: 0}); if (days <= 7) onClock(days === 7 ? "week" : "day"); };
    if (!measures(flow).length) return null;
    return h("section", {"aria-label": "The numbers", style: {display: "flex", flexDirection: "column", gap: "0.75rem", minWidth: 0}},
      h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.5rem 1rem"}}, h("h2", {style: {margin: 0, fontSize: "1.0625rem", fontWeight: 620}}, "The numbers"),
        offered.length ? h(Segments, {label: "Show the numbers", options: [["now", "Now"], ["past", "Over time"]], value: isPast ? "past" : "now", onChange: (id) => change({isPast: id === "past"})}) : null,
        offered.length ? h(Segments, {label: "How far back", options: offered.map(({days, label}) => [days, label, `${label}, the numbers`]), value: isPast ? period.days : clock === "week" ? 7 : 1, onChange: go}) : null),
      isPast ? h(Past, {flow, stations, history, period}) : h(Now, {flow}));
  };
}
