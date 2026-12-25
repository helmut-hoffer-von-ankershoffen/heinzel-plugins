// The last 7 days as columns, for every tab that counts something per day: `truth.days`, so that they add up to the number
// in the first sentence. A day nobody counted is a dash, never a zero.
import createAbout from "../about.js";
import {mix, MUTED, SMALL} from "./marks.js";

const HIGH = 84;
const NAME = new Intl.DateTimeFormat("en-GB", {weekday: "short", timeZone: "UTC"}), LONG = new Intl.DateTimeFormat("en-GB", {weekday: "long", day: "numeric", month: "long", timeZone: "UTC"});

export default function createDays(React) {
  const h = React.createElement;
  const About = createAbout(React);

  /** `parts`: [the number of a day, its color, its words with the number]; the first one stands at the bottom. */
  return function Days({title, days, parts, about}) {
    const rows = days.map((day) => ({day: day.day, found: parts.map(([key, color, words]) => ({key, color, count: day[key], words: words(day[key])}))})).map((row) => ({...row, isKnown: row.found.some(({count}) => count !== null && count !== undefined), total: row.found.reduce((sum, {count}) => sum + (count || 0), 0)}));
    const most = Math.max(1, ...rows.map(({total}) => total));
    return h("section", {"aria-label": title, style: {position: "relative", display: "grid", gap: "0.625rem"}},
      h(About, {of: title, about, style: {top: "-0.75rem"}}),
      h("h3", {style: {margin: 0, fontSize: "1rem", fontWeight: 620, paddingRight: "2.75rem"}}, title),
      h("ul", {role: "list", "aria-label": "Day by day", style: {listStyle: "none", margin: 0, padding: 0, display: "flex", gap: "clamp(0.25rem, 1vw, 0.75rem)", alignItems: "flex-end"}}, rows.map(({day, found, isKnown, total}, index) => {
        const at = new Date(`${day}T12:00:00Z`), isLast = index === rows.length - 1, words = isKnown ? found.filter(({count}) => count).map((part) => part.words).join(", ") || "none" : "nobody counted";
        return h("li", {key: day, title: `${LONG.format(at)}: ${words}`, "aria-label": `${isLast ? "Today" : LONG.format(at)}: ${words}.`, style: {flex: "1 1 0", minWidth: 0, display: "grid", gap: "0.25rem", textAlign: "center", fontVariantNumeric: "tabular-nums"}},
          h("span", {"aria-hidden": "true", style: {fontWeight: 620}}, isKnown ? total : "–"),
          h("span", {"aria-hidden": "true", style: {display: "flex", flexDirection: "column-reverse", gap: 1, height: (total / most) * HIGH, minHeight: 2, borderBottom: "1px solid var(--color-border)"}}, found.filter(({count}) => count).map((part) => h("span", {key: part.key, style: {flex: `${part.count} 1 0`, minHeight: 2, borderRadius: 3, background: mix(part.color, 70)}}))),
          h("span", {"aria-hidden": "true", style: {fontSize: SMALL, color: MUTED}}, isLast ? "today" : NAME.format(at)));
      })));
  };
}
