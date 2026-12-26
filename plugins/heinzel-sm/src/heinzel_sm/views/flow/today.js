// What a person asks first, below the picture: what waits for him, what he asked for and when he gets it, what is new for
// him, what else was finished and what is being worked on. The answers in plain functions, then the lists that show them.
import {listed, remaining, span, time, timeOf, underWay, windowWords} from "./model.js";
import createRows from "./rows.js";
import {here, isHelped, isLeft, nameOf, partName, readyAt, stepOf} from "./steps.js";

const DOING = {building: "Being built.", review: "Being reviewed.", checks: "Being tested.", queue: "Its tests passed, it gets in next."};
const FEW = {true: 3, false: 4}, IDLE = 3; // rows of a list on a phone, else; of those nobody works on
const NEW = 3; // what is new for him, in plain words
const LATE = 60; // so many minutes over the usual time at a step, and as much again as usual: nobody can say when then
const MINUTE = 60_000;
const nowOf = (flow) => flow.now ?? time(flow.as_of);
const sinceWords = (moment, now) => `since ${timeOf(moment, now).replace(/^on /, "")}`;
const stuckLine = (item, flow) => `Stuck: ${item.stuck}. ${isHelped(item, flow) ? "An agent looks at it." : "Nobody is on it."}`;

/** The changes under way: what somebody works on first, there what has an agent or a test machine on it, then yours, then
 *  what is furthest; `idle`: begun, but nobody is at it. */
export function working(flow) {
  const items = listed(flow, "under-way"), now = nowOf(flow), busy = new Set(flow.workers.filter((worker) => worker.state === "busy").map((worker) => worker.doing));
  const rank = (item) => (item.is_update ? 4 : 0) + (busy.has(item.key) ? 0 : 2) + (item.asked_by === "owner" ? 0 : 1), isIdle = isLeft;
  const row = (item) => ({key: item.key, title: partName(item, flow), tone: item.stuck ? "warn" : "",
    said: item.stuck ? stuckLine(item, flow) : item.is_update ? "An automatic update, taken in together with others." : item.station === "building" && busy.has(item.key) ? "An agent builds it now." : DOING[item.station], when: sinceWords(time(item.since), now)});
  return {count: underWay(flow, items.length), rows: items.filter((item) => !isIdle(item)).sort((a, b) => rank(a) - rank(b)).map(row), idle: items.filter(isIdle).map((item) => ({...row(item), said: "", tone: ""}))};
}

