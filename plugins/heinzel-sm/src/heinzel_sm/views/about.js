// The (i) of a card: where its numbers come from and how they were worked out. It knows nothing of this plugin: `about`
// is four short lines at most, so a host that gives every card such a field can take this file as it is.
// The card is `position: relative`; the (i) sits in its upper right corner and its words lie over the card.
const LINES = {source: "From", counted: "Counted", worked: "How", missing: "Missing"};
/** What there is to say, in the order a reader asks: from where and read when, what counts, how it was worked out, what is missing. */
export const linesOf = (about) => Object.entries(LINES).filter(([key]) => about?.[key]).map(([key, word]) => [word, about[key]]);

export default function createAbout(React) {
  const h = React.createElement;
  const {useEffect, useRef, useState} = React;

  /** `of`: the title of the card, for somebody who hears the page. `style` moves the button where a card has no free corner. */
  return function About({about, of = "", children = null, style}) {
    const [isOpen, setOpen] = useState(false), button = useRef(null), words = useRef(null);
    useEffect(() => {
      if (!isOpen) return undefined;
      const press = (event) => { if (!button.current?.contains(event.target) && !words.current?.contains(event.target)) setOpen(false); };
      const key = (event) => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        setOpen(false);
        button.current?.focus();
      };
      document.addEventListener("pointerdown", press, true);
      document.addEventListener("keydown", key, true);
      return () => { document.removeEventListener("pointerdown", press, true); document.removeEventListener("keydown", key, true); };
    }, [isOpen]);
    const lines = linesOf(about);
    if (!lines.length && !children) return null;
    return h(React.Fragment, null,
      h("button", {ref: button, type: "button", "aria-label": "About these numbers", "aria-description": of || undefined, "aria-expanded": isOpen, onClick: () => setOpen(!isOpen),
        style: {position: "absolute", top: 0, right: 0, width: "2.75rem", height: "2.75rem", padding: 0, display: "grid", placeItems: "center", background: "none", border: 0, borderRadius: "var(--radius-lg, 0.5rem)", color: isOpen ? "var(--color-foreground)" : "var(--color-muted-foreground)", cursor: "pointer", ...style}},
        h("svg", {width: 18, height: 18, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", "aria-hidden": "true"}, h("circle", {cx: 12, cy: 12, r: 9}), h("path", {d: "M12 11.2V16.5M12 7.6V7.7"}))),
      isOpen ? h("div", {ref: words, role: "note", "aria-label": of ? `About these numbers: ${of}` : "About these numbers",
        style: {position: "absolute", top: "2.625rem", right: "0.375rem", zIndex: 6, width: "min(20rem, calc(100% - 0.75rem))", boxSizing: "border-box", display: "grid", gap: "0.375rem", padding: "0.625rem 0.75rem", fontSize: "var(--text-ui-sm, 0.8125rem)", fontWeight: 400, lineHeight: 1.45, textAlign: "left",
          color: "var(--color-foreground)", background: "var(--color-popover)", border: "1px solid var(--color-border)", borderRadius: "var(--radius-lg, 0.5rem)", boxShadow: "0 8px 28px rgb(0 0 0 / 0.3)"}},
        lines.map(([word, line]) => h("p", {key: word, style: {margin: 0}}, h("strong", {style: {fontWeight: 650}}, `${word}: `), line)), children) : null);
  };
}
