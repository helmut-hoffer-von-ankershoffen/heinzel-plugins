// The Flow tab: every change under way is one mark on a river from "Asked" to "Released". This module holds the state
// (moment, filter, what is open); layout.js says where things stand, model.js what they say, picture.js draws them.
import {at, headline, matches, moments, since, span, time, when, windowWords} from "./model.js";
import {tall, wide} from "./layout.js";
import createAround, {SPEEDS} from "./around.js";
import createFrame, {BESIDE, CSS, NARROW} from "./frame.js";
import createNumbers from "./numbers.js";
import createPanel, {PANEL} from "./panel.js";
import createPicture from "./picture.js";
import {coded, MUTED, SMALL} from "./marks.js";

const TICK = 250;
const SEEN = "heinzel-sm.flow.seen";
const AWAY = 20 * 60_000;
const store = {
  read() { try { return Number(globalThis.localStorage?.getItem(SEEN)) || null; } catch { return null; } },
  write(moment) { try { globalThis.localStorage?.setItem(SEEN, String(moment)); } catch { /* a private window keeps nothing */ } },
};

export default function createFlow(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useCallback, useEffect, useMemo, useRef, useState} = React;
  const {useSize, useSeen, useCalm, Sentence} = createFrame(React);
  const Picture = createPicture(sdk), Panel = createPanel(sdk), Numbers = createNumbers(sdk);
  const {Filters, Hosts, Legend, Replay} = createAround(sdk);

  return function Flow({page, visible = true}) {
    const live = page.flow, end = time(live.as_of), start = time(live.since);
    const [box, size] = useSize(), isCalm = useCalm(), isSeen = useSeen(visible);
    const [moment, setMoment] = useState(null), [isPlaying, setPlaying] = useState(false), [speed, setSpeed] = useState(SPEEDS[0]);
    const [options, setOptions] = useState({filter: "all", search: ""});
    const [path, setPath] = useState([]), [side, setSide] = useState("right"), from = useRef(null);
    const [seen] = useState(() => store.read()), [isGreeted, setGreeted] = useState(false);
    const chosen = path[path.length - 1] || null, isBeside = Boolean(chosen) && size.width >= BESIDE;

    // The past plays only while somebody can see it; nothing else on this page has a timer.
    useEffect(() => {
      if (!isPlaying || !isSeen) return undefined;
      const timer = setInterval(() => setMoment((was) => (was === null ? null : was + TICK * speed)), TICK);
      return () => clearInterval(timer);
    }, [isPlaying, isSeen, speed]);
    useEffect(() => { if (isPlaying && (moment === null || moment >= end)) { setPlaying(false); setMoment(null); } }, [isPlaying, moment, end]);
    useEffect(() => {
      const leave = () => { if (document.hidden) store.write(end); };
      document.addEventListener("visibilitychange", leave);
      return () => { document.removeEventListener("visibilitychange", leave); store.write(end); };
    }, [end]);

    const steps = useMemo(() => moments(live), [live]);
    const reached = moment === null ? null : steps.filter((step) => step <= moment).length;
    // While it plays, the picture is made anew only when something in it moved.
    const flow = useMemo(() => at(live, moment), [live, isPlaying ? reached : moment]);
    const plan = useMemo(() => {
      if (!size.width) return null;
      const height = Math.max(430, Math.min(980, Math.round(size.high * 0.64)));
      return size.width < NARROW ? tall(flow, size, options) : wide(flow, {width: size.width - (isBeside ? PANEL + 12 : 0), height}, options);
    }, [flow, size, options, isBeside]);

    const isNarrow = size.width > 0 && size.width < NARROW;
    const choose = useCallback((opens, spot) => {
      from.current = document.activeElement;
      setSide(size.width < BESIDE && spot && spot.x > size.width * 0.52 ? "left" : "right");
      setPath([opens]);
    }, [size.width]);
    // While the past plays this page draws four times a second; the picture only when something in it moved.
    const pace = isPlaying && speed > 60 ? 2.5 : 1;
    const picture = useMemo(() => (plan ? h(Picture, {flow, plan, options, chosen, onChoose: choose, isCalm, isBeside, speed: pace}) : null), [flow, plan, options, chosen, choose, isCalm, isBeside, pace]);
    const close = () => { setPath([]); if (from.current?.isConnected) from.current.focus({preventScroll: true}); };
    const play = () => { if (!isPlaying && moment === null) setMoment(Math.max(start, end - 3 * 3_600_000)); setPlaying(!isPlaying); };
    const isEmpty = !flow.items.length && !flow.candidates.length;
    const isFiltered = options.filter !== "all" || options.search;
    const count = isFiltered ? flow.items.filter((item) => matches(item, options.filter, options.search)).length : 0;
    const wasAway = !isGreeted && moment === null && seen && seen > start && end - seen > AWAY ? since(live, seen) : null;
    const parts = headline(flow);
    const replay = h(Replay, {flow: live, moment, isPlaying, speed, isNarrow, onPlay: play, onSpeed: () => setSpeed(SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length]),
      onMoment: (next) => { setMoment(next); if (next === null) setPlaying(false); }});

    return h("div", {className: "sm-flow", style: {display: "flex", flexDirection: "column", gap: "0.75rem", minWidth: 0}}, h("style", null, CSS),
      // Room for two lines always, so the picture does not jump when the sentence grows while the past plays.
      h("div", {style: {display: "flex", flexWrap: "wrap", gap: "0.5rem 1rem", alignItems: "center", justifyContent: "space-between", minHeight: "3.75rem"}},
        h(Sentence, {parts, onOpen: choose, isLive: !isPlaying, lead: moment === null ? "" : "Then:", minHeight: isNarrow && moment !== null ? "5.6rem" : undefined}),
        h(Filters, {options, onChange: setOptions, count, total: flow.items.length})),
      wasAway ? h("p", {style: {margin: 0, display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0 0.5rem", color: MUTED}}, `Since you looked ${span((end - seen) / 60_000)} ago: ${wasAway}.`,
        h("button", {type: "button", className: "sm-flow-button", onClick: () => { setGreeted(true); setSpeed(SPEEDS[1]); setMoment(seen); setPlaying(!isCalm); }}, "Play it")) : null,
      page.is_stale ? h("p", {role: "status", style: {margin: 0, color: "var(--color-warn)"}}, h("span", {"aria-hidden": "true"}, "▲ "), `This is the flow of ${when(end, Date.now())}, ${span(page.age_minutes)} old: what moved since is not here. `,
        h("span", {style: {color: MUTED}}, coded(h, "It comes back when sm answers again; `hz sm snapshot` asks it now."))) : null,
      flow.gaps.length ? h("ul", {role: "list", "aria-label": "What is missing", style: {listStyle: "none", margin: 0, padding: 0, color: "var(--color-warn)", fontSize: SMALL}}, flow.gaps.map((gap) => h("li", {key: gap}, h("span", {"aria-hidden": "true"}, "▲ "), gap))) : null,
      isNarrow ? replay : null,
      h("section", {"aria-label": "The flow", onKeyDown: (event) => { if (event.key === "Escape" && chosen) close(); }, style: {position: "relative", minWidth: 0, minHeight: isNarrow ? 0 : 430}},
        h("div", {ref: box, style: {minWidth: 0, overflow: "hidden"}}, picture),
        isEmpty ? h("div", {style: {position: isNarrow ? "static" : "absolute", inset: "auto 0 24%", textAlign: "center", padding: "0 1rem", pointerEvents: "none"}}, h("p", {style: {margin: 0, fontSize: "1.125rem", fontWeight: 600}}, `Nothing moved in the ${windowWords(flow)}.`),
          h("p", {style: {margin: "0.25rem 0 0", color: MUTED}}, `The next change somebody asks for appears here, at the ${isNarrow ? "top" : "left end"} of the line.`)) : null,
        h("div", {style: {display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "flex-end", gap: "0.25rem 1.5rem", marginTop: "0.25rem", marginRight: isBeside ? PANEL + 12 : 0}}, h(Hosts, {flow, onChoose: choose}), h("div", {style: {maxWidth: isNarrow ? "100%" : "34rem", marginLeft: isNarrow ? 0 : "auto"}}, h(Legend, {flow, isNarrow}))),
        chosen ? h(Panel, {chosen, flow, isSheet: isNarrow, isBeside, side, canGoBack: path.length > 1, onGo: (opens) => setPath([...path, opens]), onBack: () => setPath(path.slice(0, -1)), onClose: close}) : null),
      isNarrow ? null : replay,
      h(Numbers, {flow: live, history: page.history}));
  };
}
