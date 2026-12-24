// The small drawings of the flow: a change by its kind, a worker by what it is, a release candidate as a train.
import {shortVersion} from "./model.js";

export const MUTED = "var(--color-muted-foreground)";
export const SMALL = "var(--text-ui-sm, 0.8125rem)";
export const WATER = "var(--color-series-2)";
export const mix = (color, percent, base = "transparent") => `color-mix(in srgb, ${color} ${percent}%, ${base})`;
export const KIND_COLORS = {bug: "var(--color-series-1)", feature: "var(--color-series-5)", chore: "var(--color-series-3)", release: "var(--color-series-4)"};
const LEGS = "M-5.5 -4L-9 -6.2M-6.5 0H-10M-5.5 4L-9 6.2M5.5 -4L9 -6.2M6.5 0H10M5.5 4L9 6.2M-2.2 -6.4L-4 -9M2.2 -6.4L4 -9";
export const trainColor = (state) => ({rejected: "var(--color-bad)", accepted: "var(--color-ok)"})[state] || "var(--color-series-4)";

/** A sentence whose words between backticks are commands. */
export const coded = (h, text) => text.split("`").map((part, index) => (index % 2 ? h("code", {key: index}, part) : part));

export default function createMarks(React) {
  const h = React.createElement;

  // Shape before colour: a bug is a beetle, a feature a full dot, a chore a ring, a release a square, unknown a dashed ring.
  function Mark({kind, isMine = false, isStuck = false}) {
    const color = KIND_COLORS[kind] || MUTED;
    return h(React.Fragment, null,
      isMine ? h("circle", {r: 10, fill: "none", stroke: "var(--color-foreground)", strokeWidth: 1.1, opacity: 0.8}) : null,
      kind === "bug" ? h("g", {stroke: color, strokeWidth: 1.5, strokeLinecap: "round"},
        h("path", {d: LEGS, className: "sm-flow-legs", fill: "none"}), h("ellipse", {rx: 5.6, ry: 6.8, fill: color, stroke: "none"}),
        h("path", {d: "M0 -2.6V6.4M-4.9 -2.8H4.9", stroke: "var(--color-card)", strokeWidth: 1.1, fill: "none"})) : null,
      kind === "feature" ? h("circle", {r: 6.8, fill: color}) : null,
      kind === "chore" ? h("circle", {r: 5.4, fill: "var(--color-card)", stroke: color, strokeWidth: 2.8}) : null,
      kind === "release" ? h("rect", {x: -6, y: -6, width: 12, height: 12, rx: 3, fill: color}) : null,
      KIND_COLORS[kind] ? null : h("circle", {r: 6, fill: "var(--color-card)", stroke: color, strokeWidth: 1.7, strokeDasharray: "3 2.1"}),
      isStuck ? h("g", {transform: "translate(7.5 -7.5)"}, h("circle", {r: 4.8, fill: "var(--color-warn)", stroke: "var(--color-card)", strokeWidth: 1.2}),
        h("path", {d: "M0 -2.4V0.5M0 2.3V2.4", stroke: "var(--color-card)", strokeWidth: 1.5, strokeLinecap: "round"})) : null);
  }

  // A Heinzel under its pointed cap for an agent, a screen for a VM, a cloud for a hosted runner.
  function Figure({kind}) {
    const line = {fill: "none", stroke: "currentColor", strokeWidth: 1.5, strokeLinecap: "round", strokeLinejoin: "round"};
    if (kind === "vm") return h("g", line, h("rect", {x: -8, y: -7, width: 16, height: 11, rx: 2, fill: "var(--color-card)"}), h("path", {d: "M-4 8H4M0 4V8"}));
    if (kind === "hosted") return h("path", {...line, fill: "var(--color-card)", d: "M-6 6A4.4 4.4 0 0 1 -6.4 -2.6A6 6 0 0 1 5 -3.4A4.8 4.8 0 0 1 6 6Z"});
    return h("g", {...line, strokeWidth: 1.8, transform: "translate(-10.2 -10.5) scale(0.86)"},
      h("path", {d: "M7.5 10 V13 A4.5 4.5 0 0 0 16.5 13 V10", fill: "var(--color-card)"}),
      h("path", {d: "M6 10 C7 6 9.5 3.5 14 2 C13 4.5 15.5 7 18 10Z", fill: "var(--color-primary)", stroke: "var(--color-primary)"}),
      h("path", {d: "M5 10 H19", stroke: "var(--color-primary)"}), h("path", {d: "M10 13 H10.01 M14 13 H14.01"}), h("path", {d: "M9 17 Q12 22 15 17"}));
  }

  // The train of a release candidate: name on its roof line, its changes in the windows, open windows when it is empty.
  function Train({wagon, note}) {
    const {w, h: tall, train, isAside, isBig} = wagon, left = -w / 2, right = w / 2, top = -tall / 2, low = tall / 2, nose = tall * 0.42;
    const color = trainColor(train.state), wheel = isBig ? 5.5 : 4;
    const body = `M${left + 8} ${top}H${right - nose}C${right - nose * 0.3} ${top} ${right} ${top + tall * 0.4} ${right} ${low - 7}Q${right} ${low} ${right - 7} ${low}H${left + 8}Q${left} ${low} ${left} ${low - 8}V${top + 8}Q${left} ${top} ${left + 8} ${top}Z`;
    const seats = Array.from({length: wagon.seats}, (_, index) => wagon.first + index * wagon.pitch);
    return h("g", {opacity: isAside ? 0.8 : 1},
      [left + w * 0.16, left + w * 0.3, right - w * 0.3, right - w * 0.16].map((x) => h("circle", {key: x, cx: x, cy: low + 1, r: wheel, fill: "var(--color-card)", stroke: color, strokeWidth: 1.8})),
      h("path", {d: body, fill: mix(color, 18, "var(--color-card)"), stroke: color, strokeWidth: isBig ? 2 : 1.5}),
      seats.map((x) => h("rect", {key: x, x: x - wagon.pitch * 0.44, y: wagon.window - wagon.pitch * 0.46, width: wagon.pitch * 0.88, height: wagon.pitch * 0.92, rx: 4, fill: mix("var(--color-background)", 55)})),
      h("text", {x: left + 11, y: top + (isBig ? 24 : 17), fill: "var(--color-foreground)", fontSize: isBig ? 17 : 13, fontWeight: 650}, shortVersion(train.version)),
      note ? h("text", {x: right - nose * 0.75, y: top + (isBig ? 24 : 17), textAnchor: "end", fill: MUTED, fontSize: 12}, note) : null,
      wagon.more ? h("text", {x: seats[seats.length - 1], y: wagon.window + 4, fill: "var(--color-foreground)", fontSize: isBig ? 13 : 11, textAnchor: "middle", fontWeight: 600}, `+${wagon.more}`) : null);
  }

  /** A mark on its own, for the legend and the lists. */
  function Icon({kind, isMine, isStuck, size = 20}) {
    return h("svg", {width: size, height: size, viewBox: "-12 -12 24 24", "aria-hidden": "true", style: {flex: "none", overflow: "visible"}}, h(Mark, {kind, isMine, isStuck}));
  }
  function Person({kind, size = 22}) {
    return h("svg", {width: size, height: size, viewBox: "-11 -11 22 22", "aria-hidden": "true", style: {flex: "none", overflow: "visible"}}, h(Figure, {kind}));
  }
  return {Mark, Figure, Train, Icon, Person};
}
