// The numbers over time in plain functions: which periods can be chosen, and each number as a row of points with its
// words. No React, no DOM. The input is `history` of the page; null is a time nobody recorded and stays a gap.
import {amount, isBetter, isSame, MEASURES, shortOf, targetWords} from "./measures.js";
import {plural, time} from "./model.js";
import {STEPS} from "./steps.js";

const HOUR = 3_600_000;
const clock = new Intl.DateTimeFormat("en-GB", {hour: "2-digit", minute: "2-digit"});
const date = new Intl.DateTimeFormat("en-GB", {day: "numeric", month: "short"});
const longDate = new Intl.DateTimeFormat("en-GB", {weekday: "short", day: "numeric", month: "short"});
const isKnown = (value) => value !== null && value !== undefined;
/** A day of sm begins at midnight in Berlin: its noon has the same date for every reader near by. */
const noon = (slot) => time(slot.since) + 12 * HOUR;

const rows = (past) => [...Object.values(past.measures).map((series) => series.values), ...Object.values(past.stations).flatMap((station) => [station.counts, station.minutes])];
/** The first point at which anything is known; the last one is now and says nothing about the past. */
function begin(past) {
  const found = rows(past).map((values) => values.slice(0, -1).findIndex(isKnown)).filter((index) => index >= 0);
  return found.length ? Math.min(...found) : null;
}
/** The periods to choose from. One that is longer than the records is offered once, as far back as they go. */
export function periods(history) {
  const found = [];
  if (history?.hours && begin(history.hours) !== null) found.push({days: 1, label: "24 hours"});
  const past = history?.days, first = past ? begin(past) : null;
  if (first === null) return found;
  const known = past.slots.length - 1 - first;
  for (const days of [7, 30, 90]) {
    found.push({days, label: days > known ? `Since ${date.format(noon(past.slots[first]))}` : `${days} days`});
    if (days >= known) break;
  }
  return found;
}
/** The period for a remembered choice: itself, or the longest that is offered now. */
export const chosen = (offered, days) => offered.find((period) => period.days >= days) || offered[offered.length - 1] || null;

// What one point speaks of, in words that go on after "On ..." or stand alone.
function moment(slot, {kind, span}, {isNow, isHours}) {
  if (isNow) return kind === "during" ? {long: span || "the last 24 hours", short: "now"} : {long: "right now", short: "now"};
  if (!isHours) {
    const day = longDate.format(noon(slot));
    return {long: kind === "end" ? `the end of ${day}` : day, short: date.format(noon(slot))};
  }
  const from = clock.format(time(slot.since)), to = clock.format(time(slot.until));
  return {long: kind === "during" ? `the 24 hours until ${to}` : kind === "end" ? to : `${from} to ${to}`, short: to};
}

/** "there were 8 bugs", but "it was 3 h". */
const counted = (point, unit) => (["bugs", "agents", "VMs", "changes"].includes(unit) ? point.value > 0 && point.value <= 1 ? "there was" : "there were" : "it was");
/** Fewer than three values, or none for more than a third of the time since the first one, are no curve but a few marks. */
const isPatchy = (known, since) => known < 3 || known * 3 < since * 2;
function series(period, past, about, values, cases, target) {
  const isHours = period.days === 1, end = past.slots.length, first = isHours ? 0 : Math.max(begin(past) ?? 0, end - 1 - period.days);
  const points = past.slots.slice(first).map((slot, index) => {
    const at = first + index, value = values[at] ?? null, count = cases?.[at];
    // None is known to have ended then: that is not the same as none did.
    const words = value !== null ? amount(value, about.unit) : count === 0 ? "none known" : "not recorded";
    return {value, text: words, note: value !== null && about.of && Number.isInteger(count) ? about.of(count) : "", ...moment(slot, about, {isNow: at === end - 1, isHours})};
  });
  const known = points.filter((point) => point.value !== null), last = points[points.length - 1], start = points.findIndex((point) => point.value !== null);
  const from = start >= 0 && start < points.length - 1 ? points[start] : null;
  const isShort = isPatchy(known.length, points.length - start), hasEnds = !isShort && from !== null && last.value !== null, same = hasEnds && isSame(last.value, from.value, about.unit);
  return {...about, points, isShort, target: isKnown(target) ? target : null, targetText: targetWords(target, about.unit, about.up),
    short: shortOf(last.value, target, about.unit, about.up), better: hasEnds ? isBetter(last.value, from.value, about.up, about.unit) : null, isMore: hasEnds && last.value > from.value,
    // The first value and its day, and since when there are records if that is later than the chosen time.
    first: from && !isShort ? `${isHours ? "at" : "on"} ${from.short} ${same ? "it was about the same" : `${counted(from, about.unit)} ${from.text}`}.` : "",
    gap: !isShort ? start > 0 ? `No records before ${from.short}.` : "" : about.once || (known.length ? `Too few ${isHours ? "hours" : "days"} for a curve yet.` : "Nothing is recorded for it yet.")};
}

