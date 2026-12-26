// The Macs in plain functions: the sentence, what each slot does, the stories, the averages. No React, no DOM, so the
// unit tests run them in Node. The input is the `machines-page` operation; unknown is null, never a guess.
import {plural, span, time, when} from "../flow/model.js";

const known = (value) => value !== null && value !== undefined;
const isWord = (name) => /^[a-z]+$/i.test(name);
const capital = (words) => words.replace(/^./, (letter) => letter.toUpperCase());
/** "mini" is the Mini; a name with a number or a dash stays as it is. */
export const nameOf = (mac) => (isWord(mac.name) ? capital(mac.name) : mac.name);
export const the = (mac) => (isWord(mac.name) ? `the ${nameOf(mac)}` : mac.name);
export const isOn = (mac) => mac.state !== "off" && mac.state !== "silent";
export const count = (mac, ...states) => (mac.slots || []).filter((slot) => states.includes(slot.state)).length;
const amount = (value) => (Number.isInteger(value) ? String(value) : value.toFixed(1));
const list = (words) => (words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`);
export const STATES = {off: "off", silent: "not reached", waits: "waiting", free: "with a free place", stale: "where hz doesn't update itself"};

/** How it goes, in one sentence: how many test machines run, then every Mac that takes no test or less than it could, and why. A place is the room for one test machine. */
export function headline(macs) {
  const stale = listed(macs, "stale");
  const parts = [], add = (words, opens = null, rest = "") => parts.push({words, opens, rest});
  const on = macs.filter(isOn), busy = on.reduce((sum, mac) => sum + count(mac, "busy"), 0);
  if (!macs.length) return [{words: "No Mac is listed", opens: null, rest: ""}];
  if (on.length) {
    if (busy) add(plural(busy, "test machine"), {type: "jobs", key: "now"}, busy === 1 ? " is at work" : " are at work");
    else add("No test machine is at work");
  } else add("No Mac can test now");
  const held = macs.filter((mac) => mac.state === "waits" || (isOn(mac) && mac.holds.length)), silent = macs.filter((mac) => mac.state === "silent"), off = macs.filter((mac) => mac.state === "off");
  const addStale = () => {
    if (stale.length) add(`hz on ${stale.length === 1 ? the(stale[0]) : plural(stale.length, "Mac")}`, stale.length === 1 ? {type: "mac", key: stale[0].name} : {type: "macs", key: "stale"}, " doesn't update itself");
    return parts;
  };
  if (held.length + silent.length + off.length > 3) {
    for (const [key, group, one, many] of [["waits", held, "waits", "wait"], ["silent", silent, "is not reached", "are not reached"], ["off", off, "is off", "are off"]])
      if (group.length) add(plural(group.length, "Mac"), {type: "macs", key}, ` ${group.length === 1 ? one : many}`);
    return addStale();
  }
  for (const mac of held) {
    const [hold] = mac.holds, isPartly = mac.state !== "waits" && hold?.kind !== "restart";
    add(isPartly ? `a place on ${the(mac)}` : the(mac), {type: "mac", key: mac.name}, ` ${hold?.words || "waits"}`);
  }
  for (const mac of silent) add(the(mac), {type: "mac", key: mac.name}, " is not reached");
  for (const mac of off) add(the(mac), {type: "mac", key: mac.name}, " is off");
  const free = on.reduce((sum, mac) => sum + count(mac, "free", "ready"), 0);
  if (free) add(plural(free, "place"), {type: "macs", key: "free"}, free === 1 ? " is free" : " are free");
  else if (parts.length === 1 && busy) add("every place is taken");
  return addStale();
}
export const sentence = (macs) => `${headline(macs).map((part) => part.words + part.rest).join(", ")}.`;
/** The Macs a list in the panel shows. */
export const listed = (macs, key) => macs.filter({waits: (mac) => isOn(mac) && mac.holds.length > 0, free: (mac) => count(mac, "free", "ready") > 0, stale: (mac) => mac.updates?.itself === false}[key] || ((mac) => mac.state === key));

/** Title and note of one slot; `item` is the change its job belongs to. */
export function says(slot, mac, item) {
  const since = known(slot.minutes) ? span(slot.minutes) : "";
  if (slot.state === "busy") return item ? {title: item.title, note: [slot.job, since].filter(Boolean).join(", ")} : {title: slot.job + (slot.target ? ` for ${slot.target}` : ""), note: since};
  if (slot.state === "ready") return {title: "Free", note: "a test machine is ready"};
  if (slot.state === "free") return {title: "Free", note: ""};
  const [hold] = mac.holds;
  return {title: capital(hold?.words || "waits"), note: hold?.why || ""};
}
/** The same as one line, for a screen reader. */
export const brief = (slot, mac, item) => {
  const {title, note} = says(slot, mac, item);
  return `${nameOf(mac)}, place ${slot.number}: ${title}${note ? `. ${capital(note)}` : ""}.`;
};

/** What "free" means where a Mac waits for memory; null where it does not. */
export const aboutMemory = (mac) => (isOn(mac) && mac.holds[0]?.kind === "memory" ? {
  counted: "Free means memory that is empty or was not used lately. macOS' own percentage also counts memory in use, so it is larger.",
  worked: "A further test machine needs its own memory and a reserve for the Mac.",
} : null);

/** Whether hz on this Mac updates itself, where that is worth a line: in hz's own words why not, and since when. */
export function updateWords(mac, now) {
  const {itself = null, why = "", since = null, changed = false} = mac.updates || {};
  if (itself !== false) return null;
  const day = since ? when(time(since), now) : "";
  return [`hz here ${changed && day ? `stopped updating itself ${day}` : `doesn't update itself${day ? `, first seen ${day}` : ""}`}.`, why].filter(Boolean).join(" ");
}
/** The same for its story, which also says when all is well; what nobody knows stands nowhere. */
const updateStory = (mac, now) => ((mac.updates?.itself ?? null) === null ? [] : [updateWords(mac, now) || "hz updates itself here."]);

/** Why a Mac starts no further test machine; `more` is " further" when one works already. */
const holdStory = (hold, more = "") => ({
  memory: `It starts no${more} test machine until it has the memory${hold.why ? `: ${hold.why}` : ""}.`,
  power: `It runs on battery and starts no${more} test machine until it has its power supply.`,
  user: `Somebody uses it, so it starts no${more} test machine${hold.why ? `: ${hold.why}` : ""}.`,
  restart: "It finishes its tests, then the service that takes them starts anew.",
}[hold.kind] || `It starts no${more} test machine: ${hold.why || "sm gave no reason"}.`);
/** What one Mac does and what it is, in sentences. */
export function macStory(mac, now) {
  const who = capital(the(mac));
  if (mac.state === "silent") return [`${who} did not answer. It may be asleep or away from the network; nobody knows what runs on it.`, ...updateStory(mac, now)];
  if (mac.state === "off") return [`${who} is off: the service that takes tests is stopped.`, ...updateStory(mac, now)];
  const lines = [], busy = count(mac, "busy"), all = mac.slots?.length;
  lines.push(!mac.slots ? "Nobody told how many test machines have room on it." : `${busy || "None"} of its ${plural(all, "place")} for test machines ${busy > 1 ? "are" : "is"} in use.`);
  lines.push(...mac.holds.map((hold) => holdStory(hold, busy ? " further" : "")));
  if (known(mac.jobs)) lines.push(`It ran ${plural(mac.jobs, "job")} in the last 24 hours${mac.failed ? `, ${mac.failed} failed` : mac.jobs ? ", none failed" : ""}.`);
  const size = [mac.cores ? plural(mac.cores, "core") : "", mac.memory_gb ? `${amount(mac.memory_gb)} GB of memory` : ""].filter(Boolean);
  const share = [mac.vm_cores ? plural(mac.vm_cores, "core") : "", mac.vm_memory_gb ? `${amount(mac.vm_memory_gb)} GB` : ""].filter(Boolean);
  if (size.length) lines.push(`It has ${list(size)}${share.length ? `; one test machine takes ${list(share)}` : ""}.`);
  if (mac.newest) lines.push(imageWords(mac));
  return [...lines, ...updateStory(mac, now)];
}
/** Why an old system in the test machines matters, where there is one. */
export const imageWords = (mac) => (mac.image && mac.image !== mac.newest ? `New test machines still start with the system ${mac.image}; the newest is ${mac.newest}.`
  : `${plural(mac.old_vms, "test machine")} still ${mac.old_vms === 1 ? "runs" : "run"} with a system older than ${mac.newest}.`);
/** What one slot does, in sentences, when no change is known for it. */
export function slotStory(slot, mac) {
  const place = `Place ${slot.number} on ${the(mac)}`, since = known(slot.minutes) ? ` for ${span(slot.minutes)}` : "";
  if (slot.state === "busy") return [`${place} runs "${slot.job}"${slot.target ? ` for ${slot.target}` : ""}${since}.`, slot.target === "main" ? "It tests the program as it is, so it belongs to no single change." : "sm does not say which change it belongs to."];
  if (slot.state === "ready") return [`${place} is free. A test machine has been ready${since}.`];
  if (slot.state === "free") return [`${place} is free. A test machine starts when there is something to test.`];
  return [`${place} stays empty.`, ...mac.holds.slice(0, 1).map((hold) => holdStory(hold, count(mac, "busy") ? " further" : ""))];
}

// The last 24 hours

export const QUARTERS = 96;
const QUARTER = 900_000;
/** The quarter hours of the 24 h before `end`: a place per quarter, null where sm has no reading. */
export function quarters(mac, end) {
  const first = Math.floor(end / QUARTER) - QUARTERS + 1, found = Array.from({length: QUARTERS}, () => null);
  for (const point of mac.history) {
    const index = Math.floor(time(point.at) / QUARTER) - first;
    if (index >= 0 && index < QUARTERS) found[index] = point;
  }
  return found;
}
export const startOf = (index, end) => (Math.floor(end / QUARTER) - QUARTERS + 1 + index) * QUARTER;
const n = (value) => Math.round(value * 1000) / 1000;
/** Runs of quarters that have a value; what is not known breaks the line. */
function runs(points, value) {
  const found = [];
  points.forEach((point, index) => {
    const height = point ? value(point) : null;
    if (!known(height)) return;
    const last = found[found.length - 1];
    if (last && last[last.length - 1][0] === index - 1) last.push([index, height]); else found.push([[index, height]]);
  });
  return found;
}
/** An area over the base line as a path: soft between two quarters, level at both ends of a run. */
export function area(points, key, top) {
  return runs(points, (point) => point[key]).map((run) => {
    const [first] = run, last = run[run.length - 1], y = (value) => n(top - Math.min(top, value));
    const curve = run.slice(1).map(([index, value], at) => `C${index} ${y(run[at][1])} ${index} ${y(value)} ${index + 0.5} ${y(value)}`).join("");
    return `M${first[0]} ${top}V${y(first[1])}H${first[0] + 0.5}${curve}H${last[0] + 1}V${top}Z`;
  }).join("");
}
/** One quarter hour of a Mac in words. */
export function moment(point) {
  if (!point) return "no reading";
  return `${amount(n(point.busy))} of ${amount(n(point.available))} places in use`;
}
const percent = (share) => (share > 0 && share < 0.01 ? "under 1 %" : `${Math.round(share * 100)} %`);
/** The averages of the 24 hours in sentences; what sm did not measure is left out. */
export function averages(mac) {
  const {usage} = mac, points = mac.history;
  const mean = (key) => points.reduce((sum, point) => sum + point[key], 0) / points.length;
  if (!usage && !points.length) return [];
  const open = usage?.slots_open ?? (points.length ? mean("available") : null), busy = usage?.vms_busy ?? (points.length ? mean("busy") : null);
  const lines = known(open) && known(busy) ? [`On average ${busy.toFixed(1)} of ${open.toFixed(1)} open places were in use.`] : [];
  if (known(usage?.cpu_busy_avg)) {
    const from = {load: ", worked out from its load", mixed: ", partly worked out from its load"}[usage.cpu_from] || "";
    lines.push(`The processor was ${Math.round(usage.cpu_busy_avg)} % busy on average${known(usage.cpu_busy_p95) ? ` and below ${Math.round(usage.cpu_busy_p95)} % for 95 % of the time` : ""}${from}.`);
  }
  if (known(usage?.pressure_normal)) {
    const short = [usage.pressure_warn ? `short ${percent(usage.pressure_warn)} of the time` : "", usage.pressure_critical ? `nearly used up ${percent(usage.pressure_critical)} of the time` : ""].filter(Boolean);
    lines.push(short.length ? `Memory was ${list(short)}.` : "There was enough memory all the time.");
  }
  return lines;
}

/** The jobs of the day in one line. */
export function dayWords({total, failed, waiting, dropped = 0}) {
  const parts = [known(total) ? `${plural(total, "job")} in the last 24 hours${failed ? `, ${failed} failed` : total ? ", none failed" : ""}` : "Not all jobs of the last 24 hours could be read"];
  if (known(total) && dropped) parts.push(`${dropped} more ${dropped === 1 ? "was" : "were"} cancelled before a Mac took ${dropped === 1 ? "it" : "them"}`);
  if (waiting) parts.push(`${waiting} ${waiting === 1 ? "waits" : "wait"} for a Mac at GitHub`);
  return `${parts.join(". ")}.`;
}
/** What coordinates the Macs, in one line; the Macs themselves have their rows. */
export function servicesWords({parts, driver}) {
  const wrong = parts.filter((part) => !part.label.startsWith("Runner ") && (part.tone === "warn" || part.tone === "bad"));
  const lead = driver ? `${capital(the({name: driver}))} leads` : "Nobody told which Mac leads";
  if (!wrong.length) return `${lead} the queue and the releases, and every part answers.`;
  return `${lead} the queue and the releases. ${wrong.map((part) => (part.label === "Readings" ? `Only ${part.value.replace(" fresh", "")} readings are fresh` : `${part.label}: ${part.value.replace(": ", ", ")}`)).join(". ")}.`;
}
