// Releases in plain functions: the sentence, what is on its way, what each channel has, the trains of a day. No React,
// no DOM, so the unit tests run them in Node. The input is the `releases-page` operation; unknown is null.
import {channelOf, clock, minutesBetween, plural, shortVersion, span, time, trainName, trainState, trainWords, when} from "../flow/model.js";

const known = (value) => value !== null && value !== undefined;
const HOUR = 3_600_000;
export const isUnderWay = (train) => train.state === "building" || train.state === "testing";
/** Whether something is known to be on a channel; sm says "unknown" when it could not look. */
export const isFilled = (channel) => Boolean(channel.version) && channel.version !== "unknown";
/** What a person calls it: "Test version of 14:43", or the number of a release. */
export const nameOf = (train, now) => (train.is_release ? train.version : trainName(train, now));
const inside = (words) => words.replace(/^Test/, "the test");
const capital = (words) => words.replace(/^./, (letter) => letter.toUpperCase());
/** `candidate CI` tells a reader little; a step sm names newly is shown as sm wrote it. */
const STEPS = {cut: "just begun", "release PR CI": "in its first tests", "candidate CI": "in its first tests", tagged: "being published", "tail running": "in its tests", merge: "nearly there",
  published: "published", accepted: "through", compose: "being put together", acceptance: "in its tests"};
export const step = (words) => STEPS[words] || words;
const aboard = (train) => (known(train.changes) ? plural(train.changes, "change") : "");
const middle = (values) => { const sorted = [...values].sort((a, b) => a - b), half = sorted.length >> 1; return sorted.length ? (sorted.length % 2 ? sorted[half] : (sorted[half - 1] + sorted[half]) / 2) : null; };

/** How long candidates take as a rule: from the cut to publication, then to the verdict. Under three it is no rule. */
export function usual(trains) {
  const done = trains.filter((train) => (train.state === "accepted" || train.state === "rejected") && train.began && train.at);
  const build = done.filter((train) => train.published).map((train) => minutesBetween(time(train.began), time(train.published)));
  const whole = done.map((train) => minutesBetween(time(train.began), time(train.at)));
  return {whole: whole.length < 3 ? null : middle(whole), build: build.length < 3 ? null : middle(build)};
}
/** When a train is expected: sm's own estimate, else the usual time from its cut; null when neither is known. */
export function expected(train, trains) {
  if (train.expected) return time(train.expected);
  const {whole} = usual(trains);
  return train.began && whole !== null && !train.is_release ? time(train.began) + whole * 60_000 : null;
}

/** What this tab says: what is on its way or waits for a version, how the newest did, and what the channels have. */
export function headline({trains, channels, waiting = null, truth = null}, now) {
  const parts = [], add = (words, opens = null, rest = "") => parts.push({words: parts.length ? words : capital(words), opens, rest});
  const way = trains.filter(isUnderWay), blocked = way.filter((train) => train.blockers.length);
  const open = (train) => ({type: "train", key: train.version}), named = (train) => inside(nameOf(train, now));
  for (const train of way.length > 2 ? blocked : way) {
    if (train.blockers.length) add(named(train), open(train), " is blocked");
    else add(named(train), open(train), ` ${train.stage && STEPS[train.stage] && train.stage !== "cut" ? `is ${step(train.stage)}` : trainState(train)}${aboard(train) ? ` with ${aboard(train)}` : ""}`);
  }
  if (way.length > 2) add(plural(way.length - blocked.length, blocked.length ? "more version" : "version"), {type: "trains", key: "way"}, way.length - blocked.length === 1 ? " is on its way" : " are on their way");
  if (!way.length) add(waiting ? `${plural(waiting, "change")} ${waiting === 1 ? "waits" : "wait"} for the next test version` : "no new version is on its way");
  const decided = trains.filter((train) => !isUnderWay(train)).sort((a, b) => time(b.at) - time(a.at))[0];
  if (decided) add(named(decided), open(decided), ` ${trainWords(decided, now)}`);
  if (decided?.state === "rejected" && truth?.stay) add(`your Macs stay on ${inside(versionOf({version: truth.stay}, trains, now))}`, {type: "train", key: truth.stay});
  const told = channels.filter((entry) => isFilled(entry) && (entry.name === "Dev" || entry.name === "Stable") && entry.version !== decided?.version);
  for (const channel of told) add(channel.name, {type: "channel", key: channel.name}, ` has ${inside(versionOf(channel, trains, now))}`);
  if (!told.length && (!channels.length || channels.some((entry) => entry.version === "unknown"))) add("nobody can say which version is on which channel");
  return parts;
}
/** What a channel has: the time of its test version where that is known, else its number. */
export function versionOf(channel, trains, now) {
  const train = trains.find((entry) => entry.version === channel.version);
  return train ? nameOf(train, now) : /rc\d+$/.test(channel.version) ? `Test version ${shortVersion(channel.version)}` : channel.version;
}
export const sentence = (page, now) => `${headline(page, now).map((part) => part.words + part.rest).join(", ")}.`;

