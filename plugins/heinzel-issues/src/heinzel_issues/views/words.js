// The board in plain functions: the sentence at the top, the line under each title, the filters. No React, no DOM, so
// the unit tests run them in Node. What is not known is left out, never guessed.
export const KINDS = {bug: "Bug", wish: "Wish", chore: "Chore"};
export const GROUPS = {
  now: {title: "Now", line: "Being worked on", empty: "Nobody works on anything right now.", unknown: "hz cannot see here who is working."},
  next: {title: "Next", line: "Waiting in line", empty: "Nothing waits."},
  done: {title: "Done", line: "The last 14 days", empty: "Nothing got done in the last 14 days."},
};
/** The stations sm knows on the way to a release, in their order. */
export const WAY = ["asked", "building", "review", "checks", "queue", "main", "candidate", "released"];
const HERE = {building: "being built", review: "in review", checks: "in the checks", queue: "waiting to go into the code"};
const MINUTE = 60_000;

const EMPTY = {body: "", along: {}, waits_for: [], pictures: [], files: [], trail: [], notes: [], labels: [], acts: [], outcome: "", reopened: []};
/** A report as the page uses it: the server leaves out what is empty, so hundreds of them stay light. */
export const whole = (item) => ({...EMPTY, ...item});

export const time = (stamp) => (stamp ? Date.parse(stamp) : NaN);
export const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

/** A place in the line: "1st", "12th", "23rd". */
export function ordinal(place) {
  const last = place % 100 > 10 && place % 100 < 14 ? 0 : place % 10;
  return `${place}${(["0th", "1st", "2nd", "3rd"][last] || "4th").slice(1)}`;
}

const HEADING = 200;
/** What was asked, each word once: a title often is the beginning of the text, whole or cut. The sentence it comes from
 * is the heading then, and the text goes on after it. */
export function once({title, body}) {
  const stem = title.replace(/[.…\s]+$/, "");
  if (!stem || !body.startsWith(stem) || /^[\p{L}\p{N}]/u.test(body.slice(stem.length)) && !title.endsWith("…")) return {heading: title, text: body};
  const stop = /(?<=[.!?])\s|\n|$/g;
  stop.lastIndex = stem.length;
  const end = stop.exec(body).index, sentence = body.slice(0, end);
  if (sentence.length > HEADING) return {heading: title, text: `… ${body.slice(stem.length).trim()}`};
  return {heading: sentence.replace(/\.$/, ""), text: body.slice(end).trim()};
}

/** Minutes as a person says them: "41 min", "2 h 10 min", "3 days". */
export function span(minutes) {
  if (!Number.isFinite(minutes)) return "";
  const whole = Math.round(Math.max(0, minutes));
  if (whole < 1) return "under 1 min";
  if (whole < 100) return `${whole} min`;
  if (whole < 48 * 60) {
    const rest = whole % 60;
    return rest && whole < 10 * 60 ? `${Math.floor(whole / 60)} h ${rest} min` : `${Math.round(whole / 60)} h`;
  }
  return `${Math.round(whole / 1440)} days`;
}

const hourOf = new Intl.DateTimeFormat("en-GB", {hour: "2-digit", minute: "2-digit"});
const weekday = new Intl.DateTimeFormat("en-GB", {weekday: "long"});
const dayMonth = new Intl.DateTimeFormat("en-GB", {day: "numeric", month: "long"});
const midnight = (moment) => new Date(moment).setHours(0, 0, 0, 0);
export const clock = (moment) => hourOf.format(moment);

/** "today at 14:10", "yesterday at 21:40", "on Tuesday", "on 3 March": in the reader's own time zone. */
export function when(moment, now) {
  if (!Number.isFinite(moment)) return "";
  const days = Math.round((midnight(now) - midnight(moment)) / 86_400_000);
  if (days <= 0) return `today at ${clock(moment)}`;
  if (days === 1) return `yesterday at ${clock(moment)}`;
  return days < 7 ? `on ${weekday.format(moment)}` : `on ${dayMonth.format(moment)}`;
}

