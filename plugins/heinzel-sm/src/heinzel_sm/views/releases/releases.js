// The Releases tab: one line from "On its way" to Stable with the version at each stop, then the test versions of the
// day or of 7 days. The words come from model.js.
import {absent, at, release, time} from "../flow/model.js";
import createDays from "../flow/days.js";
import createFrame from "../flow/frame.js";
import {mix, MUTED, trainColor} from "../flow/marks.js";
import {tie} from "../flow/panel.js";
import createShell, {NOTHING} from "../flow/shell.js";
import createDay from "./day.js";
import {brief, channelStory, headline, holds, isFilled, isUnderWay, more, nameOf, progress, says, story} from "./model.js";

/** The channels a version goes through; Beta only while something is on it. */
const stops = (channels) => ["Dev", "Beta", "Stable"].filter((name) => name !== "Beta" || channels.some((entry) => entry.name === name && isFilled(entry)));
const WEEK = {source: "sm's record of the versions.", counted: "Every test version whose tests ended, on the day they ended, in Berlin time.", worked: "The first day begins at this hour, 7 days ago; today is not over.", missing: "Versions that got a number and never appeared."};

export default function createReleases(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useMemo} = React;
  const {Station, Stop, Stops, Tile} = createFrame(React);
  const Day = createDay(React), Days = createDays(React);

  /** A small train in the colour of its state. */
  const Sign = ({train, size = 26}) => h("svg", {width: size, height: size, viewBox: "-13 -13 26 26", "aria-hidden": "true", style: {flex: "none"}},
    [-6, 6].map((x) => h("circle", {key: x, cx: x, cy: 7, r: 2.2, fill: trainColor(train.state)})),
    h("path", {d: "M-11 -7H3C9 -7 12 -1 12 5.5H-11Z", strokeLinejoin: "round", strokeWidth: 1.6, style: {fill: mix(trainColor(train.state), 30), stroke: trainColor(train.state)}}),
    h("path", {d: "M-8 -3H-3V1H-8ZM0 -3H3.5L6.5 1H0Z", style: {fill: trainColor(train.state)}}));

  const Shell = createShell(sdk, ({text, quiet, Row, Links, Changes}) => (chosen, {trains, channels, ...flow}, onGo) => {
    const lines = (found) => h("p", {style: text}, tie(found.join(" ")));
    const box = (children) => h("div", {style: {margin: "0 -0.5rem"}}, children);
    const trainRow = (train) => h(Row, {key: train.version, icon: h(Sign, {train, size: 24}), title: nameOf(train, flow.now), note: isUnderWay(train) ? says(train, trains, flow.now).note : brief(train, flow.now).replace(`${nameOf(train, flow.now)} `, ""), onClick: () => onGo({type: "train", key: train.version})});
    if (chosen.type === "train") {
      const train = trains.find((entry) => entry.version === chosen.key), seen = flow.candidates.find((entry) => entry.version === chosen.key);
      if (!train) return null;
      const held = seen ? flow.items.filter((item) => (seen.holds || []).includes(item.key)) : [], missing = (seen?.holds || []).length - held.length;
      const has = channels.filter((channel) => channel.version === train.version);
      return {over: train.is_release ? "Release" : train.version, icon: h(Sign, {train}), title: nameOf(train, flow.now), body: h(React.Fragment, null, lines([...story(train, flow.now), ...more(train, trains, flow.now)]),
        train.blockers.length ? h("p", {style: {...text, color: "var(--color-warn)", fontWeight: 600}}, h("span", {"aria-hidden": "true"}, "▲ "), `Blocked: ${train.blockers.join("; ")}.`) : null,
        held.length ? h(Changes, {items: held, flow, onGo}) : null, missing > 0 ? h("p", {style: quiet}, absent(missing, flow)) : null,
        has.length ? box(has.map((channel) => h(Row, {key: channel.name, icon: h(Stop, {isFull: true}), title: `It is on ${channel.name}`, note: channel.age ? `published ${channel.age} ago` : "", onClick: () => onGo({type: "channel", key: channel.name})}))) : null,
        train.state === "building" ? null : h(Links, {found: release(train.version)}))};
    }
    if (chosen.type === "trains") {
      const found = chosen.key === "way" ? trains.filter(isUnderWay) : trains;
      return {over: "Test versions", title: chosen.key === "way" ? "On their way" : "The day, newest first", body: found.length ? box(found.map(trainRow)) : h("p", {style: quiet}, "None at this moment.")};
    }
    if (chosen.type !== "channel") return undefined;
    const channel = channels.find((entry) => entry.name === chosen.key), train = trains.find((entry) => entry.version === channel?.version);
    return channel ? {over: "Channel", icon: h(Stop, {isFull: isFilled(channel)}), title: channel.name, body: h(React.Fragment, null, lines(channelStory(channel, trains, flow.now)), train ? box(trainRow(train)) : null, h(Links, {found: release(channel.version)}))} : null;
  });

  function Line({page, now, isNarrow, width, chosen, onOpen}) {
    const {trains, channels} = page, names = stops(channels), way = trains.filter(isUnderWay), shown = way.slice(0, 3), isTight = !isNarrow && width < 900;
    const isOpen = (type, key) => chosen?.type === type && chosen.key === key, list = {display: "grid", gap: "0.5rem"};
    return h(Stops, {label: "From on its way to Stable", isNarrow, columns: isTight && names.length > 2 ? "repeat(2, minmax(0, 1fr))" : `minmax(0, 1.5fr) repeat(${names.length}, minmax(0, 1fr))`},
      h(Station, {name: "On its way", isFull: way.length > 0, isNarrow}, h("div", {style: list}, shown.map((train) => {
        const {title, note} = says(train, trains, now);
        return h(Tile, {key: train.version, name: train.version, icon: h(Sign, {train}), title, note, look: train.blockers.length ? "stuck" : "busy", share: progress(train, trains, now), isChosen: isOpen("train", train.version), label: `${title}: ${note}.`, onClick: () => onOpen({type: "train", key: train.version})});
      }), way.length > shown.length ? h("button", {type: "button", className: "sm-flow-button", onClick: () => onOpen({type: "trains", key: "way"})}, `${way.length - shown.length} more`) : null,
      way.length ? null : h("p", {style: {margin: 0, color: MUTED}}, page.waiting ? `${page.waiting} ${page.waiting === 1 ? "change waits" : "changes wait"} for the next test version.` : "Nothing at this moment."))),
      names.map((name) => {
        const channel = channels.find((entry) => entry.name === name) || {name, version: "", age: "", note: "Nobody can say what it has"}, {title, note} = holds(channel, trains, now);
        return h(Station, {key: name, name, isLast: name === "Stable", isFull: isFilled(channel), isNarrow, isEdge: isTight && names.length > 2 && name === "Dev"},
          h(Tile, {name, title, note, look: isFilled(channel) ? "solid" : "quiet", isChosen: isOpen("channel", name), label: `${name}: ${title}${note ? `, ${note}` : ""}.`, onClick: () => onOpen({type: "channel", key: name})}));
      }));
  }

  return function Releases({page: found, part}) {
    const flow = useMemo(() => (found.flow ? at(found.flow, null) : {...NOTHING, now: time(found.read_at)}), [found.flow, found.read_at]);
    // When the coming one is through is said once, in the first sentence; the tile says the same.
    const {next, days} = found.truth, page = {...found, trains: found.trains.map((train) => (next?.due && next.version === train.version ? {...train, expected: next.due} : train))};
    const now = flow.now, blocked = page.trains.filter((train) => isUnderWay(train) && train.blockers.length);
    const passed = days.reduce((sum, day) => sum + day.passed, 0), failed = days.reduce((sum, day) => sum + day.failed, 0);
    return h(Shell, {label: "The line of releases", parts: headline(page, now), unknown: "Nobody can say what is released now.", page, end: time(page.read_at), flow: {...flow, trains: page.trains, channels: page.channels}, folds: [], part,
      warning: blocked.length ? blocked.map((train) => `${nameOf(train, now)} is blocked: ${train.blockers.join("; ")}`).join(". ") + "." : null,
      draw: ({open, chosen, clock, isNarrow, width}) => (page.problem ? null : h(React.Fragment, null, h(Line, {page, now, isNarrow, width, chosen, onOpen: open}),
        clock === "week" && days.length ? h(Days, {title: `Test versions, the last 7 days: ${passed + failed}, ${failed ? `${failed} failed` : "all passed"}`, days, about: WEEK,
          parts: [["passed", "var(--color-ok)", (count) => `${count} passed`], ["failed", "var(--color-bad)", (count) => `${count} failed`]]})
          : h(Day, {trains: page.trains, now, width, isNarrow, chosen, onOpen: open})))});
  };
}
