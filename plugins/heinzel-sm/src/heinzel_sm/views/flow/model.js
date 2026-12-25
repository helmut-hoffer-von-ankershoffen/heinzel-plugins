// The flow in plain functions: the past at a moment, the sentence, the stories, the filters. No React, no DOM, so the
// unit tests run them in Node. The input is the document of `sm --format json flow`; unknown is null, never a guess.
export const ORDER = ["asked", "building", "review", "checks", "queue", "main", "candidate", "released"];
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

const HOLDS = {mine: (item) => item.asked_by === "owner", bugs: (item) => item.kind === "bug", stuck: (item) => Boolean(item.stuck)};
/** Whether a change passes the filter and every word of the search: title, number, bead, branch or version. */
export function matches(item, filter = "all", search = "") {
  if (HOLDS[filter] && !HOLDS[filter](item)) return false;
  const text = [item.title, item.bead, item.pr ? `#${item.pr} ${item.pr}` : "", item.branch, item.version,
    item.version ? shortVersion(item.version) : ""].join(" ").toLowerCase();
  return search.toLowerCase().split(/\s+/).filter(Boolean).every((word) => text.includes(word));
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
/** How it goes, in one sentence from the data: parts, some of which open what they speak of. */
export function headline(flow) {
  const under = flow.items.filter((item) => UNDER_WAY.has(item.station));
  const asked = flow.items.filter((item) => item.station === "asked").length;
  const parts = [], add = (words, opens = null, rest = "") => parts.push({words, opens, rest});
  const all = underWay(flow, under.length), isLeast = flow.isPartial && all === under.length;
  if (under.length) add(`${isLeast ? "At least " : ""}${plural(all, "change")}`, {type: "list", key: "under-way"}, ` ${all === 1 ? "is" : "are"} being worked on`);
  else if (asked && !flow.isPartial) add(`Nothing is being worked on, ${asked} ${asked === 1 ? "waits" : "wait"} to be begun`);
  else add(flow.isPartial ? "Nobody recorded what was being worked on" : "Nothing is being worked on");
  const stuck = under.filter((item) => item.stuck), queue = under.filter((item) => item.station === "queue");
  if (stuck.length) add(`${stuck.length} ${stuck.length === 1 ? "needs" : "need"} somebody`, stuck.length === 1 ? {type: "item", key: stuck[0].key} : {type: "list", key: "stuck"});
  else if (queue.length) add(`${queue.length} ${queue.length === 1 ? "waits" : "wait"} to get in`, {type: "station", key: "queue"});
  const newest = [...flow.candidates].sort((a, b) => time(b.began || b.at) - time(a.began || a.at))[0];
  if (newest) add(shortVersion(newest.version), {type: "train", key: newest.version}, ` ${trainWords(newest, flow.now ?? time(flow.as_of))}`);
  return parts;
}
export const sentence = (flow) => `${headline(flow).map((part) => part.words + part.rest).join(", ")}.`;

/** The changes a list in the panel shows. */
export function listed(flow, key) {
  const test = {"under-way": (item) => UNDER_WAY.has(item.station), stuck: (item) => UNDER_WAY.has(item.station) && Boolean(item.stuck)}[key];
  return test ? flow.items.filter(test).sort((a, b) => ORDER.indexOf(b.station) - ORDER.indexOf(a.station) || time(a.since) - time(b.since)) : [];
}

/** What a station says about its time: how long work usually stays, and against the 7 days before; `word` where there is little room. */
export function pace(station) {
  const now = station.median_minutes, before = station.median_before;
  if (now === null || now === undefined) return {usual: "time unknown", change: "", word: "", better: null};
  const usual = `usually ${span(now)}`;
  if (before === null || before === undefined || !before) return {usual, change: "", word: "", better: null};
  if (Math.abs(now - before) / before < 0.05) return {usual, change: "the same as in the 7 days before", word: "", better: null};
  const word = now < before ? "faster" : "slower";
  return {usual, change: `${word} than in the 7 days before`, word, better: now < before};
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
export const HERE = {asked: "nobody has begun it yet", building: "being built", review: "in review", checks: "being tested",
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
export function remaining(item, flow) {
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

/** What "usually" means at a station, in one sentence, with the time it is measured over. */
export function usualWords(station, flow) {
  const now = station.median_minutes, before = station.median_before;
  if (now === null || now === undefined) return "";
  const left = Number.isInteger(station.left) ? station.left === 1 ? "The one change that" : `Half of the ${station.left} changes that` : "Half of the changes that";
  return `${left} left here in the ${windowWords(flow)} stayed ${station.left === 1 ? "" : "less than "}${span(now)}${before ? `; in the 7 days before it was ${span(before)}` : ""}.`;
}
/** Why a list is shorter than its number, and what is on it. */
export const absent = (count, flow) => `${plural(count, "more change")} ${count === 1 ? "is" : "are"} not listed: this page knows by name only what is under way or was released in the ${windowWords(flow)}, 200 at most.`;

/** What a station is and how it does, in sentences. */
export function stationStory(station, flow) {
  const {count, left} = station, now = station.median_minutes, before = station.median_before;
  const hours = windowWords(flow);
  if (station.id === "released") return [count === null || count === undefined ? "Nobody told how many were released." : `${station.isLeast ? "At least " : ""}${plural(count, "change")} ${count === 1 ? "was" : "were"} released ${flow.live === false ? `since ${when(time(flow.since), flow.now)}` : `in the ${hours}`}.`];
  const lines = [count === null || count === undefined ? flow.live === false ? "Nobody recorded what was here then." : "Nobody told how many are here now."
    : count && station.isLeast ? `At least ${plural(count, "change")} ${count === 1 ? "is" : "are"} here; where some others were is not recorded.` : count ? `${plural(count, "change")} ${count === 1 ? "is" : "are"} here now${station.oldest_minutes ? `, the longest for ${span(station.oldest_minutes)}` : ""}.` : "Nothing is here now."];
  // How long a change is in a test version says nothing of a step: it is there until the next stable version comes.
  if (station.id === "candidate") lines.push("You can use them with the test versions; everybody gets them with the next stable version.");
  else if (now === null || now === undefined) lines.push(left === 0 ? `Nothing left it in the ${hours}, so the usual time is unknown.` : "Its usual time is unknown.");
  else {
    const against = !before ? "" : now < before * 0.95 ? `, faster than ${span(before)} in the 7 days before` : now > before * 1.05 ? `, slower than ${span(before)} in the 7 days before` : ", as in the 7 days before";
    lines.push(`${station.id === "asked" ? "Those somebody began had usually waited" : "Work usually stays"} ${span(now)}${against}.${Number.isInteger(left) ? ` ${left} left in the ${hours}.` : ""}`);
  }
  if (flow.slowest?.station === station.id) lines.push(`This is the longest step: ${Math.round(flow.slowest.share * 100)} % of the usual time from asked to released.`);
  return lines;
}
export const windowWords = (flow) => {
  const hours = Math.round(minutesBetween(time(flow.since), time(flow.as_of)) / 60);
  return Number.isFinite(hours) && hours > 1 ? `last ${hours} hours` : "last hour";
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

/** Every moment at which the picture changes, oldest first: the replay redraws only then. */
export function moments(flow) {
  const start = time(flow.since);
  const all = [...flow.items.flatMap((item) => way(item).map((entry) => time(entry.at))),
    ...flow.candidates.flatMap((train) => [time(train.began), time(train.published), time(train.at)])];
  return [...new Set(all)].filter((moment) => moment > start).sort((a, b) => a - b);
}

/** What happened since a moment, for someone who comes back; null when nothing did. */
export function since(flow, moment) {
  const reached = (station) => flow.items.filter((item) => way(item).some((entry) => entry.station === station && time(entry.at) > moment)).length;
  const main = reached("main"), out = reached("released"), asked = reached("asked");
  const parts = [out ? `${plural(out, "change")} released` : "", main ? `${main} got in` : "", asked ? `${asked} asked for` : ""].filter(Boolean);
  return parts.length ? parts.join(", ") : null;
}

// Every number says what it counts and over which time, for somebody who never saw sm. `up`: more is better; null: neither.
// `now` and `then` are its sentence for now and for the days or hours before; `kind` says what a point of the past is:
// what happened in that time, how it was at its end, or its average.
const many = (count, words) => (Number.isInteger(count) && count > 1 ? `Half of the ${count} ${words}` : `Half of the ${words}`);
const RECORD = "sm's record of every change", MIDDLE = "The times stand in a row, and the one in the middle is shown", ISSUES = "The list of issues sm keeps";
const MEASURES = [
  {key: "lead_time", label: "From first work to ready to install", up: false, kind: "during", slower: true,
    now: (count, hours) => `${many(count, "changes")} that went into a test version or a release in the ${hours} were faster.`,
    over: (each) => `For each ${each}: half of the changes that went into a test version or a release were faster.`,
    source: RECORD, worked: `From the first work on a change until a version with it was published, nights included. ${MIDDLE}.`, missing: "Changes whose first work nobody recorded, and versions that failed."},
  {key: "ask_to_candidate", label: "From request to ready to install", up: false, kind: "during", slower: true,
    now: (count, hours) => `${many(count, "requested changes")} of the ${hours} were faster; the wait before the work counts too.`,
    over: (each) => `For each ${each}: half of the requested changes were faster; the wait before the work counts too.`,
    source: RECORD, worked: `From the moment somebody asked until a version with it was published, nights included. ${MIDDLE}.`, missing: "Changes nobody asked for in an issue."},
  {key: "candidates_per_hour", label: "New test versions", up: true, kind: "during",
    now: (_, hours) => `Test versions published per hour between 7:00 and 23:00, in the ${hours}.`,
    over: (each) => `For each ${each}: test versions published per hour between 7:00 and 23:00.`,
    source: RECORD, worked: "The test versions published between 7:00 and 23:00, divided by those hours. A published one counts even if it fails its tests later.", missing: "What is published at night."},
  {key: "first_try_green", label: "Tests passed at the first try", up: true, kind: "during", span: "yesterday and today",
    now: (count) => `${Number.isInteger(count) ? `Of the ${plural(count, "change")}` : "Of the changes"} tested yesterday and today, this share needed no second try.`,
    over: () => "For each day: the share of the tested changes that needed no second try.",
    source: "The tests GitHub ran for each pull request, counted per day", worked: "Pull requests whose first run of all tests passed, divided by all whose first run has ended.", missing: "Why a run failed: a slow machine counts like a fault."},
  {key: "bugs_open", label: "Open bugs", up: false, kind: "end",
    now: () => "Known and not yet repaired, right now.", over: (each) => `Known and not yet repaired at the end of each ${each}.`,
    source: ISSUES, worked: "Every bug that was written down and is not closed, small ones too; compared with how many were open 7 days ago.", missing: "Bugs nobody wrote down."},
  {key: "bugs_found_by_owner", label: "Bugs you found", up: false, kind: "during",
    now: (_, hours) => `Reported by you in the ${hours}.`, over: (each) => `Reported by you, for each ${each}.`,
    source: ISSUES, worked: "The bugs with you as the one who asked; of the 7 days before, the average of one day.", missing: "Bugs a Heinzel wrote down for you under its own name."},
  {key: "agents_busy", label: "Agents at work", up: null, kind: "average",
    now: () => "AI agents that did something in the last 10 minutes.", over: (each) => `AI agents at work at the same time, the average of each ${each}.`,
    source: "What sm sees of the AI programs on this Mac", worked: "Each session that ran a command in the last 10 minutes counts as one.", missing: "Agents on your other Macs, and those that only think or read."},
  {key: "vms_busy", label: "Test machines at work", up: null, kind: "average",
    now: () => "Machines inside your Macs that run a test right now.", over: (each) => `Machines inside your Macs that ran tests at the same time, the average of each ${each}.`,
    source: "What sm reads from your Macs every few minutes", worked: "Each virtual machine that runs a job counts as one; the Machines tab shows them one by one.", missing: "Macs that are asleep or cannot be reached."},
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
export const isSame = (a, b, unit) => Math.abs(a - b) <= Math.abs(b) * 0.03 || amount(a, unit) === amount(b, unit) || (Boolean(THINGS[unit]) && Math.round(a) === Math.round(b));
export const isBetter = (now, before, up, unit) => (up === null || !isKnown(now) || !isKnown(before) || isSame(now, before, unit) ? null : now > before === up);
export const targetWords = (target, unit, up) => (isKnown(target) ? `Target: ${up === null ? "" : up ? "at least " : "at most "}${amount(target, unit)}` : "");

/** How a number of now stands against the 7 days before, in one sentence. */
function against({key, up, kind, slower}, {now, before, unit}, hours) {
  if (!isKnown(now) || !isKnown(before)) return "";
  const same = isSame(now, before, unit), days = "in the 7 days before";
  if (kind === "end") return same ? "As many as 7 days ago." : `${now > before ? "More" : "Fewer"} than 7 days ago: ${amount(before, unit)}.`;
  if (slower) return same ? `About the same as ${days}.` : `${now > before ? "Slower" : "Faster"} than ${days}: ${amount(before, unit)}.`;
  const usual = key === "bugs_found_by_owner" ? `${amount(before, unit)} ${hours === "last 24 hours" ? "a day" : "in as many hours"}` : amount(before, unit);
  return `${same ? unit === "share" ? "About the same as" : "As many as" : now > before ? "More than" : unit === "share" ? "Less than" : "Fewer than"} ${days}: ${usual}.`;
}
/** Better, but not there yet: how far the target still is; empty when it is reached or there is none. */
export const shortOf = (now, target, unit, up) => (!isKnown(now) || !isKnown(target) || up === null || (up ? now >= target : now <= target) ? "" : `, still ${up ? "short of" : "above"} ${amount(target, unit)}`);
/** What stands behind a measure's (i): where it comes from and when it was read, how it was worked out, what is missing. */
export const aboutMeasure = ({source, worked, missing}, flow) => ({source: `${source}, read ${when(time(flow.as_of), flow.now ?? time(flow.as_of))}.`, worked, missing});
/** The measures of now, each with its words: the value, what it counts, how it was before, its target. */
export function measures(flow) {
  const hours = windowWords(flow);
  return MEASURES.filter(({key}) => flow.measures?.[key]).map((measure) => {
    const {key, label, up} = measure, {target, unit, cases} = flow.measures[key];
    const now = flow.measures[key].now ?? null, before = flow.measures[key].before ?? null;
    return {key, label, unit, about: aboutMeasure(measure, flow), now, before, target: target ?? null, text: amount(now, unit), better: isBetter(now, before, up, unit), isMore: now !== null && before !== null && now > before,
      short: shortOf(now, target, unit, up), reached: now === null || !isKnown(target) || up === null ? null : up ? now >= target : now <= target,
      says: now === null ? "Nothing is recorded for it yet." : measure.now(cases, hours), against: against(measure, {now, before, unit}, hours), targetText: targetWords(target, unit, up)};
  });
}
export {MEASURES};
