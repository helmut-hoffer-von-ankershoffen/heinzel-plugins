// The flow in plain functions: the past at a moment, the stories, the numbers. No React, no DOM, so the unit tests run
// them in Node. The input is the document of `sm --format json flow`; unknown is null, never a guess.
const ORDER = ["asked", "building", "review", "checks", "queue", "main", "candidate", "released"];
const UNDER_WAY = new Set(ORDER.slice(1, 5)); // what got in is done: it only waits for a version
const MINUTE = 60_000;
export const KINDS = {bug: "Bug", feature: "Feature", chore: "Housekeeping", release: "Release"};
const GITHUB = "https://github.com/helmut-hoffer-von-ankershoffen/";
const REPOS = {core: "heinzel", plugins: "heinzel-plugins", sm: "steuermaschine", management: "heinzel-management"};

export const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;
export const minutesBetween = (from, to) => Math.max(0, (to - from) / MINUTE);
export const time = (stamp) => (stamp ? Date.parse(stamp) : NaN);

/** Minutes as a person says them: "41 min", "2 h 10 min", "3 days". */
export function span(minutes) {
  if (minutes === null || minutes === undefined || !Number.isFinite(minutes)) return "unknown";
  const whole = Math.round(minutes);
  if (whole < 1) return "under 1 min";
  if (whole < 100) return `${whole} min`;
  if (whole < 48 * 60) {
    const rest = whole % 60;
    return rest && whole < 10 * 60 ? `${Math.floor(whole / 60)} h ${rest} min` : `${Math.round(whole / 60)} h`;
  }
  return `${Math.round(whole / 1440)} days`;
}

/** "RC53" for 0.9.99rc53; a candidate with a plain number keeps it. */
export function shortVersion(version) {
  const rc = /rc(\d+)$/.exec(version || "");
  return rc ? `RC${rc[1]}` : version || "RC";
}

/** Only https addresses built from the repository's short name and a number, a version or a commit. */
export function links(item) {
  const repo = REPOS[item.repo];
  const found = [];
  if (repo && Number.isInteger(item.pr) && item.pr > 0) {
    found.push({label: `Pull request ${item.pr}`, href: `${GITHUB}${repo}/pull/${item.pr}`});
    found.push({label: "Its checks", href: `${GITHUB}${repo}/pull/${item.pr}/checks`});
  }
  if (item.version && repo === "heinzel") found.push(...release(item.version));
  return found;
}
/** The run of a job, only for a repository whose address is known. */
export const runLinks = (repo, run) => (REPOS[repo] && Number.isInteger(run) && run > 0 ? [{label: "The job on GitHub", href: `${GITHUB}${REPOS[repo]}/actions/runs/${run}`}] : []);
export function release(version) {
  return /^\d{1,6}\.\d{1,6}\.\d{1,6}(rc\d{1,6})?$/.test(version || "")
    ? [{label: `Release ${version}`, href: `${GITHUB}heinzel/releases/tag/v${version}`}] : [];
}

/** Where a change was and when. Without a trail only this is known: since when it is where it is now. */
const way = (item) => (item.trail?.length ? item.trail : [{station: item.station, at: item.since}]);

