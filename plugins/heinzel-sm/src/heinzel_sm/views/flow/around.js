// What stands around the picture: filters and search, the legend and the Macs, the replay.
import {clock, KINDS, plural, time, when} from "./model.js";
import {hosts} from "./layout.js";
import createFrame from "./frame.js";
import createMarks, {mix, MUTED, SMALL, WATER} from "./marks.js";

export const FILTERS = [["all", "All"], ["mine", "You asked for"], ["bugs", "Bugs"], ["stuck", "Needs somebody"]];
export const SPEEDS = [60, 600];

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

  // The Macs that test, each with the words the Machines tab says of it.
  function Hosts({flow, onChoose}) {
    const rows = hosts(flow);
    if (!rows.length) return null;
    return h("div", {role: "group", "aria-label": "The Macs that test", style: {display: "flex", flexWrap: "wrap", gap: "0 0.25rem", alignItems: "center", fontSize: SMALL, color: MUTED}}, h("span", null, "The Macs that test:"),
      rows.map(({machine, busy, places}) => h("button", {key: machine.key, type: "button", className: "sm-flow-quiet", onClick: () => onChoose({type: "worker", key: machine.key})},
        h("span", {style: {color: "var(--color-foreground)"}}, machine.title), machine.note || (machine.state === "off" ? "off" : places === null ? "not known" : `${busy.length} of ${places} in use`))));
  }

  /** Only what is on the picture now, in the words the rest of the page uses. */
  function Legend({flow, isNarrow}) {
    const has = (test) => flow.items.some(test), at = (kind) => flow.workers.some((worker) => worker.kind === kind && worker.state === "busy" && worker.doing);
    const entry = (icon, words) => h("span", {key: words, style: {display: "inline-flex", alignItems: "center", gap: 5, whiteSpace: "nowrap"}}, icon, words);
    const kinds = Object.keys(KINDS).filter((kind) => has((item) => item.kind === kind)).map((kind) => entry(h(Icon, {kind, size: 18}), KINDS[kind].toLowerCase()));
    return h("div", {"aria-hidden": "true", style: {display: "flex", flexWrap: "wrap", gap: "0.125rem 0.75rem", justifyContent: isNarrow ? "flex-start" : "flex-end", fontSize: 12, color: MUTED, alignItems: "center"}},
      kinds, has((item) => !KINDS[item.kind]) ? entry(h(Icon, {kind: null, size: 18}), "other change") : null,
      has((item) => item.stuck) ? entry(h("svg", {width: 14, height: 14, viewBox: "-6 -6 12 12"}, h("circle", {r: 5, fill: "var(--color-warn)"}), h("path", {d: "M0 -2.4V0.5M0 2.3V2.4", stroke: "var(--color-card)", strokeWidth: 1.5, strokeLinecap: "round"})), "needs somebody") : null,
      at("agent") ? entry(h(Person, {kind: "agent", size: 18}), "AI agent at work") : null, at("vm") ? entry(h(Person, {kind: "vm", size: 18}), "test machine") : null, at("hosted") ? entry(h(Person, {kind: "hosted", size: 18}), "test machine at GitHub") : null,
      [["accepted", "var(--color-ok)", "none", "test version passed"], ["rejected", "var(--color-bad)", "rotate(45deg)", "test version failed"]].filter(([state]) => flow.candidates.some((train) => train.state === state))
        .map(([, background, transform, words]) => entry(h("span", {style: {width: 7, height: 7, borderRadius: 2, background, transform}}), words)));
  }

  // The window as a strip: what reached main per hour, a mark per release candidate; the slider lies over it.
  function Replay({flow, moment, isPlaying, speed, isNarrow, onMoment, onPlay, onSpeed}) {
    const start = time(flow.since), end = time(flow.as_of), length = Math.max(1, end - start), value = moment ?? end;
    const share = (at) => `${Math.max(0, Math.min(1, (at - start) / length)) * 100}%`;
    const hours = (flow.hours || []).filter((hour) => Number.isInteger(hour.merged) && time(hour.at) + 3_600_000 > start), most = Math.max(1, ...hours.map((hour) => hour.merged));
    const words = moment === null ? "Now" : when(value, end).replace(/^./, (letter) => letter.toUpperCase());
    return h("div", {role: "group", "aria-label": "Play the past hours", style: {display: "flex", alignItems: "center", gap: "0.5rem", minWidth: 0,
      // On a phone the line is longer than the screen: the controls stay in reach while the past is shown.
      ...(isNarrow && moment !== null ? {position: "sticky", top: 0, zIndex: 4, background: "var(--color-background)", borderBottom: "1px solid var(--color-border)", padding: "0.25rem 0 0.5rem"} : {})}},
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
          onChange: (event) => { const at = start + Number(event.target.value) * 60_000; onMoment(at >= end - 60_000 ? null : at); }}),
        h("div", {"aria-hidden": "true", style: {position: "absolute", left: 0, right: 0, bottom: -4, display: "flex", justifyContent: "space-between", fontSize: 11, color: MUTED, pointerEvents: "none"}}, h("span", null, clock(start)), h("span", null, isNarrow ? "" : "changes that got in, per hour"), h("span", null, clock(end)))),
      h("div", {style: {flex: "none", width: isNarrow ? "7.25rem" : "9rem", display: "grid", justifyItems: "end", fontSize: SMALL, lineHeight: 1.3}}, h("strong", {style: {fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap"}}, words),
        h("span", {style: {display: "flex"}}, h("button", {type: "button", className: "sm-flow-quiet", onClick: onSpeed, "aria-label": `Speed: ${speed} times. Change.`, title: "Speed"}, `${speed}×`),
          moment === null ? null : h("button", {type: "button", className: "sm-flow-quiet", onClick: () => onMoment(null)}, "To now"))));
  }

  return {Filters, Hosts, Legend, Replay};
}