const each = (period) => (period.days === 1 ? "hour" : "day");
/** In the hours a number of changes would be too small to say anything: each point then speaks of the 24 hours before it. */
const spoken = (period, about) => (period.days === 1 && about.kind === "during" ? about.over("point") .replace("For each point", "For the 24 hours before each point").replace(", for each point", ", in the 24 hours before each point") : about.over(each(period)));

/** The measures over the chosen period. */
export function measuresPast(history, period) {
  const past = period.days === 1 ? history.hours : history.days;
  return MEASURES.filter(({key}) => past.measures[key]).map((measure) => {
    const {values, cases, target, unit} = past.measures[measure.key];
    const about = {...measure, unit, says: spoken(period, measure),
      of: measure.slower || measure.key === "first_try_green" ? (count) => `of ${plural(count, "change")}` : null, once: measure.key === "first_try_green" && period.days === 1 ? "This is counted by the day: choose 7 days to see its curve." : ""};
    return series(period, past, about, values, cases, target);
  });
}

/** How many were at a step: at all stations of sm that are one step to a reader; the last value is the number of the picture. */
function countsOf(past, id, now) {
  const all = STEPS.find((step) => step.key === id).of.map((station) => past.stations[station]?.counts).filter(Boolean);
  const found = all[0].map((_, at) => (all.every((counts) => isKnown(counts[at])) ? all.reduce((sum, counts) => sum + counts[at], 0) : null));
  return id === "released" || !isKnown(now) ? found : [...found.slice(0, -1), now];
}
/** Each station over the chosen period: how many changes were there, and how long they usually stayed. */
export function stationsPast(history, period, stations) {
  const past = period.days === 1 ? history.hours : history.days, unit = each(period);
  return stations.filter(({id}) => past.stations[id]).map(({id, title, count}) => {
    const {minutes, left} = past.stations[id], isEnd = id === "released", counts = countsOf(past, id, count), isLate = id === "main" && counts.at(-1) !== past.stations.main.counts.at(-1);
    const span = {key: `${id}-counts`, unit: "changes", up: null, label: isEnd ? "How many were released" : "How many were there", kind: isEnd ? "during" : "average"};
    const stay = {key: `${id}-minutes`, unit: "min", up: false, label: "How long they usually stayed", kind: "during", of: (count) => `of ${plural(count, "change")}`};
    const both = [series(period, past, {...span, says: isEnd ? period.days === 1 ? "in the 24 hours before each point" : "on each day" : `the average of each ${unit}${isLate ? "; now with those in a version that is still being tested" : ""}`}, counts, null, null)];
    if (!isEnd) both.push(series(period, past, {...stay, says: period.days === 1 ? "of those that left in the 24 hours before each point" : "of those that left on that day"}, minutes, left, null));
    return {id, title, rows: both};
  });
}

/** The curve in a box of 100 by 100: a line per stretch without a gap, single points, and the height of the target. */
export function curve(points, target) {
  const top = Math.max(...points.map((point) => point.value ?? 0), target ?? 0) * 1.08 || 1, last = Math.max(1, points.length - 1);
  const at = (index) => Math.round((index / last) * 1000) / 10, height = (value) => Math.round((100 - (value / top) * 100) * 10) / 10;
  const lines = [], single = [];
  let run = [];
  const close = () => { if (run.length > 1) lines.push(`M${run.map((index) => `${at(index)} ${height(points[index].value)}`).join("L")}`); else if (run.length) single.push(run[0]); run = []; };
  points.forEach((point, index) => { if (point.value === null) close(); else run.push(index); });
  close();
  return {lines, single, at, height, target: target === null || target === undefined ? null : height(target)};
}
/** The point under a pointer at `share` of the width. */
export const nearest = (share, count) => Math.max(0, Math.min(count - 1, Math.round(share * (count - 1))));
