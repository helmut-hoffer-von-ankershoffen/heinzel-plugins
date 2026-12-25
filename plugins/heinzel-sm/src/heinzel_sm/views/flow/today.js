// What a person wants to know first: how today goes, what is being worked on, what needs him, when he gets it and what
// was finished since he last looked. The answers in plain functions, then the cards that show them.
import {usual} from "../releases/model.js";
import {HERE, listed, minutesBetween, plural, shortVersion, span, time, trainWords, underWay, when, windowWords} from "./model.js";
import createAbout from "../about.js";
import createMarks, {MUTED, SMALL} from "./marks.js";

const DECIDED = new Set(["accepted", "rejected"]);
const newest = (trains) => [...trains].sort((a, b) => time(b.began || b.at) - time(a.began || a.at))[0] || null;
const listWords = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);

/** The changes somebody works on: what you asked for first, then what is furthest on its way. */
export function working(flow) {
  const items = listed(flow, "under-way"), isYours = (item) => item.asked_by === "owner";
  const rows = [...items.filter(isYours), ...items.filter((item) => !isYours(item))];
  return {count: underWay(flow, items.length), rows: rows.map((item) => ({key: item.key, kind: item.kind, title: item.title, isStuck: Boolean(item.stuck),
    note: item.stuck ? `needs somebody: ${item.stuck}` : `${HERE[item.station]} for ${span(minutesBetween(time(item.since), flow.now ?? time(flow.as_of)))}`}))};
}

/** What only the owner can do, and whose turn it is with the changes that need somebody. */
export function yours(page) {
  const needs = page.today?.needs || [], work = page.truth.waiting?.needs || 0;
  return {rows: needs, says: needs.length ? "" : "Nothing here waits for you.",
    note: work ? `${work === 1 ? "The change that needs" : `The ${work} changes that need`} somebody ${work === 1 ? "needs" : "need"} the one who builds ${work === 1 ? "it" : "them"}, not you.` : ""};
}

/** When you get it: the version that is made now, what each Mac has, and what waits for the next stable version. */
export function coming(page, now) {
  const {flow, today} = page, rows = [], add = (key, title, note = "", opens = null) => rows.push({key, title, note, opens});
  const trains = flow.candidates, made = newest(trains.filter((train) => !DECIDED.has(train.state))), ready = newest(trains.filter((train) => train.state === "accepted"));
  const waiting = flow.stations.find((station) => station.id === "main")?.count, {whole} = usual(trains);
  const opens = {type: "station", key: "main"};
  const inIt = (items, count) => { const named = items.slice(0, 2).map((item) => `"${item.title}"`), more = count - named.length;
    return named.length ? ` In it: ${more > 0 ? `${named.join(", ")} and ${more} more` : listWords(named)}.` : ""; };
  if (made) {
    const due = made.began && whole !== null ? time(made.began) + whole * 60_000 : null, held = (made.holds || []).length;
    add("next", `${shortVersion(made.version)} comes next${held ? `, with ${plural(held, "change")}` : ""}`,
      `It ${trainWords(made, now)}${due === null ? "." : due > now ? ` and is usually ready about ${when(due, now).replace("today at ", "")}.` : " and takes longer than usual."}${inIt(flow.items.filter((item) => made.holds?.includes(item.key)), held)}`, {type: "train", key: made.version});
  } else if (waiting) add("next", `${plural(waiting, "change")} ${waiting === 1 ? "waits" : "wait"} for the next test version`, `Nobody has begun it yet${whole === null ? "" : `; from then on it usually takes ${span(whole)}`}.${inIt(flow.items.filter((item) => item.station === "main"), waiting)}`, opens);
  else if (waiting === 0) add("next", "Every change that got in is in a test version", "", opens);
  const macs = today?.macs || [], stable = today?.stable, versions = [...new Set(macs.map((mac) => mac.version))];
  for (const version of versions) {
    const names = macs.filter((mac) => mac.version === version).map((mac) => mac.name), one = names.length === 1, isDev = macs.find((mac) => mac.version === version).channel !== "stable";
    const target = isDev ? ready?.version : stable?.version, isNew = version === target;
    add(`mac-${version}`, `${listWords(names)} ${one ? "has" : "have"} ${shortVersion(version)}`,
      isNew ? `That is the newest ${isDev ? "test" : "stable"} version.` : target ? `${shortVersion(target)} is ready and comes with ${one ? "its" : "their"} next update.` : "");
  }
  const later = flow.stations.find((station) => station.id === "candidate")?.count;
  if (later) add("stable", `${plural(later, "change")} ${later === 1 ? "waits" : "wait"} for the next stable version`, `Nobody has set a day for it.${stable ? ` The one of now, ${stable.version}, is ${stable.age.replace(/ \d+ h$/, "").replace(/^(\d+) d$/, (_, days) => plural(Number(days), "day"))} old.` : ""}`, {type: "station", key: "candidate"});
  return rows;
}

