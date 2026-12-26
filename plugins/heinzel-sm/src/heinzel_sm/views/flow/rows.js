// A list as the Heinzels have theirs: who or what in bold, the builder's words small, how it stands, the time at the right.
// Also the bar with which something is played.
import {MUTED, SMALL} from "./marks.js";

const TONES = {warn: "var(--color-warn)", bad: "var(--color-bad)"};

export default function createRows(React) {
  const h = React.createElement;
  const {useEffect} = React;
  const edge = (index) => ({borderTop: index ? "1px solid var(--color-border)" : 0});

  /** `aside`: a few words at the right, such as the time the numbers are of. */
  function Part({title, aside = "", name, children, area}) {
    return h("section", {"aria-label": title, "data-part-of-page": name, style: {display: "grid", gap: "0.5rem", alignContent: "start", minWidth: 0, gridArea: area}},
      h("div", {style: {display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: "0.75rem", padding: "0 0.25rem"}},
        h("h2", {style: {margin: 0, fontSize: "1rem", fontWeight: 650}}, title), typeof aside === "string" ? h("span", {style: {color: MUTED, fontSize: SMALL}}, aside) : aside), children);
  }
  const Box = ({children, label, columns = 1}) => h("ul", {role: "list", "aria-label": label, style: {display: columns > 1 ? "grid" : undefined, gridTemplateColumns: columns > 1 ? `repeat(${columns}, minmax(0, 1fr))` : undefined, listStyle: "none", margin: 0, padding: 0, border: "1px solid var(--color-border)", borderRadius: "var(--radius-xl, 0.75rem)", background: "var(--color-card)", minWidth: 0}}, children);

  /** One line of a list. `isNew`: it came after the reader looked last. */
  function Line({title, said = "", when = "", tone = "", isNew = false, index = 0, onClick = null}) {
    const inside = h("span", {style: {display: "grid", gap: "0.125rem", minWidth: 0, flex: 1}},
      h("span", {style: {display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: "0 0.75rem", alignItems: "baseline"}}, h("strong", {style: {fontWeight: 620, flex: "1 1 13rem", minWidth: 0, overflowWrap: "anywhere"}}, title, isNew ? h("span", {style: {marginLeft: "0.5rem", padding: "0 0.375rem", borderRadius: 999, border: "1px solid var(--color-ok)", color: "var(--color-ok)", fontSize: "0.75rem", fontWeight: 600, whiteSpace: "nowrap"}}, "new") : null), when ? h("span", {style: {flex: "none", color: MUTED, fontSize: SMALL}}, when) : null),
      said ? h("span", {style: {color: TONES[tone], fontSize: "0.9375rem", overflowWrap: "anywhere"}}, said) : null);
    return h("li", {style: edge(index)}, onClick ? h("button", {type: "button", className: "sm-flow-line", onClick}, inside) : h("div", {className: "sm-flow-line", style: {cursor: "default", background: "none"}}, inside));
  }

  /** Plays from 0 to `most`: one button, one bar that can be drawn or stepped with the arrow keys. */
  function Player({label, value, most, says, isPlaying, isCalm, onPlay, onMove, every, children}) {
    useEffect(() => {
      if (!isPlaying) return undefined;
      const timer = setTimeout(() => onMove(Math.min(most, value + 1), value + 1 >= most), every);
      return () => clearTimeout(timer);
    }, [isPlaying, value, most, every]);
    const isEnd = value >= most, words = isPlaying ? "Pause" : isEnd ? "Play it again" : "Play";
    return h("div", {role: "group", "aria-label": label, style: {display: "grid", gap: "0.5rem", minWidth: 0}},
      h("p", {role: isPlaying ? undefined : "status", style: {margin: 0, minHeight: "2.8em", lineHeight: 1.4, overflowWrap: "anywhere"}}, says),
      h("div", {style: {display: "flex", alignItems: "center", gap: "0.75rem"}},
        isCalm ? null : h("button", {type: "button", className: "sm-flow-play", "aria-label": words, title: words, onClick: onPlay}, h("svg", {width: 20, height: 20, viewBox: "0 0 24 24", fill: "currentColor", "aria-hidden": "true"}, h("path", {d: isPlaying ? "M7 5h4v14H7zM13 5h4v14h-4z" : isEnd ? "M12 5V1.5L7 6l5 4.500V7.200a5 5 0 1 1-5 5H4.800A7.200 7.200 0 1 0 12 5z" : "M8 5l11 7-11 7z"}))),
        h("input", {type: "range", min: 0, max: most, step: 1, value, "aria-label": "Moment shown", "aria-valuetext": typeof says === "string" ? says : undefined, className: "sm-flow-bar", style: {"--sm-share": `${most ? (value / most) * 100 : 0}%`}, onChange: (event) => onMove(Number(event.target.value), true)}), children));
  }
  return {Part, Box, Line, Player};
}
