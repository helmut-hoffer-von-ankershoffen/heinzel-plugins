// Pull requests in plain functions: what is stuck and who has to move, why each one waits, how main is, and the merges
// of a day. No React, no DOM, so the unit tests run them in Node. The input is the `queue-page` operation; unknown is null.
import {minutesBetween, plural, span, time, when} from "../flow/model.js";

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

// What a group that is stuck waits for, for one and for several, in the order of the sentence.
const STUCK = [["review", "needs a review", "need a review"], ["builder", "needs a builder", "need a builder"], ["mac", "waits for a Mac", "wait for a Mac"]];

/** Whether it goes on, but slower than half of them do: three times the usual time, and at least half an hour. */
export const isSlow = (pull, usual) => !isStuck(pull) && !pull.is_idle && known(pull.waited_minutes) && known(usual) && pull.waited_minutes >= Math.max(30, usual * 3);
const capital = (words) => words.replace(/^./, (letter) => letter.toUpperCase());

/** What is stuck and who has to move, then what goes on by itself. */
export function headline({pulls, main, merged_day: merged, usual_minutes: usual}) {
  const parts = [], add = (words, opens = null, rest = "") => parts.push({words: parts.length ? words : capital(words), opens, rest});
  const stuck = pulls.filter(isStuck), of = (who) => stuck.filter((pull) => pull.who === who), count = (found) => plural(found.length, "pull request");
  const broken = of("main"), queue = waiting(pulls), isHeld = Boolean(main?.held) || of("freeze").length > 0;
  if (main?.state === "red" || broken.length) add("main", {type: "main", key: "main"}, main?.state === "red" ? " is red" : " is not cleared yet");
  if (isHeld) {
    add("all merges", {type: "main", key: "main"}, " are held");
    if (queue.length) add(count(queue), {type: "pulls", key: "queue"}, queue.length === 1 ? " waits" : " wait");
  } else if (broken.length) add(count(broken), {type: "pulls", key: "main"}, broken.length === 1 ? " waits for its repair" : " wait for its repair");
  for (const [who, one, many] of STUCK) {
    const found = of(who), [first] = found;
    if (isHeld && who === "mac") continue; // it is counted among those that are held
    if (found.length === 1) parts.push({words: first.name, opens: {type: "pull", key: first.key}, rest: ` ${one}${first.before ? ` behind ${plural(first.before, "job")}` : ""}`});
    else if (found.length) add(count(found), {type: "pulls", key: who}, ` ${many}`);
  }
  const moving = isHeld ? [] : pulls.filter((pull) => !pull.is_idle && MOVES.has(pull.who)), slow = moving.filter((pull) => isSlow(pull, usual));
  if (moving.length) {
    const isFirst = !parts.length;
    if (isFirst) add("nothing is stuck");
    add(isFirst ? count(moving) : `${moving.length} more`, {type: "pulls", key: "moving"}, moving.length === 1 ? " is on its way to main" : " are on their way to main");
    if (slow.length === 1) add(slow[0].name, {type: "pull", key: slow[0].key}, " for longer than usual");
    else if (slow.length) add(`${slow.length} of them`, {type: "pulls", key: "slow"}, " for longer than usual");
  } else if (!parts.length) add("nothing waits to merge");
  if (!main || main.state === "unknown") add("nobody can say how main is");
  if (known(merged)) add(merged ? `${merged} merged` : "nothing merged", {type: "merged", key: "day"}, " in 24 hours");
  return parts;
}
export const sentence = (page) => `${headline(page).map((part) => part.words + part.rest).join(", ")}.`;
const LISTS = {main: "Waiting until main is repaired", review: "Waiting for a review", builder: "Waiting for a builder", mac: "Waiting for a Mac", freeze: "Waiting for the end of a hold"};
/** The pull requests behind a number of the sentence, or at a stop of the line. */
export function listed(pulls, key, usual) {
  if (key === "queue") return {title: "In the merge queue, first to last", found: waiting(pulls)};
  if (key === "work") return {title: "Needs work", found: [...toWorkOn(pulls), ...idle(pulls)]};
  if (key === "slow") return {title: "Slower than usual", found: pulls.filter((pull) => isSlow(pull, usual))};
  if (key === "moving") return {title: "On their way to main", found: pulls.filter((pull) => !pull.is_idle && MOVES.has(pull.who))};
  return {title: LISTS[key] || "Pull requests", found: pulls.filter((pull) => isStuck(pull) && pull.who === key)};
}

