// The Machines tab: one row per Mac with its places for test machines and what each one tests, then the last 24 hours of all of them, then
// what stands around the Macs, folded behind one sentence each. The words come from model.js, the chart from day.js.
import createAbout from "../about.js";
import {at, runLinks, time, when} from "../flow/model.js";
import createFrame from "../flow/frame.js";
import createMarks, {MUTED, SMALL} from "../flow/marks.js";
import {tie} from "../flow/panel.js";
import createShell, {NOTHING} from "../flow/shell.js";
import createDay from "./day.js";
import {aboutMemory, brief, count, dayWords, headline, imageWords, isOn, listed, macStory, nameOf, says, servicesWords, slotStory, STATES, the, updateWords} from "./model.js";

const COLUMN = "11.5rem", CORNER = "2.75rem"; // the (i), as large as a finger needs it

export default function createMachines(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useMemo} = React;
  const {Tile} = createFrame(React);
  const {Icon, Person} = createMarks(React);
  const Day = createDay(React), About = createAbout(React);
  const itemOf = (slot, flow) => flow.items.find((item) => item.key === slot.item);
  const opens = (slot, flow) => (itemOf(slot, flow) ? {type: "item", key: slot.item} : {type: "slot", key: slot.key});

  // The stories only this tab tells; a job with a known change opens the change, like on the Flow tab.
  const Shell = createShell(sdk, ({text, quiet, Row, Links}) => (chosen, {macs, end, ...flow}, onGo) => {
    const lines = (found) => h("p", {style: text}, tie(found.join(" ")));
    const box = (children) => h("div", {style: {margin: "0 -0.5rem"}}, children);
    const slotRow = (slot, mac, isNamed) => {
      const {title, note} = says(slot, mac, itemOf(slot, flow));
      return h(Row, {key: slot.key, icon: h(Sign, {slot, flow, size: 24}), title, note: [isNamed ? nameOf(mac) : `place ${slot.number}`, note].filter(Boolean).join(", "), onClick: () => onGo(opens(slot, flow))});
    };
    const macRow = (mac) => h(Row, {key: mac.name, icon: h(Person, {kind: "vm", size: 24}), title: nameOf(mac), note: mac.says, onClick: () => onGo({type: "mac", key: mac.name})});
    if (chosen.type === "jobs") {
      const rows = macs.flatMap((mac) => (mac.slots || []).filter((slot) => slot.state === "busy").map((slot) => slotRow(slot, mac, true)));
      return {over: "Test machines", title: "At work now", body: rows.length ? box(rows) : h("p", {style: quiet}, "Nothing is tested now.")};
    }
    if (chosen.type === "macs") return {over: "Macs", title: `Macs ${STATES[chosen.key]}`, body: box(listed(macs, chosen.key).map(macRow))};
    if (chosen.type === "slot") {
      const mac = macs.find((entry) => (entry.slots || []).some((slot) => slot.key === chosen.key)), slot = mac?.slots.find((entry) => entry.key === chosen.key);
      return slot ? {over: `${nameOf(mac)}, place ${slot.number}`, icon: h(Sign, {slot, flow, size: 26}), title: says(slot, mac).title, body: h(React.Fragment, null, lines(slotStory(slot, mac)), box(macRow(mac)), h(Links, {found: runLinks(slot.repo, slot.run)}))} : null;
    }
    if (chosen.type !== "mac") return undefined;
    const mac = macs.find((entry) => entry.name === chosen.key);
    if (!mac) return null;
    const facts = [["Runs", mac.roles.join(" and ")], ["Disk", mac.disk_gb === null ? "" : `${Math.round(mac.disk_gb)} GB free`], ["System of its test machines", mac.image], ["sm says", mac.notes.join("; ")]].filter(([, value]) => value);
    return {over: "Mac", title: nameOf(mac), body: h(React.Fragment, null, lines(macStory(mac, end)), mac.slots?.length ? box(mac.slots.map((slot) => slotRow(slot, mac, false))) : null,
      facts.length ? h("dl", {style: {display: "grid", gridTemplateColumns: "auto 1fr", gap: "0.25rem 0.75rem", margin: 0, fontSize: SMALL}}, facts.map(([name, value]) => h(React.Fragment, {key: name}, h("dt", {style: {color: MUTED}}, name), h("dd", {style: {margin: 0, overflowWrap: "anywhere"}}, value)))) : null)};
  });

  /** What stands in a place: the mark of the change, a test machine, or nothing. */
  function Sign({slot, flow, size}) {
    const item = itemOf(slot, flow);
    if (item) return h(Icon, {kind: item.kind, isStuck: Boolean(item.stuck), size});
    return slot.state === "busy" ? h(Person, {kind: "vm", size}) : null;
  }

  const LOOK = {busy: "busy", waits: "warn"};
  function Slot({slot, mac, flow, isChosen, onOpen}) {
    const item = itemOf(slot, flow), {title, note} = says(slot, mac, item);
    return h(Tile, {name: slot.key, icon: h(Sign, {slot, flow, size: 26}), title, note, look: LOOK[slot.state], isChosen, label: brief(slot, mac, item), onClick: () => onOpen(opens(slot, flow))});
  }

  function MacRow({mac, end, flow, chosen, isNarrow, onOpen}) {
    const isHeld = mac.holds.length > 0 || mac.state === "silent", busy = count(mac, "busy");
    const jobs = mac.jobs === null ? "" : `${mac.jobs} ${mac.jobs === 1 ? "job" : "jobs"} in 24 hours${mac.failed ? `, ${mac.failed} failed` : ""}`;
    const updates = updateWords(mac, end), about = aboutMemory(mac), room = about ? {paddingRight: CORNER} : undefined;
    return h("li", {style: {position: "relative", display: "grid", gridTemplateColumns: isNarrow ? "minmax(0, 1fr)" : `${COLUMN} minmax(0, 1fr)`, gap: isNarrow ? "0.25rem" : "0 1rem", alignItems: "center", padding: "0.75rem 0", borderTop: "1px solid var(--color-border)"}},
      h("button", {type: "button", className: "sm-flow-name", onClick: () => onOpen({type: "mac", key: mac.name}), style: isNarrow ? {display: "flex", flexWrap: "wrap", alignItems: "baseline", gap: "0 0.5rem", ...room} : undefined},
        h("strong", {style: {display: "block", fontSize: "1.125rem", fontWeight: 620, ...(isNarrow ? null : room)}}, nameOf(mac)),
        h("span", {style: {display: "block", fontSize: SMALL, color: isHeld && !busy ? "var(--color-warn)" : MUTED, ...(isNarrow ? null : room)}}, mac.says),
        jobs ? h("span", {style: {display: "block", fontSize: SMALL, color: MUTED}}, jobs) : null),
      h("div", {style: {minWidth: 0, display: "grid", gap: "0.375rem"}},
        isOn(mac) && mac.slots ? h("ul", {role: "list", "aria-label": `Places of ${nameOf(mac)}`, style: {listStyle: "none", margin: 0, padding: 0, display: "grid", gridTemplateColumns: isNarrow ? "minmax(0, 1fr)" : `repeat(${Math.min(3, Math.max(2, mac.slots.length))}, minmax(0, 1fr))`, gap: "0.5rem"}},
          mac.slots.map((slot) => h("li", {key: slot.key, style: {display: "grid", minWidth: 0}}, h(Slot, {slot, mac, flow, onOpen, isChosen: chosen?.key === slot.key || (slot.item && chosen?.key === slot.item)}))))
          : isOn(mac) ? h("p", {style: {margin: 0, color: MUTED}}, macStory(mac)[0]) : null, // off or out of reach: its own words say it once
        mac.newest ? h("p", {style: {margin: 0, color: "var(--color-warn)", fontSize: SMALL}}, h("span", {"aria-hidden": "true"}, "▲ "), imageWords(mac)) : null,
        updates ? h("p", {style: {margin: 0, color: "var(--color-warn)", fontSize: SMALL}}, h("span", {"aria-hidden": "true"}, "▲ "), tie(updates)) : null),
      // In the corner of the Mac's name; its words lie over the row, as wide as a phone.
      about ? h("div", {style: {position: "absolute", top: "0.25rem", left: 0, height: 0, width: isNarrow ? "100%" : `calc(${COLUMN} + 9.25rem)`}},
        h(About, {about, of: `The memory of ${the(mac)}`, style: isNarrow ? undefined : {right: "9.25rem"}})) : null);
  }

  /** `bodies` draws what is behind each fold: jobs, coordination, performance, deployments. */
  return function Machines({page, part, bodies}) {
    const flow = useMemo(() => (page.flow ? at(page.flow, null) : {...NOTHING, now: time(page.read_at)}), [page.flow, page.read_at]);
    const {macs, around} = page, end = time(page.read_at), newest = around.events[0];
    const folds = [["jobs", "Jobs", page.problem ? "Unknown at this moment." : dayWords(page.day), bodies.jobs], ["coordination", "Behind the scenes", servicesWords(around.services), bodies.coordination],
      ["performance", "How fast hz answers", around.performance.verdict.sentence, bodies.performance],
      ["deployments", "What went live", newest ? `${newest.text.replace(/\.$/, "")}, ${when(time(newest.at), end)}.` : "Nothing yet.", bodies.deployments]];
    return h(Shell, {label: "The Macs", parts: headline(macs), unknown: "Nobody can say what the Macs do now.", page, end, flow: {...flow, macs, end}, folds, part,
      draw: ({open, chosen, clock, isNarrow}) => (macs.length ? h(React.Fragment, null,
        h("ul", {role: "list", "aria-label": "Macs", style: {listStyle: "none", margin: 0, padding: 0, borderBottom: macs.some((mac) => mac.history.length) ? "1px solid var(--color-border)" : undefined}}, macs.map((mac) => h(MacRow, {key: mac.name, mac, end, flow, chosen, isNarrow, onOpen: open}))),
        clock === "week" ? h("p", {style: {margin: 0, color: MUTED, fontSize: SMALL}}, "What the Macs did is kept for 24 hours only, so these numbers stay the same for 7 days.") : null,
        h(Day, {macs, end, isNarrow, column: COLUMN})) : null)});
  };
}