/** The flow at a moment of the window: each change where its trail says it was; candidates as far as they were. */
export function at(flow, moment) {
  const end = time(flow.as_of), cut = flow.cut || 0;
  // Open changes come first: with a released one here, none that is under way was cut.
  if (moment === null || moment >= end) return {...flow, now: end, live: true, isPartial: cut > 0 && !flow.items.some((item) => item.station === "released")};
  const items = [], lost = [];
  for (const item of flow.items) {
    let step = null;
    for (const entry of way(item)) if (time(entry.at) <= moment) step = entry;
    if (!step && !item.trail?.length) lost.push(ORDER.indexOf(item.station));
    if (!step) continue;
    const aboard = step.station === "candidate" || step.station === "released";
    items.push({...item, station: step.station, since: step.at, stuck: null, worker: null,
      version: aboard ? carrier(flow, item, step) : null});
  }
  const candidates = [], followed = new Set(flow.items.filter((item) => item.trail?.length).map((item) => item.key));
  for (const train of flow.candidates) {
    const began = time(train.began) || startOf(flow, train);
    if (!(began <= moment)) continue;
    if (time(train.at) <= moment) { candidates.push(train); continue; }
    // Before its verdict it was built, then tested. Only the time it was published tells which; without it: "under way".
    const published = train.state === "published" ? time(train.at) : time(train.published), isTested = published <= moment;
    const isAboard = (key) => !followed.has(key) || items.some((item) => item.key === key && item.version === train.version);
    candidates.push({...train, state: isTested ? "published" : published > moment || train.state === "building" ? "building" : "open",
      at: isTested ? train.published : new Date(began).toISOString(), holds: (train.holds || []).filter(isAboard)});
  }
  // A change nobody followed may have been at its station or at any before it: these counts are a least, or unknown.
  const stations = flow.stations.map((station, index) => {
    const here = items.filter((item) => item.station === station.id), isLeast = cut > 0 || lost.some((last) => index <= last);
    return {...station, count: here.length || !isLeast ? here.length : null, isLeast,
      oldest_minutes: here.length && !isLeast ? Math.max(...here.map((item) => minutesBetween(time(item.since), moment))) : null};
  });
  return {...flow, items, candidates, stations, workers: [], now: moment, live: false, isPartial: cut > 0 || lost.length > 0};
}

// The candidate that held a change at one step of its trail: a refused one held it before the version it has now.
function carrier(flow, item, step) {
  const holds = flow.candidates.filter((train) => (train.holds || []).includes(item.key));
  const began = (train) => time(train.began) || startOf(flow, train);
  const fits = holds.filter((train) => began(train) <= time(step.at) + MINUTE).sort((a, b) => began(b) - began(a));
  return (fits[0] || {}).version || item.version;
}
function startOf(flow, train) {
  const entries = flow.items.filter((item) => (train.holds || []).includes(item.key))
    .flatMap((item) => (item.trail || []).filter((entry) => entry.station === "candidate").map((entry) => time(entry.at)))
    .filter((moment) => moment <= time(train.at));
  return entries.length ? Math.max(...entries) : time(train.at);
}

const TRAIN = {open: "is under way", building: "is being built", published: "is being tested", testing: "is being tested", accepted: "passed its tests", rejected: "failed its tests"};
export const trainState = (train) => TRAIN[train.state] || "is under way";
/** "passed its tests 67 min ago", "is being tested for 12 min": how a test version stands, in the one wording of every tab. */
export function trainWords(train, now) {
  const isDone = train.state === "accepted" || train.state === "rejected", isTested = train.state === "published" || train.state === "testing";
  const since = time(isDone ? train.at : isTested ? train.published || train.at || train.began : train.began || train.at);
  if (!Number.isFinite(since)) return trainState(train);
  return isDone ? `${trainState(train)} ${span(minutesBetween(since, now))} ago` : `${trainState(train)} for ${span(minutesBetween(since, now))}`;
}
/** How many are under way: when some are counted at a station but not named, the stations know more than the list. */
export function underWay(flow, named) {
  const counts = flow.live === false || !flow.cut ? [] : flow.stations.filter((station) => UNDER_WAY.has(station.id)).map((station) => station.count);
  return counts.length && counts.every(Number.isInteger) ? Math.max(named, counts.reduce((a, b) => a + b, 0)) : named;
}
/** The changes a list in the panel shows. */
export function listed(flow, key) {
  const test = {"under-way": (item) => UNDER_WAY.has(item.station), stuck: (item) => UNDER_WAY.has(item.station) && Boolean(item.stuck)}[key];
  return test ? flow.items.filter(test).sort((a, b) => ORDER.indexOf(b.station) - ORDER.indexOf(a.station) || time(a.since) - time(b.since)) : [];
}

