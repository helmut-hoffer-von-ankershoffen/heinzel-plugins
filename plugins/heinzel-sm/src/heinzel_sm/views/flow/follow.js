// "Follow this change": the way of one change, step by step. A dot goes from one to the next and says what happened
// then, with the real times of that change. Red is only a step that failed.
import createRows from "./rows.js";
import {mix, MUTED, SMALL} from "./marks.js";
import {timeOf} from "./model.js";
import {momentWords, stepOf, way, wholeWords} from "./steps.js";

const EVERY = 1700;

export default function createFollow(React) {
  const h = React.createElement;
  const {useState} = React;
  const {Player} = createRows(React);
  const DONE = "var(--color-ok)";

  function Step({leg, index, reached, isLast, now}) {
    const isPast = index < reached, isAt = index === reached, color = isAt && leg.isFailed ? "var(--color-bad)" : isAt || isPast ? DONE : "var(--color-border)", size = isAt ? 22 : 14;
    const isTold = isPast || (isAt && leg.isHere);
    return h("li", {"aria-current": isAt ? "step" : undefined, style: {display: "grid", gridTemplateColumns: "1.75rem minmax(0, 1fr) auto", gap: "0 0.5rem", position: "relative", minHeight: isLast ? 0 : "2.875rem", paddingBottom: isLast ? 0 : "0.25rem"}},
      isLast ? null : h("span", {"aria-hidden": "true", style: {position: "absolute", left: 12.5, top: 12, bottom: -10, width: 3, background: isPast ? DONE : "var(--color-border)"}}),
      h("span", {"aria-hidden": "true", style: {zIndex: 1, width: size, height: size, margin: isAt ? "0 0 0 3px" : "4px 0 0 7px", boxSizing: "border-box", borderRadius: 999, background: isAt || isPast ? color : "var(--color-popover)", border: `2px solid ${color}`, boxShadow: isAt ? `0 0 0 5px ${mix(color, 24)}` : undefined, transition: "all .25s"}}),
      h("span", {style: {minWidth: 0, color: isAt || isPast ? undefined : MUTED}}, h("span", {style: {fontWeight: isAt ? 650 : 400}}, leg.name), isTold && leg.line ? h("span", {style: {display: "block", color: MUTED, fontSize: SMALL}}, leg.line) : null),
      h("span", {style: {color: MUTED, fontSize: SMALL, paddingTop: 1, whiteSpace: "nowrap"}}, (isAt || isPast) && leg.at !== null ? timeOf(leg.at, now).replace(/ at .*/, "") : ""));
  }

  /** `isPlaying`: whether it begins by itself. Whoever wants no motion sees the end and draws the bar himself. */
  return function Follow({item, flow, starts = false, isCalm = false}) {
    const last = Math.max(0, stepOf(item, flow)), legs = way(item, flow), isMoving = starts && !isCalm && last > 0;
    const [reached, setReached] = useState(isMoving ? 0 : last), [isPlaying, setPlaying] = useState(isMoving), at = Math.min(reached, last);
    const says = at === last && !isPlaying ? [momentWords(item, flow, at), wholeWords(item, flow)].filter(Boolean).join(" ") : momentWords(item, flow, at);
    return h("section", {"aria-label": "The way of this change", style: {display: "grid", gap: "0.875rem"}},
      h("ol", {style: {listStyle: "none", margin: 0, padding: 0}}, legs.map((leg, index) => h(Step, {key: leg.key, leg, index, reached: at, isLast: index === legs.length - 1, now: flow.now}))),
      last > 0 ? h(Player, {label: "Follow this change", value: at, most: last, says, isPlaying, isCalm, every: EVERY, onMove: (next, isDone) => { setReached(next); if (isDone) setPlaying(false); },
        onPlay: () => { if (!isPlaying && at >= last) { setReached(0); } setPlaying(!isPlaying); }}) : h("p", {style: {margin: 0}}, says));
  };
}
