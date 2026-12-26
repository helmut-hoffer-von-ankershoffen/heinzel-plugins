// The way of a change in six steps, from asked for to on your Macs: how many are at each now, with one line that says
// why, and the way one change took. A seventh, out for everybody, is there only once a stable version has it.
// Plain functions, so the unit tests run them in Node; follow.js and numbers.js draw them.
import {dueWords, minutesBetween, outlook, shortVersion, span, steps, time, timeOf, trainName, when} from "./model.js";

/** `of`: the stations of sm that are one step to a reader; `title`: over its number in the picture; `words`: after the number in a sentence; `name`: on the way of one change. */
export const STEPS = [
  {key: "asked", of: ["asked"], title: "Not begun", words: "not begun", name: "Asked for"},
  {key: "building", of: ["building"], title: "Being built", words: "being built", name: "Being built"},
  {key: "review", of: ["review"], title: "Being reviewed", words: "being reviewed", name: "Reviewed"},
  {key: "checks", of: ["checks", "queue"], title: "Being tested", words: "being tested", name: "Being tested"},
  {key: "main", of: ["main"], title: "Next test version", words: "wait for the next test version", one: "waits for the next test version", name: "In the program"},
  {key: "candidate", of: ["candidate"], title: "On your Macs", words: "on your Macs", name: "On your Macs"},
  {key: "released", of: ["released"], title: "Out for everybody", words: "out for everybody", name: "Out for everybody"},
];
export const KEYS = STEPS.map(({key}) => key);
/** Out for everybody: only what a stable version of hz has. A version of a plugin or of sm is out for the owner's Macs. */
export const isOut = (item, station = item.station) => station === "released" && item.repo === "core";
const keyOf = (item, station = item.station) => (station === "released" && !isOut(item, station) ? "candidate" : STEPS.find(({of}) => of.includes(station)).key);
const nowOf = (flow) => flow.now ?? time(flow.as_of);
/** From when it could be used, as a number; NaN: not yet. It is `ready` of the page, made once for every tab. */
export const readyAt = (item, flow) => { const at = time(item.ready); return at <= nowOf(flow) ? at : NaN; };
const isReady = (item, flow) => Number.isFinite(readyAt(item, flow));
/** Since when what came to the Macs is counted: the time chosen for the page, else what the flow is of. */
const fromOf = (flow) => flow.from ?? time(flow.since);
const known = (value) => value !== null && value !== undefined;
const DECIDED = new Set(["accepted", "rejected"]);
const listWords = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);
/** What a person calls a change: a sentence written for him where there is one, else the builder's title. */
export const nameOf = (item) => item.says || item.title;
/** A sentence begins with a capital; a name such as iOS keeps its own. */
export const cap = (words) => words.replace(/^.(?![A-Z])/, (letter) => letter.toUpperCase());
const bare = (words) => words.toLowerCase().split(/[.\s]+/).filter(Boolean).join(" ");
/** The name of a change that goes on after a part of it is on the Macs: the same words or the same issue came there before. */
export function partName(item, flow) {
  const isSame = (other) => other.key !== item.key && ((item.bead && other.bead === item.bead) || bare(nameOf(other)) === bare(nameOf(item)));
  return flow.items.some((other) => (other.station === "candidate" || other.station === "released") && isSame(other)) ? `Second part: ${nameOf(item)}` : nameOf(item);
}
/** The builder's title below that sentence; empty when it says the same. */
export const builderOf = (item) => (item.says && bare(item.says) !== bare(item.title) ? item.title : "");