/** What can be used since `from`: it reached a test version that did not fail, or a release; the newest first. */
export function finished(flow, from) {
  const failed = new Set(flow.candidates.filter((train) => train.state !== "accepted").map((train) => train.version)), now = flow.now ?? time(flow.as_of);
  const found = flow.items.filter((item) => (item.station === "candidate" || item.station === "released") && !failed.has(item.version)).map((item) => {
    const steps = item.trail?.length ? item.trail : [{station: item.station, at: item.since}];
    return {item, at: Math.min(...steps.filter((step) => step.station === "candidate" || step.station === "released").map((step) => time(step.at)))};
  }).filter(({at}) => at > from).sort((a, b) => b.at - a.at);
  const out = flow.stations.find((station) => station.id === "released")?.count, named = flow.items.filter((item) => item.station === "released").length;
  return {isLeast: Number.isInteger(out) && out > named, rows: found.map(({item, at}) => ({key: item.key, kind: item.kind, title: item.title, note: `${!item.version ? "" : item.repo === "plugins" ? `in version ${item.version} of its plugin, ` : `in ${shortVersion(item.version)}, `}${span(minutesBetween(at, now))} ago`}))};
}

/** Where the numbers of each card come from: from where and when, what counts, how it was worked out, what is missing. */
export function abouts(page, now) {
  const read = `sm's record of every change, read ${when(time(page.flow.as_of), now)}.`, hours = windowWords(page.flow), seen = Math.max(...(page.today?.macs || []).map((mac) => time(mac.at)).filter(Number.isFinite));
  return {
    today: {source: read, counted: `Everything that got in and every test version of the ${hours}.`,
      worked: "Bad: the program fails its tests, every test version failed or nothing got in. Mixed: the newest one failed, somebody holds everything back, or it goes much slower. A usual day is the middle one of the 7 days before.",
      missing: "How good the changes are: only their tests are known here."},
    yours: {source: "What sm says about itself and GitHub, asked every few minutes.", counted: "What goes on only when a person does it, such as a sign-in that ended.",
      missing: "Questions somebody asks you in a chat or a mail: this page does not see them."},
    finished: {source: read, counted: "What you can use since then: it reached a test version that did not fail, or a release.",
      worked: "The page remembers in this browser when you looked last. A break of less than 20 minutes is the same look.",
      missing: "What got into the program but is in no version yet: it stands under On its way to you."},
    way: {source: read, counted: `Big number: the changes that are at a step now, at the last one those released in the ${hours}. Every sign is one change; +12 stands for twelve more.`,
      worked: `The time below it: half of the changes that left the step in the ${hours} had stayed less. The arrow compares it with the 7 days before. The river is wide where many changes are.`,
      missing: page.flow.cut ? "Names of older changes: they are counted, but not listed." : ""},
    coming: {source: `${read}${Number.isFinite(seen) ? ` The Macs' versions: ${when(seen, now)}, looked at every half hour.` : ""}`, counted: "The version that is being made, the changes that wait for one, and what each Mac runs.",
      worked: "Usually ready: the middle time from the beginning of a version to the end of its tests, of the versions on this page.", missing: "The day of the next stable version: nobody has set one."},
  };
}

const LOOK = {good: ["●", "var(--color-ok)"], mixed: ["▲", "var(--color-warn)"], bad: ["✕", "var(--color-bad)"], unknown: ["○", MUTED]};
const FEW = {true: 3, false: 4}; // rows of a card on a phone, else