/** A number stays on one line with its unit, "Release candidate" words with theirs. */
export const tie = (words) => words.replace(/(\d) (?=(min|h|days?)\b)/g, "$1\u00a0").replace(/(\d\u00a0h) (?=\d)/g, "$1\u00a0");

/** A title inside a sentence stands in quotation marks, so one sees where it ends. */
export const quote = (title) => `“${title}”`;

/** A name as it is said: what quotes something itself ("Button “Add”") gets no second pair of quotes. */
export const named = (name) => (/[“”"]/.test(name) ? name : quote(name));

/** Who works on it, in two words and a place: "Builder on Pro". */
export const who = (worker) => (worker ? `${worker.title}${worker.place ? ` on ${worker.place}` : ""}` : "");

/** Where something that got done can be had: words, and whether this Heinzel has it; null when nobody said. */
export function where(item) {
  if (item.where === "not_planned") return {words: "Not planned", tone: "quiet"};
  if (item.where === "main") return {words: "Finished, in no version yet", tone: "wait"};
  if (!item.version) return null;
  const words = item.where === "released" ? `Released in ${item.version}` : `In ${item.version}`;
  if (!item.is_here) return {words, tone: "ok"};
  return item.is_here === "yes" ? {words, more: "on this Mac", tone: "ok"} : {words, more: "not on this Mac yet", tone: "wait"};
}

/** The line under a title. */
export function line(item, now) {
  if (item.group === "now") {
    const stood = span((now - time(item.since)) / MINUTE), station = HERE[item.station];
    const spot = station ? `${station}${stood ? ` for ${stood}` : ""}` : stood ? `since ${when(time(item.since), now).replace(/^on /, "").replace(/^today at /, "")}` : "";
    const person = who(item.worker);
    if (person) return `${person}${spot ? `, ${spot}` : ""}`;
    return station ? spot[0].toUpperCase() + spot.slice(1) : spot ? `Being worked on ${spot}` : "Being worked on";
  }
  if (item.group === "next") {
    if (item.waits_for.length) return `Waits for ${quote(item.waits_for[0])}${item.waits_for.length > 1 ? ` and ${item.waits_for.length - 1} more` : ""}`;
    if (item.status === "deferred") return "Set aside for now";
    return `${ordinal(item.place)} in line, ${item.is_yours ? (isFromHere(item) ? "you suggested it" : "you asked") : "asked for"} ${when(time(item.asked_at), now)}`;
  }
  return where(item) ? "" : `Done ${when(time(item.since), now)}`;
}

/** Whether it was suggested in Heinzel itself: the label core gives it. */
const isFromHere = (item) => item.labels.includes("from-hz");
const HOLDS = {yours: (item) => item.is_yours, bugs: (item) => item.kind === "bug", wishes: (item) => item.kind === "wish"};
/** Whether a report passes the filter and every word of the search: title, text, id or version. */
export function matches(item, filter = "all", search = "") {
  if (HOLDS[filter] && !HOLDS[filter](item)) return false;
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const text = [item.title, item.body, item.id, item.version, item.pull_request ? `#${item.pull_request}` : ""].join(" ").toLowerCase();
  return words.every((word) => text.includes(word));
}

/** His own first, then the rest, each in the order it came. */
export const mineFirst = (items) => [...items.filter((item) => item.is_yours), ...items.filter((item) => !item.is_yours)];

const WEEK = 7 * 24 * 60 * MINUTE;
const LISTS = {
  now: (item) => item.group === "now",
  next: (item) => item.group === "next",
  done: (item) => item.group === "done",
  stuck: (item) => item.group === "now" && Boolean(item.stuck),
  yours: (item, now) => item.group === "done" && item.is_yours && item.where !== "not_planned" && now - time(item.since) < WEEK,
  refused: (item) => Boolean(item.refused),
};
export const TITLES = {now: "Now", next: "Next", done: "Done", stuck: "Stuck", yours: "Yours, done", refused: "Not saved"};
export const listed = (items, key, now) => (LISTS[key] ? items.filter((item) => LISTS[key](item, now)) : []);
/** The group in which the row stands that an open report or list belongs to; what is not known yet comes in under Next. */
export const groupOf = ({id, list}, items) => (id ? items.find((item) => item.id === id)?.group : {stuck: "now", yours: "done"}[list] || (GROUPS[list] && list)) || "next";

/** How it goes in one sentence: parts `{words, opens, rest}`, some of which open what they count. That nobody works is
 * only said when it is known (`isKnown`: sm says who works on what). What got done for the reader stands after it: it is
 * no news, and a notice has told it. */
export function headline(items, isKnown, moment) {
  const count = (key) => listed(items, key, moment).length, parts = [];
  const now = count("now"), stuck = count("stuck"), next = count("next"), yours = count("yours"), done = count("done");
  if (now) parts.push({words: plural(now, "issue"), opens: "now", rest: ` ${now === 1 ? "is" : "are"} being worked on`});
  else if (isKnown) parts.push({words: "Nobody works on an issue right now", rest: ""});
  if (stuck) parts.push({words: String(stuck), opens: "stuck", rest: ` of them ${stuck === 1 ? "is" : "are"} stuck`});
  const counted = (number) => (parts.length ? String(number) : plural(number, "issue"));
  if (next) parts.push({words: counted(next), opens: "next", rest: ` ${next === 1 ? "waits" : "wait"}`});
  if (done && !yours) parts.push({words: counted(done), opens: "done", rest: ` ${done === 1 ? "is" : "are"} done`});
  return parts.length ? parts : [{words: "Nothing waits", rest: ""}];
}

/** Places near enough to the front to be told as a number; further back the number only sounds like never. */
const NEAR = 10;
const DAY = 24 * 60;

/** How soon suggestions are usually begun, from the median of the last month in minutes: the words and the minutes they
 * cover; null when nobody knows, or when it takes so long that saying it would not help. */
export function usually(minutes) {
  if (!Number.isFinite(minutes)) return null;
  if (minutes <= 60) return {words: "within an hour", most: 60};
  if (minutes <= 6 * 60) return {words: "within a few hours", most: 6 * 60};
  if (minutes <= DAY) return {words: "within a day", most: DAY};
  const days = Math.ceil(minutes / DAY);
  return days <= 14 ? {words: `within ${days} days`, most: days * DAY} : null;
}

/** Where one that can begin stands, in the same line the top of the page counts (`total`). */
function turn(item, total) {
  if (item.place === 1) return "It is next in line.";
  if (!total) return `It is ${ordinal(item.place)} in line.`;
  return item.place <= NEAR ? `It is ${ordinal(item.place)} of the ${total} that wait.` : `It is one of the ${total} that wait.`;
}

/** What happened to a report, told: who asked and when, and who has it or that nobody has it yet. `line` says how many
 * wait (`total`) and in how many minutes suggestions are usually begun (`begins`). */
export function story(item, now, isKnown, {total = 0, begins = null} = {}) {
  const how = isFromHere(item) ? ["You suggested this in Heinzel", "Suggested in Heinzel"] : ["You asked for this", "Asked for"];
  const asked = `${how[item.is_yours ? 0 : 1]} ${when(time(item.asked_at), now)}.`;
  if (item.group === "next") {
    const free = isKnown ? "Nobody has it yet." : "As far as Heinzel can see, nobody has it yet.";
    if (item.waits_for.length) return `${asked} ${free} It waits for ${item.waits_for.map(quote).join(" and ")}.`;
    if (item.status === "deferred") return `${asked} ${free} It is set aside for now.`;
    const usual = isFromHere(item) ? usually(begins) : null;
    const isStillUsual = usual && (now - time(item.asked_at)) / MINUTE <= usual.most; // else it would read as a broken promise
    return `${asked} ${free} ${turn(item, total)}${isStillUsual ? ` Suggestions are usually begun ${usual.words}.` : ""}`;
  }
  if (item.group === "now") {
    const person = who(item.worker), stood = span((now - time(item.since)) / MINUTE), station = HERE[item.station];
    const spot = station ? `${station}${stood ? ` for ${stood}` : ""}` : "";
    if (person) return `${asked} ${person} works on it${spot ? `, now ${spot}` : ""}.`;
    const since = spot ? `It is ${spot}.` : `Work began ${when(time(item.since), now) || "at an unknown time"}.`;
    return `${asked} ${since} Who has it cannot be seen here.`;
  }
  const place = where(item);
  if (item.where === "not_planned") return `${asked} It was closed ${when(time(item.since), now)}.`;
  return `${asked} Done ${when(time(item.since), now)}.${place ? ` ${place.words}${place.more ? `, ${place.more}` : ""}.` : ""}`;
}

const PASSED = {building: "Work began", review: "Review began", checks: "Went into the checks", queue: "Waited to go into the code", main: "Added to the code"};
/** What was done, or why not, under its heading: the sentence of whoever closed it; null while nobody said. */
export const outcome = (item) => (item.outcome ? {heading: item.where === "not_planned" ? "Why it was closed" : "What was done", words: item.outcome.replace(/(?<![.!?…])$/, ".")} : null);

/** Its way in plain words, oldest first: what sm wrote down, else what the tracker knows. That it was done once stays
 * after somebody opened it again. */
export function history(item) {
  const place = where(item), steps = [], sent = item.is_yours || isFromHere(item) ? "Sent" : "Asked";
  if (item.trail.length) for (const {station, at} of item.trail) steps.push({words: PASSED[station] || (station === "asked" ? sent : station === "candidate" ? `In ${item.version || "a release candidate"}` : `Released${item.version ? ` in ${item.version}` : ""}`), at});
  else {
    steps.push({words: sent, at: item.asked_at});
    if (item.began_at) steps.push({words: "Work began", at: item.began_at});
    if (item.group === "done") steps.push({words: item.where === "not_planned" ? "Not needed any more" : "Done", at: item.since});
  }
  for (const again of item.reopened) {
    steps.push({words: `${again.is_dropped ? "Closed" : "Done"}${again.outcome ? `: ${again.outcome}` : ""}`, at: again.done_at, before: again.at});
    steps.push({words: `Opened again${again.is_by_you ? " by you" : ""}`, at: again.at});
  }
  steps.sort((one, other) => time(one.at || one.before) - time(other.at || other.before));
  if (item.group === "done" && item.version && !item.trail.some(({station}) => station === "candidate" || station === "released")) steps.push({words: place.words, at: null});
  return steps;
}

/** What has words that are nowhere else once it is put away. */
export const GONE = {create: "This report", note: "This note"};
const ASKED_FOR = {create: "This report", note: "The note", first: "“Do this next”", drop: "“Not needed any more”", reopen: "“Open again”"};
/** A change the tracker did not take, said: what it was, that nothing changed, and why. */
export function notTaken(refused) {
  const why = (refused.problem || "").replace(/[.\s]+$/, "");
  return `${ASKED_FOR[refused.what] || "The change"} ${refused.what === "create" ? "is only on this Mac" : "was not saved"}${why ? `: ${why}` : ""}.`;
}

/** A change that waits for a tracker that is not there: what it is, for which report, and its words. */
export function leftWords({what, item, title = "", text = ""}) {
  if (what !== "create") return {heading: what === "note" ? `Note to ${item}` : `${ASKED_FOR[what]} for ${item}`, text};
  const said = once({title, body: text});
  return {heading: `New report: ${quote(said.heading)}`, text: said.text};
}

/** What is still on its way to the tracker, in one sentence; empty when nothing is. */
export const onTheWay = (count) => (count ? `${plural(count, "change")} kept on this Mac, ${count === 1 ? "goes" : "go"} to the tracker as soon as it answers.` : "");
export const KEPT = "Kept on this Mac, goes to the tracker as soon as it answers.";

/** The line for what the tracker refused; `words` open the reports it is about. */
export const notSaved = (count) => (count ? {words: plural(count, "change"), rest: ` ${count === 1 ? "was" : "were"} not saved.`} : null);