/** Where a change is now, as an index of STEPS: aboard a version that is still made or tested, it waits for that one. */
export const stepOf = (item, flow) => KEYS.indexOf(keyOf(item) === "candidate" && !isReady(item, flow) ? "main" : keyOf(item));
/** Begun, but sm sees nobody at it. It knows the agents of this Mac only, so this is no alarm. */
export const isLeft = (item) => item.station === "building" && Boolean(item.is_left);
/** Whether an agent works on a change right now. */
export const isHelped = (item, flow) => flow.workers.some((worker) => worker.kind === "agent" && worker.state === "busy" && worker.doing === item.key);
/** "2 stuck, an agent looks at 1": what does not go on by itself, and whether anybody is on it. */
export function stuckWords(items, flow) {
  const stuck = items.filter((item) => item.stuck), helped = stuck.filter((item) => isHelped(item, flow)).length, all = stuck.length;
  if (!all) return "";
  return `${all} stuck, ${helped === all ? (all === 1 ? "an agent looks at it" : "agents look at them") : helped ? `an agent looks at ${helped}` : `nobody is on ${all === 1 ? "it" : "them"}`}`;
}
/** "4 without an agent on this Mac": begun, and nobody seen at them. */
export const leftWords = (items) => { const count = items.filter(isLeft).length; return count ? `${count} without an agent on this Mac` : ""; };
/** "6 automatic updates, taken in together": a robot opened them, and nobody has to do anything about them yet. */
export const updateWords = (items) => { const count = items.filter((item) => item.is_update).length; return count ? `${count} automatic ${count === 1 ? "update, taken in with others" : "updates, taken in together"}` : ""; };
/** The changes at a step. On your Macs: what came there in the chosen time, not everything that ever did. */
export const here = (flow, key) => flow.items.filter((item) => KEYS[stepOf(item, flow)] === key && (key !== "candidate" || readyAt(item, flow) > fromOf(flow)));
/** How many are at a step; null when nobody told. What a test version holds that is still made or tested waits with the rest. */
export function countAt(flow, key) {
  const count = (id) => flow.stations.find((station) => station.id === id)?.count ?? null;
  if (key === "candidate") return flow.done !== undefined ? flow.done : count("candidate") === null ? null : here(flow, key).length;
  if (key === "released") return count("released") === null ? null : here(flow, key).length;
  if (key !== "main") {
    const found = STEPS.find((step) => step.key === key).of.map(count);
    return found.some((value) => value === null) ? null : found.reduce((a, b) => a + b, 0);
  }
  const named = here(flow, "main").filter((item) => item.station === "candidate").length, held = flow.candidates.filter((train) => !DECIDED.has(train.state)).reduce((sum, train) => sum + (train.holds || []).length, 0);
  return count("main") === null ? null : count("main") + Math.min(count("candidate") ?? 0, Math.max(named, held));
}
/** The flow over the time chosen for the page: from when, how many came to the Macs, and in 7 days also what came before today. */
export function over(flow, page, chosen) {
  const known = new Set(flow.items.map((item) => item.key)), week = chosen === "week" ? page.week : null, done = page.truth.done?.[chosen];
  return {...flow, from: chosen === "week" ? time(week?.since) || time(flow.since) : time(flow.since), items: week ? [...flow.items, ...week.items.filter((item) => !known.has(item.key))] : flow.items, ...(done === undefined ? {} : {done}), ...(page.truth.first?.[chosen]?.what ? {isHeld: true} : {})};
}

