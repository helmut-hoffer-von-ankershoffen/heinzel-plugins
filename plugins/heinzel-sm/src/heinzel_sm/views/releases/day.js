// The release candidates of a day on a time axis: each a bar from its cut to its verdict, light until it was published.
// Arrow keys walk from one to the next, Enter opens its story.
import {clock} from "../flow/model.js";
import {mix, MUTED, SMALL, trainColor} from "../flow/marks.js";
import {averages, brief, dayWords, nameOf, timetable} from "./model.js";

const HOUR = 3_600_000;
const LEGEND = [["accepted", "passed"], ["rejected", "did not pass"], ["testing", "under way"]];

export default function createDay(React) {
  const h = React.createElement;
  const {useRef, useState} = React;
  const fill = (state) => ({light: mix(trainColor(state), 34), full: mix(trainColor(state), 82)});

  function Bar({bar, width, high, isChosen, isFirst, now, onOpen, onStep}) {
    const {train} = bar, colors = fill(train.state), long = Math.max(6, (bar.to - bar.from) * width), light = bar.built === null ? 0 : (bar.built - bar.from) * width;
    const name = nameOf(train).replace(/^RC/, "");
    return h("button", {type: "button", className: "sm-flow-train", "data-train": train.version, "aria-label": `${brief(train, now)}.`, title: brief(train, now), tabIndex: isFirst ? 0 : -1, onKeyDown: onStep, onClick: () => onOpen({type: "train", key: train.version}),
      style: {position: "absolute", left: bar.from * width, width: long, top: bar.lane * high, height: high}},
      h("span", {"aria-hidden": "true", style: {position: "absolute", inset: "4px 0", borderRadius: 5, overflow: "hidden", background: bar.built === null ? colors.light : colors.full, border: `1.5px solid ${isChosen ? "var(--color-foreground)" : trainColor(train.state)}`}},
        h("span", {style: {position: "absolute", left: 0, top: 0, bottom: 0, width: light, background: `linear-gradient(${colors.light}, ${colors.light}), var(--color-background)`}})),
      long >= 18 + name.length * 4 || (train.state === "rejected" && long >= 14) ? h("span", {"aria-hidden": "true", style: {position: "relative", whiteSpace: "nowrap", pointerEvents: "none", fontSize: 12, fontWeight: 650, padding: "0 3px", borderRadius: 3, background: mix("var(--color-background)", 72)}}, train.state === "rejected" ? (long >= 34 + name.length * 4 ? `✕ ${name}` : "✕") : name) : null);
  }

  return function Day({trains, now, width, isNarrow, chosen, onOpen}) {
    const hours = isNarrow ? 8 : 24, all = timetable(trains, now, 24), {bars, lanes} = isNarrow ? timetable(trains, now, hours) : all;
    const box = useRef(null), [last, setLast] = useState(null);
    const quiet = {margin: 0, color: MUTED, fontSize: SMALL};
    if (!all.bars.length) return h("p", {style: quiet}, "The day's release candidates appear here once sm records when each was cut.");
    const high = isNarrow ? 44 : 36, first = bars.some((bar) => bar.train.version === last) ? last : bars[bars.length - 1]?.train.version;
    const walk = (event) => {
      const move = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[event.key], at = bars.findIndex((bar) => bar.train.version === event.currentTarget.dataset.train);
      const next = event.key === "Home" ? 0 : event.key === "End" ? bars.length - 1 : move ? Math.min(bars.length - 1, Math.max(0, at + move)) : null;
      if (next === null) return;
      event.preventDefault(); setLast(bars[next].train.version);
      box.current?.querySelector(`[data-train="${bars[next].train.version}"]`)?.focus();
    };
    const marks = isNarrow ? [0, 2, 4, 6, 8] : [0, 6, 12, 18, 24], start = now - hours * HOUR;
    return h("section", {"aria-label": "Release candidates of the day", style: {display: "grid", gap: "0.625rem", scrollMarginBlock: "1rem"}},
      h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", gap: "0.25rem 1.5rem"}},
        h("h3", {style: {margin: 0, fontSize: "1rem", fontWeight: 620}}, `The last ${hours} hours`, h("span", {style: {color: MUTED, fontWeight: 400}}, ", "),
          h("button", {type: "button", className: "sm-flow-open", style: {fontWeight: 400}, onClick: () => onOpen({type: "trains", key: "day"})}, isNarrow ? `all ${all.bars.length} of 24 hours` : dayWords(all.bars))),
        h("div", {"aria-hidden": "true", style: {display: "flex", flexWrap: "wrap", gap: "0.125rem 0.75rem", fontSize: 12, color: MUTED}},
          h("span", {style: {whiteSpace: "nowrap"}}, "light: being built"), LEGEND.filter(([state]) => bars.some(({train}) => (state === "testing" ? !train.at : train.state === state))).map(([state, words]) => h("span", {key: state, style: {display: "inline-flex", alignItems: "center", gap: 6, whiteSpace: "nowrap"}},
            h("span", {style: {width: 20, height: 12, borderRadius: 3, boxSizing: "border-box", border: `1.5px solid ${trainColor(state)}`, background: `linear-gradient(90deg, ${fill(state).light} 40%, ${fill(state).full} 40%)`}}), state === "rejected" ? `✕ ${words}` : words)))),
      h("div", {ref: box, role: "group", "aria-label": `${dayWords(bars)}. Arrow keys go from one to the next.`, style: {position: "relative", height: Math.max(1, lanes) * high, borderBottom: "1px solid var(--color-border)", overflow: "hidden"}},
        marks.slice(1, -1).map((mark) => h("span", {key: mark, "aria-hidden": "true", style: {position: "absolute", left: `${(mark / hours) * 100}%`, top: 0, bottom: 0, borderLeft: `1px dashed ${mix(MUTED, 32)}`}})),
        bars.map((bar) => h(Bar, {key: bar.train.version, bar, width, high, now, isFirst: bar.train.version === first, isChosen: chosen?.type === "train" && chosen.key === bar.train.version, onOpen, onStep: walk}))),
      h("div", {"aria-hidden": "true", style: {display: "flex", justifyContent: "space-between", fontSize: 12, color: MUTED, marginTop: "-0.375rem", fontVariantNumeric: "tabular-nums"}}, marks.map((mark) => h("span", {key: mark}, clock(start + mark * HOUR)))),
      h("details", null, h("summary", {className: "sm-flow-more"}, "Details"), h("p", {style: {margin: 0, fontSize: SMALL, lineHeight: 1.45}}, averages(all.bars.map((bar) => bar.train)).join(" "))));
  };
}
