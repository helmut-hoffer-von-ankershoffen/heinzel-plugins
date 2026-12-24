// The small drawings of the board. Shape before colour: a bug is a beetle, a wish a full dot, a chore a ring.
import {KINDS} from "./words.js";

const COLORS = {bug: "var(--color-series-1)", wish: "var(--color-series-5)", chore: "var(--color-series-3)"};
const LEGS = "M-5.5 -4L-9 -6.2M-6.5 0H-10M-5.5 4L-9 6.2M5.5 -4L9 -6.2M6.5 0H10M5.5 4L9 6.2M-2.2 -6.4L-4 -9M2.2 -6.4L4 -9";

export default function createMarks(React) {
  const h = React.createElement;
  /** What kind of report it is; a ring around it says that it is yours. In words where the mouse rests on it. */
  function Mark({kind, isYours = false, isStuck = false, size = 24}) {
    const color = COLORS[kind] || "var(--color-muted-foreground)";
    return h("svg", {className: "hzi-mark", width: size, height: size, viewBox: "-12 -12 24 24", "aria-hidden": "true"},
      h("title", null, [KINDS[kind] || "Neither a bug nor a wish", isYours && "yours", isStuck && "stuck"].filter(Boolean).join(", ")),
      isYours ? h("circle", {r: 10.6, fill: "none", stroke: "var(--color-foreground)", strokeWidth: 1.1, opacity: 0.8}) : null,
      kind === "bug" ? h("g", {stroke: color, strokeWidth: 1.5, strokeLinecap: "round"},
        h("path", {d: LEGS, fill: "none"}), h("ellipse", {rx: 5.6, ry: 6.8, fill: color, stroke: "none"}),
        h("path", {d: "M0 -2.6V6.4M-4.9 -2.8H4.9", stroke: "var(--color-card)", strokeWidth: 1.1, fill: "none"})) : null,
      kind === "wish" ? h("circle", {r: 6.6, fill: color}) : null,
      kind === "chore" ? h("circle", {r: 5.2, fill: "none", stroke: color, strokeWidth: 2.8}) : null,
      COLORS[kind] ? null : h("circle", {r: 6, fill: "none", stroke: color, strokeWidth: 1.7, strokeDasharray: "3 2.1"}),
      isStuck ? h("g", {transform: "translate(7.5 -7.5)"}, h("circle", {r: 4.8, fill: "var(--color-warn)", stroke: "var(--color-card)", strokeWidth: 1.2}),
        h("path", {d: "M0 -2.4V0.5M0 2.3V2.4", stroke: "var(--color-card)", strokeWidth: 1.5, strokeLinecap: "round"})) : null);
  }
  const PATHS = {
    close: "M6 6l12 12M18 6L6 18", back: "M15 5l-7 7 7 7", go: "M9 5l7 7-7 7", search: "M11 4a7 7 0 1 0 0 14a7 7 0 0 0 0-14ZM16 16l4 4",
    point: "M5 4l6 15 2.4-5.6L19 11ZM14 14l5 5", clip: "M20 11l-8.5 8.5a5 5 0 0 1-7-7L13 4a3.4 3.4 0 0 1 4.8 4.8L9.500 17a1.700 1.700 0 0 1-2.400-2.400L14.500 7.500",
    ok: "M5 12.500l4.500 4.500L19 7.500", wait: "M12 7v5l3 2M12 3.500a8.500 8.500 0 1 0 0 17a8.500 8.500 0 0 0 0-17Z", quiet: "M7 12h10",
  };
  function Icon({name, size = 20}) {
    return h("svg", {width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": "true", style: {flex: "none"}}, h("path", {d: PATHS[name]}));
  }
  return {Mark, Icon};
}
