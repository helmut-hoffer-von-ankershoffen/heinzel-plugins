// The curve beside a number: its points over the chosen time, from the `history` of the page. Plain functions, no DOM.
// null is a time nobody recorded; it stays a gap and is never drawn as nothing.
const WEEK = 7;

/** The points of one measure: the hours of the last day, or the last 7 days and now. */
export function points(history, chosen, key) {
  const past = chosen === "week" ? history?.days : history?.hours, values = past?.measures?.[key]?.values || [];
  return (chosen === "week" ? values.slice(-WEEK - 1) : values).map((value) => ({value: value ?? null}));
}

/** The curve in a box of 100 by 100, from its least to its most: a line per stretch without a gap. */
export function curve(found) {
  const values = found.map((point) => point.value).filter((value) => value !== null), least = Math.min(...values), room = Math.max(...values) - least, last = Math.max(1, found.length - 1);
  const place = (index) => `${Math.round((index / last) * 1000) / 10} ${room ? Math.round((1 - (found[index].value - least) / room) * 1000) / 10 : 50}`;
  const lines = [];
  let run = [];
  const close = () => { if (run.length > 1) { lines.push(`M${run.map(place).join("L")}`); } run = []; };
  found.forEach((point, index) => { if (point.value === null) close(); else run.push(index); });
  close();
  return {lines};
}
