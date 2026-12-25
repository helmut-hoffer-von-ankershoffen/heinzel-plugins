// The first lines of every tab: how it goes, in the one sentence `_first.py` made, and the one clock of the page. Whoever
// chooses 7 days on one tab finds 7 days on the next. What a tab knows besides stands below, without a colour of its own.
import {span, time, timeOf} from "./flow/model.js";
import createFrame from "./flow/frame.js";
import createAbout from "./about.js";

export const SPANS = [["day", "24 hours"], ["week", "7 days"]];
/** The chosen time after "in the". */
export const lastWords = (chosen) => (chosen === "week" ? "last 7 days" : "last 24 hours");
const LOOK = {good: ["●", "var(--color-ok)"], mixed: ["▲", "var(--color-warn)"], bad: ["✕", "var(--color-bad)"], unknown: ["○", "var(--color-muted-foreground)"]};
const NOBODY = {mood: "unknown", lead: "Nobody can say yet how it goes.", rest: ""};

/** What comes next, in a few words: about when, or why nobody can say. */
export function nextWords(next, now) {
  if (!next) return "";
  if (!next.began) return "Next: a test version, nobody has begun it yet.";
  const due = time(next.due);
  return Number.isFinite(due) ? due > now ? `Next: a test version, about ${timeOf(due, now)}.` : "Next: a test version, it takes longer than usual." : `Next: a test version, being made for ${span((now - time(next.began)) / 60_000)}.`;
}
/** The sentence for a time: the judgement, then the rest. The past has none: it is told where it plays. */
export function firstWords(truth, chosen, now) {
  const first = truth?.first?.[chosen] || truth?.first?.day || NOBODY, since = time(first.since);
  const lead = first.lead.replace(/\.$/, ""), but = first.but ? `, but ${first.but}.` : "";
  return {mood: first.mood, lead: Number.isFinite(since) ? `${lead} since ${timeOf(since, now)}.` : but ? lead : first.lead, but, rest: [first.rest, nextWords(truth?.next, now)].filter(Boolean).join(" ")};
}
export const about = (truth, now, read) => ({source: `sm's record of every change${Number.isFinite(read) ? `, read ${timeOf(read, now)}` : ""}.`, counted: "Changes that got into the program and test versions whose tests ended.",
  worked: "Red: nothing gets in, or no test version passed. Amber: something waits for you, somebody holds everything back, a change stands for more than a day, or the newest test version failed. Green: none of these. After \"but\" stands what got worse by a tenth or more, the two worst things at most.",
  missing: "How good the changes are: only their tests are known here."});

const KEY = "heinzel-sm.span", CHANGED = "heinzel-sm:span";
const stored = () => { try { return globalThis.localStorage?.getItem(KEY) === "week" ? "week" : "day"; } catch { return "day"; } };

export default function createFirst(React) {
  const h = React.createElement;
  const {useEffect, useState} = React;
  const {Segments} = createFrame(React), About = createAbout(React);

  /** The time chosen for all tabs, kept in this browser. */
  function useSpan() {
    const [chosen, setChosen] = useState(stored);
    useEffect(() => {
      const change = () => setChosen(stored());
      globalThis.addEventListener?.(CHANGED, change);
      return () => globalThis.removeEventListener?.(CHANGED, change);
    }, []);
    return [chosen, (next) => {
      try { globalThis.localStorage?.setItem(KEY, next); } catch { /* a private window keeps nothing */ }
      setChosen(next);
      globalThis.dispatchEvent?.(new Event(CHANGED));
    }];
  }

  /** `children`: what this tab adds in a sentence of its own. */
  function First({truth, now, read, chosen, onChange, children = null}) {
    const {mood, lead, but, rest} = firstWords(truth, chosen, now), [sign, color] = LOOK[mood] || LOOK.unknown;
    return h("div", {"data-first": mood, style: {position: "relative", display: "flex", flexWrap: "wrap", alignItems: "flex-start", justifyContent: "space-between", gap: "0.5rem 1.5rem", paddingRight: "2.75rem"}},
      h("div", {style: {flex: "1 1 24rem", minWidth: 0, display: "grid", gap: "0.375rem"}},
        h("p", {role: "status", style: {margin: 0, fontSize: "1.125rem", lineHeight: 1.45, maxWidth: "46rem", textWrap: "pretty"}},
          h("strong", {style: {color, fontWeight: 650}}, h("span", {"aria-hidden": "true", style: {fontSize: "0.875em", marginRight: "0.4em"}}, sign), lead), but, rest ? ` ${rest}` : null), children),
      h(Segments, {label: "Over which time", options: SPANS, value: chosen, onChange}), h(About, {about: about(truth, now, read), of: "How it goes"}));
  }
  return {First, useSpan};
}