const hourOf = new Intl.DateTimeFormat("en-GB", {hour: "2-digit", minute: "2-digit"});
const weekday = new Intl.DateTimeFormat("en-GB", {weekday: "long"});
const dayMonth = new Intl.DateTimeFormat("en-GB", {day: "numeric", month: "long"});
const midnight = (moment) => new Date(moment).setHours(0, 0, 0, 0);
/** "today at 14:10", "yesterday at 21:40", "on Tuesday at 09:05", "on 3 March": in the reader's own time zone. */
export function when(moment, now) {
  if (!Number.isFinite(moment)) return "at an unknown time";
  const days = Math.round((midnight(now) - midnight(moment)) / 86_400_000);
  if (days <= 0) return `today at ${hourOf.format(moment)}`;
  if (days === 1) return `yesterday at ${hourOf.format(moment)}`;
  return days < 7 ? `on ${weekday.format(moment)} at ${hourOf.format(moment)}` : `on ${dayMonth.format(moment)}`;
}
export const clock = (moment) => hourOf.format(moment);
/** "14:43", "yesterday at 14:43", "on Tuesday at 09:05": as short as the day allows. */
export const timeOf = (moment, now) => when(moment, now).replace("today at ", "");
/** The name a person can place: "Test version of 14:43". Its number stands where its details are. */
export function trainName(train, now) {
  const at = time(train.published || train.began || train.at);
  return Number.isFinite(at) ? `Test version of ${timeOf(at, now).replace(/^on (\w+) at /, "$1, ").replace(/^yesterday at /, "yesterday, ").replace(/^on /, "")}` : `Test version ${shortVersion(train.version)}`;
}

/** One line per station a change has seen: minutes there in all, how often, against the usual time. */
export function steps(item, flow) {
  const found = new Map();
  const trail = item.trail || [];
  trail.forEach((entry, index) => {
    const next = trail[index + 1], isLast = !next;
    if (time(entry.at) > flow.now) return;
    const until = next && time(next.at) <= flow.now ? time(next.at) : flow.now;
    const row = found.get(entry.station) || {station: entry.station, minutes: 0, visits: 0, here: false};
    row.minutes += minutesBetween(time(entry.at), until);
    row.visits += 1;
    row.here = isLast || time(next.at) > flow.now;
    found.set(entry.station, row);
  });
  return ORDER.filter((id) => found.has(id)).map((id) => {
    const station = flow.stations.find((entry) => entry.id === id) || {};
    const row = found.get(id), usual = station.median_minutes ?? null;
    return {...row, title: station.title || id, usual, slow: usual !== null && row.minutes > usual * 1.5 && row.minutes - usual > 5};
  });
}

const DONE = {building: (t) => `built in ${t}`, review: (t) => `reviewed in ${t}`, checks: (t) => `tested in ${t}`,
  queue: (t) => `waited ${t} to get in`, main: (t) => `waited ${t} for a version`, candidate: (t) => `was in a test version for ${t}`};
const HERE = {asked: "nobody has begun it yet", building: "being built", review: "in review", checks: "being tested",
  queue: "in line to get in", main: "waiting for the next version", candidate: "in a test version"};
