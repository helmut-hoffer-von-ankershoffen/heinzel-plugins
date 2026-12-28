// What stands around the picture: filters and search, the legend, who is at work, the bar that plays the past.
import {clock, fromWords, KINDS, plural, time, when} from "./model.js";
import {FULL, hosts} from "./layout.js";
import createFrame from "./frame.js";
import createMarks, {mix, MUTED, SMALL, WATER} from "./marks.js";
import {tie} from "./panel.js";

export const FILTERS = [["all", "All"], ["mine", "You asked for"], ["bugs", "Bugs"], ["stuck", "Stuck"]];
export const SPEEDS = [[600, "fast"], [120, "slow"]]; // how many seconds of the past pass in one
/** The agents at work: all of them, and those of whom nobody knows which change they work on. */
export function agents(flow) {
  const busy = flow.workers.filter((worker) => worker.kind === "agent" && worker.state === "busy"), items = new Set(flow.items.map((item) => item.key));
  return {all: busy.length, lost: busy.filter((worker) => !items.has(worker.doing))};
}

/** A Mac that waits goes on by itself: said there, or a reader asks what he has to do. */
const calm = (note) => (/^waits\b/.test(note) ? `${note}, goes on by itself` : note);

export default function createAround(sdk) {
  const React = sdk.React, h = React.createElement;
  const {Icon, Person} = createMarks(React), {Segments} = createFrame(React);

  function Filters({options, onChange, count, total}) {
    const isFiltered = options.filter !== "all" || options.search;
    return h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.5rem", minWidth: 0}},
      h(Segments, {label: "Show", options: FILTERS, value: options.filter, onChange: (filter) => onChange({...options, filter})}),
      h("input", {type: "search", value: options.search, placeholder: "Words, number or version", "aria-label": "Search changes by words, number or version", className: "sm-flow-search", onChange: (event) => onChange({...options, search: event.target.value})}),
      h("span", {role: "status", style: {color: MUTED, fontSize: SMALL, whiteSpace: "nowrap"}}, isFiltered ? (count ? `${count} of ${plural(total, "change")}` : "Nothing matches") : ""));
  }

  // Who is at work: the agents, also those sm does not know the change of, and the Macs in the words of the Machines tab.
  // On a good day a Mac that waits is no trouble and has no line; one that is not reached says what it has.
  function Crew({flow, isGood = false, away = () => "", onChoose}) {
    const rows = hosts(flow).filter(({machine}) => !isGood || !/^waits\b/.test(machine.note || "")), {all, lost} = agents(flow), name = (words) => h("span", {style: {color: "var(--color-foreground)", fontWeight: 600}}, words);
    if (!rows.length && !all) return null;
    const aside = (machine) => (/^not reached/.test(machine.note) && away(machine.title) ? `; ${away(machine.title)}` : "");
    return h("div", {role: "group", "aria-label": "Who is at work", style: {display: "flex", flexWrap: "wrap", gap: "0 0.25rem", alignItems: "center", fontSize: SMALL, color: MUTED}},
      all ? h("button", {type: "button", className: "sm-flow-quiet", onClick: () => onChoose({type: "agents", key: "all"})}, h(Person, {kind: "agent", size: 20}), h("span", null, name(plural(all, "agent")), tie(` at work${lost.length < all ? `, ${all - lost.length === all ? "all" : all - lost.length} on changes in this picture` : ""}`))) : null,
      rows.map(({machine, busy, places}) => h("button", {key: machine.key, type: "button", className: "sm-flow-quiet", onClick: () => onChoose({type: "worker", key: machine.key})}, h(Person, {kind: "vm", size: 20}),
        h("span", null, name(machine.title), ` ${machine.note ? calm(machine.note) + aside(machine) : (machine.state === "off" ? "off" : places === null ? "not known" : `tests in ${busy.length} of ${places} places`)}`))));
  }

  /** What the signs of the changes mean, in one line under the picture: a word for each sign that is on it. */
  function Signs({items}) {
    const words = {bug: "a bug", feature: "something new", chore: "upkeep", release: "a version"}, kinds = Object.keys(KINDS).filter((kind) => items.some((item) => item.kind === kind)), isOther = items.some((item) => !KINDS[item.kind]);
    const sign = (kind, said) => h("span", {key: said, style: {display: "inline-flex", alignItems: "center", gap: 5, whiteSpace: "nowrap"}}, h(Icon, {kind, size: 18}), said);
    return kinds.length || isOther ? h("p", {"data-signs": "", style: {margin: "0 0.5rem", display: "flex", flexWrap: "wrap", gap: "0.125rem 1rem", fontSize: SMALL, color: MUTED}}, kinds.map((kind) => sign(kind, words[kind])), isOther ? sign(null, "not known") : null) : null;
  }

  /** The signs, behind the (i) of the picture: only what is on it now, in the words the rest of the page uses. */
  function Legend({flow}) {
    const has = (test) => flow.items.some(test), at = (kind) => flow.workers.some((worker) => worker.kind === kind && worker.state === "busy" && worker.doing);
    const entry = (icon, words) => h("span", {key: words, style: {display: "inline-flex", alignItems: "center", gap: 5, whiteSpace: "nowrap"}}, icon, words);
    const kinds = Object.keys(KINDS).filter((kind) => has((item) => item.kind === kind)).map((kind) => entry(h(Icon, {kind, size: 18}), KINDS[kind].toLowerCase()));
    return h("div", {"aria-hidden": "true", style: {display: "flex", flexWrap: "wrap", gap: "0.125rem 0.75rem", fontSize: 12, color: MUTED, alignItems: "center"}},
      kinds, has((item) => !KINDS[item.kind]) ? entry(h(Icon, {kind: null, size: 18}), "other change") : null,
      has((item) => item.stuck) ? entry(h("svg", {width: 14, height: 14, viewBox: "-6 -6 12 12"}, h("circle", {r: 5, fill: "var(--color-warn)"}), h("path", {d: "M0 -2.4V0.5M0 2.3V2.4", stroke: "var(--color-card)", strokeWidth: 1.5, strokeLinecap: "round"})), "stuck") : null,
      at("agent") ? entry(h(Person, {kind: "agent", size: 18}), "AI agent at work") : null, at("vm") || at("hosted") ? entry(h(Person, {kind: "vm", size: 18}), "test machine") : null,
      flow.stations.some((station) => station.id !== "candidate" && station.count > FULL) ? entry(h("span", {style: {padding: "0 5px", borderRadius: 8, background: "var(--color-foreground)", color: "var(--color-background)", fontSize: 10.5, fontWeight: 700, lineHeight: "15px"}}, "+9"), "more, not drawn") : null,
      [["accepted", "var(--color-ok)", "test version that passed"], ["rejected", "var(--color-bad)", "one that failed"]].filter(([state]) => flow.candidates.some((train) => train.state === state))
        .map(([, background, words]) => entry(h("span", {style: {width: 16, height: 10, borderRadius: "3px 7px 3px 3px", border: `2px solid ${background}`, boxSizing: "border-box"}}), words)));
  }

  // The window as a strip: what reached main per hour, a mark per release candidate; the slider lies over it.
  function Replay({flow, moment, isPlaying, speed, isNarrow, says = "", onMoment, onPlay, onSpeed}) {
    const start = time(flow.since), end = time(flow.as_of), length = Math.max(1, end - start), value = moment ?? end;
    const share = (at) => `${Math.max(0, Math.min(1, (at - start) / length)) * 100}%`;
    const hours = (flow.hours || []).filter((hour) => Number.isInteger(hour.merged) && time(hour.at) + 3_600_000 > start), most = Math.max(1, ...hours.map((hour) => hour.merged));
    const words = moment === null ? "Now" : when(value, end).replace(/^./, (letter) => letter.toUpperCase());
    // What just happened stands over the bar, so that a mark that moves has a name.
    // On a phone the picture is longer than the screen: words and controls stay in reach below it while the past is shown.
    return h("div", {style: {minWidth: 0, ...(isNarrow && moment !== null ? {position: "sticky", bottom: 0, zIndex: 4, background: "var(--color-background)", borderTop: "1px solid var(--color-border)", padding: "0.5rem 0 calc(0.5rem + var(--hz-viewport-safe-bottom, 0px))"} : {})}}, h("p", {style: {margin: "0 0 0.25rem", minHeight: moment !== null ? "2.8em" : "1.4em", lineHeight: 1.4, color: moment === null ? MUTED : undefined, fontSize: moment === null ? SMALL : undefined}}, moment === null ? isNarrow ? "How the day went: press play." : "How the day went: press play and watch every change move. A green mark is a test version that passed, a red one failed." : says || "Nothing has moved yet."), h("div", {role: "group", "aria-label": "Play the past hours", style: {display: "flex", alignItems: "center", gap: "0.5rem", minWidth: 0,
}},
      h("button", {type: "button", className: "sm-flow-play", "aria-label": isPlaying ? "Pause" : moment === null ? "Play the past hours" : "Play", title: isPlaying ? "Pause" : "Play", onClick: onPlay},
        h("svg", {width: 20, height: 20, viewBox: "0 0 24 24", fill: "currentColor", "aria-hidden": "true"}, h("path", {d: isPlaying ? "M7 5h4v14H7zM13 5h4v14h-4z" : "M8 5l11 7-11 7z"}))),
      h("div", {style: {position: "relative", flex: "1 1 auto", minWidth: 0, height: 52}},
        h("div", {"aria-hidden": "true", style: {position: "absolute", inset: "0 0 16px 0"}},
          hours.map((hour) => h("div", {key: hour.at, style: {position: "absolute", left: share(Math.max(start, time(hour.at))), right: `calc(100% - ${share(Math.min(end, time(hour.at) + 3_600_000))} + 2px)`, bottom: 0, height: `${(hour.merged / most) * 100}%`, minHeight: 1,
            background: mix(WATER, time(hour.at) < value ? 62 : 26), borderRadius: "2px 2px 0 0"}})),
          flow.candidates.filter((train) => time(train.at) > start && (train.state === "accepted" || train.state === "rejected")).map((train) => h("div", {key: train.version, style: {position: "absolute", left: share(time(train.at)), bottom: -5, width: isNarrow ? 4 : 7, height: 7, marginLeft: isNarrow ? -2 : -3.5, borderRadius: 2,
            background: train.state === "accepted" ? "var(--color-ok)" : "var(--color-bad)", transform: train.state === "accepted" ? undefined : "rotate(45deg)"}})),
          h("div", {style: {position: "absolute", left: share(value), top: 0, bottom: -8, width: 2, marginLeft: -1, background: "var(--color-foreground)"}})),
        h("input", {type: "range", min: 0, max: Math.round(length / 60_000), step: 1, value: Math.round((value - start) / 60_000), "aria-label": "Moment shown", "aria-valuetext": words, className: "sm-flow-range",
          onChange: (event) => { const at = Number(event.target.value); onMoment(at >= Math.round(length / 60_000) ? null : start + at * 60_000); }}),
        h("div", {"aria-hidden": "true", style: {position: "absolute", left: 0, right: 0, bottom: -4, display: "flex", justifyContent: "space-between", fontSize: 11, color: MUTED, pointerEvents: "none"}}, h("span", null, fromWords(start, end)), h("span", null, isNarrow ? "" : "changes that got in, per hour"), h("span", null, clock(end)))),
      h("div", {style: {flex: "none", width: moment === null ? "3rem" : isNarrow ? "7.25rem" : "9rem", display: "grid", justifyItems: "end", fontSize: SMALL, lineHeight: 1.3}}, h("strong", {style: {fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap"}}, words),
        moment === null ? null : h("span", {style: {display: "flex"}}, h("button", {type: "button", className: "sm-flow-quiet", onClick: onSpeed, "aria-label": `Speed: ${speed[1]}. Change.`, title: "Speed"}, speed[1]),
          h("button", {type: "button", className: "sm-flow-quiet", onClick: () => onMoment(null)}, "To now")))));
  }

  return {Filters, Crew, Legend, Replay, Signs};
}
