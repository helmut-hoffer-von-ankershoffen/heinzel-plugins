// The way of a change in seven steps: how many are at each now, with one line that says why, and the way one change took.
// Plain functions, so the unit tests run them in Node; follow.js and numbers.js draw them.
import {at, minutesBetween, outlook, plural, shortVersion, span, steps, time, timeOf, trainName, when} from "./model.js";

/** `of`: the stations of sm that are one step to a reader; `words`: after the number; `name`: on the way of one change. */
export const STEPS = [
  {key: "asked", of: ["asked"], words: "asked for", name: "Asked for"},
  {key: "building", of: ["building"], words: "being built", name: "Being built"},
  {key: "review", of: ["review"], words: "being reviewed", name: "Reviewed"},
  {key: "checks", of: ["checks", "queue"], words: "being tested", name: "Being tested"},
  {key: "main", of: ["main"], words: "wait for the next test version", one: "waits for the next test version", name: "In the program"},
  {key: "candidate", of: ["candidate"], words: "in a test version, not yet for everybody", name: "In a test version"},
  {key: "released", of: ["released"], words: "out for everybody", name: "Out for everybody"},
];
export const stepOf = (station) => STEPS.findIndex(({of}) => of.includes(station));
const known = (value) => value !== null && value !== undefined;
const DECIDED = new Set(["accepted", "rejected"]);
const listWords = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);
/** What a person calls a change: a sentence written for him where there is one, else the builder's title. */
export const nameOf = (item) => item.says || item.title;
const bare = (words) => words.toLowerCase().split(/[.\s]+/).filter(Boolean).join(" ");
/** The builder's title below that sentence; empty when it says the same. */
export const builderOf = (item) => (item.says && bare(item.says) !== bare(item.title) ? item.title : "");

/** Whether a change that got in is in a test version whose tests passed; until then it waits for one. */
const isWaiting = (item, flow) => item.station === "main" || (item.station === "candidate" && flow.candidates.some((train) => train.version === item.version && train.state !== "accepted"));
/** The changes at a step. */
export function here(flow, key) {
  if (key === "main") return flow.items.filter((item) => isWaiting(item, flow));
  if (key === "candidate") return flow.items.filter((item) => item.station === "candidate" && !isWaiting(item, flow));
  const {of} = STEPS.find((step) => step.key === key);
  return flow.items.filter((item) => of.includes(item.station));
}
/** How many are at a step; null when nobody told. What a test version holds that is still made or tested waits with the rest. */
export function countAt(flow, key) {
  const count = (id) => flow.stations.find((station) => station.id === id)?.count ?? null;
  if (key !== "main" && key !== "candidate") {
    const found = STEPS.find((step) => step.key === key).of.map(count);
    return found.some((value) => value === null) ? null : found.reduce((a, b) => a + b, 0);
  }
  const aboard = count("candidate"), named = here(flow, "main").filter((item) => item.station === "candidate").length;
  const held = flow.candidates.filter((train) => !DECIDED.has(train.state)).reduce((sum, train) => sum + (train.holds || []).length, 0);
  const waiting = Math.min(aboard ?? 0, Math.max(named, held));
  return key === "candidate" ? (aboard === null ? null : aboard - waiting) : count("main") === null ? null : count("main") + waiting;
}

/** The step that takes longest over the chosen time. How the whole way did against before stands once, under Speed and quality. */
function longest(doc) {
  const station = doc?.slowest && doc.stations.find((entry) => entry.id === doc.slowest.station), now = station?.median_minutes;
  if (!known(now)) return null;
  return {step: STEPS[stepOf(station.id)].key, line: `The longest step, about ${span(now)}.`};
}
const named = (items, count) => {
  const shown = items.slice(0, 2).map((item) => `"${nameOf(item)}"`), more = count - shown.length;
  return shown.length ? `In it: ${more > 0 ? `${shown.join(", ")} and ${more} more` : listWords(shown)}.` : "";
};
/** When the next test version comes, and what is in it. */
function nextLine(page, now, count) {
  const {next} = page.truth, inIt = named(here(page.flow, "main"), count);
  if (!next) return inIt;
  const due = time(next.due);
  const when = !next.began ? `Nobody has begun it yet${known(next.usual_minutes) ? `; from then on it takes about ${span(next.usual_minutes)}` : ""}.`
    : !Number.isFinite(due) ? `It is being made for ${span(minutesBetween(time(next.began), now))}.` : due > now ? `It is ready about ${timeOf(due, now)}.` : "It takes longer than usual.";
  return [when, inIt].filter(Boolean).join(" ");
}
/** The Macs that do not have the newest version of their channel. */
function behind(page) {
  const {macs = [], stable} = page.today || {}, ready = page.flow.candidates.filter((train) => train.state === "accepted").sort((a, b) => time(b.at) - time(a.at))[0];
  const old = macs.filter((mac) => { const newest = mac.channel === "stable" ? stable?.version : ready?.version; return newest && mac.version !== newest; }).map((mac) => mac.name);
  return {macs, old};
}
/** The Macs that test, each with the words the Machines tab says of it. */
const crew = (flow) => { const macs = flow.workers.filter((worker) => worker.kind === "machine" && worker.note); return macs.length ? `${macs.map((mac) => `${mac.title}: ${mac.note}`).join(", ")}.` : ""; };