/** The story of one change in one or two sentences from its trail. */
export function story(item, flow) {
  const rows = steps(item, flow), trail = item.trail || [];
  const asked = trail.find((entry) => entry.station === "asked");
  const isYours = item.asked_by === "owner", by = item.asked_by === "agent" ? " by an agent" : "";
  const first = asked ? `${isYours ? "You asked" : `Asked for${by}`} ${when(time(asked.at), flow.now)}`
    : trail.length ? `${isYours ? "You asked for it, first" : "First"} seen ${when(time(trail[0].at), flow.now)}` : "Its way so far is unknown";
  const parts = [first];
  for (const row of rows) {
    if (row.here || !DONE[row.station]) continue;
    parts.push(DONE[row.station](span(row.minutes)) + (row.visits > 1 ? ` in ${row.visits} rounds` : ""));
  }
  const here = rows.find((row) => row.here);
  const version = item.version ? shortVersion(item.version) : "";
  if (item.station === "released") {
    parts.push(`released${version ? ` with ${version}` : ""} ${when(time(item.since), flow.now)}`);
    return `${parts.join(", ")}.`;
  }
  const place = item.station === "candidate" && version ? `in the test version ${version}` : HERE[item.station];
  const spent = here ? span(here.minutes) : span(minutesBetween(time(item.since), flow.now));
  return item.station === "asked" ? `${parts.join(", ")}. For ${spent} ${place}.` : `${parts.join(", ")}. Now ${place} for ${spent}.`;
}

/** Minutes until it is in a test version if the rest goes as usual, for an unbegun one from its beginning on; null when it needs somebody or a time is unknown. */
function remaining(item, flow) {
  const index = ORDER.indexOf(item.station);
  if (item.stuck || index < 0 || index > 5) return null;
  // What nobody has begun yet has its whole way before it, but not the time it waits to be begun.
  const isBegun = item.station !== "asked";
  const usual = ORDER.slice(isBegun ? index : 1, 6).map((id) => flow.stations.find((station) => station.id === id)?.median_minutes);
  if (usual.some((value) => value === null || value === undefined)) return null;
  const [here, ...later] = usual;
  return Math.max(0, here - (isBegun ? minutesBetween(time(item.since), flow.now) : 0)) + later.reduce((a, b) => a + b, 0);
}
export function outlook(item, flow) {
  if (item.station === "released") return "";
  if (item.station === "candidate") return "You can use it now with the test versions; everybody gets it with the next stable version.";
  if (item.stuck) return "Nobody can say when it is ready while it needs somebody.";
  const left = remaining(item, flow);
  if (left === null) return "Nobody can say when it is ready: the usual time of a step is unknown.";
  return item.station === "asked" ? `Once somebody begins, it is usually in a test version after about ${span(left)}.` : `If the rest goes as usual, it is in a test version in about ${span(left)}.`;
}

/** "it waits for a Mac", "its tests run" as the rest of a sentence that begins with "it": what is no verb gets a "waits: ". */
export const itWords = (words) => (/^(waits|changes|changed|gets|goes|has|is|needs) /.test(words) ? words : `waits: ${words}`);
/** Where a change is, for how long, whose it is, and whether it needs somebody. */
export function whereabouts(item, flow) {
  const station = flow.stations.find((entry) => entry.id === item.station);
  return [`${station?.title || item.station}, ${span(minutesBetween(time(item.since), flow.now))}`,
    item.asked_by === "owner" ? "You asked for it" : "", item.stuck ? `Needs somebody: ${item.stuck}` : item.waits ? `Nobody has to do anything: it ${itWords(item.waits)}` : ""].filter(Boolean).join(". ");
}
/** The same after its kind and title: one line for a list and a screen reader. */
export const brief = (item, flow) => `${KINDS[item.kind] || "Change"}: ${item.title}. ${whereabouts(item, flow)}`;

/** Why a list is shorter than its number, and what is on it. */
export const absent = (count, flow) => `${plural(count, "more change")} ${count === 1 ? "is" : "are"} not listed: this page knows by name only what is under way or was released in the ${windowWords(flow)}, 200 at most.`;

export const windowWords = (flow) => {
  const hours = Math.round(minutesBetween(time(flow.since), time(flow.as_of)) / 60);
  return !Number.isFinite(hours) || hours <= 1 ? "last hour" : hours > 48 ? `last ${Math.round(hours / 24)} days` : `last ${hours} hours`;
};

