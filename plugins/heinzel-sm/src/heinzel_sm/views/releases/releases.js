// The Releases tab: one line from "On its way" to Stable with the version at each stop, then the release candidates of
// the day, then the figures behind them, folded behind one sentence each. The words come from model.js.
import {at, release, time} from "../flow/model.js";
import createFrame from "../flow/frame.js";
import createMarks, {mix, MUTED, SMALL, trainColor, WATER} from "../flow/marks.js";
import {tie} from "../flow/panel.js";
import createShell, {NOTHING} from "../flow/shell.js";
import createDay from "./day.js";
import {brief, channelStory, headline, holds, isFilled, isUnderWay, leversWords, more, nameOf, productsWords, progress, says, stepsWords, story, targetsWords, timeWords, tokensWords} from "./model.js";

const STOPS = ["Dev", "Beta", "Stable"];

export default function createReleases(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useMemo} = React;
  const {Tile} = createFrame(React);
  const {Icon} = createMarks(React);
  const Day = createDay(React);

  /** A small train in the colour of its state. */
  const Sign = ({train, size = 26}) => h("svg", {width: size, height: size, viewBox: "-13 -13 26 26", "aria-hidden": "true", style: {flex: "none"}},
    [-6, 6].map((x) => h("circle", {key: x, cx: x, cy: 7, r: 2.2, fill: trainColor(train.state)})),
    h("path", {d: "M-11 -7H3C9 -7 12 -1 12 5.5H-11Z", strokeLinejoin: "round", strokeWidth: 1.6, style: {fill: mix(trainColor(train.state), 30), stroke: trainColor(train.state)}}),
    h("path", {d: "M-8 -3H-3V1H-8ZM0 -3H3.5L6.5 1H0Z", style: {fill: trainColor(train.state)}}));

  const Shell = createShell(sdk, ({text, quiet, Row, Links, Changes}) => (chosen, {trains, channels, ...flow}, onGo) => {
    const lines = (found) => h("p", {style: text}, tie(found.join(" ")));
    const box = (children) => h("div", {style: {margin: "0 -0.5rem"}}, children);
    const trainRow = (train) => h(Row, {key: train.version, icon: h(Sign, {train, size: 24}), title: nameOf(train), note: isUnderWay(train) ? says(train, trains, flow.now).note : brief(train, flow.now).replace(`${nameOf(train)} `, ""), onClick: () => onGo({type: "train", key: train.version})});
    if (chosen.type === "train") {
      const train = trains.find((entry) => entry.version === chosen.key), seen = flow.candidates.find((entry) => entry.version === chosen.key);
      if (!train) return null;
      const held = seen ? flow.items.filter((item) => (seen.holds || []).includes(item.key)) : [], missing = (seen?.holds || []).length - held.length;
      const has = channels.filter((channel) => channel.version === train.version);
      return {over: train.is_release ? "Release" : "Release candidate", icon: h(Sign, {train}), title: train.version, body: h(React.Fragment, null, lines([...story(train, flow.now), ...more(train, trains, flow.now)]),
        train.blockers.length ? h("p", {style: {...text, color: "var(--color-warn)", fontWeight: 600}}, h("span", {"aria-hidden": "true"}, "▲ "), `Blocked: ${train.blockers.join("; ")}.`) : null,
        held.length ? h(Changes, {items: held, flow, onGo}) : null, missing > 0 ? h("p", {style: quiet}, `${missing} more ${missing === 1 ? "is" : "are"} no longer in this window.`) : null,
        has.length ? box(has.map((channel) => h(Row, {key: channel.name, icon: h(Stop, {isFull: true}), title: `It is on ${channel.name}`, note: channel.age ? `${channel.age} old` : "", onClick: () => onGo({type: "channel", key: channel.name})}))) : null,
        train.state === "building" ? null : h(Links, {found: release(train.version)}))};
    }
    if (chosen.type === "trains") {
      const found = chosen.key === "way" ? trains.filter(isUnderWay) : trains;
      return {over: "Release candidates", title: chosen.key === "way" ? "On their way" : "The day, newest first", body: found.length ? box(found.map(trainRow)) : h("p", {style: quiet}, "None at this moment.")};
    }
    if (chosen.type !== "channel") return undefined;
    const channel = channels.find((entry) => entry.name === chosen.key), train = trains.find((entry) => entry.version === channel?.version);
    return channel ? {over: "Channel", icon: h(Stop, {isFull: isFilled(channel)}), title: channel.name, body: h(React.Fragment, null, lines(channelStory(channel, trains, flow.now)), train ? box(trainRow(train)) : null, h(Links, {found: release(channel.version)}))} : null;
  });

  const Stop = ({isFull}) => h("span", {"aria-hidden": "true", style: {width: 14, height: 14, boxSizing: "border-box", borderRadius: 999, flex: "none", border: `3px solid ${WATER}`, background: isFull ? WATER : "var(--color-background)"}});

  /** One stop of the line: its dot, its name, the rail to the next one, and what stands there. */
  function Station({name, isLast, isFull, isNarrow, isEdge, children}) {
    const rail = {"aria-hidden": "true", style: isNarrow ? {position: "absolute", left: 5, top: "1.75rem", bottom: "-0.25rem", width: 4, background: mix(WATER, 45)} : {flex: 1, height: 4, background: mix(WATER, 45), marginRight: isEdge ? 0 : -14}};
    return h("li", {style: {display: "grid", alignContent: "start", gap: "0.5rem", minWidth: 0, position: "relative", paddingLeft: isNarrow ? "1.75rem" : 0}},
      h("div", {style: {display: "flex", alignItems: "center", gap: isNarrow ? 0 : "0.625rem", minHeight: "1.5rem"}}, h("span", {style: {display: "inline-flex", ...(isNarrow ? {position: "absolute", left: 0} : {})}}, h(Stop, {isFull})),
        h("strong", {style: {fontSize: "1.125rem", fontWeight: 620, whiteSpace: "nowrap"}}, name), isLast || isNarrow ? null : h("span", rail)), isLast || !isNarrow ? null : h("span", rail),
      children);
  }

  function Line({page, now, isNarrow, width, chosen, onOpen}) {
    const {trains, channels} = page, way = trains.filter(isUnderWay), shown = way.slice(0, 3), isTight = !isNarrow && width < 900;
    const isOpen = (type, key) => chosen?.type === type && chosen.key === key, list = {display: "grid", gap: "0.5rem"};
    return h("ol", {"aria-label": "From on its way to Stable", style: {listStyle: "none", margin: 0, padding: "0.75rem 0 1rem", display: "grid", gap: isNarrow ? "1rem" : isTight ? "1.25rem 0.875rem" : "0.875rem", borderTop: "1px solid var(--color-border)", borderBottom: "1px solid var(--color-border)",
      gridTemplateColumns: isNarrow ? "minmax(0, 1fr)" : isTight ? "repeat(2, minmax(0, 1fr))" : "minmax(0, 1.5fr) repeat(3, minmax(0, 1fr))"}},
      h(Station, {name: "On its way", isFull: way.length > 0, isNarrow}, h("div", {style: list}, shown.map((train) => {
        const {title, note} = says(train, trains, now);
        return h(Tile, {key: train.version, name: train.version, icon: h(Sign, {train}), title, note, look: train.blockers.length ? "warn" : "busy", share: progress(train, trains, now), isChosen: isOpen("train", train.version), label: `${title}: ${note}.`, onClick: () => onOpen({type: "train", key: train.version})});
      }), way.length > shown.length ? h("button", {type: "button", className: "sm-flow-button", onClick: () => onOpen({type: "trains", key: "way"})}, `${way.length - shown.length} more`) : null,
      way.length ? null : h("p", {style: {margin: 0, color: MUTED}}, page.waiting ? `Nothing. ${page.waiting} ${page.waiting === 1 ? "change waits" : "changes wait"} on main for the next one.` : "Nothing at this moment."))),
      STOPS.map((name) => {
        const channel = channels.find((entry) => entry.name === name) || {name, version: "", age: "", note: "sm does not say what it has"}, {title, note} = holds(channel, trains);
        return h(Station, {key: name, name, isLast: name === "Stable", isFull: isFilled(channel), isNarrow, isEdge: isTight && name === "Dev"},
          h(Tile, {name, title, note, look: isFilled(channel) ? "solid" : "quiet", isChosen: isOpen("channel", name), label: `${name}: ${title}${note ? `, ${note}` : ""}.`, onClick: () => onOpen({type: "channel", key: name})}));
      }));
  }

  /** `bodies` draws what is behind each fold: targets, time, levers, tokens, steps, products, older. */
  return function Releases({page, part, bodies}) {
    const flow = useMemo(() => (page.flow ? at(page.flow, null) : {...NOTHING, now: time(page.read_at)}), [page.flow, page.read_at]);
    const {measures, delivery, headline: steps, tiles} = page.more, now = flow.now, blocked = page.trains.filter((train) => isUnderWay(train) && train.blockers.length);
    const channels = STOPS.map((name) => page.channels.find((entry) => entry.name === name)).filter(Boolean);
    const folds = [measures && ["targets", "Targets", targetsWords(measures), bodies.targets], measures?.parts.length && ["time", "Where the time goes", timeWords(measures.parts), bodies.time],
      measures?.levers.length && ["levers", "Levers", leversWords(measures.levers), bodies.levers], measures?.tokens && ["tokens", "Tokens", tokensWords(measures.tokens), bodies.tokens],
      ["steps", "Step by step", stepsWords(page.trains, steps), bodies.steps], delivery.length && ["products", "Every product", productsWords(delivery), bodies.products], tiles.length && ["older", "Older figures", "What this sm measured before it had targets.", bodies.older]].filter(Boolean);
    return h(Shell, {label: "The line of releases", parts: headline({...page, channels}), unknown: "Nobody can say what is released now.", page, end: time(page.read_at), flow: {...flow, trains: page.trains, channels: page.channels}, folds, part,
      warning: blocked.length ? blocked.map((train) => `${nameOf(train)} is blocked: ${train.blockers.join("; ")}`).join(". ") + "." : null,
      draw: ({open, chosen, isNarrow, width}) => (page.problem ? null : h(React.Fragment, null, h(Line, {page, now, isNarrow, width, chosen, onOpen: open}),
        h(Day, {trains: page.trains, now, width, isNarrow, chosen, onOpen: open})))});
  };
}
