// The Flow tab: how it goes, the living picture of every change on its way, what waits for the reader, what is worked on
// and what was finished, and the numbers. This module holds the state: the chosen time, the moment that is shown, what is
// open. steps.js says what the seven steps are, layout.js where things stand, picture.js draws them.
import createAbout from "../about.js";
import createFirst from "../first.js";
import createAround, {SPEEDS} from "./around.js";
import createFrame, {BESIDE, CSS, NARROW} from "./frame.js";
import {matches, tall, wide} from "./layout.js";
import {coded, MUTED, SMALL} from "./marks.js";
import {at, moments, span, time, when} from "./model.js";
import createNumbers from "./numbers.js";
import createPanel, {PANEL} from "./panel.js";
import createPicture from "./picture.js";
import {countAt, eventWords, lastEvent, notes, numbers, seven} from "./steps.js";
import createToday, {finished} from "./today.js";

/** How many lines the words under each number take beside the line of a phone. */
const linesOf = (words) => Object.fromEntries(Object.entries(words).map(([key, found]) => [key, found.reduce((sum, {words: said}) => sum + Math.ceil(said.length / 22), 0)]));
const TICK = 250;
const TWO = 900; // from this width on the lists stand in two columns
const SEEN = "heinzel-sm.flow.seen";
const AWAY = 20 * 60_000;
// A look ends when the page is left. Coming back at once is the same look, so the look before that one is kept too.
const store = {
  read() { try { return (globalThis.localStorage?.getItem(SEEN) || "").split(" ").map(Number).filter(Number.isFinite); } catch { return []; } },
  write(looks) { try { globalThis.localStorage?.setItem(SEEN, looks.filter(Boolean).join(" ")); } catch { /* a private window keeps nothing */ } },
};
/** When he looked last, a short break aside; null when nobody knows. */
export const lastLook = ([last = null, before = null], now) => (last && now - last > AWAY ? last : before);
const ABOUT = {counted: "Every mark is one change. The river is wide where many are.", worked: "A change goes from left to right, on a phone from top to bottom. It moves here when it goes on.", missing: "Changes sm has no name for; they are only counted."};

