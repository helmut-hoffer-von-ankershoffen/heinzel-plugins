// The picture: a drawing nobody has to read, and over it the same as a list of real buttons (station by station), so
// mouse, touch, keyboard and screen reader use one thing. A button stands where its mark stands.
import {brief, ORDER, pace, shortVersion, span, stationStory, time, minutesBetween, trainState, trainStory, usualWords, windowWords, workerStory, matches} from "./model.js";
import createMarks, {mix, MUTED, SMALL, WATER} from "./marks.js";

export const GLIDE = 1500;
const EASE = "cubic-bezier(0.45, 0, 0.2, 1)";
const same = (a, b) => a.x === b.x && a.y === b.y && a.scale === b.scale;
const place = (spot) => `translate(${spot.x}px, ${spot.y}px) scale(${spot.scale})`;

/** The way from one spot to the next: along the river, through the channel at every border between. Pure, for tests. */
export function way(was, spot, necks) {
  const frames = [was];
  if (was.column !== spot.column) {
    const isOn = was.column < spot.column, passed = necks.slice(Math.min(was.column, spot.column) + 1, Math.max(was.column, spot.column) + 1);
    for (const neck of isOn ? passed : [...passed].reverse()) frames.push({...neck, scale: Math.min(was.scale, spot.scale)});
  }
  return [...frames, spot];
}
/** Which lines carry a pulse: a change that left the checks, with the line of the worker who checked it. */
export function finished(before, plan) {
  if (!before) return [];
  const now = new Map(plan.dots.map((dot) => [dot.item.key, dot.item.station]));
  const was = new Map(before.dots.map((dot) => [dot.item.key, dot.item.station]));
  return before.threads.filter((thread) => was.get(thread.item) === "checks" && ORDER.indexOf(now.get(thread.item)) > ORDER.indexOf("checks"));
}

