// Pull requests in plain functions: how many wait to get in and who has to move, why each one waits, whether the
// program passes its tests, and what got in within a day. No React, no DOM, so the unit tests run them in Node. The input is the `queue-page` operation; unknown is null.
import {itWords, minutesBetween, plural, span, time, when} from "../flow/model.js";

const known = (value) => value !== null && value !== undefined;
const HOUR = 3_600_000;
export const waiting = (pulls) => pulls.filter((pull) => pull.place === "queue");
/** What somebody has to work on now; what was queued days ago is counted apart. */
export const toWorkOn = (pulls) => pulls.filter((pull) => pull.place === "work" && !pull.is_idle);
export const idle = (pulls) => pulls.filter((pull) => pull.place === "work" && pull.is_idle);
const MOVES = new Set(["queue", "checks", "unknown"]); // it goes on without anybody
export const isStuck = (pull) => !pull.is_idle && !MOVES.has(pull.who);
/** What a reader calls it: the title of its change, else its number. */
export const titleOf = (pull, flow) => pull.title || flow?.items.find((item) => item.key === pull.item)?.title || pull.name;

/** Whether it goes on, but slower than half of them do: three times the usual time, and at least half an hour. */
export const isSlow = (pull, usual) => !isStuck(pull) && !pull.is_idle && known(pull.waited_minutes) && known(usual) && pull.waited_minutes >= Math.max(30, usual * 3);
const capital = (words) => words.replace(/^./, (letter) => letter.toUpperCase());

/** How many wait to get in and how many of them need somebody, then what keeps the others. */
export function headline({pulls, main, truth}) {
  const parts = [], add = (words, opens = null, rest = "") => parts.push({words: parts.length ? words : capital(words), opens, rest});
  const isRed = main?.state === "red", behind = pulls.filter((pull) => pull.who === "main"), isHeld = Boolean(main?.held) || pulls.some((pull) => pull.who === "freeze");
  const {all, needs, left = 0} = truth.waiting || {all: pulls.length, needs: toWorkOn(pulls).length, left: idle(pulls).length}, usual = truth.to_main_minutes;
  if (isRed || behind.length) add("the program", {type: "main", key: "main"}, isRed ? " does not pass its tests" : " has to be tested again first");
  if (isHeld) add("nothing gets in now", {type: "main", key: "main"});
  if (all) add(plural(all, "change"), {type: "pulls", key: "all"}, all === 1 ? " waits to get in" : " wait to get in");
  else add("nothing waits to get in");
  if (needs) add(`${needs} of them ${needs === 1 ? "needs" : "need"} somebody`, {type: "pulls", key: "work"});
  else if (all > left && !isRed && !isHeld) add("nobody has to do anything");
  if (left) add(`${left} left for days`, {type: "pulls", key: "left"});
  const mac = isHeld ? [] : pulls.filter((pull) => pull.who === "mac"), slow = isHeld ? [] : pulls.filter((pull) => isSlow(pull, usual));
  if (mac.length) add(`${mac.length} ${mac.length === 1 ? "waits" : "wait"} for a Mac`, {type: "pulls", key: "mac"});
  if (slow.length) add(String(slow.length), {type: "pulls", key: "slow"}, slow.length === 1 ? " takes longer than usual" : " take longer than usual");
  if (!main || main.state === "unknown") add("nobody can say whether the program passes its tests");
  return parts;
}
export const sentence = (page) => `${headline(page).map((part) => part.words + part.rest).join(", ")}.`;
/** The changes behind a number of the sentence, or at a stop of the line. */
export function listed(pulls, key, usual) {
  if (key === "all") return {title: "Waiting to get in", found: pulls};
  if (key === "queue") return {title: "They go on by themselves, first to last", found: waiting(pulls)};
  if (key === "work") return {title: "They need somebody", found: toWorkOn(pulls)};
  if (key === "left") return {title: "Left for days", found: idle(pulls)};
  if (key === "slow") return {title: "Slower than usual", found: pulls.filter((pull) => isSlow(pull, usual))};
  return {title: "Waiting for a Mac", found: pulls.filter((pull) => pull.who === key)};
}