export default function createFlow(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useCallback, useEffect, useMemo, useRef, useState} = React;
  const {useSize, useSeen, useCalm} = createFrame(React), {First, useNow, useSpan} = createFirst(React), About = createAbout(React);
  const Picture = createPicture(sdk), Panel = createPanel(sdk), Numbers = createNumbers(sdk), {Needs, Work, Finished} = createToday(React);
  const {Filters, Crew, Legend, Replay} = createAround(sdk);

  return function Flow({page, visible = true}) {
    const live = page.flow, end = time(live.as_of), start = time(live.since);
    const [box, size] = useSize(), isCalm = useCalm(), isSeen = useSeen(visible), [clock, setClock] = useSpan(), now = useNow(end, page.truth?.next);
    const [moment, setMoment] = useState(null), [isPlaying, setPlaying] = useState(false), [speed, setSpeed] = useState(SPEEDS[0]);
    const [options, setOptions] = useState({filter: "all", search: ""});
    const [path, setPath] = useState([]), [side, setSide] = useState("right"), [isDrawer, setDrawer] = useState(false), from = useRef(null), top = useRef(null);
    const [looked, setLooked] = useState(null);
    const chosen = path[path.length - 1] || null, isNarrow = size.width > 0 && size.width < NARROW, isBeside = Boolean(chosen) && !isDrawer && size.width >= BESIDE;

    // The past plays only while somebody can see it; nothing else on this page has a timer.
    useEffect(() => {
      if (!isPlaying || !isSeen) return undefined;
      const timer = setInterval(() => setMoment((was) => (was === null ? null : was + TICK * speed[0])), TICK);
      return () => clearInterval(timer);
    }, [isPlaying, isSeen, speed]);
    useEffect(() => { if (isPlaying && (moment === null || moment >= end)) { setPlaying(false); setMoment(null); } }, [isPlaying, moment, end]);
    // A look ends when nobody can see the page any more; what is kept is up to when he saw the flow.
    const latest = useRef(end);
    latest.current = end;
    useEffect(() => {
      if (!isSeen) return undefined;
      const found = lastLook(store.read(), Date.now()), keep = () => store.write([latest.current, found]);
      setLooked(found);
      document.addEventListener("visibilitychange", keep);
      return () => { document.removeEventListener("visibilitychange", keep); keep(); };
    }, [isSeen]);

    const steps = useMemo(() => moments(live), [live]), reached = moment === null ? null : steps.filter((step) => step <= moment).length;
    // While it plays, the picture is made anew only when something in it moved.
    const flow = useMemo(() => at(live, moment), [live, isPlaying ? reached : moment]);
    const out = moment === null && clock === "week" && page.week ? countAt(page.week, "released") : undefined;
    const drawn = useMemo(() => seven(flow, out), [flow, out]);
    const words = useMemo(() => (moment === null ? notes({...page, flow}, clock, now) : {released: [{words: "by then"}]}), [page, flow, clock, now, moment === null]);
    const plan = useMemo(() => {
      if (!size.width) return null;
      const high = Math.max(430, Math.min(760, Math.round(size.high * 0.56)));
      return size.width < NARROW ? tall(drawn, size, options, linesOf(words)) : wide(drawn, {width: size.width - (isBeside ? PANEL + 12 : 0), height: high}, options);
    }, [drawn, size, options, words, isBeside]);

    const choose = useCallback((opens, spot) => {
      from.current = document.activeElement;
      setSide(size.width < BESIDE && spot && spot.x > size.width * 0.52 ? "left" : "right");
      setDrawer(false);
      setPath([opens]);
    }, [size.width]);
    // What the lists open lies over the page: beside the picture it would be out of sight.
    const show = useCallback((opens) => { from.current = document.activeElement; setDrawer(size.width >= NARROW); setPath([opens]); }, [size.width]);
    const pace = isPlaying && speed === SPEEDS[0] ? 2.5 : 1, next = useMemo(() => (moment === null && page.truth?.next ? {...page.truth.next, now} : null), [moment === null, page, now]);
    const picture = useMemo(() => (plan ? h(Picture, {flow: drawn, plan, options, notes: words, next, chosen, onChoose: choose, isCalm, isBeside, speed: pace}) : null), [drawn, plan, options, words, next, chosen, choose, isCalm, isBeside, pace]);
    const close = () => { setPath([]); if (from.current?.isConnected) from.current.focus({preventScroll: true}); };
    const play = () => { if (!isPlaying && moment === null) setMoment(start); setPlaying(!isPlaying); };
    const film = (since) => { setPath([]); setMoment(since); setPlaying(!isCalm); globalThis.requestAnimationFrame?.(() => top.current?.scrollIntoView?.({block: "start", behavior: isCalm ? "auto" : "smooth"})); };
    const isFiltered = options.filter !== "all" || options.search, count = isFiltered ? drawn.items.filter((item) => matches(item, options)).length : 0;
    const seen = looked && looked > start && looked < end ? looked : null, whole = useMemo(() => at(live, null), [live]), event = moment === null ? null : lastEvent(live, moment);
    const says = useMemo(() => Object.fromEntries(numbers({...page, flow: whole}, clock, now).map(({key, line}) => [key, line])), [page, whole, clock, now]);
    const isTwo = size.width >= TWO, warn = {margin: 0, color: "var(--color-warn)"}, sample = finished(whole, start).rows[0];
    const replay = h(Replay, {flow: live, moment, isPlaying, speed, isNarrow, says: event ? eventWords(event, end) : "", onPlay: play, onSpeed: () => setSpeed(SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length]),
      onMoment: (to) => { setMoment(to); if (to === null) setPlaying(false); }});

    return h("div", {className: "sm-flow", style: {display: "flex", flexDirection: "column", gap: "1rem", minWidth: 0}}, h("style", null, CSS),
      h(First, {truth: page.truth, now: end, read: end, chosen: clock, onChange: setClock}),
      page.is_stale ? h("p", {role: "status", style: warn}, h("span", {"aria-hidden": "true"}, "▲ "), `This is how it was ${when(end, Date.now())}, ${span(page.age_minutes)} ago. `, h("span", {style: {color: MUTED}}, coded(h, "It comes back when sm answers again; `hz sm snapshot` asks it now."))) : null,
      flow.gaps.length ? h("ul", {role: "list", "aria-label": "What is missing", style: {...warn, listStyle: "none", padding: 0, fontSize: SMALL}}, flow.gaps.map((gap) => h("li", {key: gap}, h("span", {"aria-hidden": "true"}, "▲ "), gap))) : null,
      h("section", {ref: top, "aria-label": "Every change on its way", onKeyDown: (press) => { if (press.key === "Escape" && chosen) close(); }, style: {display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: "0.5rem", minWidth: 0, scrollMarginTop: "0.75rem"}},
        h("div", {style: {position: "relative", paddingRight: "2.75rem", display: "flex", flexWrap: "wrap", gap: "0.5rem 1rem", alignItems: "center", justifyContent: "space-between"}},
          h("h2", {style: {margin: 0, flex: "1 1 auto", fontSize: "1.0625rem", fontWeight: 650}}, `Every change on its way, ${moment === null ? "now" : when(moment, end)}`),
          h(Filters, {options, onChange: setOptions, count, total: drawn.items.length}), h(About, {about: ABOUT, of: "Every change on its way"})),
        h("div", {style: {minWidth: 0}}, h("p", {style: {margin: "0.125rem 0 0.25rem", fontSize: SMALL, color: MUTED, textWrap: "pretty"}}, isNarrow ? "Each sign is one change on its way down. Wide: many are there. A test version is the whole program: your Macs get it first, everybody later." : "Each sign is one change. It goes from left to right. The blue line is wide where many are, narrow where few are. A test version is the whole program with its newest changes: your Macs get it first, everybody gets it later."), h(Legend, {flow: drawn, isNarrow: true})),
        isNarrow ? replay : null,
        h("div", {style: {position: "relative", minWidth: 0, minHeight: isNarrow ? 0 : 430}},
          h("div", {ref: box, style: {minWidth: 0, overflow: "hidden"}}, picture),
          h("div", {style: {marginRight: isBeside ? PANEL + 12 : 0}}, moment === null ? h(Crew, {flow: whole, onChoose: choose}) : null),
          chosen ? h(Panel, {chosen, flow: whole, says, isCalm, isSheet: isNarrow || isDrawer, isDrawer, isBeside, side, canGoBack: path.length > 1, onGo: (opens) => setPath([...path, opens]), onBack: () => setPath(path.slice(0, -1)), onClose: close}) : null),
        isNarrow ? null : replay),
      h(Needs, {needs: page.today?.needs || []}),
      size.width ? h("div", {style: {display: "grid", gap: "1.25rem", gridTemplateColumns: isTwo ? "repeat(2, minmax(0, 1fr))" : "minmax(0, 1fr)"}},
        h("div", {style: {minWidth: 0}}, h(Work, {flow: whole, isNarrow, onOpen: show})), h("div", {style: {display: "grid", gap: "0.75rem", alignContent: "start", minWidth: 0}}, h(Finished, {flow: whole, seen, now: end, isNarrow, onOpen: show, onPlay: film}),
          sample ? h("button", {type: "button", className: "sm-flow-button", style: {textAlign: "left", padding: "0.5rem 0.875rem"}, onClick: () => show({type: "item", key: sample.key, starts: true})}, h("span", {"aria-hidden": "true"}, "▶ "), `Follow this change: ${sample.title}`) : null)) : null,
      h(Numbers, {flow: clock === "week" && page.week ? {...page.week, now: end} : whole, stations: drawn.stations, history: page.history, clock: clock, onClock: setClock}));
  };
}
