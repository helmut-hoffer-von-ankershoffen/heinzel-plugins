// One page view for Releases, Merge queue and Runners: each source returns the same `Page` data (see _models.py),
// so every page reads the same. Phone first: one column, values wrap instead of being cut, the page owns its scroll.
// No bundler: plain ES module over the host's versioned SDK; styles use the host theme's CSS variables only.
const TONES = {
  ok: {word: "OK", mark: "●", color: "var(--color-ok)"},
  warn: {word: "Attention", mark: "▲", color: "var(--color-warn)"},
  bad: {word: "Problem", mark: "■", color: "var(--color-bad)"},
  neutral: {word: "Info", mark: "○", color: "var(--color-muted-foreground)"},
};
const WRAP = {overflowWrap: "anywhere", minWidth: 0};
const MUTED = {color: "var(--color-muted-foreground)", fontSize: "var(--text-ui-sm, 0.875rem)"};
const CARD = {
  background: "var(--color-card)",
  border: "1px solid var(--color-border)",
  borderRadius: "var(--radius-xl, 0.75rem)",
  padding: "0.75rem 1rem",
};

export default function createView(sdk) {
  if (sdk.abi !== 1) throw new Error("Steuermaschine pages require plugin SDK 1");
  const h = sdk.React.createElement;

  function Tone({tone, label}) {
    const t = TONES[tone] || TONES.neutral;
    // Colour plus shape plus a word: a tone never depends on colour alone.
    return h("span", {style: {color: t.color, whiteSpace: "nowrap"}, "aria-label": label ? `${t.word}: ${label}` : t.word},
      h("span", {"aria-hidden": "true"}, t.mark), " ", t.word);
  }

  function Row({row}) {
    return h("div", {role: "listitem", style: {display: "flex", flexWrap: "wrap", gap: "0.125rem 0.75rem", padding: "0.5rem 0",
      borderTop: "1px solid var(--color-border)"}},
      h("span", {style: {...WRAP, flex: "1 1 8rem", fontWeight: 600}}, row.label),
      h("span", {style: {...WRAP, flex: "2 1 12rem", color: row.tone === "neutral" ? undefined : TONES[row.tone]?.color}},
        row.tone === "neutral" ? null : h("span", {"aria-hidden": "true"}, `${TONES[row.tone].mark} `), row.value),
      row.detail ? h("span", {style: {...WRAP, ...MUTED, flexBasis: "100%"}}, row.detail) : null);
  }

  function Section({section}) {
    const id = `sm-${section.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
    return h("section", {"aria-labelledby": id, style: CARD},
      h("h3", {id, style: {fontWeight: 600, margin: "0 0 0.25rem"}}, section.title),
      section.rows.length
        ? h("div", {role: "list"}, section.rows.map((row, index) => h(Row, {key: `${row.label}-${index}`, row})))
        : h("p", {style: MUTED}, section.empty || "Nothing to show."));
  }

  return function SmPage({data, loading, flowing}) {
    const page = data;
    const body = !page
      ? h("p", {role: "status", style: MUTED}, loading ? "Asking sm…" : "No answer from sm yet.")
      : h(sdk.React.Fragment, null,
        h("div", {style: {...CARD, display: "flex", flexDirection: "column", gap: "0.25rem"}},
          h("p", {role: "status", style: {...WRAP, fontSize: "1.125rem", fontWeight: 600, margin: 0}},
            h(Tone, {tone: page.tone}), " ", page.headline),
          page.summary ? h("p", {style: {...WRAP, ...MUTED, margin: 0}}, page.summary) : null,
          page.problem?.fix ? h("p", {style: {...WRAP, margin: 0}}, page.problem.fix) : null),
        page.sections.map((section) => h(Section, {key: section.title, section})),
        h("p", {style: {...WRAP, ...MUTED}},
          page.read_at ? `Read ${new Date(page.read_at).toLocaleString()} · ` : "",
          "From ", page.commands.join(", "), " (read only)"));
    return h("section", {"aria-label": page ? page.title : "Steuermaschine",
      style: flowing ? {} : {display: "flex", flexDirection: "column", height: "100%", minHeight: 0}},
      h("div", {style: {padding: "0.75rem 0.75rem 0"}}, h(sdk.PaneTitle, null, page ? page.title : "Steuermaschine")),
      h("div", {style: {display: "flex", flexDirection: "column", gap: "0.75rem", padding: "0.75rem",
        paddingBottom: "calc(0.75rem + var(--hz-viewport-safe-bottom, 0px))", minHeight: 0, minWidth: 0,
        ...(flowing ? {} : {flex: "1 1 auto", overflowY: "auto"})}}, body));
  };
}
