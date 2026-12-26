// The numbers of the page in plain functions: what each one counts, how it is now, how it was before and what it should be.
// No React, no DOM. past.js tells the same numbers over time, numbers.js draws both.
import {plural, span, time, when, windowWords} from "./model.js";

// Every number says what it counts and over which time, for somebody who never saw sm. `up`: more is better; null: neither.
// `now` and `then` are its sentence for now and for the days or hours before; `kind` says what a point of the past is:
// what happened in that time, how it was at its end, or its average.
const usual = (count, words) => `The usual time of the ${Number.isInteger(count) && count > 1 ? `${count} ` : ""}${words}`;
const RECORD = "sm's record of every change", MIDDLE = "The times stand in a row, and the one in the middle is shown: half took less, half took more", ISSUES = "The list of issues sm keeps";
export const MEASURES = [
  {key: "lead_time", label: "From first work to ready for your Macs", up: false, kind: "during", slower: true,
    now: (count, hours) => `${usual(count, "changes")} that came out in the ${hours}.`,
    over: (each) => `For each ${each}: the usual time of the changes that came out.`,
    source: RECORD, worked: `From the first work on a change until a version with it was published, nights included. ${MIDDLE}.`, missing: "Changes whose first work nobody recorded, and versions that failed."},
  {key: "ask_to_candidate", label: "From request to ready for your Macs", up: false, kind: "during", slower: true,
    now: (count, hours) => `${usual(count, "requested changes")} of the ${hours}, with the wait before the work.`,
    over: (each) => `For each ${each}: the usual time of the requested changes, with the wait before the work.`,
    source: RECORD, worked: `From the moment somebody asked until a version with it was published, nights included. ${MIDDLE}.`, missing: "Changes nobody asked for in an issue."},
  {key: "candidates_per_hour", label: "New test versions", up: true, kind: "during",
    now: (_, hours) => `How many came out in an hour, between 7:00 and 23:00, in the ${hours}.`,
    over: (each) => `For each ${each}: how many came out in an hour, between 7:00 and 23:00.`,
    source: RECORD, worked: "The test versions published between 7:00 and 23:00, divided by those hours. A published one counts even if it fails its tests later.", missing: "What is published at night."},
  {key: "first_try_green", label: "Tests passed at the first try", up: true, kind: "during", span: "yesterday and today",
    now: (count) => `${Number.isInteger(count) ? `Of the ${plural(count, "change")}` : "Of the changes"} tested yesterday and today, this share needed no second try.`,
    over: () => "For each day: the share of the tested changes that needed no second try.",
    source: "The tests GitHub ran for each pull request, counted per day", worked: "Pull requests whose first run of all tests passed, divided by all whose first run has ended.", missing: "Why a run failed: a slow machine counts like a fault."},
  {key: "bugs_open", label: "Open bugs", up: false, kind: "end",
    now: () => "Known and not yet repaired, right now.", over: (each) => `Known and not yet repaired at the end of each ${each}.`,
    source: ISSUES, worked: "Every bug that was written down and is not closed, small ones too; compared with how many were open 7 days ago.", missing: "Bugs nobody wrote down."},
  {key: "bugs_found_by_owner", label: "Bugs you found", up: false, kind: "during",
    now: (_, hours) => `Reported by you in the ${hours}.`, over: (each) => `Reported by you, for each ${each}.`,
    source: ISSUES, worked: "The bugs with you as the one who asked; of the 7 days before, the average of one day.", missing: "Bugs a Heinzel wrote down for you under its own name."},
  {key: "agents_busy", label: "Agents at work", up: null, kind: "average",
    now: () => "AI agents that did something in the last 10 minutes.", over: (each) => `AI agents at work at the same time, the average of each ${each}.`,
    source: "What sm sees of the AI programs on this Mac", worked: "Each session that ran a command in the last 10 minutes counts as one.", missing: "Agents on your other Macs, and those that only think or read."},
  {key: "vms_busy", label: "Test machines at work", up: null, kind: "average",
    now: () => "Machines inside your Macs that run a test right now.", over: (each) => `Machines inside your Macs that ran tests at the same time, the average of each ${each}.`,
    source: "What sm reads from your Macs every few minutes", worked: "Each virtual machine that runs a job counts as one; the Machines tab shows them one by one.", missing: "Macs that are asleep or cannot be reached."},
];
const THINGS = {bugs: "bug", agents: "agent", VMs: "machine", changes: "change"};
/** A figure short enough to read; what is not nothing never prints as 0, what is not all never as 100 %. Things are whole. */
export function amount(value, unit) {
  if (value === null || value === undefined) return "unknown";
  if (unit === "min") return span(value);
  if (unit === "share") return value > 0 && value < 0.01 ? "under 1 %" : value < 1 && value > 0.99 ? "over 99 %" : `${Math.round(value * 100)} %`;
  if (THINGS[unit]) return Number.isInteger(value) ? plural(value, THINGS[unit]) : value < 1 ? `less than 1 ${THINGS[unit]}` : `about ${plural(Math.round(value), THINGS[unit])}`;
  const size = Math.abs(value), number = Number.isInteger(value) ? String(value) : size < 0.001 ? "under 0.001" : size < 0.1 ? String(Number(value.toPrecision(2))) : value.toFixed(size < 10 ? 1 : 0);
  return unit === "per hour" ? `${number} an hour` : `${number} ${unit}`;
}
const isKnown = (value) => value !== null && value !== undefined;
/** Whether two figures are the same to a reader: within 3 %, or printed alike; "about 3 bugs" is the same as 3. */
export const isSame = (a, b, unit) => Math.abs(a - b) <= Math.abs(b) * 0.03 || amount(a, unit) === amount(b, unit) || (Boolean(THINGS[unit]) && Math.round(a) === Math.round(b));
export const isBetter = (now, before, up, unit) => (up === null || !isKnown(now) || !isKnown(before) || isSame(now, before, unit) ? null : now > before === up);
export const targetWords = (target, unit, up) => (isKnown(target) ? `Target: ${up === null ? "" : up ? "at least " : "at most "}${amount(target, unit)}` : "");