/** A newest test version that failed, beside the good one before it; `good` is that one. */
function failure({flow, truth}, now) {
  const done = flow.candidates.filter((train) => DECIDED.has(train.state)).sort((a, b) => time(b.at) - time(a.at)), good = done.find((train) => train.state === "accepted");
  if (done[0]?.state !== "rejected") return {line: "", good: null};
  const that = good ? `the one ${trainName(good, now).replace("Test version ", "")}` : "";
  return {good, line: `${trainName(done[0], now).replace("Test", "The test")} failed its tests${good ? truth.stay ? `, your Macs stay on ${that}` : `, ${that} passed` : ""}.`};
}

/** The seven numbers: `{key, count, words, line}`. Six say how it is now; the last one counts what happened in the chosen time. */
export function numbers(page, chosen, now) {
  const {flow} = page, doc = chosen === "week" ? page.week : flow, slow = longest(doc), agents = flow.measures?.agents_busy?.now;
  return STEPS.map(({key, words, one}) => {
    const count = key === "released" ? doc ? countAt(doc, key) : null : countAt(flow, key), lines = [], stuck = here(flow, key).filter((item) => item.stuck).length;
    const add = (...found) => lines.push(...found.filter(Boolean));
    let says = count === 1 && one ? one : words;
    if (key === "asked") add(count ? `Nobody has begun ${count === 1 ? "it" : "them"} yet.` : "");
    if (stuck && key !== "asked") add(`${stuck === count ? count === 1 ? "It needs" : "All of them need" : `${stuck} of them ${stuck === 1 ? "needs" : "need"}`} somebody.`);
    if (slow?.step === key) add(slow.line);
    if (key === "building") add(agents ? `${plural(agents, "agent is", "agents are")} at work.` : "");
    if (key === "review") add(count ? "Another agent reads them before they are tested." : "Nothing waits there.");
    if (key === "checks") add(crew(flow));
    if (key === "main") add(count ? nextLine(page, now, count) : "Every change that got in is in a test version.");
    if (key === "candidate") {
      const {macs, old} = behind(page), failed = failure(page, now);
      if (macs.length && !old.length) says = "on your Macs, not yet for everybody";
      add(failed.line, old.length ? `${listWords(old)} ${old.length === 1 ? "gets" : "get"} ${failed.good ? "that one" : "the newest one"} with ${old.length === 1 ? "its" : "their"} next update.` : "", count ? "Nobody has set a day for the next stable version." : "");
    }
    if (key === "released") add(!doc ? "The 7 days are not there yet." : chosen === "week" ? "In the last 7 days." : "In the last 24 hours.");
    return {key, count, words: says, line: lines.join(" ")};
  });
}

// The way of one change

