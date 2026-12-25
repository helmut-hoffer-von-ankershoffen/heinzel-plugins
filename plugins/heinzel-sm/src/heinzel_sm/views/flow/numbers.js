// The numbers of the page. The seven of the way: where the changes are now, each a sentence that begins with its number;
// they also play what happened. And speed and quality over the chosen time, each with its curve and what stands behind it.
import createAbout from "../about.js";
import {lastWords} from "../first.js";
import {MUTED, SMALL, WATER} from "./marks.js";
import {measures, timeOf} from "./model.js";
import {tie} from "./panel.js";
import {curve, points} from "./past.js";
import createRows from "./rows.js";
import {countsAt, events, eventWords, numbers} from "./steps.js";

const FILM = 15_000; // so long a film is, whatever happened
export const MOST_EVENTS = 40;
/** The moments of the film: every step any change made, thinned out evenly when there are too many. */
export function reel(flow, from) {
  const all = events(flow, from), every = Math.max(1, Math.ceil(all.length / MOST_EVENTS));
  return all.filter((_, index) => (all.length - 1 - index) % every === 0);
}

export default function createNumbers(React) {
  const h = React.createElement;
  const {useMemo, useState} = React;
  const About = createAbout(React), {Box, Part, Player} = createRows(React);

  function StepNumber({row, index, was, onClick}) {
    const count = was === undefined ? row.count : was;
    return h("li", {"data-step": row.key, style: {borderTop: index ? "1px solid var(--color-border)" : 0}}, h("button", {type: "button", className: "sm-flow-line", onClick, style: {display: "grid", gridTemplateColumns: "3rem minmax(0, 1fr)", gap: "0 0.75rem", alignItems: "baseline"}},
      h("strong", {style: {fontSize: "1.25rem", fontWeight: 650, textAlign: "right", fontVariantNumeric: "tabular-nums", color: count ? undefined : MUTED}}, count === null ? "?" : count),
      h("span", {style: {minWidth: 0}}, h("span", {style: {display: "block"}}, row.words), row.line && was === undefined ? h("span", {style: {display: "block", color: MUTED, fontSize: SMALL, lineHeight: 1.4, overflowWrap: "anywhere"}}, tie(row.line)) : null)));
  }

  /** `film`: from when on to play what happened; null: how it is now. */
  function Way({page, chosen, now, film, isCalm, onOpen, onEnd}) {
    const rows = numbers(page, chosen, now), shots = useMemo(() => (film === null ? [] : reel(page.flow, film)), [film, page.flow]);
    const [at, setAt] = useState(0), [isPlaying, setPlaying] = useState(!isCalm), shot = shots[Math.min(at, shots.length - 1)] || null;
    const then = useMemo(() => (shot ? countsAt(page.flow, shot.at) : null), [shot, page.flow]);
    return h(Part, {title: "Where the changes are", name: "way", aside: shot ? timeOf(shot.at, now) : "now"},
      shots.length ? h("div", {style: {border: "1px solid var(--color-border)", borderRadius: "var(--radius-xl, 0.75rem)", background: "var(--color-card)", padding: "0.75rem"}},
        h(Player, {label: "Play what happened", value: Math.min(at, shots.length - 1), most: shots.length - 1, says: eventWords(shot, now), isPlaying, isCalm, every: Math.max(350, FILM / shots.length), onMove: (next, isDone) => { setAt(next); if (isDone) setPlaying(false); },
          onPlay: () => { if (!isPlaying && at >= shots.length - 1) { setAt(0); } setPlaying(!isPlaying); }}, h("button", {type: "button", className: "sm-flow-button", onClick: onEnd}, "To now"))) : film === null ? null : h("p", {role: "status", style: {margin: "0 0.25rem", color: MUTED}}, "Nothing moved since then."),
      h(Box, {label: "The seven steps"}, rows.map((row, index) => h(StepNumber, {key: row.key, row, index, was: then ? then[row.key] : undefined, onClick: () => onOpen({type: "step", key: row.key})}))));
  }

  /** The curve beside a number, over the chosen time; its words are in the line beside it. */
  function Spark({found}) {
    const {lines} = curve(found);
    return lines.length ? h("svg", {"aria-hidden": "true", viewBox: "0 -6 100 112", preserveAspectRatio: "none", style: {display: "block", width: "5.75rem", height: "1.625rem"}}, lines.map((d) => h("path", {key: d, d, fill: "none", stroke: WATER, strokeWidth: 2, strokeLinejoin: "round", strokeLinecap: "round", vectorEffect: "non-scaling-stroke"}))) : null;
  }
  /** `isTwo`: on a wide window two stand side by side. */
  function Speed({page, chosen, isTwo = false}) {
    const doc = chosen === "week" ? page.week : page.flow;
    return h(Part, {title: "Speed and quality", name: "speed", aside: lastWords(chosen)}, doc ? h(Box, {label: "Speed and quality", columns: isTwo ? 2 : 1}, measures({...doc, now: page.flow.now}).map((row, index) =>
      h("li", {key: row.key, "data-measure": row.key, style: {position: "relative", borderTop: index >= (isTwo ? 2 : 1) ? "1px solid var(--color-border)" : 0, borderLeft: isTwo && index % 2 ? "1px solid var(--color-border)" : 0, display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto", gap: "0 0.75rem", alignItems: "center", padding: "0.625rem 2.75rem 0.625rem 0.875rem", minHeight: "3.5rem", boxSizing: "border-box"}},
        h("span", {style: {minWidth: 0}}, h("span", {style: {display: "block"}}, row.label), h("span", {style: {display: "block", color: MUTED, fontSize: SMALL, lineHeight: 1.4}}, tie(row.line))),
        h("span", {style: {display: "grid", justifyItems: "end", gap: 2}}, h("strong", {style: {fontSize: "1.125rem", fontWeight: 650, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums"}}, row.text), h(Spark, {found: points(page.history, chosen, row.key)})),
        h(About, {about: row.about, of: row.label, style: {top: "0.375rem"}})))) : h("p", {role: "status", style: {margin: "0 0.25rem", color: MUTED}}, "The 7 days are not there yet. Choose 24 hours, or look again in a few minutes."));
  }
  return {Way, Speed};
}
