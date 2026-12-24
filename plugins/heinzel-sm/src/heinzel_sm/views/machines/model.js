// The Macs in plain functions: the sentence, what each slot does, the stories, the averages. No React, no DOM, so the
// unit tests run them in Node. The input is the `machines-page` operation; unknown is null, never a guess.
import {plural, span, time} from "../flow/model.js";

const known = (value) => value !== null && value !== undefined;
const isWord = (name) => /^[a-z]+$/i.test(name);
const capital = (words) => words.replace(/^./, (letter) => letter.toUpperCase());
/** "mini" is the Mini; a name with a number or a dash stays as it is. */
export const nameOf = (mac) => (isWord(mac.name) ? capital(mac.name) : mac.name);
export const the = (mac) => (isWord(mac.name) ? `the ${nameOf(mac)}` : mac.name);
export const isOn = (mac) => mac.state !== "off" && mac.state !== "silent";
export const count = (mac, ...states) => (mac.slots || []).filter((slot) => states.includes(slot.state)).length;
/** Why a Mac has no curve in the chart. */
export const noReadings = (mac) => `${capital(the(mac))} has no readings${{off: " while it is off", silent: " because it did not answer"}[mac.state] || " yet"}.`;
const amount = (value) => (Number.isInteger(value) ? String(value) : value.toFixed(1));
const list = (words) => (words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`);
export const STATES = {off: "off", silent: "without an answer", waits: "waiting", free: "with a free slot"};

/** How it goes, in one sentence: what works, then every Mac that takes no job or less than it could, and why. */
export function headline(macs) {
  const parts = [], add = (words, opens = null, rest = "") => parts.push({words, opens, rest});
  const on = macs.filter(isOn), busy = on.reduce((sum, mac) => sum + count(mac, "busy"), 0);
  if (!macs.length) return [{words: "No Mac is listed", opens: null, rest: ""}];
  if (on.length) {
    const isSized = on.every((mac) => mac.cores && mac.vm_cores);
    const all = on.reduce((sum, mac) => sum + (isSized ? mac.cores : (mac.slots || []).length), 0);
    const work = isSized ? on.reduce((sum, mac) => sum + count(mac, "busy") * mac.vm_cores, 0) : busy;
    const unit = isSized ? "cores" : "VM slots";
    if (busy) add(`${work} of ${all} ${unit}`, {type: "jobs", key: "now"}, work === 1 ? " works" : " work");
    else add(`None of ${all} ${unit} works`);
  } else add("No Mac takes a job");
  const held = macs.filter((mac) => mac.state === "waits" || (isOn(mac) && mac.holds.length)), silent = macs.filter((mac) => mac.state === "silent"), off = macs.filter((mac) => mac.state === "off");
  if (held.length + silent.length + off.length > 3) {
    for (const [key, group, one, many] of [["waits", held, "waits", "wait"], ["silent", silent, "does not answer", "do not answer"], ["off", off, "is off", "are off"]])
      if (group.length) add(plural(group.length, "Mac"), {type: "macs", key}, ` ${group.length === 1 ? one : many}`);
    return parts;
  }
  for (const mac of held) {
    const [hold] = mac.holds, isPartly = mac.state !== "waits" && hold?.kind !== "restart";
    add(isPartly ? `a slot on ${the(mac)}` : the(mac), {type: "mac", key: mac.name}, ` ${hold?.words || "waits"}`);
  }
  for (const mac of silent) add(the(mac), {type: "mac", key: mac.name}, " does not answer");
  for (const mac of off) add(the(mac), {type: "mac", key: mac.name}, " is off");
  const free = on.reduce((sum, mac) => sum + count(mac, "free", "ready"), 0);
  if (free) add(plural(free, "VM slot"), {type: "macs", key: "free"}, free === 1 ? " is free" : " are free");
  else if (parts.length === 1 && busy) add("every VM slot is taken");
  return parts;
}
export const sentence = (macs) => `${headline(macs).map((part) => part.words + part.rest).join(", ")}.`;
/** The Macs a list in the panel shows. */
export const listed = (macs, key) => macs.filter({waits: (mac) => isOn(mac) && mac.holds.length > 0, free: (mac) => count(mac, "free", "ready") > 0}[key] || ((mac) => mac.state === key));

/** A Mac's state in two or three words, for its row. */
export function status(mac) {
  if (mac.state === "off") return "off";
  if (mac.state === "silent") return "does not answer";
  if (!mac.slots) return "VM slots unknown";
  const busy = count(mac, "busy"), all = mac.slots.length;
  if (mac.state === "waits") return mac.holds[0]?.words || "waits";
  return busy === all ? "full" : busy ? `${busy} of ${all} slots ${busy === 1 ? "works" : "work"}` : all === 1 ? "free" : `all ${all} slots free`;
}
/** Title and note of one slot; `item` is the change its job belongs to. */
export function says(slot, mac, item) {
  const since = known(slot.minutes) ? span(slot.minutes) : "";
  if (slot.state === "busy") return item ? {title: item.title, note: [slot.job, since].filter(Boolean).join(", ")} : {title: slot.job + (slot.target ? ` for ${slot.target}` : ""), note: since};
  if (slot.state === "ready") return {title: "Ready for a job", note: since ? `VM up for ${since}` : ""};
  if (slot.state === "free") return {title: "Free", note: "a VM starts with the next job"};
  const [hold] = mac.holds;
  return {title: capital(hold?.words || "waits"), note: hold?.why || ""};
}
/** The same as one line, for a screen reader. */
export const brief = (slot, mac, item) => {
  const {title, note} = says(slot, mac, item);
  return `${nameOf(mac)}, VM slot ${slot.number}: ${title}${note ? `. ${capital(note)}` : ""}.`;
};

/** Why a Mac starts no further VM; `more` is " more" when one works already. */
const holdStory = (hold, more = "") => ({
  memory: `It starts no${more} VM until it has the memory${hold.why ? `: ${hold.why}` : ""}.`,
  power: `It runs on battery and starts no${more} VM until it has its power supply.`,
  user: `Somebody uses it, so it starts no${more} VM${hold.why ? `: ${hold.why}` : ""}.`,
  restart: "It finishes its jobs, then its runner service restarts.",
}[hold.kind] || `It starts no${more} VM: ${hold.why || "sm gave no reason"}.`);
/** What one Mac does and what it is, in sentences. */
export function macStory(mac) {
  const who = capital(the(mac));
  if (mac.state === "silent") return [`${who} did not answer, so nobody knows what runs on it.`];
  if (mac.state === "off") return [`${who} is off: its runner service is stopped, so it takes no jobs.`];
  const lines = [], busy = count(mac, "busy"), all = mac.slots?.length;
  lines.push(!mac.slots ? "Nobody told how many VM slots it has." : busy === all ? `${all === 1 ? "Its VM slot works" : `All ${all} VM slots work`}.` : busy ? `${busy} of ${all} VM slots ${busy === 1 ? "works" : "work"}.` : `None of its ${plural(all, "VM slot")} works.`);
  lines.push(...mac.holds.map((hold) => holdStory(hold, busy ? " more" : "")));
  if (known(mac.jobs)) lines.push(`It ran ${plural(mac.jobs, "job")} in the last 24 hours${mac.failed ? `, ${mac.failed} failed` : mac.jobs ? ", none failed" : ""}.`);
  const size = [mac.cores ? plural(mac.cores, "core") : "", mac.memory_gb ? `${amount(mac.memory_gb)} GB of memory` : ""].filter(Boolean);
  const share = [mac.vm_cores ? plural(mac.vm_cores, "core") : "", mac.vm_memory_gb ? `${amount(mac.vm_memory_gb)} GB` : ""].filter(Boolean);
  if (size.length) lines.push(`It has ${list(size)}${share.length ? `; one VM takes ${list(share)}` : ""}.`);
  if (mac.newest) lines.push(imageWords(mac));
  return lines;
}
/** Why an old VM image matters, where there is one. */
export const imageWords = (mac) => (mac.image && mac.image !== mac.newest ? `New VMs still start from image ${mac.image}; the newest is ${mac.newest}.`
  : `${plural(mac.old_vms, "VM")} still ${mac.old_vms === 1 ? "runs" : "run"} on an image older than ${mac.newest}.`);
/** What one slot does, in sentences, when no change is known for it. */
export function slotStory(slot, mac) {
  const place = `VM slot ${slot.number} on ${the(mac)}`, since = known(slot.minutes) ? ` for ${span(slot.minutes)}` : "";
  if (slot.state === "busy") return [`${place} runs "${slot.job}"${slot.target ? ` for ${slot.target}` : ""}${since}.`, slot.target === "main" ? "It checks main after a merge, so it belongs to no single change." : "sm does not say which change it belongs to."];
  if (slot.state === "ready") return [`${place} has a VM that waits for a job${since}.`];
  if (slot.state === "free") return [`${place} is free. A VM starts when a job comes.`];
  return [`${place} stays empty.`, ...mac.holds.slice(0, 1).map((hold) => holdStory(hold, count(mac, "busy") ? " more" : ""))];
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
/** The processor as a line: 0 at the bottom, 100 % at the top. */
export function line(points, key, top) {
  return runs(points, (point) => point[key]).map((run) => {
    const y = (value) => n(top - (Math.min(100, Math.max(0, value)) / 100) * top), [first] = run;
    return `M${first[0]} ${y(first[1])}${run.map(([index, value]) => `L${index + 0.5} ${y(value)}`).join("")}H${run[run.length - 1][0] + 1}`;
  }).join("");
}
/** One quarter hour of a Mac in words. */
export function moment(point) {
  if (!point) return "no reading";
  const memory = point.pressure_critical ? "memory nearly used up" : point.pressure_warn ? "memory short" : "";
  return [`${amount(n(point.busy))} of ${amount(n(point.available))} open slots worked`, known(point.cpu_busy) ? `processor ${Math.round(point.cpu_busy)} %` : "", memory].filter(Boolean).join(", ");
}
const percent = (share) => (share > 0 && share < 0.01 ? "under 1 %" : `${Math.round(share * 100)} %`);
/** The averages of the 24 hours in sentences; what sm did not measure is left out. */
export function averages(mac) {
  const {usage} = mac, points = mac.history;
  const mean = (key) => points.reduce((sum, point) => sum + point[key], 0) / points.length;
  if (!usage && !points.length) return [];
  const open = usage?.slots_open ?? (points.length ? mean("available") : null), busy = usage?.vms_busy ?? (points.length ? mean("busy") : null);
  const lines = known(open) && known(busy) ? [`${busy.toFixed(1)} of ${open.toFixed(1)} open VM slots worked on average.`] : [];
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
export function dayWords({total, failed, waiting}) {
  const parts = [known(total) ? `${plural(total, "job")} in the last 24 hours${failed ? `, ${failed} failed` : total ? ", none failed" : ""}` : "Not all jobs of the last 24 hours could be read"];
  if (waiting) parts.push(`${waiting} ${waiting === 1 ? "waits" : "wait"} for a Mac at GitHub`);
  return `${parts.join(". ")}.`;
}
/** What coordinates the Macs, in one line; the Macs themselves have their rows. */
export function servicesWords({parts, driver}) {
  const wrong = parts.filter((part) => !part.label.startsWith("Runner ") && (part.tone === "warn" || part.tone === "bad"));
  const lead = driver ? `${capital(the({name: driver}))} leads` : "Nobody told which Mac leads";
  if (!wrong.length) return `${lead}, every part answers.`;
  return `${lead}. ${wrong.map((part) => (part.label === "Readings" ? `Only ${part.value.replace(" fresh", "")} readings are fresh` : `${part.label}: ${part.value.replace(": ", ", ")}`)).join(". ")}.`;
}
