// The shape of a tab in this voice: the one sentence and the one clock of all tabs, what this tab adds to it, the living
// thing under it, the panel beside it, folds below.
import createFirst from "../first.js";
import {span, when} from "./model.js";
import createFrame, {BESIDE, CSS, NARROW} from "./frame.js";
import {coded, MUTED} from "./marks.js";
import createPanel, {PANEL} from "./panel.js";

const HEADLINE = {margin: 0, fontSize: "1.125rem", lineHeight: 1.45, fontWeight: 650};

/** `extend` gives the panel the tab's own stories, see panel.js. */
export default function createShell(sdk, extend) {
  const React = sdk.React, h = React.createElement;
  const {useRef, useState} = React;
  const {useSize, Sentence, Fold} = createFrame(React), {First, useSpan} = createFirst(React);
  const Panel = createPanel(sdk, extend);

  /** `parts`: what this tab adds; `unknown`: what to say while sm has a `problem`; `folds`: `[id, title, line, draw]`. `draw` gets the chosen time as `clock`. */
  return function Shell({label, parts, unknown, page, end, warning, flow, folds, part, draw}) {
    const [clock, choose] = useSpan(), [box, size] = useSize(), [path, setPath] = useState([]), from = useRef(null);
    const chosen = path[path.length - 1] || null, isNarrow = size.width > 0 && size.width < NARROW, isBeside = Boolean(chosen) && size.width >= BESIDE;
    const open = (next) => { from.current = document.activeElement; setPath([next]); };
    const close = () => { setPath([]); if (from.current?.isConnected) from.current.focus({preventScroll: true}); };
    const {problem} = page, sign = h("span", {"aria-hidden": "true"}, "▲ "), warn = {margin: 0, color: "var(--color-warn)"};
    const body = size.width ? draw({open, chosen, clock, isNarrow, isBeside, width: size.width - (isBeside ? PANEL + 12 : 0)}) : null;
    return h("div", {className: "sm-flow", style: {display: "flex", flexDirection: "column", gap: "0.75rem", minWidth: 0}}, h("style", null, CSS),
      problem ? h("div", null, h("p", {role: "status", style: HEADLINE}, unknown), h("p", {style: {margin: "0.25rem 0 0", color: MUTED}}, coded(h, [problem.message, problem.fix].filter(Boolean).join(" "))))
        : h(First, {truth: page.truth, now: flow.now, read: end, chosen: clock, onChange: choose}, h(Sentence, {parts, onOpen: open})),
      warning ? h("p", {style: warn}, sign, warning) : null,
      page.is_stale && !problem ? h("p", {role: "status", style: warn}, sign, `This is how it was ${when(end, Date.now())}, ${span(page.age_minutes)} ago. `, h("span", {style: {color: MUTED}}, coded(h, "It comes back when sm answers again; `hz sm snapshot` asks it now."))) : null,
      h("section", {"aria-label": label, onKeyDown: (event) => { if (event.key === "Escape" && chosen) close(); }, style: {position: "relative", minWidth: 0}},
        h("div", {ref: box, style: {minWidth: 0}}, body ? h("div", {style: {display: "grid", gap: "1.25rem", marginRight: isBeside ? PANEL + 12 : 0, minHeight: isBeside ? 420 : undefined, alignContent: "start"}}, body) : null),
        chosen ? h(Panel, {chosen, flow, isSheet: isNarrow, isBeside, side: "right", canGoBack: path.length > 1, onGo: (next) => setPath([...path, next]), onBack: () => setPath(path.slice(0, -1)), onClose: close}) : null),
      folds.length ? h("div", {style: {borderBottom: "1px solid var(--color-border)"}}, folds.map(([id, title, line, inside]) => h(Fold, {key: id, id, title, line, isNamed: part === id, draw: inside}))) : null);
  };
}

/** A flow for the panel while sm has none: nothing is known, nothing is invented. */
export const NOTHING = {items: [], workers: [], candidates: [], stations: [], gaps: [], measures: {}, hours: []};