/** Whether a change stays much longer at its step than others do: nobody can say then when it goes on. */
function isLate(item, flow) {
  const usual = flow.stations.find((station) => station.id === item.station)?.median_minutes ?? 0, spent = (nowOf(flow) - time(item.since)) / MINUTE;
  return spent > usual * 2 && spent - usual > LATE;
}
const rounded = (moment) => Math.ceil(moment / (10 * MINUTE)) * 10 * MINUTE; // nobody knows it to the minute
/** About when a change can be used on the Macs, as a number: when its own test version is ready, else the usual time of what is before it and of a test version. Null when nobody can say. */
export function dueOf(item, flow, next) {
  const now = nowOf(flow), whole = next?.usual_minutes, ready = next?.began ? time(next.due) : NaN;
  if (item.station === "candidate") return next?.version === item.version && ready > now ? ready : null;
  if (item.station === "asked" || item.stuck || isLeft(item) || flow.isHeld || whole === null || whole === undefined) return null;
  if (item.station === "main") return item.repo === "core" && ready > now ? rounded(ready + whole * MINUTE) : null; // it goes into the one after
  const left = remaining(item, flow);
  return left === null || isLate(item, flow) ? null : rounded(now + (left + whole) * MINUTE);
}
/** Where a wish is, in one or two sentences; `due`: about when it is there, null when nobody can say. */
function wishWords(item, flow, next, due) {
  if (item.station === "asked") return "Nobody has begun it yet.";
  if (isLeft(item)) return "It was begun, but no agent on this Mac works on it.";
  if (item.stuck) return stuckLine(item, flow);
  if (item.station === "candidate") return `In the test version that comes next.${due === null ? " Nobody can say when it is there." : ""}`;
  if (item.station === "main") return item.repo !== "core" ? "Its tests passed, its own version comes next." : `Its tests passed, it waits for the next test version.${next && !next.began ? " Nobody has begun that one yet." : ""}`;
  const doing = {building: isHelped(item, flow) ? "An agent builds it" : "Being built", review: "Being reviewed", checks: "Being tested", queue: "Its tests passed, it waits to get in"}[item.station];
  if (flow.isHeld) return `${doing}. Then it waits until hz passes its tests again.`;
  return isLate(item, flow) ? `${doing} ${sinceWords(time(item.since), nowOf(flow))}, longer than usual.` : `${doing}.${due === null ? " Nobody can say when it is there." : ""}`;
}
/** What you asked for and cannot use yet: what is furthest first, there what comes soonest. Each says where it is and about when it is there. */
export function wishes(flow, next) {
  const now = nowOf(flow), items = flow.items.filter((item) => item.asked_by === "owner" && stepOf(item, flow) < 5);
  const whole = remaining({station: "asked"}, flow), ever = !flow.isHeld && whole !== null && next?.usual_minutes ? `; from then on it takes about ${span(Math.ceil((whole + next.usual_minutes) / 30) * 30)}` : "";
  const rank = (item) => (item.station === "asked" ? 9 : isLeft(item) ? 8 : item.stuck ? 7 : 5 - stepOf(item, flow));
  const known = items.map((item) => ({item, due: dueOf(item, flow, next)})).sort((a, b) => rank(a.item) - rank(b.item) || (a.due ?? Infinity) - (b.due ?? Infinity) || time(b.item.since) - time(a.item.since));
  return {begun: items.filter((item) => item.station !== "asked").length, ever, rows: known.map(({item, due}) => ({key: item.key, title: partName(item, flow), said: wishWords(item, flow, next, due),
    tone: item.stuck && item.station !== "asked" ? "warn" : "", when: due === null ? "" : `about ${timeOf(due, now).replace(/^on /, "")}`}))};
}

/** What only a builder notices: upkeep that nobody wrote a sentence about. */
const isUpkeep = (item) => !item.says && item.kind !== "feature" && item.kind !== "bug";
/** What came to the Macs in the chosen time, the newest first. One time stands there: the one from which it can be used. A repair is named after what was wrong, so it says that this is over. `seen`: when he looked last. */
export function finished(flow, seen = null) {
  const now = nowOf(flow), at = (item) => readyAt(item, flow);
  return [...here(flow, "candidate"), ...here(flow, "released")].sort((a, b) => at(b) - at(a)).map((item) => ({item, key: item.key, title: item.kind === "bug" && !item.says ? `Mended: ${item.title}` : nameOf(item), isUpkeep: isUpkeep(item), when: sinceWords(at(item), now), isNew: seen !== null && at(item) > seen}));
}
/** The few that a person notices, in plain words: what somebody wrote for him, features before repairs, each thing once. */
export function news(rows) {
  const told = rows.filter(({item}) => item.says), rank = ({item}) => ({feature: 0, bug: 1}[item.kind] ?? 2);
  return told.filter((row, index) => told.findIndex((other) => other.title === row.title) === index).sort((a, b) => rank(a) - rank(b)).slice(0, NEW);
}

