// The Flow tab: every change under way is one mark on a river from "Asked" to "Released". This module holds the state
// (moment, filter, what is open); layout.js says where things stand, model.js what they say, picture.js draws them.
import {at, headline, matches, moments, since, span, time, when, windowWords} from "./model.js";
import {tall, wide} from "./layout.js";
import createAround, {SPEEDS} from "./around.js";
import createPanel, {PANEL} from "./panel.js";
import createPicture from "./picture.js";
import {MUTED, SMALL} from "./marks.js";

const NARROW = 600; // below it the line runs down; a tablet held upright still shows it from left to right
const BESIDE = 1000; // from this width on the panel stands beside the picture, below it lies over it
const TICK = 250;
const SEEN = "heinzel-sm.flow.seen";
const AWAY = 20 * 60_000;
const CSS = `
.sm-flow-stop{background:none;border:0;color:inherit;font:inherit;cursor:pointer;border-radius:var(--radius-lg,.5rem);-webkit-tap-highlight-color:transparent}
.sm-flow-stop:focus-visible,.sm-flow button:focus-visible,.sm-flow input:focus-visible,.sm-flow summary:focus-visible,.sm-flow-sheet button:focus-visible{outline:2px solid var(--color-ring);outline-offset:1px}
.sm-flow-legs{transition:transform .25s ease}.sm-flow-near .sm-flow-legs{transform:rotate(12deg)}
.sm-flow-bed{transition:d .75s cubic-bezier(.45,0,.2,1)}
.sm-flow-open{background:none;border:0;padding:0;font:inherit;color:inherit;cursor:pointer;text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:.2em;text-decoration-color:color-mix(in srgb,currentColor 35%,transparent)}
.sm-flow-open:hover{text-decoration-color:currentColor}
.sm-flow-button,.sm-flow-quiet,.sm-flow-icon,.sm-flow-play,.sm-flow-row{font:inherit;color:inherit;cursor:pointer;background:none;border:0;border-radius:var(--radius-lg,.5rem)}
.sm-flow-button{border:1px solid var(--color-border);padding:0 .75rem;min-height:2.75rem;font-size:var(--text-ui-sm,.8125rem)}
.sm-flow-quiet{display:inline-flex;align-items:center;gap:6px;padding:0 .5rem;min-height:2rem;color:var(--color-muted-foreground);font-size:var(--text-ui-sm,.8125rem)}
.sm-flow-icon,.sm-flow-play{display:inline-flex;align-items:center;justify-content:center;width:2.75rem;height:2.75rem;flex:none}
.sm-flow-play{background:var(--color-primary);color:var(--color-primary-foreground);border-radius:999px}
.sm-flow-row{display:flex;align-items:center;gap:.625rem;width:100%;min-height:2.75rem;padding:.375rem .5rem;text-align:left;line-height:1.35}
.sm-flow-button:hover,.sm-flow-quiet:hover,.sm-flow-icon:hover,.sm-flow-row:hover{background:var(--color-accent)}
.sm-flow-more{cursor:pointer;color:var(--color-muted-foreground);font-size:var(--text-ui-sm,.8125rem);min-height:2.75rem;display:flex;align-items:center;gap:.375rem;list-style:none}.sm-flow-more::before{content:"▸"}details[open]>.sm-flow-more::before{content:"▾"}
.sm-flow-segments{display:inline-flex;background:var(--color-muted);border-radius:var(--radius-lg,.5rem);padding:2px}
.sm-flow-segments button{font:inherit;font-size:var(--text-ui-sm,.8125rem);color:inherit;background:none;border:0;cursor:pointer;min-height:2.25rem;min-width:2.75rem;padding:0 .75rem;border-radius:calc(var(--radius-lg,.5rem) - 2px)}
.sm-flow-segments button[aria-checked=true]{background:var(--color-primary);color:var(--color-primary-foreground)}
.sm-flow-search{font:inherit;font-size:var(--text-ui-sm,.8125rem);color:inherit;background:var(--color-input);border:1px solid var(--color-border);border-radius:var(--radius-lg,.5rem);min-height:2.5rem;padding:0 .75rem;width:14rem;max-width:100%;min-width:0;box-sizing:border-box}
.sm-flow-range{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:ew-resize}
.sm-flow-range:focus-visible{opacity:.35}
@keyframes sm-flow-right{from{transform:translateX(24px);opacity:0}}@keyframes sm-flow-left{from{transform:translateX(-24px);opacity:0}}@keyframes sm-flow-up{from{transform:translateY(100%)}}@keyframes sm-flow-fade{from{opacity:0}}
.sm-flow-from-right{animation:sm-flow-right .22s ease-out}.sm-flow-from-left{animation:sm-flow-left .22s ease-out}.sm-flow-sheet{animation:sm-flow-up .28s cubic-bezier(.2,.8,.2,1)}.sm-flow-shade{animation:sm-flow-fade .2s}
@media (max-width:699px),(pointer:coarse){.sm-flow-segments button,.sm-flow-search{min-height:2.75rem}.sm-flow-search{font-size:16px;flex:1 1 10rem}.sm-flow-quiet{min-height:2.75rem;min-width:2.75rem;justify-content:flex-end}.sm-flow-open{position:relative}.sm-flow-open::after{content:"";position:absolute;inset:-8px 0}}
@media (prefers-reduced-motion:reduce){.sm-flow *,.sm-flow-sheet,.sm-flow-shade{animation:none!important;transition:none!important}}
`;