const later = (pull, now) => (pull.expected && time(pull.expected) > now ? time(pull.expected) : null);
const queued = (pull) => (pull.is_idle && known(pull.queued_days) ? `queued ${plural(pull.queued_days, "day")} ago` : "");
/** The line under a title: its number, why it waits and how long, and when it is expected on main. */
export function says(pull, now, isTitled = true) {
  const due = later(pull, now), before = known(pull.before) ? (pull.before ? `${plural(pull.before, "job")} before it` : "it is next") : "";
  const long = pull.is_idle || !known(pull.waited_minutes) ? "" : `${pull.is_green ? "green " : ""}for ${span(pull.waited_minutes)}`;
  return [isTitled ? pull.name : "", pull.says, before, long, queued(pull), due !== null ? `on main about ${when(due, now).replace("today at ", "")}` : ""].filter(Boolean).join(", ");
}
const MOVE = {builder: "A builder has to move.", review: "Somebody has to review it.", main: "It goes on when main is repaired.", freeze: "It goes on by itself when the hold ends.", mac: "Nobody has to do anything: it goes on when a Mac is free.", queue: "Nobody has to do anything.", checks: "Nobody has to do anything while they run."};
const some = (words) => (words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`);
/** The story of a pull request in sentences, with who has to move; its change adds its own. */
export function story(pull, pulls, macs, now) {
  const queue = waiting(pulls), place = queue.findIndex((entry) => entry.key === pull.key) + 1, due = later(pull, now), long = known(pull.waited_minutes) ? span(pull.waited_minutes) : "";
  const lines = [place ? `${pull.name} is number ${place} of ${queue.length} in the merge queue.` : `${pull.name} needs work before it can merge.`];
  const why = /^(waits|conflicts|changes|merges|has|needs) /.test(pull.says) ? `It ${pull.says}` : capital(pull.says);
  if (pull.says && pull.says !== "needs work") lines.push(`${why}${long && !pull.is_green ? `, for ${long} now` : ""}.`);
  if (long && pull.is_green) lines.push(`Its own checks have been green for ${long}.`);
  if (known(pull.before)) lines.push(pull.before ? `${plural(pull.before, "job")} ${pull.before === 1 ? "is" : "are"} before it.` : "It is next.");
  if (pull.who === "mac" && macs.length) lines.push(`The Macs work for ${some(macs)} now.`);
  if (queued(pull)) lines.push(`It was ${queued(pull)}.`);
  if (MOVE[pull.who]) lines.push(MOVE[pull.who]);
  if (due !== null) lines.push(`It should be on main ${when(due, now)}.`);
  return lines;
}

/** Title and note of main itself. */
export function mainSays(main) {
  if (!main || main.state === "unknown") return {title: "Not known", note: "sm could not read its checks"};
  const failed = main.failing.length, first = main.failing.slice(0, 2).join(" and ");
  if (main.state === "red") return {title: "Red", note: failed ? `${first}${failed > 2 ? ` and ${failed - 2} more` : ""} failed` : "its checks failed"};
  if (main.state === "running") return {title: "Being checked", note: main.before === "unknown" ? "" : `the run before was ${main.before}`};
  return {title: "Green", note: "all its checks passed"};
}
export function mainStory(main) {
  const {title, note} = mainSays(main);
  const lines = [{Green: "main is green: all its checks passed.", Red: `main is red: ${note}. In Core, only a pull request that repairs it can merge now.`, "Being checked": `main is being checked${note ? `; ${note}` : ""}.`}[title] || "Nobody can say how main is: sm could not read its checks."];
  if (main?.held) lines.push(`All merges are held: ${main.held}.`);
  return lines;
}

// The merges of a day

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
export const total = (found) => found.reduce((sum, column) => sum + (column.count || 0), 0);
/** "3 merged today between 09:00 and 10:00". */
export function hourWords(column, now) {
  const start = when(column.from, now).replace(" at ", " between "), end = when(column.at + HOUR, now).split(" at ").pop();
  return `${column.count === null ? "Nobody counted" : column.count ? `${column.count} merged` : "Nothing merged"} ${column.at + HOUR > now ? when(column.at, now).replace(" at ", " since ") : `${start} and ${end}`}`;
}
/** What a day looks like as a rule; what is not known is left out. */
export function averages(found, usual) {
  const lines = [], most = [...found].sort((a, b) => (b.count || 0) - (a.count || 0))[0], waits = found.flatMap((column) => column.items).map(({item, at}) => {
    const queued = time((item.trail || []).filter((step) => step.station === "queue").pop()?.at);
    return Number.isFinite(queued) ? minutesBetween(queued, at) : null;
  }).filter(known);
  if (known(usual)) lines.push(`From the queue to main it takes ${span(usual)} as a rule.`);
  if (waits.length) lines.push(`The longest wait of the day was ${span(Math.max(...waits))}.`);
  if (most?.count) lines.push(`The busiest hour had ${plural(most.count, "merge")}.`);
  return lines;
}

// What stands behind the folds, one sentence each

export function paceWords({usual_minutes: usual, merged_week: week}) {
  return [known(usual) ? `${span(usual)} from the queue to main as a rule` : "", known(week) ? `${week} merged in 7 days` : ""].filter(Boolean).join(", ").concat(".").replace(/^\.$/, "Not measured yet.");
}
export function mainWords(main) {
  const {title, note} = mainSays(main);
  return `${title}${note ? `: ${note}` : ""}.${main?.held ? " All merges are held." : ""}`;
}
export function rowsWords(pulls) {
  const old = idle(pulls).length;
  return pulls.length ? `${plural(pulls.length, "pull request")} with sm's own reasons${old ? `, ${old} from days ago` : ""}.` : "None at this moment.";
}