/** How much of the expected time is over, 0 to 1; null when no end is known. */
export function progress(train, trains, now) {
  const due = expected(train, trains), began = train.began ? time(train.began) : null;
  return due === null || began === null || due <= began ? null : Math.min(1, Math.max(0, (now - began) / (due - began)));
}
/** Title and note of a train on its way. */
export function says(train, trains, now) {
  const since = {building: train.began, testing: train.published || train.began}[train.state], due = expected(train, trains);
  const doing = train.stage && train.stage !== "cut" ? step(train.stage) : {building: "being built", testing: "being tested"}[train.state];
  const soFar = since ? ` for ${span(minutesBetween(time(since), now))}` : "";
  const later = due === null ? "" : due > now ? `through about ${when(due, now).replace("today at ", "")}` : "longer than usual";
  return {title: nameOf(train, now), note: train.blockers.length ? `blocked: ${train.blockers[0]}` : [doing + soFar, aboard(train), later].filter(Boolean).join(", ")};
}
const ABOUT = {Dev: "Dev gets every test version, as soon as it is built.", Beta: "Beta gets the last test version before a stable one. If it holds, the same files become the release.",
  Stable: "Stable is what everybody gets who did not choose another channel."};
/** Title and note of a channel; a version whose tests are known says how they went, as every tab does. */
export function holds(channel, trains, now) {
  if (!isFilled(channel)) return {title: channel.version ? "Not known" : "None yet", note: channel.note};
  const train = trains.find((entry) => entry.version === channel.version);
  return {title: versionOf(channel, trains, now), note: [train?.at || train?.began ? trainWords(train, now) : channel.age ? `published ${channel.age} ago` : "", train && known(train.changes) ? plural(train.changes, "change") : "", channel.note].filter(Boolean).join(", ")};
}
export function channelStory(channel, trains, now) {
  const train = trains.find((entry) => entry.version === channel.version), next = trains.filter(isUnderWay).find((entry) => !entry.is_release && channelOf(entry.version) === channel.name);
  const lines = [channel.version === "unknown" ? `Nobody knows what ${channel.name} has${channel.note ? `: ${channel.note}` : ""}.` : channel.version ? `${channel.name} has ${channel.version}${channel.age ? `, published ${channel.age} ago` : ""}.` : channel.note.startsWith("The first ") ? channel.note : `${channel.name} has no version yet${channel.note ? `: ${channel.note}` : ""}.`];
  if (train && !isUnderWay(train)) lines.push(`It ${trainState(train)}${train.at ? ` ${when(time(train.at), now)}` : ""}.`);
  if (next) lines.push(`${nameOf(next, now)} comes next and ${trainState(next)}.`);
  return [...lines, ABOUT[channel.name] || ""].filter(Boolean);
}
/** What sm adds to the story of a train: the step it is in, when it is through, TestFlight, what blocks it. */
export function more(train, trains, now) {
  const lines = [], due = isUnderWay(train) ? expected(train, trains) : null;
  if (train.stage && isUnderWay(train)) lines.push(`It is ${step(train.stage)}${train.next_stage ? `; next: ${step(train.next_stage)}` : ""}.`);
  if (due !== null) lines.push(due > now ? `${train.expected ? "It should be through" : "If it takes the usual time, it is through"} ${when(due, now)}.` : `It takes longer than usual: it should have been through ${when(due, now)}.`);
  if (train.testflight) lines.push(`TestFlight: ${train.testflight}.`);
  return lines;
}
/** The story of a train the flow does not know: a release in flight, or any with an sm that has no flow. */
export function story(train, now) {
  const cut = train.began ? `It was begun ${when(time(train.began), now)}.` : "";
  const does = isUnderWay(train) ? (cut ? "" : `It ${trainState(train)}.`) : `It ${trainState(train)}${train.at ? ` ${when(time(train.at), now)}` : ""}.`;
  return [cut, does, train.is_release ? "" : known(train.changes) ? `It holds ${plural(train.changes, "change")}.` : "Nobody recorded what it holds."].filter(Boolean);
}

