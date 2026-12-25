// One panel for anything on the line: its story in sentences, the time each step took against the usual one, its links.
import {itWords, absent, KINDS, links, listed, outlook, release, shortVersion, span, stationStory, steps, story, time, trainState, trainStory, underWay, whereabouts, workerStory} from "./model.js";
import {finished} from "./today.js";
import createMarks, {MUTED, SMALL, trainColor, WATER} from "./marks.js";

export const PANEL = 372;
/** A number stays on one line with its unit. */
export const tie = (words) => words.replace(/(\d) (?=(min|h|days?|%)\b|%)/g, "$1\u00a0").replace(/(\d\u00a0h) (?=\d)/g, "$1\u00a0");

/** `extend` gives a tab its own kinds of story: from the building blocks it makes `(chosen, flow, onGo) => found`. */
export default function createPanel(sdk, extend = null) {
  const React = sdk.React, h = React.createElement;
  const {useEffect, useRef} = React;
  const {Icon, Person} = createMarks(React);
  const open = (href) => (sdk.openLink || ((url) => window.open(url, "_blank", "noopener")))(href);
  const text = {margin: 0, overflowWrap: "anywhere"};
  const quiet = {...text, color: MUTED, fontSize: SMALL};

  function Links({found}) {
    if (!found.length) return null;
    return h("div", {style: {display: "flex", flexWrap: "wrap", gap: "0.5rem"}}, found.map(({label, href}) =>
      h("button", {key: href, type: "button", "data-href": href, className: "sm-flow-button", onClick: () => open(href)}, label, h("span", {"aria-hidden": "true"}, " ↗"))));
  }
  function Row({icon, title, note, onClick}) {
    return h("button", {type: "button", className: "sm-flow-row", onClick}, icon, h("span", {style: {flex: "1 1 auto", minWidth: 0}},
      h("span", {style: {display: "block", overflowWrap: "anywhere"}}, title), note ? h("span", {style: {display: "block", color: MUTED, fontSize: SMALL}}, note) : null), h("span", {"aria-hidden": "true", style: {color: MUTED}}, "›"));
  }
  function Changes({items, flow, onGo}) {
    return h("ul", {role: "list", style: {listStyle: "none", margin: "0 -0.5rem", padding: 0}}, items.map((item) => h("li", {key: item.key}, h(Row, {
      icon: h(Icon, {kind: item.kind, isStuck: Boolean(item.stuck), size: 24}), title: item.title, onClick: () => onGo({type: "item", key: item.key}),
      note: whereabouts(item, flow)}))));
  }

  // Each step: a bar for its time, a line where the usual time ends.
  function Steps({item, flow}) {
    const rows = steps(item, flow).filter((row) => row.station !== "released");
    // A step that took days must not press the others flat: the scale ends at three times the longest usual time.
    const usual = Math.max(0, ...rows.map((row) => row.usual || 0)), longest = Math.max(1, ...rows.map((row) => row.minutes));
    const most = Math.max(usual * 1.1, usual ? Math.min(longest, usual * 3) : longest);
    const share = (minutes) => `${Math.min(100, Math.max(1.5, (minutes / most) * 100))}%`;
    if (!rows.length) return null;
    return h("section", {"aria-label": "Time per step"}, h("ul", {role: "list", style: {listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "0.5rem"}}, rows.map((row) => {
      const color = row.slow ? "var(--color-warn)" : WATER;
      return h("li", {key: row.station}, h("div", {style: {display: "flex", justifyContent: "space-between", gap: "0.75rem", fontSize: SMALL}},
        h("span", null, row.title, row.visits > 1 ? h("span", {style: {color: MUTED}}, `, ${row.visits} rounds`) : null, row.here ? h("span", {style: {color: MUTED}}, ", now") : null),
        h("span", {style: {whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums"}}, h("strong", {style: {color: row.slow ? color : "inherit"}}, span(row.minutes)), h("span", {style: {color: MUTED}}, row.usual === null ? ", usual time unknown" : `, usually ${span(row.usual)}`))),
      h("div", {"aria-hidden": "true", style: {position: "relative", height: 8, marginTop: 4, borderRadius: 4, background: "var(--color-muted)"}},
        h("div", {style: {width: share(row.minutes), height: "100%", borderRadius: 4, background: color, opacity: row.here ? 0.65 : 1}}),
        row.usual === null ? null : h("div", {style: {position: "absolute", left: share(row.usual), top: -3, bottom: -3, width: 2, background: "var(--color-foreground)"}})));
    })), h("p", {style: {...quiet, marginTop: "0.375rem"}}, "The line on each bar marks the usual time."));
  }

  function Item({item, flow, onGo}) {
    const worker = flow.workers.find((entry) => entry.key === item.worker) || flow.workers.find((entry) => entry.doing === item.key);
    const train = flow.candidates.find((entry) => entry.version === item.version);
    const ids = [["Issue", item.bead], ["Branch", item.branch], ["Commit", item.sha?.slice(0, 10)], ["To do", ["at once", "next", "later", "some day"][item.priority]], ["Repository", item.repo]].filter(([, value]) => value);
    return h(React.Fragment, null, h("p", {style: text}, tie(story(item, flow))),
      item.stuck ? h("p", {style: {...text, color: "var(--color-warn)", fontWeight: 600}}, h("span", {"aria-hidden": "true"}, "▲ "), `Needs somebody: ${item.stuck}.`) : item.waits ? h("p", {style: text}, `Nobody has to do anything: it ${itWords(item.waits)}.`) : null,
      outlook(item, flow) ? h("p", {style: text}, tie(outlook(item, flow))) : null,
      h(Steps, {item, flow}),
      worker || train ? h("div", {style: {margin: "0 -0.5rem"}}, worker ? h(Row, {icon: h(Person, {kind: worker.kind}), title: worker.title, note: workerStory(worker, flow), onClick: () => onGo({type: "worker", key: worker.key})}) : null,
        train ? h(Row, {icon: h("span", {"aria-hidden": "true", style: {width: 22, height: 14, borderRadius: "4px 9px 4px 4px", border: `2px solid ${trainColor(train.state)}`, flex: "none"}}), title: `Test version ${shortVersion(train.version)}`, note: `${trainState(train)}`, onClick: () => onGo({type: "train", key: train.version})}) : null) : null,
      h(Links, {found: links(item)}),
      ids.length ? h("details", null, h("summary", {className: "sm-flow-more"}, "Details"), h("dl", {style: {display: "grid", gridTemplateColumns: "auto 1fr", gap: "0.25rem 0.75rem", margin: 0, fontSize: SMALL}},
        ids.map(([name, value]) => h(React.Fragment, {key: name}, h("dt", {style: {color: MUTED}}, name), h("dd", {style: {margin: 0, overflowWrap: "anywhere"}}, value))))) : null);
  }

  const own = extend?.({h, text, quiet, Row, Links, Changes, Icon, Person, Story: Item});
  /** Title and body for what was chosen; null when it is no longer there. */
  function content(chosen, flow, onGo) {
    const found = own?.(chosen, flow, onGo);
    if (found !== undefined) return found;
    if (chosen.type === "item") {
      const item = flow.items.find((entry) => entry.key === chosen.key);
      return item && {over: KINDS[item.kind] || "Change", icon: h(Icon, {kind: item.kind, isStuck: Boolean(item.stuck), size: 26}), title: item.title, body: h(Item, {item, flow, onGo})};
    }
    if (chosen.type === "train") {
      const train = flow.candidates.find((entry) => entry.version === chosen.key);
      if (!train) return null;
      const held = flow.items.filter((item) => (train.holds || []).includes(item.key)), missing = (train.holds || []).length - held.length;
      return {over: "Test version", title: train.version, body: h(React.Fragment, null, h("p", {style: text}, tie(trainStory(train, flow).join(" "))), h(Changes, {items: held, flow, onGo}),
        missing > 0 ? h("p", {style: quiet}, absent(missing, flow)) : null, h(Links, {found: release(train.version)}))};
    }
    if (chosen.type === "worker") {
      const worker = flow.workers.find((entry) => entry.key === chosen.key);
      if (!worker) return null;
      const doing = flow.items.filter((item) => item.key === worker.doing);
      return {over: {agent: "Heinzel at work", vm: "Test machine", hosted: "Test machine at GitHub", machine: "Mac", loop: "Service"}[worker.kind] || "Worker", icon: h(Person, {kind: worker.kind, size: 26}), title: worker.title,
        body: h(React.Fragment, null, h("p", {style: text}, tie(workerStory(worker, flow))), h(Changes, {items: doing, flow, onGo}))};
    }
    if (chosen.type === "list" && chosen.key === "finished") {
      const rows = new Map(finished(flow, chosen.from).rows.map((row) => [row.key, row.note]));
      return {over: "Changes", title: "Finished: you can use them", body: h("ul", {role: "list", style: {listStyle: "none", margin: "0 -0.5rem", padding: 0}}, flow.items.filter((item) => rows.has(item.key)).sort((a, b) => [...rows.keys()].indexOf(a.key) - [...rows.keys()].indexOf(b.key)).map((item) => h("li", {key: item.key},
        h(Row, {icon: h(Icon, {kind: item.kind, size: 24}), title: item.title, note: rows.get(item.key), onClick: () => onGo({type: "item", key: item.key})}))))};
    }
    if (chosen.type === "list") {
      const items = listed(flow, chosen.key), missing = chosen.key === "under-way" ? underWay(flow, items.length) - items.length : 0;
      return {over: "Changes", title: chosen.key === "stuck" ? "They need somebody" : "Being worked on", body: items.length ? h(React.Fragment, null, h(Changes, {items, flow, onGo}), missing > 0 ? h("p", {style: quiet}, absent(missing, flow)) : null) : h("p", {style: quiet}, "None at this moment.")};
    }
    const station = flow.stations.find((entry) => entry.id === chosen.key);
    const here = flow.items.filter((item) => item.station === chosen.key).sort((a, b) => (chosen.key === "released" ? time(b.since) - time(a.since) : time(a.since) - time(b.since)));
    const crew = flow.workers.filter((worker) => worker.state === "busy" && here.some((item) => item.key === worker.doing));
    return station && {over: "Step", title: station.title, body: h(React.Fragment, null, h("p", {style: text}, tie(stationStory(station, flow).join(" "))), h(Changes, {items: here, flow, onGo}),
      station.count > here.length ? h("p", {style: quiet}, absent(station.count - here.length, flow)) : null,
      crew.length ? h("div", {style: {margin: "0 -0.5rem"}}, crew.map((worker) => h(Row, {key: worker.key, icon: h(Person, {kind: worker.kind}), title: worker.title, note: workerStory(worker, flow, true), onClick: () => onGo({type: "worker", key: worker.key})}))) : null)};
  }

  return function Panel({chosen, flow, isSheet, isDrawer = false, isBeside, side, canGoBack, onGo, onBack, onClose}) {
    const box = useRef(null), title = useRef(null);
    const found = content(chosen, flow, onGo) || {over: "", title: "No longer there", body: h("p", {style: quiet}, "It moved too long ago to be on this page.")};
    useEffect(() => { title.current?.focus({preventScroll: true}); if (box.current) box.current.scrollTop = 0; }, [chosen.type, chosen.key]);
    const onKeyDown = (event) => {
      if (event.key === "Escape") { event.stopPropagation(); onClose(); return; }
      if (event.key !== "Tab" || !isSheet) return; // a sheet covers the page: the focus stays in it
      const all = [...box.current.querySelectorAll("button, summary")], first = all[0], last = all[all.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === title.current)) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    // A sheet from below on a phone; on a wide window it comes from the side and leaves the page in sight.
    const place = isDrawer ? {position: "fixed", top: 0, right: 0, bottom: 0, width: "min(26rem, 100vw)", borderWidth: "0 0 0 1px", paddingTop: "var(--hz-viewport-safe-top, 0px)"} : isSheet ? {position: "fixed", left: 0, right: 0, bottom: 0, maxHeight: "78vh", borderRadius: "1rem 1rem 0 0", paddingBottom: "calc(1rem + var(--hz-viewport-safe-bottom, 0px))"}
      : {position: "absolute", top: isBeside ? 0 : 8, maxHeight: isBeside ? "100%" : "calc(100% - 16px)", [side]: isBeside ? 0 : 8, width: isBeside ? PANEL : `min(${PANEL}px, calc(100% - 16px))`, borderRadius: "var(--radius-xl, 0.75rem)"};
    const icon = (label, onClick, d) => h("button", {type: "button", "aria-label": label, title: label, className: "sm-flow-icon", onClick}, h("svg", {width: 20, height: 20, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", "aria-hidden": "true"}, h("path", {d})));
    const panel = h("div", {ref: box, role: "dialog", "aria-modal": isSheet || undefined, "aria-label": `${found.over ? `${found.over}: ` : ""}${found.title}`, "data-flow-panel": chosen.type, onKeyDown, className: isDrawer ? "sm-flow-panel sm-flow-from-right" : isSheet ? "sm-flow-sheet" : `sm-flow-panel sm-flow-from-${side}`,
      style: {...place, zIndex: 5, overflowY: "auto", overscrollBehavior: "contain", background: "var(--color-popover)", color: "var(--color-foreground)", border: "1px solid var(--color-border)", boxShadow: "0 12px 40px rgb(0 0 0 / 0.35)", padding: "0 1rem 1rem", boxSizing: "border-box"}},
      h("div", {style: {position: "sticky", top: 0, zIndex: 1, background: "inherit", display: "flex", alignItems: "center", margin: "0 -0.5rem", padding: "0.375rem 0"}},
        canGoBack ? icon("Back", onBack, "M15 5l-7 7 7 7") : null, h("span", {style: {flex: 1, color: MUTED, fontSize: SMALL, paddingLeft: canGoBack ? 0 : "0.5rem"}}, found.over), icon("Close", onClose, "M6 6l12 12M18 6L6 18")),
      h("div", {style: {display: "grid", gap: "0.75rem", minWidth: 0}},
        h("div", {style: {display: "flex", gap: "0.625rem", alignItems: "center"}}, found.icon || null, h("h2", {ref: title, tabIndex: -1, style: {...text, outline: "none", fontSize: "1.125rem", lineHeight: 1.3, fontWeight: 650}}, found.title)), found.body));
    if (!isSheet) return panel;
    const sheet = h("div", {style: {position: "fixed", inset: 0, zIndex: "var(--layer-modal, 60)"}}, h("div", {"aria-hidden": "true", onClick: onClose, className: "sm-flow-shade", style: {position: "absolute", inset: 0, background: "rgb(0 0 0 / 0.45)"}}), panel);
    return sdk.ReactDOM?.createPortal ? sdk.ReactDOM.createPortal(sheet, document.body) : sheet;
  };
}