export default function createToday(React) {
  const h = React.createElement;
  const {Box, Line, Part} = createRows(React);
  const Changes = ({label, rows, most = rows.length, onOpen}) => h(Box, {label}, rows.slice(0, most).map((row, index) => h(Line, {...row, key: row.key, index, onClick: () => onOpen({type: "item", key: row.key})})));
  const quiet = (words) => h("p", {style: {margin: "0 0.25rem"}}, words);
  const all = (words, onClick) => h("button", {type: "button", className: "sm-flow-all", onClick}, `${words} ›`);

  const Needs = ({needs}) => (needs.length ? h(Part, {title: "Waits for you", name: "yours"}, h(Box, {label: "Waits for you"}, needs.map((need, index) => h(Line, {key: need.says, index, title: need.says, said: need.how.replaceAll("`", ""), tone: "warn"})))) : null);
  /** The first list under the picture: his wishes, where each is and about when it is there. */
  function Asked({flow, next, isNarrow, onOpen}) {
    const {rows, ever} = wishes(flow, next), most = FEW[isNarrow];
    if (!rows.length) return h(Part, {title: "What you asked for", name: "asked"}, quiet("Everything you asked for is on your Macs."));
    const waiting = rows.filter((row) => row.said === "Nobody has begun it yet.").length;
    return h(Part, {title: "What you asked for", name: "asked", aside: rows.length > most ? all(`all ${rows.length}`, () => onOpen({type: "list", key: "asked"})) : ""},
      h(Changes, {label: "What you asked for", rows, most, onOpen}), waiting ? h("p", {style: {margin: "0 0.25rem", color: "var(--color-muted-foreground)", fontSize: "0.875rem"}}, `${waiting} of them ${waiting === 1 ? "is" : "are"} not begun yet${ever}.`) : null);
  }
  /** Without what he asked for: that has a list of its own. */
  function Work({flow, next, isNarrow, onOpen}) {
    const most = FEW[isNarrow], {rows: wished} = wishes(flow, next), keys = (rows) => new Set(rows.map((row) => row.key)), his = keys(wished), shown = keys(wished.slice(0, most)), {count, idle: left, ...found} = working(flow), idle = left.filter((row) => !shown.has(row.key)), rows = found.rows.filter((row) => !his.has(row.key));
    return h(Part, {title: rows.length < found.rows.length ? "Also being worked on" : "Being worked on", name: "work", aside: count > Math.min(most, rows.length) + Math.min(IDLE, idle.length) ? all(`all ${count}${rows.length < found.rows.length ? " with yours" : ""}`, () => onOpen({type: "list", key: "under-way"})) : ""},
      rows.length ? h(Changes, {label: "Being worked on", rows, most, onOpen}) : quiet(rows.length < found.rows.length ? "Nothing else right now." : "Nothing right now."),
      idle.length ? h("h3", {style: {margin: "0.25rem 0.25rem 0", fontSize: "0.9375rem", fontWeight: 600}}, "Begun, but no agent on this Mac works on them") : null, idle.length ? h(Changes, {label: "No agent on this Mac works on them", rows: idle, most: IDLE, onOpen}) : null);
  }
  /** `seen`: when he looked last; what came since then says so. The number is the one the first sentence and the picture have. */
  function Finished({flow, seen, isNarrow, onOpen}) {
    const rows = finished(flow, seen), fresh = news(rows), shown = new Set(fresh.map((row) => row.key)), rest = rows.filter((row) => !shown.has(row.key) && !row.isUpkeep), isToday = fresh.every((row) => !row.when.includes("yesterday")), most = FEW[isNarrow], count = Math.max(flow.done ?? 0, rows.length);
    return h(React.Fragment, null,
      fresh.length ? h(Part, {title: `New for you${windowWords(flow) !== "last 24 hours" ? " this week" : isToday ? " today" : ""}`, name: "new"}, h(Changes, {label: "New for you", rows: fresh, onOpen})) : null,
      h(Part, {title: fresh.length ? "Also finished" : "Finished", name: "finished", aside: count > fresh.length + Math.min(most, rest.length) ? all(`all ${count}`, () => onOpen({type: "list", key: "finished"})) : ""},
        rest.length ? h(Changes, {label: "Finished", rows: rest, most, onOpen}) : fresh.length ? null : quiet(rows.length ? "Only upkeep, nothing you would notice." : "Nothing new can be used yet.")));
  }
  return {Needs, Asked, Work, Finished};
}