/** Where a test version is published: one with an rc number on Dev, one with a plain number on Beta. */
export const channelOf = (version) => (/rc\d+$/.test(version || "") ? "Dev" : "Beta");
const TESTED = {accepted: "passed its tests", rejected: "failed its tests"};
/** What a test version is, since when, and what it holds. */
export function trainStory(train, flow) {
  const began = time(train.began), reached = time(train.at), isDated = Number.isFinite(began) && began <= reached;
  const cut = isDated ? `It was begun ${when(began, flow.now)}` : "", soFar = span(minutesBetween(reached, flow.now));
  const lines = [];
  if (TESTED[train.state]) lines.push(isDated ? `${cut} and ${TESTED[train.state]} ${span(minutesBetween(began, reached))} later.` : `It ${TESTED[train.state]} ${when(reached, flow.now)}.`);
  else if (train.state === "published") lines.push(isDated ? `${cut}.` : "", `It is published on ${channelOf(train.version)} and has been tested for ${soFar}.`);
  else if (train.state === "open") lines.push(`It was begun ${when(reached, flow.now)} and has been under way for ${soFar}.`);
  else lines.push(isDated ? `${cut} and is being built, for ${soFar} so far.` : `It is being built, for ${soFar} so far.`);
  const holds = (train.holds || []).length;
  if (train.state === "rejected") lines.push(holds ? `It held ${plural(holds, "change")}; ${holds === 1 ? "it goes" : "they go"} into the next one.` : "What it held goes into the next one.");
  else lines.push(holds ? `It holds ${plural(holds, "change")}.` : "Nobody recorded what it holds.");
  return lines.filter(Boolean);
}

const PLACES = {agent: "", vm: " on ", hosted: " at ", loop: " on "};
/** What a worker does; `isNamed` when its change is not on show beside the sentence. */
export function workerStory(worker, flow, isNamed = false) {
  const item = flow.items.find((entry) => entry.key === worker.doing);
  const since = worker.since ? ` for ${span(minutesBetween(time(worker.since), flow.now))}` : "";
  const place = worker.place ? `${PLACES[worker.kind] || " on "}${worker.place}` : "";
  const who = `${worker.title}${place}`;
  if (worker.kind === "machine") return `${worker.title}: ${worker.note || worker.state}.`;
  if (worker.state === "off") return `${who} is off${since}.`;
  if (worker.state === "idle") return `${who} is free${since}.`;
  return `${who} works${item ? isNamed ? ` on "${item.title}"` : " on this change" : ""}${since}${worker.note ? `: ${worker.note}` : ""}.`;
}

