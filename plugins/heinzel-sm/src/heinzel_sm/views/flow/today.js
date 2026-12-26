// What a person asks first, below the sentence: what waits for him, what is being worked on, what was finished since he
// last looked. The answers in plain functions, then the lists that show them.
import {channelOf, listed, minutesBetween, plural, shortVersion, span, time, timeOf, trainName, underWay, windowWords} from "./model.js";
import createRows from "./rows.js";
import {builderOf, isLeft, nameOf} from "./steps.js";

/** A sentence begins with a capital; a name such as iOS keeps its own. */
const cap = (words) => words.replace(/^.(?![A-Z])/, (letter) => letter.toUpperCase());
const DOING = {building: "Being built.", review: "Being reviewed.", checks: "Being tested.", queue: "Its tests passed, it gets in next."};
const FEW = {true: 3, false: 4}, IDLE = 3; // rows of a list on a phone, else; of those nobody works on

/** The changes under way: what somebody works on first, there what has an agent or a test machine on it, then yours, then
 *  what is furthest; `idle`: begun, but nobody is at it. */
export function working(flow) {
  const items = listed(flow, "under-way"), now = flow.now ?? time(flow.as_of), busy = new Set(flow.workers.filter((worker) => worker.state === "busy").map((worker) => worker.doing));
  const rank = (item) => (busy.has(item.key) ? 0 : 2) + (item.asked_by === "owner" ? 0 : 1), isIdle = isLeft;
  const row = (item) => ({key: item.key, title: nameOf(item), builder: builderOf(item), tone: item.stuck ? "warn" : "",
    said: item.stuck ? `${cap(item.stuck)}. Its builder has to look.` : item.station === "building" && busy.has(item.key) ? "An agent builds it now." : DOING[item.station], when: `since ${timeOf(time(item.since), now)}`.replace("since on ", "since ")});
  return {count: underWay(flow, items.length), rows: items.filter((item) => !isIdle(item)).sort((a, b) => rank(a) - rank(b)).map(row), idle: items.filter(isIdle).map((item) => ({...row(item), said: "", tone: ""}))};
}

/** What can be used since `from`: it reached a test version that did not fail, or a release; the newest first. */
export function finished(flow, from) {
  const failed = new Set(flow.candidates.filter((train) => train.state !== "accepted").map((train) => train.version)), now = flow.now ?? time(flow.as_of);
  const found = flow.items.filter((item) => (item.station === "candidate" || item.station === "released") && !failed.has(item.version)).map((item) => {
    const steps = item.trail?.length ? item.trail : [{station: item.station, at: item.since}], ready = time(flow.candidates.find((train) => train.version === item.version)?.at);
    const aboard = Math.min(...steps.filter((step) => step.station === "candidate" || step.station === "released").map((step) => time(step.at)));
    return {item, at: Number.isFinite(ready) ? Math.max(aboard, ready) : aboard}; // the Macs get a version once it passed its tests
  }).filter(({at}) => at > from).sort((a, b) => b.at - a.at);
  const out = flow.stations.find((station) => station.id === "released")?.count, named = flow.items.filter((item) => item.station === "released").length;
  const where = (item) => {
    const train = flow.candidates.find((entry) => entry.version === item.version);
    if (train) return `For your Macs, in the ${trainName(train, now).replace("Test", "test")}.`;
    if (!item.version) return item.station === "released" ? "Out for everybody." : "In a test version.";
    return item.repo === "plugins" ? `In version ${item.version} of its plugin.` : channelOf(item.version) === "Dev" ? `For your Macs, in the test version ${shortVersion(item.version)}.` : `Out for everybody, in ${item.version}.`;
  };
  return {isLeast: Number.isInteger(out) && out > named, rows: found.map(({item, at}) => ({key: item.key, title: nameOf(item), builder: builderOf(item), said: where(item), when: timeOf(at, now).replace(/^on /, "")}))};
}

export default function createToday(React) {
  const h = React.createElement;
  const {Box, Line, Part} = createRows(React);
  const button = (words, onClick) => h("button", {type: "button", className: "sm-flow-button", onClick}, words);
  const Changes = ({label, rows, most, onOpen, starts = false}) => h(Box, {label}, rows.slice(0, most).map((row, index) => h(Line, {...row, key: row.key, index, onClick: () => onOpen({type: "item", key: row.key, starts})})));
  const quiet = (words) => h("p", {style: {margin: "0 0.25rem"}}, words);

  const Needs = ({needs}) => (needs.length ? h(Part, {title: "Waits for you", name: "yours"}, h(Box, {label: "Waits for you"}, needs.map((need, index) => h(Line, {key: need.says, index, title: need.says, said: need.how.replaceAll("`", ""), tone: "warn"})))) : null);
  function Work({flow, isNarrow, onOpen}) {
    const {count, rows, idle} = working(flow), most = FEW[isNarrow];
    return h(Part, {title: "Being worked on", name: "work", aside: count > Math.min(most, rows.length) + Math.min(IDLE, idle.length) ? h("button", {type: "button", className: "sm-flow-all", onClick: () => onOpen({type: "list", key: "under-way"})}, `all ${count} ›`) : ""},
      rows.length ? h(Changes, {label: "Being worked on", rows, most, onOpen}) : quiet("Nothing right now."),
      idle.length ? h("h3", {style: {margin: "0.25rem 0.25rem 0", fontSize: "0.9375rem", fontWeight: 600, color: "var(--color-warn)"}}, `${idle.length} ${idle.length === 1 ? "needs" : "need"} somebody: begun, but nobody works on ${idle.length === 1 ? "it" : "them"}`) : null, idle.length ? h(Changes, {label: "Nobody works on them", rows: idle, most: IDLE, onOpen}) : null);
  }
  /** `seen`: when he looked last, null when that is not known or longer ago than this page goes back. */
  function Finished({flow, seen, now, isNarrow, onOpen, onPlay}) {
    const from = seen ?? time(flow.since), {rows, isLeast} = finished(flow, from), most = FEW[isNarrow];
    return h(Part, {title: seen ? "Finished since you looked" : `Finished in the ${windowWords(flow)}`, name: "finished", aside: seen ? `${span(minutesBetween(seen, now))} ago` : ""},
      rows.length ? h(Changes, {label: "Finished", rows, most, onOpen, starts: true}) : quiet("Nothing new can be used yet."),
      h("div", {style: {display: "flex", flexWrap: "wrap", gap: "0.5rem"}}, h("button", {type: "button", className: "sm-flow-button", onClick: () => onPlay(from)}, h("span", {"aria-hidden": "true"}, "▶ "), "Play what happened"),
        rows.length > most ? button(`${isLeast ? "At least" : "All"} ${plural(rows.length, "change")}`, () => onOpen({type: "list", key: "finished", from})) : null));
  }
  return {Needs, Work, Finished};
}
