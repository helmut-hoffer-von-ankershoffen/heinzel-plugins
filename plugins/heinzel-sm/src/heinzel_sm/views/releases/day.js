// The test versions of a day on a time axis: each a bar from its beginning to the result of its tests, light until it
// was published.
// Arrow keys walk from one to the next, Enter opens its story.
import createAbout from "../about.js";
import {clock} from "../flow/model.js";
import {stepTo} from "../flow/frame.js";
import {mix, MUTED, SMALL, trainColor} from "../flow/marks.js";
import {averages, brief, dayWords, labelsOf, timetable} from "./model.js";

const HOUR = 3_600_000;
const ABOUT = {source: "sm's record of the versions, read every few minutes.", counted: "Every test version whose tests ended or still run; one that got a number and never appeared is not here.",
  worked: "A bar begins when somebody begins the version. It is light until the version is published and full until its tests end."};
const LEGEND = [["accepted", "passed its tests"], ["rejected", "failed its tests"], ["testing", "being tested"]];

export default function createDay(React) {
  const h = React.createElement;
  const {useRef, useState} = React;
  const About = createAbout(React);
  const fill = (state) => ({light: mix(trainColor(state), 34), full: mix(trainColor(state), 82)});

  function Bar({bar, label, width, high, isChosen, isFirst, now, onOpen, onStep}) {
    const {train} = bar, colors = fill(train.state), long = Math.max(6, (bar.to - bar.from) * width), light = bar.built === null ? 0 : (bar.built - bar.from) * width;
    return h("button", {type: "button", className: "sm-flow-train", "data-train": train.version, "aria-label": `${brief(train, now)}.`, title: brief(train, now), tabIndex: isFirst ? 0 : -1, onKeyDown: onStep, onClick: () => onOpen({type: "train", key: train.version}),
      style: {position: "absolute", left: bar.from * width, width: long, top: bar.lane * high, height: high}},
      h("span", {"aria-hidden": "true", style: {position: "absolute", inset: "4px 0", borderRadius: 5, overflow: "hidden", background: bar.built === null ? colors.light : colors.full, border: `1.5px solid ${isChosen ? "var(--color-foreground)" : trainColor(train.state)}`}},
        h("span", {style: {position: "absolute", left: 0, top: 0, bottom: 0, width: light, background: `linear-gradient(${colors.light}, ${colors.light}), var(--color-background)`}})),
      label ? h("span", {"aria-hidden": "true", style: {position: "relative", whiteSpace: "nowrap", pointerEvents: "none", flex: "none", fontSize: 12, fontWeight: 650, padding: "0 3px", borderRadius: 3, background: mix("var(--color-background)", 72)}}, label) : null);
  }

  return function Day({trains, now, width, isNarrow, chosen, onOpen}) {
    const hours = isNarrow ? 8 : 24, all = timetable(trains, now, 24), {bars, lanes} = isNarrow ? timetable(trains, now, hours) : all;
    const box = useRef(null), [last, setLast] = useState(null);
    const quiet = {margin: 0, color: MUTED, fontSize: SMALL};
    if (!all.bars.length) return h("p", {style: quiet}, "The day's test versions appear here once it is recorded when each was begun.");
    const labels = labelsOf(bars, width), high = isNarrow ? 44 : 36, first = bars.some((bar) => bar.train.version === last) ? last : bars[bars.length - 1]?.train.version;
    const walk = (event) => {
      const next = stepTo(event.key, bars.findIndex((bar) => bar.train.version === event.currentTarget.dataset.train), bars.length);
      if (next === null) return;
      event.preventDefault(); setLast(bars[next].train.version);
      box.current?.querySelector(`[data-train="${bars[next].train.version}"]`)?.focus();
    };
    const marks = isNarrow ? [0, 2, 4, 6, 8] : [0, 6, 12, 18, 24], start = now - hours * HOUR;
    return h("section", {"aria-label": "Test versions of the day", style: {position: "relative", display: "grid", gap: "0.625rem", scrollMarginBlock: "1rem"}},
      h(About, {of: "Test versions of the day", about: ABOUT, style: {top: "-0.75rem"}}),
      h("div", {style: {paddingRight: "2.75rem", display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", gap: "0.25rem 1.5rem"}},
        h("h3", {style: {margin: 0, fontSize: "1rem", fontWeight: 620}}, `From begun to tested, the last ${hours} hours`, h("span", {style: {color: MUTED, fontWeight: 400}}, ", "),
          h("button", {type: "button", className: "sm-flow-open", style: {fontWeight: 400}, onClick: () => onOpen({type: "trains", key: "day"})}, isNarrow ? `all ${all.bars.length} of 24 hours` : dayWords(all.bars))),
        h("div", {"aria-hidden": "true", style: {display: "flex", flexWrap: "wrap", gap: "0.125rem 0.75rem", fontSize: 12, color: MUTED}},
          h("span", {style: {whiteSpace: "nowrap"}}, "light: being built"), LEGEND.filter(([state]) => bars.some(({train}) => (state === "testing" ? !train.at : train.state === state))).map(([state, words]) => h("span", {key: state, style: {display: "inline-flex", alignItems: "center", gap: 6, whiteSpace: "nowrap"}},
            h("span", {style: {width: 20, height: 12, borderRadius: 3, boxSizing: "border-box", border: `1.5px solid ${trainColor(state)}`, background: `linear-gradient(90deg, ${fill(state).light} 40%, ${fill(state).full} 40%)`}}), state === "rejected" ? `✕ ${words}` : words)))),
      h("div", {ref: box, role: "group", "aria-label": `${dayWords(bars)}. Arrow keys go from one to the next.`, style: {position: "relative", height: Math.max(1, lanes) * high, borderBottom: "1px solid var(--color-border)", overflow: "hidden"}},
        marks.slice(1, -1).map((mark) => h("span", {key: mark, "aria-hidden": "true", style: {position: "absolute", left: `${(mark / hours) * 100}%`, top: 0, bottom: 0, borderLeft: `1px dashed ${mix(MUTED, 32)}`}})),
        bars.map((bar, index) => h(Bar, {key: bar.train.version, bar, label: labels[index], width, high, now, isFirst: bar.train.version === first, isChosen: chosen?.type === "train" && chosen.key === bar.train.version, onOpen, onStep: walk}))),
      h("div", {"aria-hidden": "true", style: {display: "flex", justifyContent: "space-between", fontSize: 12, color: MUTED, marginTop: "-0.375rem", fontVariantNumeric: "tabular-nums"}}, marks.map((mark) => h("span", {key: mark}, clock(start + mark * HOUR)))),
      h("details", null, h("summary", {className: "sm-flow-more"}, "Details"), h("p", {style: {margin: 0, fontSize: SMALL, lineHeight: 1.45}}, averages(all.bars.map((bar) => bar.train)).join(" "))));
  };
}