// Speed and quality: each number with what a reader asks behind its (i). `up`: more is better. `kind`: a time that is
// shorter when it is better, what was counted, or how it stands now.
const RECORD = "sm's record of every change", MIDDLE = "The times stand in a row, and the one in the middle is shown", ISSUES = "The list of issues sm keeps";
const MEASURES = [
  {key: "lead_time", label: "From first work to ready for your Macs", up: false, kind: "time", source: RECORD, counted: (count) => `${plural(count, "change")} that went into a test version or a release.`,
    worked: `From the first work on a change until a version with it was published, nights included. ${MIDDLE}.`, missing: "Changes whose first work nobody recorded, and versions that failed."},
  {key: "ask_to_candidate", label: "From request to ready for your Macs", up: false, kind: "time", source: RECORD, counted: (count) => `${plural(count, "change")} somebody had asked for; the wait before the work counts too.`,
    worked: `From the moment somebody asked until a version with it was published, nights included. ${MIDDLE}.`, missing: "Changes nobody asked for in an issue."},
  {key: "candidates_per_hour", label: "New test versions", up: true, kind: "count", source: RECORD, counted: (count) => `${plural(count, "test version")} published between 7:00 and 23:00. One counts even if it fails its tests later.`,
    worked: "Their number divided by those hours.", missing: "What is published at night."},
  {key: "first_try_green", label: "Tests passed at the first try", up: true, kind: "count", source: "The tests GitHub ran for each pull request, counted by whole days", counted: (count) => `${plural(count, "pull request")} whose first run of all tests has ended.`,
    worked: "Those whose first run passed, divided by all of them.", missing: "Why a run failed: a slow machine counts like a fault."},
  {key: "bugs_open", label: "Open bugs, now", up: false, kind: "now", source: ISSUES, worked: "Every bug that was written down and is not closed, small ones too.", missing: "Bugs nobody wrote down."},
  {key: "bugs_found_by_owner", label: "Bugs you found", up: false, kind: "count", source: ISSUES, counted: () => "Only bugs you asked somebody to repair; what agents and reviews found is not in it.",
    worked: "Compared with as many days of the 7 days before, on average.", missing: "Bugs an agent wrote down for you under its own name."},
];
const THINGS = {bugs: "bug", agents: "agent", VMs: "machine", changes: "change"};
/** A figure short enough to read; what is not nothing never prints as 0, what is not all never as 100 %. Things are whole. */
export function amount(value, unit) {
  if (value === null || value === undefined) return "unknown";
  if (unit === "min") return span(value);
  if (unit === "share") return value > 0 && value < 0.01 ? "under 1 %" : value < 1 && value > 0.99 ? "over 99 %" : `${Math.round(value * 100)} %`;
  if (THINGS[unit]) return Number.isInteger(value) ? plural(value, THINGS[unit]) : value < 1 ? `less than 1 ${THINGS[unit]}` : `about ${plural(Math.round(value), THINGS[unit])}`;
  const size = Math.abs(value), number = Number.isInteger(value) ? String(value) : size < 0.001 ? "under 0.001" : size < 0.1 ? String(Number(value.toPrecision(2))) : value.toFixed(size < 10 ? 1 : 0);
  return unit === "per hour" ? `${number} an hour` : `${number} ${unit}`;
}
const isKnown = (value) => value !== null && value !== undefined;
/** Whether two figures are the same to a reader: within 3 %, or printed alike; "about 3 bugs" is the same as 3. */
const isSame = (a, b, unit) => Math.abs(a - b) <= Math.abs(b) * 0.03 || amount(a, unit) === amount(b, unit) || (Boolean(THINGS[unit]) && Math.round(a) === Math.round(b));

/** How a number stands against the 7 days before, and what it is still short of: "better" never stands without its goal. */
function standing({up, kind}, {now, before, target, unit}) {
  if (!isKnown(now)) return "Nothing is recorded for it yet.";
  const goal = isKnown(target) ? amount(target, unit) : "", isReached = goal && (up ? now >= target : now <= target);
  const end = !goal ? "" : isReached ? `, the goal of ${goal} is reached` : `, still ${up ? "short of" : "above"} ${goal}`;
  if (!isKnown(before)) return goal ? `${end.replace(/^, (.)/, (_, first) => first.toUpperCase())}.` : "";
  const same = isSame(now, before, unit), days = kind === "now" ? "7 days ago" : "in the 7 days before", isMore = now > before;
  const word = kind === "time" ? isMore ? "Slower than" : "Faster than" : unit === "share" ? isMore === up ? "Better than" : "Worse than" : isMore ? "More than" : "Fewer than";
  return `${same ? `As ${days}` : `${word} ${days}: ${amount(before, unit)}`}${end}.`;
}
/** The measures of a flow, each with its words: the value, how it stands, and what is behind its (i). */
export function measures(flow) {
  const read = when(time(flow.as_of), flow.now ?? time(flow.as_of)), hours = windowWords(flow);
  return MEASURES.filter(({key}) => flow.measures?.[key]).map((measure) => {
    const {key, label, source, counted, worked, missing} = measure, {now = null, before = null, target = null, unit, cases} = flow.measures[key];
    return {key, label, text: amount(now, unit), line: standing(measure, {now, before, target, unit}), about: {source: `${source}, read ${read}.`, counted: counted && (Number.isInteger(cases) || !counted.length) ? `In the ${hours}: ${counted(cases)}` : "", worked, missing}};
  });
}
