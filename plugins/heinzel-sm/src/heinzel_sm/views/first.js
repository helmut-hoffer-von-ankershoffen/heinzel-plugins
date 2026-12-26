// The first lines of every tab: how it goes, in the one sentence `_first.py` made, and the one clock of the page. Whoever
// chooses 7 days on one tab finds 7 days on the next. What a tab knows besides stands below, without a colour of its own.
import {dueWords, span, time, timeOf} from "./flow/model.js";
import createFrame from "./flow/frame.js";
import createAbout from "./about.js";

export const SPANS = [["day", "24 hours"], ["week", "7 days"]];
const LOOK = {good: ["●", "var(--color-ok)"], mixed: ["▲", "var(--color-warn)"], bad: ["✕", "var(--color-bad)"], unknown: ["○", "var(--color-muted-foreground)"]};
const NOBODY = {mood: "unknown", lead: "Nobody can say yet how it goes.", rest: ""};

/** What comes next, in a few words: about when, or why nobody can say. While hz is stuck only what was begun before still comes. */
export function nextWords(next, now, isStuck = false) {
  if (!next) return "";
  if (isStuck) return next.began ? `The test version that was begun before still comes${dueWords(next, now) ? `, ${dueWords(next, now)}` : ""}.` : "";
  if (!next.began) return "Next: a test version, nobody has begun it yet.";
  return `Next: a test version, ${dueWords(next, now) || `being made for ${span((now - time(next.began)) / 60_000)}`}.`;
}
/** The sentence for a time: the judgement, then the rest. The past has none: it is told where it plays. */
export function firstWords(truth, chosen, now) {
  const first = truth?.first?.[chosen] || truth?.first?.day || NOBODY, since = time(first.since);
  const but = first.but ? `, but ${first.but}.` : "", lead = first.lead.replace(/\.$/, "") + (Number.isFinite(since) ? ` since ${timeOf(since, now).replace(/^on /, "")}` : "");
  // Who mends it, since when, and when one can look again: one time, or that nobody knows it yet.
  const helped = time(first.helped), due = time(first.due), mends = (first.mends || "").replace(/\.$/, Number.isFinite(helped) ? ` since ${timeOf(helped, now).replace(/^on /, "")}.` : ".");
  const when = due > now ? `Its tests should be through about ${timeOf(due, now)}.` : first.when || (Number.isFinite(due) ? "Its tests take longer than usual." : "");
  return {mood: first.mood, lead: first.what ? `${lead}: ${first.what}` : but ? lead : `${lead}.`, but, mends, when, isAlone: Boolean(first.is_alone), rest: [first.rest, nextWords(truth?.next, now, Boolean(first.what))].filter(Boolean).join(" ")};
}
export const about = (truth, now, read) => ({source: `sm's record of every change${Number.isFinite(read) ? `, read ${timeOf(read, now)}` : ""}.`, counted: "Changes from the moment on from which your Macs could have them, and test versions whose tests ended.",
  worked: "Red: hz does not pass its own tests, so nothing goes on, or no test version passed. Amber: something waits for you, somebody holds everything back, a change stands for more than a day, or the newest test version failed. Green: none of these. After \"but\" stands what got worse by a tenth or more, the two worst things at most.",
  missing: "How good the changes are: only their tests are known here. Whether somebody mends a fault is known only when he told sm."});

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

  /** The time on the reader's clock, never before what was read. It moves on when the next test version is due, so that no time that is over stands on the page. */
  function useNow(read, next) {
    const [now, setNow] = useState(() => Math.max(read || 0, Date.now())), due = time(next?.due);
    useEffect(() => {
      const look = () => setNow(Math.max(read || 0, Date.now())), left = due - Date.now();
      look();
      if (!(left > 0 && left < 86_400_000)) return undefined;
      const timer = setTimeout(look, left + 500);
      return () => clearTimeout(timer);
    }, [read, due]);
    return now;
  }

  /** `children`: what this tab adds in a sentence of its own. */
  function First({truth, now: known, read, chosen, onChange, children = null}) {
    const now = useNow(known, truth?.next);
    const {mood, lead, but, mends, when, isAlone, rest} = firstWords(truth, chosen, now), [sign, color] = LOOK[mood] || LOOK.unknown;
    return h("div", {"data-first": mood, style: {position: "relative", display: "flex", flexWrap: "wrap", alignItems: "flex-start", justifyContent: "space-between", gap: "0.5rem 1.5rem", paddingRight: "2.75rem"}},
      h("div", {style: {flex: "1 1 24rem", minWidth: 0, display: "grid", gap: "0.375rem"}},
        h("p", {role: "status", style: {margin: 0, fontSize: "1.125rem", lineHeight: 1.45, maxWidth: "46rem", textWrap: "pretty"}},
          h("strong", {style: {color, fontWeight: 650}}, h("span", {"aria-hidden": "true", style: {fontSize: "0.875em", marginRight: "0.4em"}}, sign), lead), but, mends ? " " : null, mends ? isAlone ? h("strong", {style: {color: "var(--color-bad)", fontWeight: 650}}, mends) : mends : null, when ? ` ${when}` : null, rest ? ` ${rest}` : null), children),
      h(Segments, {label: "Over which time", options: SPANS, value: chosen, onChange}), h(About, {about: about(truth, now, read), of: "How it goes"}));
  }
  return {First, useNow, useSpan};
}