export default function createToday(sdk) {
  const React = sdk.React, h = React.createElement;
  const About = createAbout(React), {Icon} = createMarks(React);
  const card = {position: "relative", background: "var(--color-card)", border: "1px solid var(--color-border)", borderRadius: "var(--radius-xl, 0.75rem)", padding: "0.75rem 0.875rem", minWidth: 0, display: "grid", alignContent: "start", gap: "0.25rem"};
  const said = {margin: "0.25rem 0 0", fontSize: "1rem", lineHeight: 1.5, maxWidth: "60rem", textWrap: "pretty"};
  const quiet = {margin: 0, color: MUTED, fontSize: SMALL, lineHeight: 1.4};

  function Card({name, title, about, area, children}) {
    return h("section", {"aria-label": title, "data-answer": name, style: {...card, gridArea: area}},
      h("h3", {style: {margin: "0 2rem 0 0", fontSize: SMALL, fontWeight: 600, lineHeight: 1.4, color: MUTED}}, title), about ? h(About, {about, of: title}) : null, children);
  }
  const Words = ({title, note}) => h("span", {style: {flex: "1 1 auto", minWidth: 0}}, h("span", {style: {display: "block", overflowWrap: "anywhere"}}, title), note ? h("span", {style: {display: "block", color: MUTED, fontSize: SMALL}}, note) : null);
  const Rows = ({children}) => h("ul", {role: "list", style: {listStyle: "none", margin: "0 -0.5rem", padding: 0}}, children);
  const Line = ({icon, title, note, onClick}) => h("li", null, onClick ? h("button", {type: "button", className: "sm-flow-row", onClick}, icon, h(Words, {title, note})) : h("div", {className: "sm-flow-row", style: {cursor: "default", background: "none"}}, icon, h(Words, {title, note})));
  const Changes = ({rows, most, onOpen}) => h(Rows, null, rows.slice(0, most).map((row) => h(Line, {key: row.key, icon: h(Icon, {kind: row.kind, isStuck: row.isStuck, size: 22}), title: row.title, note: row.note, onClick: () => onOpen({type: "item", key: row.key})})));

  /** `seen`: when he looked last, null when that is not known or longer ago than this page goes back. `onPlay` shows it as a film. */
  return function Today({page, now, seen, width, onOpen, onPlay}) {
    const {flow, today} = page, isNarrow = width < 600, most = FEW[isNarrow], notes = abouts(page, now), [sign, color] = LOOK[today?.mood] || LOOK.unknown;
    const work = working(flow), own = yours(page), way = coming(page, now), {rows: done, isLeast} = finished(flow, seen ?? time(flow.since));
    const since = seen ? `Finished since you looked ${span(minutesBetween(seen, now))} ago` : `Finished in the ${windowWords(flow)}`;
    const button = (words, onClick) => h("button", {type: "button", className: "sm-flow-button", onClick}, words);
    const foot = (...found) => h("div", {style: {display: "flex", flexWrap: "wrap", gap: "0.5rem", marginTop: "0.25rem"}}, ...found);
    return h("div", {style: {display: "grid", gap: "0.75rem", minWidth: 0}},
      today ? h("section", {"aria-label": "How today goes", style: {position: "relative", paddingRight: "2.75rem"}},
        h("h2", {style: {margin: 0, fontSize: "1.5rem", lineHeight: 1.3, fontWeight: 650}}, h("span", {"aria-hidden": "true", style: {color, marginRight: "0.5rem", fontSize: "1.125rem"}}, sign), today.says),
        today.why ? h("p", {style: said}, today.why, !isNarrow && today.but ? ` ${today.but}` : "") : null, h(About, {about: notes.today, of: "How today goes"})) : null,
      // The two short answers stand above each other, so no card is stretched to the height of a long one.
      h("div", {style: {display: "grid", gap: "0.75rem", ...(isNarrow ? {gridTemplateColumns: "minmax(0, 1fr)"} : width < 900
        ? {gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gridTemplateRows: "auto 1fr auto", gridTemplateAreas: '"work yours" "work coming" "finished finished"'}
        : {gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gridTemplateRows: "auto 1fr", gridTemplateAreas: '"work yours finished" "work coming finished"'})}},
        h(Card, {name: "work", area: isNarrow ? undefined : "work", title: work.count ? `Being worked on: ${plural(work.count, "change")}` : "Being worked on"},
          work.rows.length ? h(Changes, {rows: work.rows, most, onOpen}) : h("p", {style: {margin: 0}}, "Nothing right now."),
          work.count > most ? foot(button(`All ${work.count}`, () => onOpen({type: "list", key: "under-way"}))) : null),
        h(Card, {name: "yours", area: isNarrow ? undefined : "yours", title: "Needs you", about: notes.yours},
          own.rows.length ? h(Rows, null, own.rows.map((row) => h(Line, {key: row.says, icon: h("span", {"aria-hidden": "true", style: {color: "var(--color-warn)"}}, "▲"), title: row.says, note: row.how.replaceAll("`", "")}))) : h("p", {style: {margin: 0}}, own.says),
          own.note ? h("p", {style: quiet}, own.note) : null),
        h(Card, {name: "coming", area: isNarrow ? undefined : "coming", title: "On its way to you", about: notes.coming},
          way.length ? h(Rows, null, way.map((row) => h(Line, {key: row.key, title: row.title, note: row.note, onClick: row.opens ? () => onOpen(row.opens) : null}))) : h("p", {style: {margin: 0}}, "Nobody can say what comes next.")),
        h(Card, {name: "finished", area: isNarrow ? undefined : "finished", title: `${since}: ${done.length ? `${isLeast ? "at least " : ""}${plural(done.length, "change")}` : "nothing"}`, about: notes.finished},
          done.length ? h(Changes, {rows: done, most, onOpen}) : h("p", {style: {margin: 0}}, "Nothing new can be used yet."),
          done.length > most || onPlay ? foot(done.length > most ? button(`All ${done.length}`, () => onOpen({type: "list", key: "finished", from: seen ?? time(flow.since)})) : null, onPlay ? button("Play what happened", onPlay) : null) : null)),
      // On a phone the answers come before the smaller print.
      isNarrow && today?.but ? h("p", {style: {...said, margin: 0}}, today.but.replace(/^But (.)/, (_, first) => first.toUpperCase())) : null);
  };
}
