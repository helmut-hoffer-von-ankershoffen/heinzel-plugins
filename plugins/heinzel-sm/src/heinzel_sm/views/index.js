// The Steuermaschine pages: one route per tab (Releases, Queue, Activity, Runners, Chat), each with its own
// source, and a tab bar drawn here with the SDK's router, so the tabs need nothing from Core beyond ABI 1.
// Every tab reads the same `Page` data (see _models.py); the plugin writes nothing.
// Phone first: one column, values wrap instead of being cut, the page owns its scroll.
// No bundler: plain ES module over the host's versioned SDK; styles use the host theme's CSS variables only.
const TONES = {
  ok: {word: "OK", mark: "●", color: "var(--color-ok)"},
  warn: {word: "Attention", mark: "▲", color: "var(--color-warn)"},
  bad: {word: "Problem", mark: "■", color: "var(--color-bad)"},
  neutral: {word: "Info", mark: "○", color: "var(--color-muted-foreground)"},
};
const TABS = [
  ["releases", "Releases"], ["queue", "Queue"], ["activity", "Activity"],
  ["runners", "Runners"], ["chat", "Chat"],
];
const BASE = "/plugins/sm/";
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
  const React = sdk.React;
  const h = React.createElement;
  const {useLocation, useNavigate} = sdk.router;

  function Tone({tone, label}) {
    const t = TONES[tone] || TONES.neutral;
    // Colour plus shape plus a word: a tone never depends on colour alone.
    return h("span", {style: {color: t.color, whiteSpace: "nowrap"}, "aria-label": label ? `${t.word}: ${label}` : t.word},
      h("span", {"aria-hidden": "true"}, t.mark), " ", t.word);
  }

  function useGo() {
    const navigate = useNavigate();
    return (href) => {
      if (!href) return;
      if (href.startsWith("https://")) (sdk.openLink || ((url) => window.open(url, "_blank", "noopener")))(href);
      else navigate(href);
    };
  }

  function Tabs({current}) {
    const navigate = useNavigate();
    const active = React.useRef(null);
    // On a narrow phone the bar scrolls; the open tab is always brought into view.
    React.useEffect(() => {
      const tab = active.current;
      const bar = tab?.parentElement;
      if (!tab || !bar) return;
      // Only the bar scrolls sideways; the page's own scroll position is left alone.
      if (tab.offsetLeft + tab.offsetWidth > bar.scrollLeft + bar.clientWidth || tab.offsetLeft < bar.scrollLeft) {
        bar.scrollLeft = Math.max(0, tab.offsetLeft - (bar.clientWidth - tab.offsetWidth) / 2);
      }
    }, [current]);
    return h("nav", {"aria-label": "Steuermaschine", style: {position: "relative", display: "flex", gap: "0.25rem", overflowX: "auto",
      padding: "0 0.75rem", minWidth: 0, scrollbarWidth: "none", borderBottom: "1px solid var(--color-border)"}},
      TABS.map(([name, label]) => {
        const isActive = name === current;
        return h("a", {key: name, href: BASE + name, "aria-current": isActive ? "page" : undefined, ref: isActive ? active : undefined,
          onClick: (event) => { event.preventDefault(); navigate(BASE + name); },
          style: {padding: "0.625rem 0.75rem", minHeight: "2.75rem", boxSizing: "border-box", whiteSpace: "nowrap",
            color: isActive ? "inherit" : "var(--color-muted-foreground)", fontWeight: isActive ? 600 : 400,
            textDecoration: "none", borderBottom: isActive ? "2px solid currentColor" : "2px solid transparent"}}, label);
      }));
  }

  function Row({row}) {
    const go = useGo();
    const inner = [
      h("span", {key: "l", style: {...WRAP, flex: "1 1 8rem", fontWeight: 600}}, row.label),
      h("span", {key: "v", style: {...WRAP, flex: "2 1 12rem", color: row.tone === "neutral" ? undefined : TONES[row.tone]?.color}},
        row.tone === "neutral" ? null : h("span", {"aria-hidden": "true"}, `${TONES[row.tone].mark} `), row.value,
        row.href ? h("span", {"aria-hidden": "true", style: MUTED}, " ›") : null),
      row.detail ? h("span", {key: "d", style: {...WRAP, ...MUTED, flexBasis: "100%"}}, row.detail) : null,
    ];
    const style = {display: "flex", flexWrap: "wrap", gap: "0.125rem 0.75rem", padding: "0.5rem 0",
      borderTop: "1px solid var(--color-border)"};
    if (!row.href) return h("div", {role: "listitem", style}, inner);
    return h("div", {role: "listitem"}, h("a", {href: row.href, onClick: (event) => { event.preventDefault(); go(row.href); },
      style: {...style, color: "inherit", textDecoration: "none", minHeight: "2.75rem"}}, inner));
  }

  function Section({section}) {
    const id = `sm-${section.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
    return h("section", {"aria-labelledby": id, style: CARD},
      h("h3", {id, style: {fontWeight: 600, margin: "0 0 0.25rem"}}, section.title),
      section.rows.length
        ? h("div", {role: "list"}, section.rows.map((row, index) => h(Row, {key: `${row.label}-${index}`, row})))
        : h("p", {style: MUTED}, section.empty || "Nothing to show."));
  }

  // Bars per day, one small chart per series: readable at 320 px, and `summary` says it in words.
  function Chart({chart}) {
    const colors = ["var(--color-ok)", "var(--color-primary, var(--color-muted-foreground))"];
    return h("section", {"aria-label": chart.title, style: CARD},
      h("h3", {style: {fontWeight: 600, margin: "0 0 0.25rem"}}, chart.title),
      h("p", {style: {...WRAP, ...MUTED, margin: "0 0 0.5rem"}}, chart.summary),
      chart.series.map((series, index) => {
        const top = Math.max(1, ...series.values);
        const total = series.values.reduce((a, b) => a + b, 0);
        return h("figure", {key: series.name, style: {margin: "0 0 0.75rem"}},
          h("figcaption", {style: {display: "flex", justifyContent: "space-between", ...MUTED}},
            h("span", null, series.name), h("span", null, `${total} in ${series.values.length} days`)),
          h("div", {role: "img", "aria-label": `${series.name}: ${series.values.join(", ")}`,
            style: {display: "flex", alignItems: "flex-end", gap: "2px", height: "4rem", marginTop: "0.25rem"}},
            series.values.map((value, day) => h("div", {key: day, title: `${chart.labels[day]}: ${value}`,
              style: {flex: "1 1 0", minWidth: 0, height: `${Math.max(2, (value / top) * 100)}%`,
                background: colors[index % colors.length], borderRadius: "2px 2px 0 0", opacity: value ? 1 : 0.3}}))),
          h("div", {"aria-hidden": "true", style: {display: "flex", justifyContent: "space-between", ...MUTED}},
            h("span", null, chart.labels[0]), h("span", null, chart.labels[chart.labels.length - 1])));
      }));
  }

  function Footer({read_at, commands}) {
    if (!commands.length) return null;
    return h("p", {style: {...WRAP, ...MUTED}},
      read_at ? `Read ${new Date(read_at).toLocaleString()} · ` : "",
      "From ", commands.join(", "), " (read only)");
  }

  function PageBody({page}) {
    return h(React.Fragment, null,
      h("div", {style: {...CARD, display: "flex", flexDirection: "column", gap: "0.25rem"}},
        h("p", {role: "status", style: {...WRAP, fontSize: "1.125rem", fontWeight: 600, margin: 0}},
          h(Tone, {tone: page.tone}), " ", page.headline),
        page.summary ? h("p", {style: {...WRAP, ...MUTED, margin: 0}}, page.summary) : null,
        page.problem?.fix ? h("p", {style: {...WRAP, margin: 0}}, page.problem.fix) : null),
      page.chart ? h(Chart, {chart: page.chart}) : null,
      page.sections.map((section) => h(Section, {key: section.title, section})),
      h(Footer, {read_at: page.read_at, commands: page.commands}));
  }

  return function SmPage({data, loading, flowing}) {
    const location = useLocation();
    const tab = location.pathname.slice(BASE.length).split("/")[0] || "releases";
    const title = (TABS.find(([name]) => name === tab) || [tab, "Steuermaschine"])[1];
    const top = React.useRef(null);
    // The app keeps its scroll position across routes; a tab opens at its top.
    React.useEffect(() => { top.current?.scrollIntoView?.({block: "start"}); }, [tab, location.search]);
    let body;
    if (!data) body = h("p", {role: "status", style: MUTED}, loading ? "Asking sm…" : "No answer from sm yet.");
    else body = h(PageBody, {page: data});
    return h("section", {ref: top, "aria-label": `Steuermaschine: ${title}`,
      style: flowing ? {} : {display: "flex", flexDirection: "column", height: "100%", minHeight: 0}},
      h("div", {style: {padding: "0.75rem 0.75rem 0"}}, h(sdk.PaneTitle, null, "Steuermaschine")),
      h(Tabs, {current: tab}),
      h("div", {style: {display: "flex", flexDirection: "column", gap: "0.75rem", padding: "0.75rem",
        paddingBottom: "calc(0.75rem + var(--hz-viewport-safe-bottom, 0px))", minHeight: 0, minWidth: 0,
        ...(flowing ? {} : {flex: "1 1 auto", overflowY: "auto"})}}, body));
  };
}