const cap = (words) => words.replace(/^./, (letter) => letter.toUpperCase());
/** The seven steps of one change: when it came there, how long it stayed, in one line; `isHere`: where it is now. */
export function way(item, flow) {
  const trail = item.trail?.length ? item.trail : [{station: item.station, at: item.since}], stays = steps({...item, trail}, flow), now = flow.now ?? time(flow.as_of);
  const last = stepOf(item.station), train = flow.candidates.find((entry) => entry.version === item.version);
  return STEPS.map(({key, of, name}, index) => {
    const first = trail.find((entry) => of.includes(entry.station)), rows = stays.filter((row) => of.includes(row.station));
    const minutes = rows.reduce((sum, row) => sum + row.minutes, 0), rounds = Math.max(0, ...rows.map((row) => row.visits));
    const took = span(minutes) + (rounds > 1 ? ` in ${rounds} rounds` : ""), isHere = index === last, isDone = index < last;
    const line = !first ? "" : {
      asked: item.asked_by === "owner" ? "You asked for it." : item.asked_by === "agent" ? "An agent asked for it." : "",
      building: isHere ? `For ${took} so far.` : `Built in ${took}.`, review: isHere ? `For ${took} so far.` : `Read by another agent in ${took}.`,
      checks: isHere ? `For ${took} so far.` : `Tested in ${took}.`, main: isHere ? `It waits for a test version for ${took}.` : `Waited ${took} for a test version.`,
      candidate: train ? `${trainName(train, now)}.` : item.version ? `Version ${shortVersion(item.version)}.` : "", released: item.version ? `Version ${item.version}.` : ""}[key];
    return {key, name, at: first ? time(first.at) : null, minutes, line, isHere, isDone, isFailed: isHere && /\bfailed\b/.test(item.stuck || "")};
  });
}
const MOMENTS = {asked: "Somebody asks for it.", building: "An agent begins to build it.", review: "Another agent reads it.", checks: "Its tests begin.",
  main: "It gets into the program and waits for the next test version.", candidate: "It is in a test version.", released: "Everybody can have it."};
/** A change goes aboard long before anybody can have it: its version is made and tested first. */
function aboard(item, flow, now) {
  const train = flow.candidates.find((entry) => entry.version === item.version), done = time(train?.at);
  if (!train) return MOMENTS.candidate;
  if (!(time(train.published) <= now)) return "It goes into a test version that is still being made.";
  const into = `It goes into the ${trainName(train, now).replace("Test", "test")}`;
  if (train.state === "rejected") return `${into}, which failed its tests.`;
  return train.state === "accepted" && Number.isFinite(done) ? `${into}. It was ready for your Macs ${when(done, now)}.` : `${into}, which is still being tested.`;
}
/** What the film says at a step: the time and what happens then; at the last step how it stands. */
export function momentWords(item, flow, index) {
  const legs = way(item, flow), leg = legs[index], now = flow.now ?? time(flow.as_of);
  if (!leg) return "";
  const words = leg.key === "asked" && item.asked_by === "owner" ? "You ask for it." : leg.key === "candidate" ? aboard(item, flow, now) : MOMENTS[leg.key];
  return `${known(leg.at) ? `${cap(timeOf(leg.at, now))}. ` : ""}${leg.isFailed ? `${cap(item.stuck)}.` : words}`;
}
/** How long the whole way took, or what is still before it. */
export function wholeWords(item, flow) {
  const legs = way(item, flow), begun = legs.slice(1).find((leg) => known(leg.at)), ready = legs[5].at ?? legs[6].at;
  if (!begun || !known(ready)) return outlook(item, flow);
  const slow = legs.slice(1, 5).filter((leg) => known(leg.at)).sort((a, b) => b.minutes - a.minutes)[0], whole = minutesBetween(begun.at, ready);
  return `${span(whole)} from the first work to a test version.${slow && slow.minutes > whole * 0.3 ? ` The longest part: ${slow.name.toLowerCase()}, ${span(slow.minutes)}.` : ""}${item.station === "candidate" ? " Everybody gets it with the next stable version." : ""}`;
}

// What happened since he looked, as a film over the seven numbers

const EVENTS = {asked: "is asked for", building: "is being built", review: "is being reviewed", checks: "is being tested", main: "got into the program", candidate: "goes into a test version", released: "is out for everybody"};
/** Every step a change made after `from`, oldest first. */
export function events(flow, from) {
  return flow.items.flatMap((item) => (item.trail || []).filter((entry) => time(entry.at) > from && time(entry.at) <= time(flow.as_of) && entry.station !== "queue").map((entry) => ({at: time(entry.at), item, key: STEPS[stepOf(entry.station)].key})))
    .sort((a, b) => a.at - b.at);
}
export const eventWords = ({at: moment, item, key}, now) => `${cap(timeOf(moment, now))}. "${nameOf(item)}" ${EVENTS[key]}.`;
/** The seven counts at a moment of the past. */
export function countsAt(flow, moment) { const then = at(flow, moment); return Object.fromEntries(STEPS.map(({key}) => [key, countAt(then, key)])); }