const later = (pull, now) => (pull.expected && time(pull.expected) > now ? time(pull.expected) : null);
const queued = (pull) => (pull.is_idle && known(pull.queued_days) ? `queued ${plural(pull.queued_days, "day")} ago` : "");
/** The line under a title: its number, why it waits and how long, and when it is expected on main. */
export function says(pull, now, isTitled = true) {
  const due = later(pull, now), before = known(pull.before) ? (pull.before ? `${plural(pull.before, "job")} before it` : "it is next") : "";
  const long = pull.is_idle || !known(pull.waited_minutes) ? "" : `${pull.is_green ? "green " : ""}for ${span(pull.waited_minutes)}`;
  return [isTitled ? pull.name : "", pull.says, before, long, queued(pull), due !== null ? `gets in about ${when(due, now).replace("today at ", "")}` : ""].filter(Boolean).join(", ");
}
const MOVE = {builder: "Somebody has to work on it.", review: "Somebody has to review it.", main: "It goes on when the program passes its tests again.", freeze: "It goes on by itself when the hold ends.", mac: "Nobody has to do anything: it goes on when a Mac is free.", queue: "Nobody has to do anything.", checks: "Nobody has to do anything while its tests run."};
const some = (words) => (words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`);
/** The story of a pull request in sentences, with who has to move; its change adds its own. */
export function story(pull, pulls, macs, now) {
  const queue = waiting(pulls), place = queue.findIndex((entry) => entry.key === pull.key) + 1, due = later(pull, now), long = known(pull.waited_minutes) ? span(pull.waited_minutes) : "";
  const lines = [place ? `${pull.name} is number ${place} of the ${queue.length} that get in by themselves.` : `${pull.name} needs somebody before it can get in.`];
  const why = itWords(pull.says) === pull.says ? `It ${pull.says}` : capital(pull.says);
  if (pull.says && pull.says !== "needs work") lines.push(`${why}${long && !pull.is_green ? `, for ${long} now` : ""}.`);
  if (long && pull.is_green) lines.push(`Its own tests have been fine for ${long}.`);
  if (known(pull.before)) lines.push(pull.before ? `${plural(pull.before, "job")} ${pull.before === 1 ? "is" : "are"} before it.` : "It is next.");
  if (pull.who === "mac" && macs.length) lines.push(`The Macs work for ${some(macs)} now.`);
  if (queued(pull)) lines.push(`It was ${queued(pull)}.`);
  if (MOVE[pull.who]) lines.push(MOVE[pull.who]);
  if (due !== null) lines.push(`It should be in ${when(due, now)}.`);
  return lines;
}

/** Title and note of the program as it is now, with all that got in (the branch main). */
export function mainSays(main) {
  if (!main || main.state === "unknown") return {title: "Not known", note: "its tests could not be read"};
  const failed = main.failing.length, first = main.failing.slice(0, 2).join(" and ");
  if (main.state === "red") return {title: "Does not pass its tests", note: failed ? `${first}${failed > 2 ? ` and ${failed - 2} more` : ""} failed` : "some failed"};
  if (main.state === "running") return {title: "Being tested", note: {green: "the last test passed", red: "the last test failed"}[main.before] || ""};
  return {title: "Passes all its tests", note: ""};
}
export function mainStory(main) {
  const {title, note} = mainSays(main);
  const lines = ["This is the program with every change that got in; the branch is called main.", {green: "It passes all its tests.", red: `It does not pass its tests: ${note}. Until it is repaired, only the repair can get in.`, running: `It is being tested${note ? `; ${note}` : ""}.`}[main?.state] || "Nobody can say whether it passes its tests: sm could not read them."];
  if (main?.held) lines.push(`Nothing gets in now: ${main.held}.`);
  return lines;
}

// What got in within a day

/** The hours of the picture of a day: the one that runs now, and 24 before it. */
export const DAY = 25;
/** One column per hour, the last one still open: `{at, from, count, items}`; count is null when nobody counted. The
    first of a day begins 24 hours ago, not at the full hour, so that a day is a day; sm's count of that hour is too much. */
export function columns(flow, hours) {
  const last = Math.floor(flow.now / HOUR) * HOUR, since = flow.now - 24 * HOUR, counted = new Map(flow.hours.map((hour) => [time(hour.at), hour.merged]));
  const merged = flow.items.map((item) => ({item, at: time((item.trail || []).filter((step) => step.station === "main").pop()?.at)})).filter((entry) => Number.isFinite(entry.at)).sort((a, b) => a.at - b.at);
  return Array.from({length: hours}, (_, index) => {
    const start = last - (hours - 1 - index) * HOUR, from = Math.max(start, since), items = merged.filter((entry) => entry.at >= from && entry.at < start + HOUR), said = from === start || !counted.get(start) ? counted.get(start) : null;
    return {at: start, from, items, count: known(said) || items.length ? Math.max(said || 0, items.length) : null};
  });
}
/** Beside what got in: how many of them came to the Macs, the sum every other tab names. A test version stands between the two. */
export const cameWords = (truth, chosen) => (known(truth.done?.[chosen]) ? `, ${truth.done[chosen]} came to your Macs` : "");
export const total = (found) => found.reduce((sum, column) => sum + (column.count || 0), 0);
/** "3 got in today between 09:00 and 10:00". */
export function hourWords(column, now) {
  const start = when(column.from, now).replace(" at ", " between "), end = when(column.at + HOUR, now).split(" at ").pop();
  return `${column.count === null ? "Nobody counted" : column.count ? `${column.count} got in` : "Nothing got in"} ${column.at + HOUR > now ? when(column.at, now).replace(" at ", " since ") : `${start} and ${end}`}`;
}
/** What a day looks like as a rule; what is not known is left out. */
export function averages(found, usual) {
  const lines = [], most = [...found].sort((a, b) => (b.count || 0) - (a.count || 0))[0], waits = found.flatMap((column) => column.items).map(({item, at}) => {
    const queued = time((item.trail || []).filter((step) => step.station === "queue").pop()?.at);
    return Number.isFinite(queued) ? minutesBetween(queued, at) : null;
  }).filter(known);
  if (known(usual)) lines.push(`Once its tests are fine, a change usually gets in after ${span(usual)}.`);
  if (waits.length) lines.push(`The longest wait of the day was ${span(Math.max(...waits))}.`);
  if (most?.count) lines.push(`In the busiest hour ${most.count} got in.`);
  return lines;
}

// What stands behind the folds, one sentence each

export function paceWords({to_main_minutes: usual, changes_week: week}) {
  return [known(usual) ? `Usually ${span(usual)} once its tests are fine` : "", known(week) ? `${plural(week, "change")} got in within 7 days` : ""].filter(Boolean).join(", ").concat(".").replace(/^\.$/, "Not measured yet.");
}
export function mainWords(main) {
  const {title, note} = mainSays(main);
  return `${title}${note ? `: ${note}` : ""}.${main?.held ? " Nothing gets in now." : ""}`;
}
export function rowsWords(pulls) {
  const old = idle(pulls).length;
  return pulls.length ? `Why each one waits, in the words of the queue${old ? `; ${old} left for days` : ""}.` : "None at this moment.";
}