/** How a number of now stands against the 7 days before, in one sentence. */
function against({key, kind, slower}, {now, before, unit}, hours) {
  if (!isKnown(now) || !isKnown(before)) return "";
  const same = isSame(now, before, unit), days = "In the 7 days before";
  if (kind === "end") return same ? "As many as 7 days ago." : `7 days ago: ${amount(before, unit)}.`;
  if (same) return `${days} ${slower || unit === "share" || unit === "per hour" ? "it was about the same" : "there were as many"}.`;
  return `${days}: ${key === "bugs_found_by_owner" ? `${amount(before, unit)} ${hours === "last 24 hours" ? "a day" : "in as many hours"}` : amount(before, unit)}.`;
}
/** Better, but not there yet: how far the target still is; empty when it is reached or there is none. */
export const shortOf = (now, target, unit, up) => (!isKnown(now) || !isKnown(target) || up === null || (up ? now >= target : now <= target) ? "" : `, still ${up ? "short of" : "above"} ${amount(target, unit)}`);
/** What stands behind a measure's (i): where it comes from and when it was read, how it was worked out, what is missing. */
export const aboutMeasure = ({source, worked, missing}, flow) => ({source: `${source}, read ${when(time(flow.as_of), flow.now ?? time(flow.as_of))}.`, worked, missing});
/** The measures of now, each with its words: the value, what it counts, how it was before, its target. */
export function measures(flow) {
  const hours = windowWords(flow);
  return MEASURES.filter(({key}) => flow.measures?.[key]).map((measure) => {
    const {key, label, up} = measure, {target, unit, cases} = flow.measures[key];
    const now = flow.measures[key].now ?? null, before = flow.measures[key].before ?? null;
    return {key, label, unit, about: aboutMeasure(measure, flow), now, before, target: target ?? null, text: amount(now, unit), better: isBetter(now, before, up, unit), isMore: now !== null && before !== null && now > before,
      short: shortOf(now, target, unit, up), reached: now === null || !isKnown(target) || up === null ? null : up ? now >= target : now <= target,
      says: now === null ? "Nothing is recorded for it yet." : measure.now(cases, hours), against: against(measure, {now, before, unit}, hours), targetText: targetWords(target, unit, up)};
  });
}