// The trains of a day

/** The trains with a known cut in the last `hours`, each in the first lane that is free: `{train, from, built, to, lane}`, places 0 to 1. */
export function timetable(trains, now, hours, gap = 0.004) {
  const start = now - hours * HOUR, place = (moment) => Math.min(1, Math.max(0, (moment - start) / (hours * HOUR))), lanes = [];
  const drawn = trains.filter((train) => !train.is_release && train.began).map((train) => {
    const began = time(train.began), end = isUnderWay(train) ? now : time(train.at);
    const built = train.published ? time(train.published) : train.state === "building" ? now : null;
    return {train, began, end, from: place(began), to: place(end), built: built === null ? null : place(built)};
  }).filter((bar) => bar.end > start && bar.began <= now && Number.isFinite(bar.end)).sort((a, b) => a.began - b.began);
  for (const bar of drawn) {
    let lane = lanes.findIndex((free) => free + gap <= bar.from);
    if (lane < 0) lane = lanes.push(0) - 1;
    lanes[lane] = bar.to; bar.lane = lane;
  }
  return {bars: drawn, lanes: lanes.length};
}
/** The time on each bar, when it was published. It may be wider than its bar, but keeps to its half of the gap to the next one in its lane. */
export function labelsOf(bars, width) {
  return bars.map((bar) => {
    const lane = bars.filter((entry) => entry.lane === bar.lane), place = lane.indexOf(bar), name = clock(time(bar.train.published || bar.train.began));
    const left = place ? (bar.from - lane[place - 1].to) / 2 : bar.from, right = place < lane.length - 1 ? (lane[place + 1].from - bar.to) / 2 : 1 - bar.to;
    const room = (bar.to - bar.from + 2 * Math.min(left, right)) * width, fits = (words) => words.length * 7.5 + 6 <= room;
    return (bar.train.state === "rejected" ? [`✕ ${name}`, "✕"] : [name]).find(fits) || "";
  });
}
/** "17 test versions, 1 failed its tests". */
export function dayWords(bars) {
  const failed = bars.filter(({train}) => train.state === "rejected").length;
  return `${plural(bars.length, "test version")}${failed ? `, ${failed} failed ${failed === 1 ? "its" : "their"} tests` : ""}`;
}
/** One train of the day for a screen reader and the line under the pointer. */
export function brief(train, now) {
  const end = train.at ? ` ${when(time(train.at), now)}` : "";
  const took = train.at && train.began ? ` after ${span(minutesBetween(time(train.began), time(train.at)))}` : "";
  return `${nameOf(train, now)} ${trainState(train)}${end}${took}${aboard(train) ? `, ${aboard(train)}` : ""}`;
}
/** The averages of the day in sentences; what is not known is left out. */
export function averages(trains) {
  const {whole, build} = usual(trains), done = trains.filter((train) => !train.is_release && (train.state === "accepted" || train.state === "rejected"));
  const lines = [], passed = done.filter((train) => train.state === "accepted").length;
  if (done.length) lines.push(`${passed} of ${done.length} passed their tests.`);
  if (whole !== null) lines.push(`From its beginning to the result of its tests a version usually takes ${span(whole)}${build === null ? "" : `: ${span(build)} until it is published, then its tests`}.`);
  return lines;
}
