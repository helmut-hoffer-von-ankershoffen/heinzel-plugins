// The Flow tab: how it goes, what waits for the reader, what is being worked on, what was finished since he looked,
// where the changes are, and how fast and good it all is. This module holds the state: the chosen time, what is open,
// what plays. The words come from model.js, steps.js and today.js.
import createFirst from "../first.js";
import createFrame, {CSS, NARROW} from "./frame.js";
import {coded, MUTED, SMALL} from "./marks.js";
import {at, span, time, when} from "./model.js";
import createNumbers from "./numbers.js";
import createPanel from "./panel.js";
import createToday, {finished} from "./today.js";

const TWO = 900; // from this width on there are two columns
const SEEN = "heinzel-sm.flow.seen";
const AWAY = 20 * 60_000;
// A look ends when the page is left. Coming back at once is the same look, so the look before that one is kept too.
const store = {
  read() { try { return (globalThis.localStorage?.getItem(SEEN) || "").split(" ").map(Number).filter(Number.isFinite); } catch { return []; } },
  write(looks) { try { globalThis.localStorage?.setItem(SEEN, looks.filter(Boolean).join(" ")); } catch { /* a private window keeps nothing */ } },
};
/** When he looked last, a short break aside; null when nobody knows. */
export const lastLook = ([last = null, before = null], now) => (last && now - last > AWAY ? last : before);

export default function createFlow(sdk) {
  const React = sdk.React, h = React.createElement;
  const {useEffect, useMemo, useRef, useState} = React;
  const {useSize, useSeen, useCalm} = createFrame(React), {First, useSpan} = createFirst(React);
  const Panel = createPanel(sdk), {Way, Speed} = createNumbers(React), {Needs, Work, Finished} = createToday(React);

  return function Flow({page, visible = true}) {
    const flow = useMemo(() => at(page.flow, null), [page.flow]), now = flow.now, start = time(flow.since);
    const [box, size] = useSize(), isCalm = useCalm(), isSeen = useSeen(visible), [chosen, choose] = useSpan();
    const [path, setPath] = useState([]), from = useRef(null), [looked, setLooked] = useState(null), [film, setFilm] = useState(null), way = useRef(null);
    // A look ends when nobody can see the page any more; what is kept is up to when he saw the flow.
    const latest = useRef(now);
    latest.current = now;
    useEffect(() => {
      if (!isSeen) return undefined;
      const found = lastLook(store.read(), Date.now()), keep = () => store.write([latest.current, found]);
      setLooked(found);
      document.addEventListener("visibilitychange", keep);
      return () => { document.removeEventListener("visibilitychange", keep); keep(); };
    }, [isSeen]);

    const isNarrow = size.width > 0 && size.width < NARROW, isTwo = size.width >= TWO, opened = path[path.length - 1] || null;
    const open = (next) => { from.current = document.activeElement; setPath([next]); };
    const close = () => { setPath([]); if (from.current?.isConnected) from.current.focus({preventScroll: true}); };
    const play = (moment) => { setFilm(moment); globalThis.requestAnimationFrame?.(() => way.current?.scrollIntoView?.({block: "start", behavior: isCalm ? "auto" : "smooth"})); };
    const seen = looked && looked > start && looked < now ? looked : null, sample = finished(flow, start).rows[0];
    const warn = {margin: 0, color: "var(--color-warn)"}, column = {display: "grid", gap: "1.25rem", alignContent: "start", minWidth: 0};
    return h("div", {ref: box, className: "sm-flow", style: {display: "grid", gap: "1.25rem", minWidth: 0}}, h("style", null, CSS),
      h(First, {truth: page.truth, now, read: now, chosen, onChange: choose}),
      page.is_stale ? h("p", {role: "status", style: warn}, h("span", {"aria-hidden": "true"}, "▲ "), `This is how it was ${when(now, Date.now())}, ${span(page.age_minutes)} ago. `, h("span", {style: {color: MUTED}}, coded(h, "It comes back when sm answers again; `hz sm snapshot` asks it now."))) : null,
      flow.gaps.length ? h("ul", {role: "list", "aria-label": "What is missing", style: {...warn, listStyle: "none", padding: 0, fontSize: SMALL}}, flow.gaps.map((gap) => h("li", {key: gap}, h("span", {"aria-hidden": "true"}, "▲ "), gap))) : null,
      h(Needs, {needs: page.today?.needs || []}),
      size.width ? h("div", {style: {display: "grid", gap: "1.25rem", gridTemplateColumns: isTwo ? "repeat(2, minmax(0, 1fr))" : "minmax(0, 1fr)"}},
        h("div", {style: column}, h(Work, {flow, isNarrow, onOpen: open}), h(Finished, {flow, seen, now, isNarrow, onOpen: open, onPlay: play})),
        h("div", {ref: way, style: {...column, scrollMarginTop: "0.75rem"}}, h(Way, {key: film, page: {...page, flow}, chosen, now, film, isCalm, onOpen: open, onEnd: () => setFilm(null)}),
          sample ? h("button", {type: "button", className: "sm-flow-button", style: {textAlign: "left", padding: "0.5rem 0.875rem"}, onClick: () => open({type: "item", key: sample.key, starts: true})}, h("span", {"aria-hidden": "true"}, "▶ "), `Follow this change: ${sample.title}`) : null),
        h("div", {style: {gridColumn: "1 / -1", minWidth: 0}}, h(Speed, {page: {...page, flow}, chosen, isTwo}))) : null,
      opened ? h(Panel, {chosen: opened, flow, isCalm, isSheet: true, isDrawer: size.width >= NARROW, isBeside: false, side: "right", canGoBack: path.length > 1, onGo: (next) => setPath([...path, next]), onBack: () => setPath(path.slice(0, -1)), onClose: close}) : null);
  };
}
