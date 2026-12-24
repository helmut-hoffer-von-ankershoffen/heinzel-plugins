// What every tab of this voice shares: the type sizes and buttons, the sentence at the top, and three small hooks.
import {mix, MUTED, SMALL, WATER} from "./marks.js";

export const NARROW = 600; // below it the line runs down; a tablet held upright still shows it from left to right
export const BESIDE = 1000; // from this width on the panel stands beside the picture, below it lies over it
export const CSS = `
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
.sm-flow-tile{font:inherit;color:inherit;text-align:left;cursor:pointer;display:flex;align-items:center;gap:.625rem;position:relative;overflow:hidden;min-width:0;min-height:3.5rem;padding:.5rem .75rem;border-radius:var(--radius-xl,.75rem);line-height:1.35}
.sm-flow-tile:hover{border-color:var(--color-foreground)!important}
.sm-flow-name{font:inherit;color:inherit;text-align:left;cursor:pointer;background:none;border:0;padding:.25rem .5rem;margin:0 -.5rem;border-radius:var(--radius-lg,.5rem);min-height:2.75rem;line-height:1.35}
.sm-flow-name:hover{background:var(--color-accent)}
.sm-flow-train{background:none;border:0;padding:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;justify-content:center;border-radius:6px}.sm-flow-train:hover{filter:brightness(1.12)}
.sm-flow-fold>summary{cursor:pointer;list-style:none;display:grid;grid-template-columns:1rem minmax(0,1fr);gap:0 .5rem;align-items:baseline;padding:.75rem 0;min-height:2.75rem;box-sizing:border-box}
.sm-flow-fold>summary::before{content:"▸";color:var(--color-muted-foreground)}.sm-flow-fold[open]>summary::before{content:"▾"}
.sm-flow-fold>summary::-webkit-details-marker{display:none}
@media (max-width:699px),(pointer:coarse){.sm-flow-segments button,.sm-flow-search{min-height:2.75rem}.sm-flow-search{font-size:16px;flex:1 1 10rem}.sm-flow-quiet{min-height:2.75rem;min-width:2.75rem;justify-content:flex-end}.sm-flow-open{position:relative}.sm-flow-open::after{content:"";position:absolute;inset:-8px 0}}
@media (prefers-reduced-motion:reduce){.sm-flow *,.sm-flow-sheet,.sm-flow-shade{animation:none!important;transition:none!important}}
`;

export default function createFrame(React) {
  const h = React.createElement;
  const {useEffect, useLayoutEffect, useMemo, useRef, useState} = React;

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

  /** How it goes in one sentence; what it counts or names is underlined and opens. Parts are `{words, opens, rest}`. */
  function Sentence({parts, onOpen, lead = "", isLive = true, minHeight}) {
    return h("p", {role: isLive ? "status" : undefined, style: {margin: 0, flex: "1 1 24rem", minWidth: 0, minHeight, fontSize: "1.375rem", lineHeight: 1.35, fontWeight: 620, textWrap: "balance"}}, lead ? h("span", {style: {color: MUTED}}, `${lead} `) : null,
      parts.map((part, index) => {
        const stop = index < parts.length - 1 ? "," : ".";
        return h(React.Fragment, {key: index}, index ? " " : null, part.opens ? h("span", {style: {whiteSpace: "nowrap"}}, h("button", {type: "button", className: "sm-flow-open", onClick: () => onOpen(part.opens)}, part.words), part.rest ? null : stop) : part.words, part.rest, part.opens && !part.rest ? null : stop);
      }));
  }

  /** One thing on a tab: solid and tinted while something happens in it, dashed while it is empty. `share`: how far it is. */
  function Tile({name, icon, title, note, look = "quiet", share = null, isChosen, label, onClick}) {
    const isBusy = look === "busy", edge = {busy: mix(WATER, 70), warn: mix("var(--color-warn)", 55)}[look] || "var(--color-border)";
    return h("button", {type: "button", className: "sm-flow-tile", "data-tile": name, "aria-label": label, onClick,
      style: {background: isBusy ? mix(WATER, 24, "var(--color-card)") : "transparent", border: `1.5px ${isBusy || look === "solid" ? "solid" : "dashed"} ${isChosen ? "var(--color-foreground)" : edge}`}},
      icon, h("span", {style: {minWidth: 0}},
        h("span", {style: {display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden", overflowWrap: "anywhere", color: isBusy || look === "solid" ? "inherit" : MUTED}}, title),
        note ? h("span", {style: {display: "block", color: MUTED, fontSize: SMALL}}, note) : null),
      share === null ? null : h("span", {"aria-hidden": "true", style: {position: "absolute", left: 0, bottom: 0, height: 3, width: `${share * 100}%`, background: WATER}}));
  }

  /** What stands behind one sentence. It is made only once it is open; `isNamed`: the address asks for it. */
  function Fold({id, title, line, isNamed, draw}) {
    const [isOpen, setOpen] = useState(isNamed), box = useRef(null);
    useEffect(() => { if (isNamed) { setOpen(true); box.current?.scrollIntoView?.({block: "start"}); } }, [isNamed]);
    return h("details", {ref: box, id: `sm-${id}`, className: "sm-flow-fold", open: isOpen, onToggle: (event) => { if (event.target === event.currentTarget) setOpen(event.currentTarget.open); }, style: {borderTop: "1px solid var(--color-border)", scrollMarginTop: "0.5rem"}},
      h("summary", null, h("span", null, h("strong", {style: {fontWeight: 620, marginRight: "0.625rem"}}, title), h("span", {style: {color: MUTED}}, line))),
      isOpen ? h("div", {style: {display: "grid", gap: "0.75rem", padding: "0 0 1rem"}}, draw()) : null);
  }
  return {useSize, useSeen, useCalm, Sentence, Tile, Fold};
}
