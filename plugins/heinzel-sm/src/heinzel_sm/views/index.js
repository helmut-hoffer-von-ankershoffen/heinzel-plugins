// The Steuermaschine pages: one route per tab (Overview, Releases, Queue, Activity, Runners, Events, Control Plane, Chat), each with its own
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
  ["overview", "Overview"], ["releases", "Releases"], ["queue", "Queue"], ["activity", "Activity"],
  ["runners", "Runners"], ["events", "Events"], ["control", "Control Plane"], ["chat", "Chat"],
];
const BASE = "/plugins/sm/";
const REPO = "https://github.com/helmut-hoffer-von-ankershoffen/steuermaschine";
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

  // The Overview: verdict, three numbers, delivery matrix, runner squares, next and events. Read only: nothing here acts.
  const FACT = {known: "inherit", unknown: "var(--color-warn)", placeholder: "var(--color-muted-foreground)"};
  const FRESH = {fresh: ["ok", "fresh"], stale: ["warn", "stale"], missing: ["bad", "not read"]};
  const SQUARE = {
    busy: {background: "var(--color-foreground)", border: "1px solid var(--color-foreground)"},
    idle: {background: "color-mix(in srgb, var(--color-foreground) 28%, transparent)", border: "1px solid var(--color-foreground)"},
    free: {background: "transparent", border: "1px solid var(--color-muted-foreground)"},
    held: {background: "repeating-linear-gradient(45deg, var(--color-warn) 0 2px, transparent 2px 4px)", border: "1px solid var(--color-warn)"},
    unknown: {background: "transparent", border: "1px dashed var(--color-muted-foreground)"},
    host: {background: "color-mix(in srgb, var(--color-muted-foreground) 45%, transparent)", border: "1px solid var(--color-muted-foreground)"},
  };
  const STATE_WORD = {busy: "in a job", idle: "VM idle", free: "free", held: "held", unknown: "not known", host: "host"};

  // Unchanging text (definitions, legends) sits behind a button, never in front.
  function Info({title, children}) {
    return h("details", {style: {position: "relative", fontWeight: 400}},
      h("summary", {"aria-label": `What is behind ${title}`, style: {cursor: "pointer", listStyle: "none", ...MUTED, minWidth: "1.75rem", textAlign: "center"}}, "ⓘ"),
      h("div", {style: {...MUTED, position: "absolute", right: 0, zIndex: 2, width: "min(18rem, 70vw)", margin: "0.25rem 0 0", padding: "0.5rem 0.75rem",
        background: "var(--color-card)", border: "1px solid var(--color-border)", borderRadius: "0.5rem"}}, children));
  }

  function Head({title, to, children}) {
    const go = useGo();
    return h("h3", {style: {display: "flex", alignItems: "baseline", gap: "0.5rem", fontWeight: 600, margin: "0 0 0.5rem"}},
      h("span", null, title), children,
      to ? h("a", {href: to, "aria-label": `${title}: details`, onClick: (e) => { e.preventDefault(); go(to); },
        style: {marginLeft: "auto", color: "var(--color-muted-foreground)", textDecoration: "none"}}, "↗") : null);
  }

  function Chips({sources}) {
    const worst = sources.some((x) => x.state === "missing") ? "missing" : sources.some((x) => x.state === "stale") ? "stale" : "fresh";
    const [tone] = FRESH[worst];
    const oldest = sources.map((x) => x.age).sort().pop();
    const summary = worst === "fresh" ? `All sources fresh, oldest ${oldest}` : `${sources.filter((x) => x.state !== "fresh").length} of ${sources.length} sources not fresh`;
    return h("details", {style: MUTED},
      h("summary", {style: {cursor: "pointer", listStyle: "none", display: "inline-block", border: "1px solid var(--color-border)",
        borderRadius: "999px", padding: "0.125rem 0.625rem", minHeight: "1.5rem"}},
        h("span", {style: {color: TONES[tone].color}, "aria-hidden": "true"}, TONES[tone].mark), ` ${summary}`),
      h("div", {role: "list", style: {marginTop: "0.25rem"}}, sources.map((source) => h("div", {key: source.command, role: "listitem", style: WRAP},
        h("span", {style: {color: TONES[FRESH[source.state][0]].color}, "aria-hidden": "true"}, TONES[FRESH[source.state][0]].mark),
        ` ${source.name} (${source.command}): ${FRESH[source.state][1]}, ${source.age}${source.problem ? ", " + source.problem : ""}`))));
  }

  function Bars({view}) {
    if (!view.bars.length) return null;
    const top = Math.max(1, ...view.bars);
    return h("div", null,
      h("div", {role: "img", "aria-label": `Per day: ${view.bars.join(", ")}`,
        style: {display: "flex", alignItems: "flex-end", gap: "1px", height: "2.5rem", marginTop: "0.5rem"}},
        view.bars.map((v, i) => h("div", {key: i, title: String(v), style: {flex: "1 1 0", minWidth: 0, height: `${Math.max(4, (v / top) * 100)}%`,
          background: "var(--color-ok)", opacity: v ? 1 : 0.25, borderRadius: "1px 1px 0 0"}}))),
      h("div", {"aria-hidden": "true", style: {display: "flex", justifyContent: "space-between", ...MUTED}},
        h("span", null, view.bar_labels[0]), h("span", null, view.bar_labels[1])));
  }

  function TileCard({tile, range, setRange}) {
    const view = tile.views.find((v) => v.label === range) || tile.views[0];
    const ranged = tile.views.length > 1;
    return h("section", {"aria-label": tile.title, style: {...CARD, minWidth: 0}},
      h("div", {style: {display: "flex", alignItems: "center", gap: "0.5rem"}},
        h("h3", {style: {fontWeight: 600, margin: 0, flex: "1 1 auto"}}, tile.title),
        ranged ? tile.views.map((v) => h("button", {key: v.label, type: "button", "aria-pressed": v.label === view.label, onClick: () => setRange(v.label),
          style: {...MUTED, whiteSpace: "nowrap", minHeight: "1.75rem", padding: "0 0.5rem", borderRadius: "999px", cursor: "pointer", color: "inherit",
            background: v.label === view.label ? "var(--color-muted)" : "transparent", border: "1px solid var(--color-border)"}}, v.label)) : null,
        h(Info, {title: tile.title}, tile.definition)),
      h("p", {style: {fontSize: "1.25rem", fontWeight: 650, margin: "0.25rem 0", color: FACT[view.state], ...WRAP}}, view.value),
      view.lines.map((line, i) => h("p", {key: i, style: {...WRAP, ...MUTED, margin: "0 0 0.25rem"}}, line)),
      h(Bars, {view}));
  }

  function Cellv({cell}) {
    return h("div", {style: {...WRAP, color: FACT[cell.state]}},
      h("div", {style: {fontWeight: 600, color: cell.state === "known" && cell.tone !== "neutral" ? TONES[cell.tone].color : undefined}},
        cell.state === "placeholder" ? h("span", {style: {fontWeight: 400, fontStyle: "italic"}}, cell.text) : cell.text),
      cell.detail ? h("div", {style: {...MUTED, fontWeight: 400}}, cell.detail) : null);
  }

  function Delivery({rows}) {
    return h("div", {role: "list", "aria-label": "Delivery per product"},
      rows.map((row) => {
        const cells = [["Next", row.next], ["Live", row.live]].filter(([, cell]) => cell);
        return h("div", {key: row.product, role: "listitem", style: {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(10rem, 1fr))",
          gap: "0.25rem 0.75rem", padding: "0.5rem 0", borderTop: "1px solid var(--color-border)"}},
          h("div", null, h("div", {style: {fontWeight: 600}}, row.product), h("div", {style: MUTED}, row.sub)),
          cells.map(([label, cell]) => h("div", {key: label}, h("div", {style: {...MUTED, fontSize: "0.7rem"}}, label), h(Cellv, {cell}))));
      }));
  }

  function Squares({boxes, size}) {
    return h("div", {style: {display: "flex", flexWrap: "wrap", gap: "0.5rem"}},
      boxes.map((box) => h("div", {key: box.name, title: `${box.name}: ${STATE_WORD[box.state]}${box.caption ? ", " + box.caption : ""}`,
        style: {border: "1px solid var(--color-border)", borderRadius: "0.375rem", padding: "0.25rem", minWidth: 0}},
        h("div", {style: {display: "grid", gridTemplateColumns: `repeat(${Math.min(4, box.squares)}, ${size}px)`, gap: "2px"}},
          Array.from({length: box.squares}, (_, i) => h("span", {key: i, "aria-hidden": "true", style: {width: size, height: size, borderRadius: 2, ...SQUARE[box.state]}}))),
        h("div", {style: {...MUTED, fontSize: "0.7rem", marginTop: "0.125rem"}}, box.name))));
  }

  function Runners({glance}) {
    const size = 12;
    return h("div", null,
      glance.line ? h("p", {style: {...WRAP, margin: "0 0 0.5rem"}}, glance.line) : null,
      glance.hosts.map((host) => h("div", {key: host.name, role: "group", "aria-label": host.summary,
        style: {borderTop: "1px solid var(--color-border)", padding: "0.5rem 0"}},
        h("div", {style: {display: "flex", flexWrap: "wrap", gap: "0 0.5rem", alignItems: "baseline"}},
          h("strong", null, host.name), h("span", {style: {color: TONES[host.tone].color}}, `${TONES[host.tone].mark} ${host.word}`),
          h("span", {style: MUTED}, host.role),
          host.image ? h("span", {style: host.behind ? {...WRAP, color: TONES.warn.color} : {...WRAP, ...MUTED}}, host.behind ? `${TONES.warn.mark} ${host.image}` : host.image) : null,
          host.reason ? h("span", {style: {...WRAP, ...MUTED}}, host.reason) : null),
        h("div", {style: {display: "grid", gridTemplateColumns: "4.5rem 1fr", gap: "0.25rem 0.5rem", marginTop: "0.25rem", alignItems: "start"}},
          h("span", {style: MUTED}, "cores"), h(Squares, {boxes: host.cores, size}),
          h("span", {style: MUTED}, "memory"), h(Squares, {boxes: host.memory, size})))));
  }

  function Legend({caption}) {
    return h(React.Fragment, null,
      h("div", {style: {display: "flex", flexWrap: "wrap", gap: "0.25rem 0.75rem"}},
        Object.keys(SQUARE).map((state) => h("span", {key: state, style: {display: "inline-flex", alignItems: "center", gap: "0.25rem"}},
          h("span", {"aria-hidden": "true", style: {width: 10, height: 10, borderRadius: 2, display: "inline-block", ...SQUARE[state]}}), STATE_WORD[state]))),
      h("p", {style: {...WRAP, margin: "0.25rem 0 0"}}, caption));
  }

  function EventList({events}) {
    const go = useGo();
    if (!events.length) return h("p", {style: MUTED}, "No events to show.");
    return h("div", {role: "list"}, events.map((event, i) => {
      const when = new Date(event.at).toLocaleString([], {weekday: "short", hour: "2-digit", minute: "2-digit"});
      const body = [h("span", {key: "w", style: {...MUTED, minWidth: "6rem"}}, when),
        h("span", {key: "t", style: {color: TONES[event.tone].color}}, `${TONES[event.tone].mark} `), h("span", {key: "x", style: WRAP}, event.text)];
      const style = {display: "flex", gap: "0.5rem", padding: "0.25rem 0", color: "inherit", textDecoration: "none"};
      return h("div", {key: i, role: "listitem"}, event.href
        ? h("a", {href: event.href, onClick: (e) => { e.preventDefault(); go(event.href); }, style}, body)
        : h("div", {style}, body));
    }));
  }

  function OverviewBody({page}) {
    const [range, setRange] = React.useState("7 d");
    const v = page.verdict;
    return h(React.Fragment, null,
      h("div", {style: {...CARD, display: "flex", flexDirection: "column", gap: "0.375rem"}},
        h("p", {role: "status", style: {...WRAP, fontSize: "1.125rem", fontWeight: 600, margin: 0}}, h(Tone, {tone: v.tone}), " ", v.sentence),
        v.details.map((d, i) => h("p", {key: i, style: {...WRAP, ...MUTED, margin: 0}}, d)),
        h(Chips, {sources: page.sources})),
      h("div", {style: {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(15rem, 1fr))", gap: "0.75rem"}},
        page.tiles.map((tile) => h(TileCard, {key: tile.key, tile, range, setRange}))),
      h("section", {"aria-label": "Events", style: CARD}, h(Head, {title: "Events", to: BASE + "events"}), h(EventList, {events: page.events.slice(0, 5)})),
      h("section", {"aria-label": "Delivery", style: CARD}, h(Head, {title: "Delivery", to: BASE + "releases"}), h(Delivery, {rows: page.delivery})),
      h("section", {"aria-label": "Runners", style: CARD}, h(Head, {title: "Runners", to: BASE + "runners"},
        h(Info, {title: "Runners"}, h(Legend, {caption: page.runners.caption}))), h(Runners, {glance: page.runners})),
      h("section", {"aria-label": "Next", style: CARD}, h(Head, {title: "Next"}),
        h("div", {role: "list"}, page.next.map((row, i) => h(Row, {key: i, row})))));
  }

  function EventsBody({page}) {
    return h("section", {"aria-label": "Events", style: CARD}, h(Head, {title: "Events"}), h(EventList, {events: page.events}));
  }

  // Read only: sm has no command that changes the offer yet, so the buttons of the stepper are disabled.
  function Stepper({offer}) {
    const button = (label, sign) => h("button", {type: "button", disabled: true, "aria-label": `${label} on ${offer.host}`,
      title: "sm cannot change the offer yet", style: {width: "2.75rem", height: "2.75rem", borderRadius: "999px", fontSize: "1.125rem",
        border: "1px solid var(--color-border)", background: "transparent", color: "var(--color-muted-foreground)", opacity: 0.6}}, sign);
    return h("div", {role: "group", "aria-label": `VMs offered by ${offer.host}`, style: {display: "flex", alignItems: "center", gap: "0.5rem"}},
      button("One VM less", "−"),
      h("span", {style: {fontWeight: 650, fontSize: "1.25rem", minWidth: "3.5rem", textAlign: "center", whiteSpace: "nowrap"}},
        offer.offered === null ? "?" : `${offer.offered} of ${offer.most}`),
      button("One VM more", "+"));
  }

  function ControlBody({page}) {
    const v = page.verdict;
    return h(React.Fragment, null,
      h("div", {style: {...CARD, display: "flex", flexDirection: "column", gap: "0.375rem"}},
        h("p", {role: "status", style: {...WRAP, fontSize: "1.125rem", fontWeight: 600, margin: 0}}, h(Tone, {tone: v.tone}), " ", v.sentence),
        h(Chips, {sources: page.sources})),
      h("section", {"aria-label": "VMs offered", style: CARD},
        h(Head, {title: "VMs offered", to: BASE + "runners"},
          h(Info, {title: "VMs offered"}, "What each Mac offers to CI and release jobs; macOS allows two VMs per Mac. "
            + "Read only until sm has a command to change it.")),
        page.offers.map((offer) => h("div", {key: offer.host, style: {display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.25rem 0.75rem",
          padding: "0.5rem 0", borderTop: "1px solid var(--color-border)"}},
          h("strong", {style: {flex: "1 1 6rem"}}, offer.host), h(Stepper, {offer}),
          offer.note ? h("span", {style: {...WRAP, ...MUTED, flexBasis: "100%", color: offer.tone === "neutral" ? MUTED.color : TONES[offer.tone].color}}, offer.note) : null)),
        h("p", {style: {...WRAP, margin: "0.5rem 0 0", fontWeight: 600}}, page.consequence)),
      h("section", {"aria-label": "Parts", style: CARD}, h(Head, {title: "Parts"}),
        h("div", {role: "list"}, page.parts.map((row, i) => h(Row, {key: i, row})))));
  }

  function PageBody({page}) {
    return h(React.Fragment, null,
      h("div", {style: {...CARD, display: "flex", flexDirection: "column", gap: "0.25rem"}},
        h("p", {role: "status", style: {...WRAP, fontSize: "1.125rem", fontWeight: 600, margin: 0}},
          h(Tone, {tone: page.tone}), " ", page.headline),
        page.summary ? h("p", {style: {...WRAP, ...MUTED, margin: 0}}, page.summary) : null,
        page.problem?.fix ? h("p", {style: {...WRAP, margin: 0}}, page.problem.fix) : null),
      page.chart ? h(Chart, {chart: page.chart}) : null,
      page.sections.map((section) => h(Section, {key: section.title, section})));
  }

  return function SmPage({data, loading, flowing}) {
    const location = useLocation();
    const tab = location.pathname.slice(BASE.length).split("/")[0] || "overview";
    const title = (TABS.find(([name]) => name === tab) || [tab, "Steuermaschine"])[1];
    const top = React.useRef(null);
    // The app keeps its scroll position across routes; a tab opens at its top.
    React.useEffect(() => { top.current?.scrollIntoView?.({block: "start"}); }, [tab, location.search]);
    let body;
    if (!data) body = h("p", {role: "status", style: MUTED}, loading ? "Asking sm…" : "No answer from sm yet.");
    else if (tab === "overview" && data.verdict) body = h(OverviewBody, {page: data});
    else if (tab === "events" && data.verdict) body = h(EventsBody, {page: data});
    else if (tab === "control" && data.verdict) body = h(ControlBody, {page: data});
    else body = h(PageBody, {page: data});
    return h("section", {ref: top, "aria-label": `Steuermaschine: ${title}`,
      style: flowing ? {} : {display: "flex", flexDirection: "column", height: "100%", minHeight: 0}},
      h("div", {style: {padding: "0.75rem 0.75rem 0", display: "flex", alignItems: "center", gap: "0.5rem"}},
        h("div", {style: {flex: "1 1 auto", minWidth: 0}}, h(sdk.PaneTitle, null, "Steuermaschine")),
        data?.plugin_version ? h("span", {style: {...MUTED, whiteSpace: "nowrap"}, title: "Version of the heinzel-sm plugin"}, `heinzel-sm ${data.plugin_version}`) : null,
        h("a", {href: REPO, "aria-label": "Steuermaschine on GitHub", title: "Steuermaschine on GitHub",
          onClick: (e) => { e.preventDefault(); (sdk.openLink || ((url) => window.open(url, "_blank", "noopener")))(REPO); },
          style: {color: "var(--color-muted-foreground)", display: "inline-flex", minWidth: "2.75rem", minHeight: "2.75rem", alignItems: "center", justifyContent: "center"}},
          h("svg", {width: 20, height: 20, viewBox: "0 0 16 16", fill: "currentColor", "aria-hidden": "true"},
            h("path", {d: "M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z"})))),
      h(Tabs, {current: tab}),
      h("div", {style: {display: "flex", flexDirection: "column", gap: "0.75rem", padding: "0.75rem",
        paddingBottom: "calc(0.75rem + var(--hz-viewport-safe-bottom, 0px))", minHeight: 0, minWidth: 0,
        ...(flowing ? {} : {flex: "1 1 auto", overflowY: "auto"})}}, body));
  };
}