export default function createPicture(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useLayoutEffect, useRef, useState} = React;
  const {Mark, Figure, Train} = createMarks(React);

  // Every mark and train goes to its place; when its station changed it travels there along the river.
  function useTravel(plan, spots, {isCalm, speed, isBeside}) {
    const before = useRef(null), nodes = useRef(new Map()), pulses = useRef(null);
    useLayoutEffect(() => {
      const last = before.current, next = new Map(spots.map((spot) => [spot.key, spot]));
      // A new width means new places at once, unless the panel asked for room: then all make way together.
      const canMove = last && !isCalm && last.plan.isDown === plan.isDown && ((last.plan.width === plan.width && last.plan.height === plan.height) || last.isBeside !== isBeside);
      const done = canMove && last.plan !== plan ? finished(last.plan, plan) : [];
      const pulse = done.length ? 420 : 0;
      for (const [key, spot] of next) {
        const node = nodes.current.get(key);
        if (!node) continue;
        node.style.transform = place(spot);
        if (!node.animate || isCalm) continue;
        const was = canMove ? last.next.get(key) : null;
        if (!was) {
          if (last && canMove) node.animate([{opacity: 0}, {opacity: 1}], {duration: GLIDE / 2 / speed});
          else if (!last) node.animate([{transform: place({...spot, x: spot.x - (plan.isDown ? 0 : 26), y: spot.y - (plan.isDown ? 26 : 0)}), opacity: 0}, {transform: place(spot), opacity: 1}],
            {duration: 700, delay: spot.column * 55, easing: "ease-out", fill: "backwards"});
          continue;
        }
        if (same(was, spot)) continue;
        const frames = way(was, spot, plan.necks).map((frame) => ({transform: place(frame)}));
        node.animate(frames, {duration: (was.column === spot.column ? GLIDE / 2 : GLIDE) / speed, delay: done.some((thread) => thread.item === key) ? pulse / speed : 0, easing: EASE, fill: "backwards"});
      }
      if (pulses.current && done.length) for (const thread of done) {
        const line = pulses.current.ownerDocument.createElementNS("http://www.w3.org/2000/svg", "path");
        for (const [name, value] of Object.entries({d: thread.d, fill: "none", stroke: "var(--color-ok)", "stroke-width": 4, "stroke-linecap": "round", pathLength: 1, "stroke-dasharray": "0.14 2"})) line.setAttribute(name, value);
        pulses.current.append(line);
        const run = line.animate([{strokeDashoffset: 0.14}, {strokeDashoffset: -1}], {duration: 800 / speed, easing: "ease-in-out", fill: "forwards"});
        run.onfinish = run.oncancel = () => line.remove();
      }
      if (!last || last.plan !== plan) before.current = {plan, next, isBeside};
    });
    return {pulses, hold: (key) => (node) => { if (node) nodes.current.set(key, node); else nodes.current.delete(key); }};
  }

  function Head({station, flow, plan, isSlow}) {
    const isShort = !plan.isDown && plan.width < 880, isBrief = isShort || plan.isDown, rate = pace(station), change = isBrief ? rate.word : rate.change, isEnd = station.id === "released", isReady = station.id === "candidate", isNew = station.id === "asked" && !isSlow;
    const tone = rate.better ? "var(--color-ok)" : rate.better === false ? "var(--color-warn)" : MUTED;
    const line = {fontSize: isShort ? 11.5 : 12, lineHeight: 1.3, color: MUTED, textWrap: "balance"};
    return h(React.Fragment, null,
      h("span", {style: {whiteSpace: plan.isDown ? "normal" : "nowrap", fontSize: plan.isDown ? 15 : isShort ? 12 : SMALL, color: plan.isDown ? "inherit" : MUTED, fontWeight: plan.isDown ? 600 : 400, lineHeight: 1.2}}, station.title),
      h("span", {style: {fontSize: 28, fontWeight: 620, fontVariantNumeric: "tabular-nums", lineHeight: 1.15, color: station.count ? "inherit" : MUTED}}, station.count === null || station.count === undefined ? "–" : `${station.count}${station.isLeast ? "+" : ""}`),
      h("span", {style: {...line, ...(isSlow ? {color: "var(--color-warn)", fontWeight: 650} : {})}}, isNew ? station.count ? "not begun yet" : "" : isReady ? "wait for the next stable version" : isEnd ? flow.live === false ? "by then" : `in the ${windowWords(flow)}` : isShort ? rate.usual.replace("usually ", "") : rate.usual),
      isSlow ? h("span", {style: {...line, color: "var(--color-warn)", fontWeight: 650}}, isBrief ? "longest step" : "the longest step") : null,
      !isEnd && !isReady && !isNew && change ? h("span", {style: {...line, color: tone}}, rate.better === null ? "" : h("span", {"aria-hidden": "true"}, rate.better ? "▼ " : "▲ "), change) : null);
  }

  // What the pointer or the keyboard is on, in words, next to it.
  function Label({spot, plan, text}) {
    const width = Math.min(280, plan.width - 8), left = Math.max(4, Math.min(plan.width - width - 4, spot.x - width / 2)), isBelow = spot.y < 120;
    return h("div", {"aria-hidden": "true", style: {position: "absolute", left, top: spot.y + (isBelow ? 20 : -18) * (plan.k / 1.5), width, transform: isBelow ? undefined : "translateY(-100%)", pointerEvents: "none", display: "flex", justifyContent: "center", zIndex: 3}},
      h("span", {style: {background: "var(--color-popover)", color: "inherit", border: "1px solid var(--color-border)", borderRadius: "var(--radius-lg, 0.5rem)", boxShadow: "0 6px 20px rgb(0 0 0 / 0.25)", padding: "0.375rem 0.625rem", fontSize: SMALL, lineHeight: 1.35}}, text));
  }

  return function Picture({flow, plan, options, chosen, onChoose, isCalm, isBeside = false, speed = 1}) {
    const [near, setNear] = useState(null), [stop, setStop] = useState("s:asked");
    const root = useRef(null);
    const isFiltered = options.filter !== "all" || Boolean(options.search);
    const isFaint = (item) => isFiltered && !matches(item, options.filter, options.search);
    const spots = [...plan.wagons.map((wagon) => ({key: `t:${wagon.train.version}`, x: wagon.x, y: wagon.y, scale: 1, column: wagon.column})),
      ...plan.dots.map((dot) => ({key: `i:${dot.item.key}`, x: dot.x, y: dot.y, scale: dot.scale, column: ORDER.indexOf(dot.item.station)}))];
    const {hold, pulses} = useTravel(plan, spots, {isCalm, speed, isBeside});
    const slow = flow.slowest && plan.columns.find((column) => column.id === flow.slowest.station);
    const doing = near?.item || (chosen?.type === "item" ? chosen.key : null);
    const target = plan.isDown ? 44 : null;

    // One list per station: its trains, its changes, the rest as a stack, its workers. Buttons say their whole story line.
    const lists = plan.columns.map((column, index) => {
      const station = flow.stations[index], entries = [];
      for (const wagon of plan.wagons.filter((entry) => entry.column === index)) entries.push({id: `t:${wagon.train.version}`, opens: {type: "train", key: wagon.train.version}, x: wagon.x, y: wagon.y, w: wagon.w, h: wagon.h,
        label: `Test version ${shortVersion(wagon.train.version)}. ${trainStory(wagon.train, flow).join(" ")}`, says: `${shortVersion(wagon.train.version)} ${trainState(wagon.train)}, ${wagon.total} ${wagon.total === 1 ? "change" : "changes"}`});
      for (const dot of plan.dots.filter((entry) => entry.item.station === column.id)) {
        if (plan.isDown && dot.aboard) continue; // too small for a finger: the train opens the list of its changes
        const size = target || Math.max(18, 21 * dot.scale);
        entries.push({id: `i:${dot.item.key}`, opens: {type: "item", key: dot.item.key}, item: dot.item.key, x: dot.x, y: dot.y, w: dot.aboard ? 14 * dot.scale + 6 : size, h: size, label: brief(dot.item, flow), says: brief(dot.item, flow)});
      }
      for (const stack of plan.stacks.filter((entry) => entry.id === column.id)) entries.push({id: `k:${stack.id}`, opens: {type: "station", key: stack.id}, x: stack.x, y: stack.y, w: stack.isPlain ? 120 : 34 * plan.k, h: target || 26 * plan.k,
        label: stack.isPlain ? `${stack.count} more, in earlier test versions. Open the list.` : `${stack.count} more in ${station.title}. Open the list.`, says: `${stack.count} more: open the list`});
      for (const one of plan.crewed.filter((entry) => entry.station === column.id)) entries.push({id: `w:${one.worker.key}`, opens: {type: "worker", key: one.worker.key}, item: one.worker.doing, x: one.x, y: one.y, w: target || 20 * plan.k, h: target || 24 * plan.k,
        label: workerStory(one.worker, flow, true), says: workerStory(one.worker, flow, true)});
      return {column, station, entries, head: plan.heads[index]};
    });
    const go = (event) => {
      const [line, entry] = (() => { for (let i = 0; i < lists.length; i += 1) { if (`s:${lists[i].column.id}` === stop) return [i, -1]; const j = lists[i].entries.findIndex((one) => one.id === stop); if (j >= 0) return [i, j]; } return [0, -1]; })();
      const along = plan.isDown ? {ArrowDown: 1, ArrowUp: -1} : {ArrowRight: 1, ArrowLeft: -1}, into = plan.isDown ? {ArrowRight: 1, ArrowLeft: -1} : {ArrowDown: 1, ArrowUp: -1};
      let next = null;
      if (along[event.key]) next = [Math.max(0, Math.min(lists.length - 1, line + along[event.key])), -1];
      else if (into[event.key]) next = [line, Math.max(-1, Math.min(lists[line].entries.length - 1, entry + into[event.key]))];
      else if (event.key === "Home") next = [0, -1];
      else if (event.key === "End") next = [lists.length - 1, -1];
      if (!next) return;
      event.preventDefault();
      const id = next[1] < 0 ? `s:${lists[next[0]].column.id}` : lists[next[0]].entries[next[1]].id;
      setStop(id);
      [...root.current.querySelectorAll("[data-stop]")].find((node) => node.dataset.stop === id)?.focus();
    };
    const isKnown = lists.some((list) => `s:${list.column.id}` === stop || list.entries.some((entry) => entry.id === stop));
    const button = (id, opens, label, spot) => ({key: id, type: "button", "data-stop": id, tabIndex: (isKnown ? stop : "s:asked") === id ? 0 : -1, "aria-label": label, className: "sm-flow-stop",
      onClick: () => { setStop(id); onChoose(opens, spot); }, onFocus: () => { setStop(id); }});
    const nearBy = (entry) => ({onMouseEnter: () => setNear(entry), onMouseLeave: () => setNear(null), onFocus: (event) => { setStop(entry.id); if (event.currentTarget.matches?.(":focus-visible")) setNear(entry); }, onBlur: () => setNear(null)});
    const gradient = plan.isDown ? {x1: 0, x2: 0, y1: 0, y2: 1} : {x1: 0, x2: 1, y1: 0, y2: 0};
    const drawn = {position: "absolute", inset: 0, overflow: "visible", pointerEvents: "none"};
    return h("div", {ref: root, "data-flow-picture": plan.isDown ? "down" : "across", role: "group", "aria-label": `The way of every change, step by step. Arrow keys ${plan.isDown ? "up and down" : "left and right"} go along the line, ${plan.isDown ? "right" : "down"} goes into a step, Enter opens.`,
      onKeyDown: go, style: {position: "relative", width: plan.width, height: plan.height}},
      h("svg", {width: plan.width, height: plan.height, "aria-hidden": "true", style: drawn},
        h("defs", null,
          h("linearGradient", {id: "sm-flow-water", ...gradient}, [["0%", 0.03], ["7%", 0.22], ["88%", 0.22], ["100%", 0.02]].map(([offset, stopOpacity]) => h("stop", {key: offset, offset, style: {stopColor: WATER, stopOpacity}}))),
          h("radialGradient", {id: "sm-flow-slow"}, [["0%", 1], ["45%", 0.75], ["100%", 0]].map(([offset, stopOpacity]) => h("stop", {key: offset, offset, style: {stopColor: mix("var(--color-warn)", 38, "var(--color-background)"), stopOpacity}}))),
          h("clipPath", {id: "sm-flow-bed"}, h("path", {d: plan.river.outline}))),
        h("path", {d: plan.river.outline, fill: "url(#sm-flow-water)", className: "sm-flow-bed", style: {d: `path("${plan.river.outline}")`}}),
        slow ? h("ellipse", {clipPath: "url(#sm-flow-bed)", fill: "url(#sm-flow-slow)", ...(plan.isDown ? {cx: plan.centre, cy: slow.middle, rx: slow.wide * 0.75, ry: slow.size * 0.62} : {cx: slow.middle, cy: plan.centre, rx: slow.size * 0.66, ry: slow.wide * 0.66})}) : null,
        plan.river.streams.map((d, index) => h("path", {key: index, d, className: "sm-flow-bed", style: {d: `path("${d}")`}, fill: "none", stroke: WATER, strokeWidth: 1, opacity: index === 2 ? 0.36 : 0.22})),
        plan.threads.map((thread) => h("path", {key: thread.worker, d: thread.d, fill: "none", stroke: "var(--color-foreground)", strokeWidth: doing === thread.item ? 2 : 1.1, opacity: doing === thread.item ? 0.95 : 0.34})),
        h("g", {ref: pulses}),
        plan.crewed.map(({worker, x, y}) => h("g", {key: worker.key, transform: `translate(${x} ${y}) scale(${plan.k * 0.92})`, color: "var(--color-foreground)"}, h(Figure, {kind: worker.kind}))),
        plan.groups.map((group) => {
          const names = new Map();
          for (const worker of group.workers) { const name = {vm: "test machine", hosted: "test machine", agent: "AI agent"}[worker.kind] || worker.title; names.set(name, (names.get(name) || 0) + 1); }
          return h("g", {key: group.id, fill: MUTED, fontSize: 12}, group.more ? h("text", {x: group.moreAt.x, y: group.moreAt.y + 4, textAnchor: "middle", fontSize: 13, fontWeight: 600}, `+${group.more}`) : null,
            group.isBeside ? null : [...names].map(([name, count], index) => h("text", {key: name, x: group.x, y: group.y + index * 15, textAnchor: "middle"}, count > 1 ? `${count} ${name}s` : name)));
        }),
        plan.wagons.map((wagon) => h("g", {key: wagon.train.version, ref: hold(`t:${wagon.train.version}`), "data-train": wagon.train.version},
          h(Train, {wagon, note: wagon.isBig ? "" : `${span(minutesBetween(time(wagon.train.at), flow.now))} ago`}),
          wagon.isBig ? h("text", {textAnchor: "middle", fontSize: wagon.isTight ? 12 : 13, fill: wagon.isAside ? "var(--color-bad)" : "var(--color-foreground)"},
            [`${wagon.isAside ? "✕ " : ""}${trainState(wagon.train)}`, span(minutesBetween(time(wagon.train.at), flow.now))].map((words, index) => h("tspan", {key: index, ...(wagon.isTight ? {x: 0} : {}), ...(index && !wagon.isTight ? {} : {y: wagon.h / 2 + 20 + index * 14})}, index && !wagon.isTight ? `, ${words}` : words))) : null)),
        plan.dots.map((dot) => h("g", {key: dot.item.key, ref: hold(`i:${dot.item.key}`), "data-key": dot.item.key, "data-station": dot.item.station, className: near?.id === `i:${dot.item.key}` ? "sm-flow-near" : undefined},
          h("g", {opacity: isFaint(dot.item) ? 0.14 : 1}, doing === dot.item.key ? h("circle", {r: 12.5, fill: mix("var(--color-foreground)", 22)}) : null,
            h(Mark, {kind: dot.item.kind, isStuck: Boolean(dot.item.stuck)})))),
        plan.stacks.map((stack) => stack.isPlain ? h("text", {key: stack.id, x: stack.x, y: stack.y + 4, textAnchor: "middle", fontSize: 13, fill: MUTED}, `and ${stack.count} more`)
          : h("g", {key: stack.id, transform: `translate(${stack.x} ${stack.y}) scale(${plan.k * 0.82})`}, [7, 3.5].map((off) => h("rect", {key: off, x: -13 + off / 2, y: -10 - off, width: 26 - off, height: 14, rx: 7, fill: "var(--color-card)", stroke: MUTED, strokeWidth: 1})),
            h("rect", {x: stack.count > 99 ? -17 : -15, y: -10, width: stack.count > 99 ? 34 : 30, height: 20, rx: 10, fill: "var(--color-foreground)"}), h("text", {y: 4.3, textAnchor: "middle", fontSize: stack.count > 99 ? 11 : 12, fontWeight: 700, fill: "var(--color-background)"}, `+${stack.count}`)))),
      h("ol", {role: "list", style: {listStyle: "none", margin: 0, padding: 0}}, lists.map(({column, station, entries, head}) => h("li", {key: column.id},
        h("button", {...button(`s:${column.id}`, {type: "station", key: column.id}, `${station.title}: ${stationStory(station, flow).join(" ")}`, {x: head.x + head.w / 2}), title: usualWords(station, flow) || undefined,
          style: {position: "absolute", left: head.x, top: head.y, width: head.w, height: head.h, display: "flex", flexDirection: "column", alignItems: plan.isDown ? "flex-start" : "center", justifyContent: "flex-start", textAlign: plan.isDown ? "left" : "center",
            padding: plan.isDown ? `14px 0 0 ${head.words}px` : "4px 0 0"}}, h(Head, {station, flow, plan, isSlow: slow === column})),
        entries.length ? h("ul", {role: "list", "aria-label": `In ${station.title}`, style: {listStyle: "none", margin: 0, padding: 0}}, entries.map((entry) => h("li", {key: entry.id},
          h("button", {...button(entry.id, entry.opens, entry.label, entry), ...nearBy(entry), style: {position: "absolute", left: entry.x - entry.w / 2, top: entry.y - entry.h / 2, width: entry.w, height: entry.h}})))) : null))),
      near && !plan.isDown ? h(Label, {spot: {...near, y: near.y - (near.id.startsWith("t:") ? near.h / 2 - 8 : 0)}, plan, text: near.says}) : null);
  };
}
