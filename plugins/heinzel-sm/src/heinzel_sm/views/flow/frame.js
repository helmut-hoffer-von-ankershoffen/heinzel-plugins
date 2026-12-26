// What every tab of this voice shares: the type sizes and buttons, the sentence at the top, and three small hooks.
import {mix, MUTED, SMALL, WATER} from "./marks.js";

export const NARROW = 600; // below it the line runs down; a tablet held upright still shows it from left to right
export const BESIDE = 1000; // from this width on the panel stands beside the picture, below it lies over it
export const CSS = `
.sm-flow-stop{background:none;border:0;color:inherit;font:inherit;cursor:pointer;border-radius:var(--radius-lg,.5rem);-webkit-tap-highlight-color:transparent}.sm-flow-stop:focus-visible,.sm-flow-curve:focus-visible{outline:2px solid var(--color-ring);outline-offset:1px}
.sm-flow-legs{transition:transform .25s ease}.sm-flow-near .sm-flow-legs{transform:rotate(12deg)}
.sm-flow-bed{transition:d .75s cubic-bezier(.45,0,.2,1)}
.sm-flow button:focus-visible,.sm-flow input:focus-visible,.sm-flow summary:focus-visible,.sm-flow-sheet button:focus-visible{outline:2px solid var(--color-ring);outline-offset:1px}
.sm-flow-open{background:none;border:0;padding:0;text-align:left;font:inherit;color:inherit;cursor:pointer;text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:.2em;text-decoration-color:color-mix(in srgb,currentColor 35%,transparent)}
.sm-flow-open:hover{text-decoration-color:currentColor}
.sm-flow-button,.sm-flow-icon,.sm-flow-play,.sm-flow-row{font:inherit;color:inherit;cursor:pointer;background:none;border:0;border-radius:var(--radius-lg,.5rem)}
.sm-flow-button{border:1px solid var(--color-border);padding:0 .75rem;min-height:2.75rem;font-size:var(--text-ui-sm,.8125rem)}
.sm-flow-quiet{font:inherit;cursor:pointer;background:none;border:0;border-radius:var(--radius-lg,.5rem);display:inline-flex;align-items:center;gap:6px;padding:0 .5rem;min-height:2.75rem;color:var(--color-muted-foreground);font-size:var(--text-ui-sm,.8125rem);text-align:left}.sm-flow-quiet:hover{background:var(--color-accent)}
.sm-flow-search{font:inherit;font-size:var(--text-ui-sm,.8125rem);color:inherit;background:var(--color-input);border:1px solid var(--color-border);border-radius:var(--radius-lg,.5rem);min-height:2.5rem;padding:0 .75rem;width:13rem;max-width:100%;min-width:0;box-sizing:border-box}
.sm-flow-curve{height:4rem;padding:6px 5px 5px;box-sizing:border-box;cursor:crosshair;touch-action:pan-y;border-bottom:1px solid var(--color-border)}
.sm-flow-range{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:ew-resize}.sm-flow-range:focus-visible{opacity:.35}
.sm-flow-icon,.sm-flow-play{display:inline-flex;align-items:center;justify-content:center;width:2.75rem;height:2.75rem;flex:none}
.sm-flow-play{background:var(--color-ok);color:var(--color-background);border-radius:999px}
.sm-flow-row{display:flex;align-items:center;gap:.625rem;width:100%;min-height:2.75rem;padding:.375rem .5rem;text-align:left;line-height:1.35}
.sm-flow-button:hover,.sm-flow-icon:hover,.sm-flow-row:hover{background:var(--color-accent)}
.sm-flow-line{font:inherit;color:inherit;text-align:left;cursor:pointer;background:none;border:0;display:flex;width:100%;min-height:2.75rem;padding:.625rem .875rem;box-sizing:border-box;line-height:1.35;border-radius:var(--radius-xl,.75rem)}
.sm-flow button.sm-flow-line:hover{background:var(--color-accent)}
.sm-flow-all{font:inherit;font-size:var(--text-ui-sm,.8125rem);color:var(--color-muted-foreground);background:none;border:0;cursor:pointer;display:inline-flex;align-items:center;min-height:2.75rem;min-width:2.75rem;padding:0 .5rem;margin:-.75rem -.5rem}.sm-flow-all:hover{color:var(--color-foreground)}
.sm-flow-bar{appearance:none;flex:1;min-width:0;height:2.75rem;margin:0;background:none;cursor:ew-resize}
.sm-flow-bar::-webkit-slider-runnable-track{height:4px;border-radius:9px;background:linear-gradient(to right,var(--color-ok) var(--sm-share),var(--color-border) var(--sm-share))}.sm-flow-bar::-moz-range-track{height:4px;border-radius:9px;background:linear-gradient(to right,var(--color-ok) var(--sm-share),var(--color-border) var(--sm-share))}
.sm-flow-bar::-webkit-slider-thumb{appearance:none;width:16px;height:16px;margin-top:-6px;border-radius:50%;background:var(--color-ok)}.sm-flow-bar::-moz-range-thumb{width:16px;height:16px;border:0;border-radius:50%;background:var(--color-ok)}
.sm-flow-bar:focus-visible{outline:2px solid var(--color-ring);outline-offset:1px;border-radius:.5rem}
.sm-flow-more{cursor:pointer;color:var(--color-muted-foreground);font-size:var(--text-ui-sm,.8125rem);min-height:2.75rem;display:flex;align-items:center;gap:.375rem;list-style:none}.sm-flow-more::before{content:"▸"}details[open]>.sm-flow-more::before{content:"▾"}
.sm-flow-segments{display:inline-flex;background:var(--color-muted);border-radius:var(--radius-lg,.5rem);padding:2px}
.sm-flow-segments button{font:inherit;font-size:var(--text-ui-sm,.8125rem);color:inherit;background:none;border:0;cursor:pointer;min-height:2.25rem;min-width:2.75rem;padding:0 .75rem;white-space:nowrap;border-radius:calc(var(--radius-lg,.5rem) - 2px)}
.sm-flow-segments button[aria-checked=true]{background:var(--color-card);font-weight:650;box-shadow:0 0 0 1px color-mix(in srgb,currentColor 45%,transparent)}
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
@media (max-width:699px){.sm-flow-segments button{padding:0 .5rem}}
@media (max-width:699px),(pointer:coarse){.sm-flow-segments button,.sm-flow-search{min-height:2.75rem}.sm-flow-search{font-size:16px;flex:1 1 10rem}.sm-flow-open{position:relative}.sm-flow-open::after{content:"";position:absolute;inset:-8px 0}.sm-flow-title{min-height:2.75rem;margin:-.875rem 0}}
@media (prefers-reduced-motion:reduce){.sm-flow *,.sm-flow-sheet,.sm-flow-shade{animation:none!important;transition:none!important}}
`;