/** The step that takes longest over the chosen time. How the whole way did against before stands once, under Speed and quality. */
function longest(doc) {
  const station = doc?.slowest && doc.stations.find((entry) => entry.id === doc.slowest.station), now = station?.median_minutes;
  if (!known(now)) return null;
  return {step: STEPS.find(({of}) => of.includes(station.id)).key, line: `The longest step, about ${span(now)}.`};
}
const named = (items, count) => {
  const shown = items.slice(0, 2).map((item) => `"${nameOf(item)}"`), more = count - shown.length;
  return shown.length ? `In it: ${more > 0 ? `${shown.join(", ")} and ${more} more` : listWords(shown)}.` : "";
};
/** What got in and is no part of hz itself: a plugin and sm come in versions of their own, not in a test version of hz. */
const isOwn = (item) => item.station === "main" && Boolean(item.repo) && item.repo !== "core";
const ownWords = (own) => (own ? `${own} ${own === 1 ? "comes in a version of its own" : "come in versions of their own"}` : "");
/** When the next test version comes, and what is in it. */
function nextLine(page, now, all) {
  const {next} = page.truth, found = here(page.flow, "main"), own = found.filter(isOwn).length, count = Math.max(0, all - own), waiting = found.filter((item) => !isOwn(item));
  if (!count) return `${ownWords(own)}.`;
  return [hzLine(next, waiting, now, count), own ? `${ownWords(own)}.` : ""].filter(Boolean).join(" ");
}
function hzLine(next, waiting, now, count) {
  const aboard = waiting.filter((item) => item.station === "candidate"), after = aboard.length ? count - aboard.length : 0;
  const inIt = `${named(aboard.length ? aboard : waiting, aboard.length || count)}${after > 0 ? ` ${after} more ${after === 1 ? "goes" : "go"} into the one after it.` : ""}`;
  if (!next) return inIt;
  const due = time(next.due);
  const when = !next.began ? `Nobody has begun it yet${known(next.usual_minutes) ? `; from then on it takes about ${span(next.usual_minutes)}` : ""}.`
    : !Number.isFinite(due) ? `It is being made for ${span(minutesBetween(time(next.began), now))}.` : `It is ready ${dueWords(next, now)}.`;
  return [when, inIt].filter(Boolean).join(" ");
}
/** The order of versions: 1.5.0rc9 before 1.5.0rc10, both before 1.5.0. */
const rank = (version) => { const found = /^(\d+)\.(\d+)\.(\d+)(?:rc(\d+))?$/.exec(version || ""); return found && [...found.slice(1, 4), found[4] ?? Infinity].map(Number); };
const isFrom = (version, other) => { const [a, b] = [rank(version), rank(other)], at = a && b ? a.findIndex((part, index) => part !== b[index]) : -1; return at < 0 || a[at] > b[at]; };
/** For each Mac whether it has the newest test version that passed: true, false, or null where sm has not looked since. */
export function having({flow, today}) {
  const ready = flow.candidates.filter((train) => train.state === "accepted").sort((a, b) => time(b.at) - time(a.at))[0];
  return !ready ? [] : (today?.macs || []).filter((mac) => rank(mac.version)).map((mac) => ({name: mac.name, updates: mac.updates ?? null, isStable: mac.channel === "stable", has: isFrom(mac.version, ready.version) ? true : mac.channel === "stable" || time(mac.at) > time(ready.at) ? false : null}));
}
/** On how many Macs all of it is, in a few words; empty when it is on each, or when sm has seen it on none yet. */
function onMacs(page) {
  const macs = having(page), many = macs.filter((mac) => mac.has).length;
  return !many || many === macs.length ? "" : `all ${macs.some((mac) => mac.has === null) ? "seen " : ""}on ${many} of your ${macs.length} Macs`;
}
/** What a Mac that sm does not reach has, as far as that is known: the end of the sentence about it. */
export function awayWords(page, name) {
  const mac = having(page).find((one) => one.name.toLowerCase() === name.toLowerCase());
  if (!mac) return "";
  if (mac.has) return "it has the newest version";
  if (mac.isStable) return "it gets stable versions only";
  if (mac.updates) return "it gets the newest version when it wakes";
  return mac.has === null ? "nobody knows whether it has the newest version" : "it does not have the newest version";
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

const overWords = (chosen) => (chosen === "week" ? "in the last 7 days" : "in the last 24 hours");
/** The numbers of the steps: `{key, count, words, line}`. They say how it is now; the last one counts what came in the chosen time. */
export function numbers(page, chosen, now) {
  const {flow} = page, slow = longest(chosen === "week" ? page.week : flow), built = new Set(here(flow, "building").map((item) => item.key)), agents = flow.workers.filter((worker) => worker.kind === "agent" && worker.state === "busy" && built.has(worker.doing)).length;
  return stepsOf(flow).map(({key, words, one}) => {
    const count = countAt(flow, key), lines = [], stuck = key === "asked" ? "" : stuckWords(here(flow, key), flow), add = (...found) => lines.push(...found.filter(Boolean));
    if (key === "asked") add(count ? `Nobody has begun ${count === 1 ? "it" : "them"} yet.` : "");
    if (stuck) add(`${stuck}.`);
    if (leftWords(here(flow, key))) add(`${leftWords(here(flow, key))}.`);
    if (slow?.step === key) add(slow.line);
    if (key === "building") add(agents ? `${agents === 1 ? "An agent works" : `${agents} agents work`} on ${agents === 1 ? "one of them" : "them"}.` : "");
    if (updateWords(here(flow, key))) add(`${updateWords(here(flow, key))}.`);
    if (key === "review" && !(count && here(flow, key).every((item) => item.is_update))) add(count ? "Another agent reads them before they are tested." : "Nothing waits there.");
    if (key === "checks") add(crew(flow));
    if (key === "main") add(count ? nextLine(page, now, count) : "Every change that got in is on your Macs.", failure(page, now).line);
    if (key === "candidate") {
      const {old} = behind(page), {good} = failure(page, now);
      add(count === null ? `${cap(overWords(chosen))}: not there yet.` : `${cap(overWords(chosen))}.`, old.length ? `${listWords(old)} ${old.length === 1 ? "gets" : "get"} ${good ? "the last good one" : "the newest one"} with ${old.length === 1 ? "its" : "their"} next update.` : "",
        count ? "These are test versions for your own Macs. Everybody else gets them with the next stable version, and nobody has set a day for it." : "");
    }
    return {key, count, words: count === 1 && one ? one : words, line: lines.join(" ")};
  });
}

/** The steps a flow has: the last one only when something is out for everybody. */
export const stepsOf = (flow) => STEPS.filter(({key}) => key !== "released" || flow.items.some((item) => isOut(item)));
/** The flow as the picture shows it: the steps in place of sm's stations, every change at the step that counts it. */
export function seven(flow) {
  const at = new Map(KEYS.flatMap((key) => here(flow, key).map((item) => [item.key, key])));
  return {...flow, items: flow.items.filter((item) => at.has(item.key)).map((item) => ({...item, station: at.get(item.key)})), stations: stepsOf(flow).map(({key, title, of}) => ({id: key, title, count: countAt(flow, key), isLeast: flow.stations.some((station) => of.includes(station.id) && station.isLeast)}))};
}
/** Under each number of the picture: why it is so, in a few words; `isWarning`: it does not go on by itself; `isBad`: nothing gets past here. */
export function notes(page, chosen, now) {
  const {flow, truth} = page, doc = chosen === "week" ? page.week || flow : flow, slow = longest(doc)?.step, due = dueWords(truth.next, now);
  return Object.fromEntries(stepsOf(flow).map(({key}) => {
    const items = here(flow, key), count = countAt(flow, key), stuck = key === "asked" ? "" : stuckWords(items, flow), station = doc.stations.find((entry) => entry.id === key), found = [];
    const add = (words, isWarning = false, isBad = false) => found.push({words, isWarning, ...(isBad ? {isBad} : {})});
    if (key === "checks" && flow.isHeld) add(count ? `${count === 1 ? "it stands" : "they stand"} still: nothing gets in` : "nothing gets in", false, true);
    if (stuck) add(stuck, true); // why stands in the panel of the step
    for (const words of [leftWords(items), updateWords(items)]) if (words) add(words);
    if (key === "checks" && flow.isHeld) return [key, found]; // how long it usually takes is no news now
    if (slow === key) add(`takes longest: about ${span(station.median_minutes)}`);
    else if ((key === "building" || key === "checks") && known(station?.median_minutes)) add(`usually ${span(station.median_minutes)}`);
    if (key === "review" && !(count && items.every((item) => item.is_update))) add(count ? "another agent reads them" : "nothing waits");
    const own = key === "main" ? items.filter(isOwn).length : 0;
    if (own && own === count) { add(count === 1 ? "in a version of its own" : "in versions of their own"); return [key, found]; }
    if (key === "main" && truth.next?.began) { const inIt = items.filter((item) => item.station === "candidate" && item.version === truth.next.version).length; if (inIt && count - own > inIt) { add(`${inIt} ${inIt === 1 ? "is" : "are"} in it${due ? `, ready ${due}` : ", it is being made"}`); add(`${count - own - inIt} for the one after`); return [key, found]; } }
    if (key === "main") add(!truth.next ? "nothing waits for one" : !truth.next.began ? "nobody has begun it yet" : due ? `${flow.isHeld ? "begun before, " : ""}ready ${due}` : "is being made");
    if (key === "candidate") { add(overWords(chosen)); if (count && onMacs(page)) add(onMacs(page)); }
    if (key === "released") add("with the stable version");
    return [key, found];
  }));
}

// The way of one change

/** The steps of one change: when it came there, how long it stayed, in one line; `isHere`: where it is now. It is on your Macs from when it could be used. */
export function way(item, flow) {
  const trail = item.trail?.length ? item.trail : [{station: item.station, at: item.since}], stays = steps({...item, trail}, flow), now = nowOf(flow);
  const last = stepOf(item, flow), train = flow.candidates.find((entry) => entry.version === item.version);
  return STEPS.filter(({key}) => key !== "released" || isOut(item)).map(({key, name}, index) => {
    const isOf = (station) => keyOf(item, station) === key, first = trail.find((entry) => isOf(entry.station)), rows = stays.filter((row) => isOf(row.station));
    const minutes = rows.reduce((sum, row) => sum + row.minutes, 0), rounds = Math.max(0, ...rows.map((row) => row.visits));
    const took = span(minutes) + (rounds > 1 ? ` in ${rounds} rounds` : ""), isHere = index === last, isDone = index < last;
    const line = !first ? "" : {
      asked: item.asked_by === "owner" ? "You asked for it." : item.asked_by === "agent" ? "An agent asked for it." : "",
      building: isHere ? `For ${took} so far.` : `Built in ${took}.`, review: isHere ? `For ${took} so far.` : `Read by another agent in ${took}.`,
      checks: isHere ? `For ${took} so far.` : `Tested in ${took}.`, main: isHere ? aboard(item, flow) || `It waits for a test version for ${took}.` : `Waited ${took} for a test version.`,
      candidate: train ? `${trainName(train, now)}.` : item.version ? `Version ${shortVersion(item.version)}.` : "", released: item.version ? `Version ${item.version}.` : ""}[key];
    const at = key === "candidate" ? readyAt(item, flow) : time(first?.at);
    return {key, name, at: first && Number.isFinite(at) ? at : null, minutes, line, isHere, isDone, isFailed: isHere && /\bfailed\b/.test(item.stuck || "")};
  });
}
const MOMENTS = {asked: "Somebody asks for it.", building: "An agent begins to build it.", review: "Another agent reads it.", checks: "Its tests begin.",
  main: "It gets into the program and waits for the next test version.", candidate: "It can be used on your Macs.", released: "Everybody can have it."};
/** Where a change is that is in a version nobody can use yet: that one is made and tested first. Empty when it is in none. */
function aboard(item, flow) {
  const train = item.station === "candidate" ? flow.candidates.find((entry) => entry.version === item.version) : null, now = nowOf(flow);
  if (!train || train.state === "accepted") return "";
  if (!(time(train.published) <= now)) return "It is in a test version that is still being made.";
  return `It is in the ${trainName(train, now).replace("Test", "test")}, which ${train.state === "rejected" ? "failed its tests; it goes into the next one" : "is still being tested"}.`;
}
/** What the film says at a step: the time and what happens then; at the last step how it stands. */
export function momentWords(item, flow, index) {
  const legs = way(item, flow), leg = legs[index], now = flow.now ?? time(flow.as_of);
  if (!leg) return "";
  const train = leg.key === "candidate" && flow.candidates.find((entry) => entry.version === item.version && entry.state === "accepted");
  const words = leg.key === "asked" && item.asked_by === "owner" ? "You ask for it." : train ? `The ${trainName(train, now).replace("Test", "test")} passed its tests: it can be used on your Macs.` : (leg.key === "main" && leg.isHere && aboard(item, flow)) || MOMENTS[leg.key];
  return `${known(leg.at) ? `${cap(timeOf(leg.at, now))}. ` : ""}${leg.isFailed ? `${cap(item.stuck)}.` : words}`;
}
/** How long the whole way took, or what is still before it. */
export function wholeWords(item, flow) {
  const legs = way(item, flow), begun = legs.slice(1).find((leg) => known(leg.at)), ready = legs[5].at;
  if (!begun || !known(ready)) return outlook(item, flow);
  const slow = legs.slice(1, 5).filter((leg) => known(leg.at)).sort((a, b) => b.minutes - a.minutes)[0], whole = minutesBetween(begun.at, ready);
  return `${span(whole)} from the first work to your Macs.${slow && slow.minutes > whole * 0.3 ? ` The longest part: ${slow.name.toLowerCase()}, ${span(slow.minutes)}.` : ""}`;
}

// What happened, while the past plays

const EVENTS = {asked: "is asked for", building: "is being built", review: "is being reviewed", checks: "is being tested", main: "got into the program", candidate: "goes into a test version", usable: "can be used on your Macs", released: "is out for everybody"};
/** The last step any change made up to a moment; null when none did. */
export function lastEvent(flow, moment) {
  let found = null;
  for (const item of flow.items) for (const entry of item.trail || []) {
    const at = time(entry.at);
    if (at <= moment && at > time(flow.since) && entry.station !== "queue" && (!found || at > found.at)) found = {at, item, key: entry.station === "released" && !isOut(item, entry.station) ? "usable" : keyOf(item, entry.station)};
  }
  return found;
}
export const eventWords = ({at: moment, item, key}, now) => `${cap(timeOf(moment, now))}. "${nameOf(item)}" ${EVENTS[key]}.`;
