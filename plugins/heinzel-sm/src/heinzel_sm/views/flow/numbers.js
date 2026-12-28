// The numbers under the lists: each with how it is now, whether that is better, and its curve over the time chosen for the
// page. Whoever opens one sees it further back. An sm that cannot tell the past shows a bar in place of the curve.
import createAbout, {linesOf} from "../about.js";
import {measures} from "./measures.js";
import {curve, measuresPast, nearest, periods, stationsPast} from "./past.js";
import {stepTo} from "./frame.js";
import {tie} from "./panel.js";
import {MUTED, SMALL, WATER} from "./marks.js";

/** The periods the page's own time does not show: what stands behind a number, from 7 days on. */
export const further = (history, clock) => periods(history).filter(({days}) => days > (clock === "week" ? 7 : 1));
const ofClock = (history, clock) => periods(history).find(({days}) => days === (clock === "week" ? 7 : 1)) || null;

export default function createNumbers(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useRef, useState} = React;
  const About = createAbout(React);
  const small = {color: MUTED, fontSize: 12, lineHeight: 1.4}, card = {position: "relative", background: "var(--color-card)", border: "1px solid var(--color-border)", borderRadius: "var(--radius-xl, 0.75rem)", padding: "0.75rem 0.875rem", minWidth: 0};
  // Title, explanation, number and notes stand at the same height in all cards of a row.
  const lined = (rows) => ({...card, display: "grid", gridTemplateRows: "subgrid", gridRow: `span ${rows}`, rowGap: 4, alignContent: "start"});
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

  /** Where nobody recorded enough for a curve: now, before and the target on one line. */
  function Bar({row}) {
    const most = Math.max(row.now || 0, row.before || 0, row.target || 0) * 1.08 || 1, share = (value) => `${Math.min(100, (value / most) * 100)}%`;
    if (row.now === null || (row.before === null && row.target === null)) return h("div");
    return h("div", {"aria-hidden": "true", style: {position: "relative", height: 8, margin: "6px 0 4px", borderRadius: 4, background: "var(--color-muted)"}},
      h("div", {style: {width: share(row.now), height: "100%", borderRadius: 4, background: row.reached ? "var(--color-ok)" : WATER}}),
      row.before === null ? null : h(Before, {style: {position: "absolute", left: share(row.before), top: -1, marginLeft: -5}}),
      row.target === null ? null : h(Target, {style: {position: "absolute", left: share(row.target), top: -4, bottom: -4, height: "auto"}}));
  }
  /** One number: how it is, whether that is better, and its curve. Its name opens it further back. */
  function Card({row, past, onOpen}) {
    const hasCurve = past && !past.isShort, title = {margin: "0 2rem 0 0", fontSize: SMALL, fontWeight: 600, lineHeight: 1.3};
    const head = h("div", {style: {display: "grid", gap: 4, alignContent: "start"}}, h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "baseline", gap: "0 8px"}}, h(Value, {text: row.text, isKnown: row.now !== null}), h(Verdict, row)), h("p", {style: {...small, margin: 0}}, row.says));
    const notes = h("div", {style: {display: "grid", gap: 2, alignContent: "start", ...small}}, row.against ? hasCurve ? h("div", null, tie(row.against)) : h(Note, {mark: h(Before)}, tie(row.against)) : null,
      row.targetText ? h(Note, {mark: hasCurve ? h("span", {"aria-hidden": "true", style: {width: 10, borderTop: "1.5px dashed var(--color-ok)", alignSelf: "center"}}) : h(Target)}, tie(`${row.targetText}${row.reached ? ", reached" : ""}.`)) : null);
    return h("li", {"data-measure": row.key, style: lined(4)},
      h("h3", {style: title}, onOpen ? h("button", {type: "button", className: "sm-flow-open sm-flow-title", "aria-label": `${row.label}: further back`, onClick: onOpen}, row.label) : row.label),
      hasCurve ? h(Curve, {row: past, name: row.label, head, foot: notes}) : h(React.Fragment, null, head, h(Bar, {row}), notes), h(About, {about: row.about, of: row.label}));
  }

  /** One number over time: the curve, and in words the point that is looked at; without one the last. In a card `head` and `foot` say how it is now. */
  function Curve({row, name, isQuiet = false, head = null, foot = null}) {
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
      head && near === null ? head : h("div", null, isQuiet ? h("strong", {style: {fontSize: "1.0625rem", fontWeight: 620, color: point.value === null ? MUTED : "inherit", whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums"}}, point.text) : h(Value, {text: point.text, isKnown: point.value !== null}),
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
      foot || h("div", {style: {...small, display: "grid", gap: 2, alignContent: "start"}},
        row.first ? h("div", null, h(Verdict, row), tie(row.better === null ? row.first.replace(/^./, (letter) => letter.toUpperCase()) : `: ${row.first}`)) : null, row.gap && !isFlat ? h("div", null, row.gap) : null,
        row.targetText && !isFlat ? h("div", null, h("span", {"aria-hidden": "true", style: {display: "inline-block", width: 16, borderTop: "1.5px dashed var(--color-ok)", verticalAlign: "middle", marginRight: 6}}), `${row.targetText}.`) : null));
  }

  const Told = ({row, name, period}) => h("div", {style: {display: "grid", gap: 4}}, h("h3", {style: {margin: 0, fontSize: "0.9375rem", fontWeight: 600}}, period.label), h("p", {style: {...small, margin: 0}}, row.says), h(Curve, {row, name: `${name}, ${period.label}`, isQuiet: true}));
  /** What stands behind a number: the same further back, and where it comes from. */
  function Measure({measure, flow, history}) {
    const about = measures(flow).find(({key}) => key === measure)?.about, found = periods(history).filter(({days}) => days > 1).map((period) => [period, measuresPast(history, period).find(({key}) => key === measure)]).filter(([, row]) => row);
    return h("div", {style: {display: "grid", gap: "1.25rem"}}, found.map(([period, row]) => h(Told, {key: period.days, row, period, name: row.label})),
      h("div", {style: {display: "grid", gap: 4, fontSize: SMALL}}, linesOf(about).map(([word, line]) => h("p", {key: word, style: {margin: 0}}, h("strong", {style: {fontWeight: 650}}, `${word}: `), line))));
  }
  /** One step of the picture over the time of the page: how many were there and how long they stayed. */
  function Step({step, count, history, clock}) {
    const period = ofClock(history, clock), station = period && stationsPast(history, period, [{id: step, title: step, count}])[0];
    if (!station) return null;
    return h("div", {style: {display: "grid", gap: "0.75rem", borderTop: "1px solid var(--color-border)", paddingTop: "0.75rem"}}, station.rows.map((row) => h("div", {key: row.key, style: {display: "grid", gap: 4}},
      h("p", {style: {...small, margin: 0}}, h("span", {style: {color: "var(--color-foreground)", fontWeight: 600}}, row.label), `, ${row.says}`), h(Curve, {row, name: row.label, isQuiet: true}))));
  }

  /** `clock`: the time chosen for the whole page, "day" or "week". */
  function Numbers({flow, history, clock, onOpen}) {
    const rows = measures(flow), period = ofClock(history, clock), past = new Map(period ? measuresPast(history, period).map((row) => [row.key, row]) : []), isLonger = further(history, clock).length > 0;
    if (!rows.length) return null;
    return h("section", {"aria-label": "The numbers", style: {display: "flex", flexDirection: "column", gap: "0.75rem", minWidth: 0}},
      h("h2", {style: {margin: 0, fontSize: "1.0625rem", fontWeight: 620}}, "The numbers"),
      h("ul", {role: "list", style: grid("15.5rem")}, rows.map((row) => h(Card, {key: row.key, row, past: past.get(row.key), onOpen: isLonger ? () => onOpen({type: "measure", key: row.key, title: row.label}) : null}))));
  }
  return {Numbers, Measure, Step};
}