/** The next place for an arrow key in a row of `count` things; null for every other key. */
export function stepTo(key, at, count) {
  const move = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[key];
  return key === "Home" ? 0 : key === "End" ? count - 1 : move ? Math.min(count - 1, Math.max(0, at + move)) : null;
}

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

  /** What a tab says in one sentence; what it counts or names is underlined and opens. Parts are `{words, opens, rest}`. */
  function Sentence({parts, onOpen}) {
    return h("p", {style: {margin: 0, minWidth: 0, lineHeight: 1.45, maxWidth: "46rem", textWrap: "pretty"}},
      parts.map((part, index) => {
        const stop = index < parts.length - 1 ? "," : ".";
        return h(React.Fragment, {key: index}, index ? " " : null, part.opens ? h("span", {style: {whiteSpace: "nowrap"}}, h("button", {type: "button", className: "sm-flow-open", onClick: () => onOpen(part.opens)}, part.words), part.rest ? null : stop) : part.words, part.rest, part.opens && !part.rest ? null : stop);
      }));
  }

  /** One thing on a tab: tinted while something happens in it, with a warning edge while it is `stuck`, dashed while it is empty (`quiet`, `warn`). `share`: how far it is. */
  function Tile({name, icon, title, note, look = "quiet", share = null, isChosen, label, onClick}) {
    const isBusy = look === "busy", isSolid = look !== "quiet" && look !== "warn", edge = {busy: mix(WATER, 70), warn: mix("var(--color-warn)", 55), stuck: "var(--color-warn)"}[look] || "var(--color-border)";
    return h("button", {type: "button", className: "sm-flow-tile", "data-tile": name, "aria-label": label, onClick,
      style: {background: isBusy ? mix(WATER, 24, "var(--color-card)") : "transparent", border: `1.5px ${isSolid ? "solid" : "dashed"} ${isChosen ? "var(--color-foreground)" : edge}`}},
      icon, h("span", {style: {minWidth: 0}},
        h("span", {style: {display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden", overflowWrap: "anywhere", color: isSolid ? "inherit" : MUTED}}, title),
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
  /** The dot of a stop: full while something is there. */
  const Stop = ({isFull}) => h("span", {"aria-hidden": "true", style: {width: 14, height: 14, boxSizing: "border-box", borderRadius: 999, flex: "none", border: `3px solid ${WATER}`, background: isFull ? WATER : "var(--color-background)"}});

  /** One stop of the line: its dot, its name, the rail to the next one, and what stands there. */
  function Station({name, isLast, isFull, isNarrow, isEdge, children}) {
    const rail = {"aria-hidden": "true", style: isNarrow ? {position: "absolute", left: 5, top: "1.75rem", bottom: "-0.25rem", width: 4, background: mix(WATER, 45)} : {flex: 1, height: 4, background: mix(WATER, 45), marginRight: isEdge ? 0 : -14}};
    return h("li", {style: {display: "grid", alignContent: "start", gap: "0.5rem", minWidth: 0, position: "relative", paddingLeft: isNarrow ? "1.75rem" : 0}},
      h("div", {style: {display: "flex", alignItems: "center", gap: isNarrow ? 0 : "0.625rem", minHeight: "1.5rem"}}, h("span", {style: {display: "inline-flex", ...(isNarrow ? {position: "absolute", left: 0} : {})}}, h(Stop, {isFull})),
        h("strong", {style: {fontSize: "1.125rem", fontWeight: 620, whiteSpace: "nowrap"}}, name), isLast || isNarrow ? null : h("span", rail)), isLast || !isNarrow ? null : h("span", rail),
      children);
  }
  /** A line with stops, from left to right; on a phone it runs down. `columns`: how wide each stop is. */
  function Stops({label, isNarrow, columns, children}) {
    return h("ol", {"aria-label": label, style: {listStyle: "none", margin: 0, padding: "0.75rem 0 1rem", display: "grid", gap: isNarrow ? "1rem" : "1.25rem 0.875rem", gridTemplateColumns: isNarrow ? "minmax(0, 1fr)" : columns,
      borderTop: "1px solid var(--color-border)", borderBottom: "1px solid var(--color-border)"}}, children);
  }
  /** One of a few: the arrow keys go through them. `options`: [value, words] each. */
  function Segments({label, options, value, onChange}) {
    const at = options.findIndex(([id]) => id === value);
    const onKeyDown = (event) => {
      const step = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[event.key];
      if (!step) return;
      event.preventDefault();
      const next = (at + step + options.length) % options.length;
      onChange(options[next][0]);
      event.currentTarget.querySelectorAll("[role=radio]")[next]?.focus();
    };
    return h("div", {role: "radiogroup", "aria-label": label, onKeyDown, className: "sm-flow-segments"}, options.map(([id, words, name]) => h("button", {key: id, type: "button", role: "radio", "aria-label": name, "aria-checked": id === value, tabIndex: id === value ? 0 : -1, onClick: () => onChange(id)}, words)));
  }
  return {Segments, useSize, useSeen, useCalm, Sentence, Tile, Fold, Station, Stop, Stops};
}
