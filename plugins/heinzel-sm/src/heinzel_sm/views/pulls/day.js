// The merges of a day: one column per hour, one block per change in the colour of its kind. Arrow keys walk the hours,
// Enter lists what merged in one.
import {clock} from "../flow/model.js";
import {stepTo} from "../flow/frame.js";
import {KIND_COLORS, mix, MUTED, SMALL} from "../flow/marks.js";
import {averages, columns, DAY, hourWords, total} from "./model.js";

const HIGH = 84;
const NAMES = {bug: "bug", feature: "feature", chore: "chore", release: "release"};

export default function createDay(React) {
  const h = React.createElement;
  const {useRef, useState} = React;
  const colorOf = (kind) => KIND_COLORS[kind] || MUTED;

  function Column({column, most, now, isFirst, isChosen, onOpen, onStep}) {
    const tall = Math.min(16, (HIGH - 8) / Math.max(1, most)), rest = (column.count || 0) - column.items.length, words = hourWords(column, now);
    const block = (key, color, isKnown) => h("span", {key, style: {height: tall - 2, borderRadius: 3, boxSizing: "border-box", background: isKnown ? mix(color, 82) : "transparent", border: `1.5px solid ${color}`}});
    return h("button", {type: "button", className: "sm-flow-train", "data-hour": new Date(column.at).toISOString(), "aria-label": `${words}.`, title: words, tabIndex: isFirst ? 0 : -1, onKeyDown: onStep, onClick: () => onOpen({type: "merged", key: String(column.at)}),
      style: {flex: "1 1 0", minWidth: 0, height: HIGH, flexDirection: "column", alignItems: "stretch", justifyContent: "flex-end", gap: 2, padding: "0 1px", background: isChosen ? mix("var(--color-foreground)", 14) : undefined}},
      column.count === null ? h("span", {"aria-hidden": "true", style: {height: 4, borderRadius: 2, border: `1px dashed ${MUTED}`}}) : null,
      Array.from({length: rest}, (_, index) => block(`rest${index}`, MUTED, false)), [...column.items].reverse().map(({item}) => block(item.key, colorOf(item.kind), true)));
  }

  return function Day({flow, usual, width, isNarrow, chosen, onOpen}) {
    const all = columns(flow, DAY), hours = isNarrow ? 8 : 24, shown = all.slice(isNarrow ? -hours : 0), box = useRef(null), [last, setLast] = useState(null);
    if (!flow.hours.length && !total(all)) return h("p", {style: {margin: 0, color: MUTED, fontSize: SMALL}}, "The day's merges appear here once sm records when each change reached main.");
    const most = Math.max(...shown.map((column) => column.count || 0)), first = shown.some((column) => column.at === last) ? last : shown[shown.length - 1].at;
    const kinds = Object.keys(NAMES).filter((kind) => shown.some((column) => column.items.some(({item}) => item.kind === kind)));
    const walk = (event) => {
      const next = stepTo(event.key, shown.findIndex((column) => new Date(column.at).toISOString() === event.currentTarget.dataset.hour), shown.length);
      if (next === null) return;
      event.preventDefault(); setLast(shown[next].at);
      box.current?.children[next]?.focus();
    };
    const marks = isNarrow ? [0, 2, 4, 6] : [0, 6, 12, 18, 24];
    return h("section", {"aria-label": "Merges of the day", style: {display: "grid", gap: "0.625rem", scrollMarginBlock: "1rem"}},
      h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", gap: "0.25rem 1.5rem"}},
        h("h3", {style: {margin: 0, fontSize: "1rem", fontWeight: 620}}, `The last ${hours} hours`, h("span", {style: {color: MUTED, fontWeight: 400}}, ", "),
          h("button", {type: "button", className: "sm-flow-open", style: {fontWeight: 400}, onClick: () => onOpen({type: "merged", key: "day"})}, isNarrow ? `all ${total(all)} of 24 hours` : `${total(all)} merged`)),
        h("div", {"aria-hidden": "true", style: {display: "flex", flexWrap: "wrap", gap: "0.125rem 0.75rem", fontSize: 12, color: MUTED}},
          h("span", {style: {whiteSpace: "nowrap"}}, "one block: one change"), [...kinds.map((kind) => [kind, NAMES[kind], colorOf(kind), true]), ...(shown.some((column) => (column.count || 0) > column.items.length) ? [["rest", "kind unknown", MUTED, false]] : [])].map(([key, words, color, isKnown]) =>
            h("span", {key, style: {display: "inline-flex", alignItems: "center", gap: 6, whiteSpace: "nowrap"}}, h("span", {style: {width: 12, height: 12, borderRadius: 3, boxSizing: "border-box", border: `1.5px solid ${color}`, background: isKnown ? mix(color, 82) : "transparent"}}), words)))),
      h("div", {ref: box, role: "group", "aria-label": `Merges per hour, ${total(shown)} in ${hours} hours. Arrow keys go from one hour to the next.`, style: {display: "flex", borderBottom: "1px solid var(--color-border)"}},
        shown.map((column) => h(Column, {key: column.at, column, most, now: flow.now, isFirst: column.at === first, isChosen: chosen?.type === "merged" && chosen.key === String(column.at), onOpen, onStep: walk}))),
      h("div", {"aria-hidden": "true", style: {position: "relative", height: "1.125rem", fontSize: 12, color: MUTED, marginTop: "-0.375rem", fontVariantNumeric: "tabular-nums"}}, marks.map((mark) =>
        h("span", {key: mark, style: {position: "absolute", ...(mark === shown.length - 1 ? {right: 0} : {left: `${(mark / shown.length) * 100}%`})}}, clock(shown[mark].at)))),
      h("details", null, h("summary", {className: "sm-flow-more"}, "Details"), h("p", {style: {margin: 0, fontSize: SMALL, lineHeight: 1.45}}, averages(all, usual).join(" ") || "Not measured yet.")));
  };
}