const store = {
  read() { try { return Number(globalThis.localStorage?.getItem(SEEN)) || null; } catch { return null; } },
  write(moment) { try { globalThis.localStorage?.setItem(SEEN, String(moment)); } catch { /* a private window keeps nothing */ } },
};

export default function createFlow(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState} = React;
  const Picture = createPicture(sdk), Panel = createPanel(sdk);
  const {Filters, Hosts, Legend, Replay, Measures} = createAround(sdk);

  function useSize() {
    const box = useRef(null), [size, setSize] = useState({width: 0, high: 0});
    useLayoutEffect(() => {
      if (!box.current) return undefined;
      const read = () => {
        const width = Math.floor(box.current?.clientWidth || 0), high = globalThis.innerHeight || 800;
        setSize((was) => (was.width === width && Math.abs(was.high - high) < 2 ? was : {width, high}));
      };
      read();
      const watch = new ResizeObserver(read);
      watch.observe(box.current);
      globalThis.addEventListener("resize", read);
      return () => { watch.disconnect(); globalThis.removeEventListener("resize", read); };
    }, []);
    return [box, size];
  }
  /** Whether somebody can see the page: this tab of hz, in a window that is not hidden. */
  function useSeen(isVisible) {
    const [isHidden, setHidden] = useState(() => Boolean(globalThis.document?.hidden));
    useEffect(() => {
      const change = () => setHidden(document.hidden);
      document.addEventListener("visibilitychange", change);
      return () => document.removeEventListener("visibilitychange", change);
    }, []);
    return isVisible && !isHidden;
  }
  function useCalm() {
    const query = useMemo(() => globalThis.matchMedia?.("(prefers-reduced-motion: reduce)"), []);
    const [isCalm, setCalm] = useState(Boolean(query?.matches));
    useEffect(() => {
      const change = () => setCalm(Boolean(query?.matches));
      query?.addEventListener?.("change", change);
      return () => query?.removeEventListener?.("change", change);
    }, [query]);
    return isCalm;
  }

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
        h("p", {role: isPlaying ? undefined : "status", style: {margin: 0, flex: "1 1 24rem", minWidth: 0, minHeight: isNarrow && moment !== null ? "5.6rem" : undefined, fontSize: "1.375rem", lineHeight: 1.35, fontWeight: 620, textWrap: "balance"}}, moment === null ? null : h("span", {style: {color: MUTED}}, "Then: "),
          parts.map((part, index) => {
            const stop = index < parts.length - 1 ? "," : ".";
            return h(React.Fragment, {key: index}, index ? " " : null, part.opens ? h("span", {style: {whiteSpace: "nowrap"}}, h("button", {type: "button", className: "sm-flow-open", onClick: () => choose(part.opens)}, part.words), part.rest ? null : stop) : part.words, part.rest, part.opens && !part.rest ? null : stop);
          })),
        h(Filters, {options, onChange: setOptions, count, total: flow.items.length})),
      wasAway ? h("p", {style: {margin: 0, display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0 0.5rem", color: MUTED}}, `Since you looked ${span((end - seen) / 60_000)} ago: ${wasAway}.`,
        h("button", {type: "button", className: "sm-flow-button", onClick: () => { setGreeted(true); setSpeed(SPEEDS[1]); setMoment(seen); setPlaying(!isCalm); }}, "Play it")) : null,
      page.is_stale ? h("p", {role: "status", style: {margin: 0, color: "var(--color-warn)"}}, h("span", {"aria-hidden": "true"}, "▲ "), `This is the flow of ${when(end, Date.now())}, ${span(page.age_minutes)} old: what moved since is not here. `,
        h("span", {style: {color: MUTED}}, "It comes back when sm answers again; `hz sm snapshot` asks it now.")) : null,
      flow.gaps.length ? h("ul", {role: "list", "aria-label": "What is missing", style: {listStyle: "none", margin: 0, padding: 0, color: "var(--color-warn)", fontSize: SMALL}}, flow.gaps.map((gap) => h("li", {key: gap}, h("span", {"aria-hidden": "true"}, "▲ "), gap))) : null,
      isNarrow ? replay : null,
      h("section", {"aria-label": "The flow", onKeyDown: (event) => { if (event.key === "Escape" && chosen) close(); }, style: {position: "relative", minWidth: 0, minHeight: isNarrow ? 0 : 430}},
        h("div", {ref: box, style: {minWidth: 0, overflow: "hidden"}}, picture),
        isEmpty ? h("div", {style: {position: isNarrow ? "static" : "absolute", inset: "auto 0 24%", textAlign: "center", padding: "0 1rem", pointerEvents: "none"}}, h("p", {style: {margin: 0, fontSize: "1.125rem", fontWeight: 600}}, `Nothing moved in the ${windowWords(flow)}.`),
          h("p", {style: {margin: "0.25rem 0 0", color: MUTED}}, `The next change somebody asks for appears here, at the ${isNarrow ? "top" : "left end"} of the line.`)) : null,
        h("div", {style: {display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "flex-end", gap: "0.25rem 1.5rem", marginTop: "0.25rem", marginRight: isBeside ? PANEL + 12 : 0}}, h(Hosts, {flow, onChoose: choose}), h("div", {style: {maxWidth: isNarrow ? "100%" : "34rem", marginLeft: isNarrow ? 0 : "auto"}}, h(Legend, {flow, isNarrow}))),
        chosen ? h(Panel, {chosen, flow, isSheet: isNarrow, isBeside, side, canGoBack: path.length > 1, onGo: (opens) => setPath([...path, opens]), onBack: () => setPath(path.slice(0, -1)), onClose: close}) : null),
      isNarrow ? null : replay,
      h(Measures, {flow: live}));
  };
}
