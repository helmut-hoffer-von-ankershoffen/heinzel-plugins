// The Pull requests tab: what needs somebody, what goes on by itself and how the program is, then what got in, then
// sm's own rows, folded behind one sentence each. The words come from model.js.
import {absent, at, KINDS, plural, time} from "../flow/model.js";
import createFrame from "../flow/frame.js";
import createMarks, {MUTED} from "../flow/marks.js";
import {tie} from "../flow/panel.js";
import createShell, {NOTHING} from "../flow/shell.js";
import createDay from "./day.js";
import createDays from "../flow/days.js";
import {cameWords, columns, DAY, headline, hourWords, idle, isStuck, listed, mainSays, mainStory, mainWords, paceWords, rowsWords, says, story, titleOf, total, toWorkOn, waiting} from "./model.js";

const LOOK = {green: "solid", red: "stuck", running: "busy"};
const WEEK = {source: "sm's record of every change.", counted: "Every change once, on the day it got into the program, in Berlin time.", worked: "The first day begins at this hour, 7 days ago; today is not over.", missing: "Which changes those were: only the last 24 hours have them by name."};

export default function createPulls(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useMemo} = React;
  const {Tile, Stops, Station} = createFrame(React);
  const {Icon} = createMarks(React);
  const Day = createDay(React), Days = createDays(React);

  /** The mark of its change; an unknown one keeps the dashed ring. */
  function Sign({pull, flow, size = 24}) {
    const item = flow.items.find((entry) => entry.key === pull.item);
    return h(Icon, {kind: item?.kind, isStuck: Boolean(item?.stuck), size});
  }

  const Shell = createShell(sdk, ({text, quiet, Row, Links, Changes, Story}) => (chosen, {pulls, main, macs, usual, ...flow}, onGo) => {
    const lines = (found) => h("p", {style: text}, tie(found.join(" ")));
    if (chosen.type === "pull") {
      const pull = pulls.find((entry) => entry.key === chosen.key), item = flow.items.find((entry) => entry.key === pull?.item);
      return pull ? {over: KINDS[item?.kind] || "Pull request", icon: h(Sign, {pull, flow, size: 26}), title: titleOf(pull, flow), body: h(React.Fragment, null, lines(story(pull, pulls, macs, flow.now)),
        pull.checks.length ? h("ul", {style: {...quiet, paddingLeft: "1.125rem"}}, pull.checks.map((name) => h("li", {key: name}, name))) : null,
        item ? h(Story, {item, flow, onGo}) : h(Links, {found: pull.url ? [{label: `Pull request ${pull.name.split("#").pop()}`, href: pull.url}] : []}))} : null;
    }
    if (chosen.type === "pulls") {
      const {title, found} = listed(pulls, chosen.key, usual);
      return {over: "Pull requests", title, body: found.length ? h("div", {style: {margin: "0 -0.5rem"}}, found.map((pull) => h(Row, {key: pull.key, icon: h(Sign, {pull, flow}), title: titleOf(pull, flow), note: says(pull, flow.now), onClick: () => onGo({type: "pull", key: pull.key})}))) : h("p", {style: quiet}, "None at this moment.")};
    }
    if (chosen.type === "main") return {over: "Core", title: "The program now", body: h(React.Fragment, null, lines(mainStory(main)), main?.failing.length > 1 ? h("ul", {style: {...quiet, paddingLeft: "1.125rem"}}, main.failing.map((name) => h("li", {key: name}, name))) : null,
      h(Links, {found: main?.url ? [{label: "Its checks", href: main.url}] : []}))};
    if (chosen.type !== "merged") return undefined;
    const all = columns(flow, DAY), column = all.find((entry) => String(entry.at) === chosen.key), items = (column ? column.items : all.flatMap((entry) => entry.items)).map((entry) => entry.item).reverse(), count = column ? column.count : total(all);
    return {over: "Got in", title: column ? hourWords(column, flow.now) : "The last 24 hours, newest first", body: h(React.Fragment, null, items.length ? h(Changes, {items, flow, onGo}) : null,
      count > items.length ? h("p", {style: quiet}, absent(count - items.length, flow)) : items.length ? null : h("p", {style: quiet}, "Nothing got in then."))};
  });

  function Line({page, flow, isNarrow, width, chosen, onOpen}) {
    const {pulls, main} = page, work = toWorkOn(pulls), queue = waiting(pulls), old = idle(pulls).length;
    const isOpen = (type, key) => chosen?.type === type && chosen.key === key, list = {display: "grid", gap: "0.5rem"}, {title, note} = mainSays(main);
    const tiles = (found, most, lookOf, key) => h("div", {style: list}, found.slice(0, most).map((pull, index) => h(Tile, {key: pull.key, name: pull.key, icon: h(Sign, {pull, flow}), title: titleOf(pull, flow), note: says(pull, flow.now, titleOf(pull, flow) !== pull.name), look: lookOf(pull, index), isChosen: isOpen("pull", pull.key),
      label: `${titleOf(pull, flow)}: ${says(pull, flow.now)}.`, onClick: () => onOpen({type: "pull", key: pull.key})})),
      found.length > most ? h("button", {type: "button", className: "sm-flow-button", onClick: () => onOpen({type: "pulls", key})}, `${found.length - most} more`) : null);
    const empty = (words) => h("p", {style: {margin: 0, color: MUTED}}, words);
    // The first of the queue is the one that merges next, unless main or a hold keeps all of them.
    const isMoving = Boolean(main) && main.state !== "red" && !main.held;
    return h(Stops, {label: "The way in", isNarrow, columns: "minmax(0, 1fr) minmax(0, 1.4fr) minmax(0, 1fr)"},
      h(Station, {name: "Needs somebody", isFull: work.length > 0, isNarrow}, work.length ? tiles(work, 3, () => "stuck", "work") : empty("Nobody has to do anything."),
        old ? h("button", {type: "button", className: "sm-flow-button", style: {justifySelf: "start"}, onClick: () => onOpen({type: "pulls", key: "left"})}, `${old} left for days`) : null),
      h(Station, {name: "Goes on by itself", isFull: queue.length > 0, isNarrow}, queue.length ? tiles(queue, 4, (pull, index) => (isStuck(pull) ? "stuck" : index === 0 && isMoving ? "busy" : "solid"), "queue") : empty("Nothing waits.")),
      h(Station, {name: "The program now", isLast: true, isFull: main?.state === "green", isNarrow}, h("div", {style: list},
        h(Tile, {name: "main", title, note, look: LOOK[main?.state] || "quiet", isChosen: isOpen("main", "main"), label: `The program now: ${title}${note ? `, ${note}` : ""}.`, onClick: () => onOpen({type: "main", key: "main"})}),
        main?.held ? h(Tile, {name: "held", title: "Nothing gets in now", note: main.held, look: "stuck", label: `Nothing gets in now: ${main.held}.`, onClick: () => onOpen({type: "main", key: "main"})}) : null)));
  }

  /** `bodies` draws sm's own rows behind the folds: pace, main, advice, rows. */
  return function Pulls({page, part, bodies}) {
    const flow = useMemo(() => (page.flow ? at(page.flow, null) : {...NOTHING, now: time(page.read_at)}), [page.flow, page.read_at]);
    const folds = page.problem ? [] : [["pace", "How long it takes", paceWords(page.truth), bodies.pace], ["main", "The program now", mainWords(page.main), bodies.main],
      page.advice.length && ["advice", "What to do about it", `${page.advice[0].replace(/\.$/, "")}.`, bodies.advice], ["rows", "Every pull request", rowsWords(page.pulls), bodies.rows]].filter(Boolean);
    return h(Shell, {label: "The way in", parts: headline(page), unknown: "Nobody can say what waits to get in now.", page, end: time(page.read_at), flow: {...flow, pulls: page.pulls, main: page.main, macs: page.macs_do, usual: page.truth.to_main_minutes}, folds, part,
      draw: ({open, chosen, clock, isNarrow, width}) => (page.problem ? null : h(React.Fragment, null, h(Line, {page, flow, isNarrow, width, chosen, onOpen: open}),
        clock === "week" && page.truth.days.length ? h(Days, {title: `What got in, the last 7 days, ${plural(page.truth.changes_week ?? 0, "change")}${cameWords(page.truth, "week")}`, days: page.truth.days, about: WEEK, parts: [["merged", "var(--color-ok)", (count) => `${count} got in`]]})
          : h(Day, {flow, truth: page.truth, width, isNarrow, chosen, onOpen: open})))});
  };
}
