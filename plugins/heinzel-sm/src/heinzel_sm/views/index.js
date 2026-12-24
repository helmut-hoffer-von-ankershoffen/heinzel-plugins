// The Steuermaschine pages: one route per tab (Flow, Issues, Pull requests, Releases, Machines), each with its own
// source, and a tab bar drawn here with the SDK's router, so the tabs need nothing from Core beyond ABI 1.
// Slugs and words follow the sm glossary; the tab label is the page title (TABS mirrors _routes.py).
// An old slug redirects to its new tab, and to the part of it that took its place (RENAMED).
// The Flow tab lives in flow/: model.js (words), layout.js (places), picture.js, panel.js and around.js (drawing).
// Every tab reads the same `Page` data (see _models.py); the plugin writes nothing.
// Phone first: one column, values wrap instead of being cut, the page owns its scroll.
// No bundler: plain ES module over the host's versioned SDK; styles use the host theme's CSS variables only.
import createFlow from "./flow/flow.js";

const TONES = {
  ok: {word: "OK", mark: "●", color: "var(--color-ok)"},
  warn: {word: "Attention", mark: "▲", color: "var(--color-warn)"},
  bad: {word: "Problem", mark: "■", color: "var(--color-bad)"},
  neutral: {word: "Info", mark: "○", color: "var(--color-muted-foreground)"},
};
const TABS = [["flow", "Flow"], ["issues", "Issues"], ["pull-requests", "Pull requests"], ["releases", "Releases"], ["machines", "Machines"]];
const RENAMED = {overview: "flow", deployments: "machines?part=deployments", runners: "machines", fleet: "machines?part=coordination",
  performance: "machines?part=performance", queue: "pull-requests", activity: "issues", events: "machines?part=deployments", control: "machines?part=coordination"};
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
  const Flow = createFlow(sdk);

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

  // Every tab is visible at any width: on a phone the bar wraps to a second line instead of scrolling tabs away.
  function Tabs({current}) {
    const navigate = useNavigate();
    return h("nav", {"aria-label": "Steuermaschine", style: {display: "flex", flexWrap: "wrap",
      padding: "0 clamp(0.25rem, 1vw, 0.5rem)", minWidth: 0, borderBottom: "1px solid var(--color-border)"}},
      TABS.map(([name, label]) => {
        const isActive = name === current;
        return h("a", {key: name, href: BASE + name, "aria-current": isActive ? "page" : undefined,
          onClick: (event) => { event.preventDefault(); navigate(BASE + name); },
          style: {padding: "0.625rem clamp(0.25rem, 1vw, 0.5rem)", minHeight: "2.75rem", boxSizing: "border-box", whiteSpace: "nowrap",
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

  // Keep the summary and first few rows in view. Native disclosures preserve keyboard navigation and links.
  function More({label, children}) {
    return h("details", {style: {...WRAP, marginTop: 4}},
      h("summary", {style: {...MUTED, cursor: "pointer", minHeight: 44, paddingBlock: 10, boxSizing: "border-box"}}, label),
      children);
  }

  function Section({section}) {
    const id = `sm-${section.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
    const rows = section.rows;
    const limit = section.preview ?? 5;
    const list = (items) => h("div", {role: "list"}, items.map((row, i) => h(Row, {key: `${row.label}-${i}`, row})));
    const heading = h("h3", {id, style: {fontWeight: 600, margin: "0 0 0.25rem"}}, section.title);
    return h("section", {"aria-label": section.title, style: CARD},
      !rows.length || limit ? heading : null,
      rows.length ? limit ? list(rows.slice(0, limit)) : null : h("p", {style: MUTED}, section.empty || "Nothing to show."),
      rows.length > limit ? h(More, {label: limit ? `${rows.length - limit} more · ${section.title}` :
        `${section.title} (${rows.length})`}, list(rows.slice(limit))) : null);
  }

  // The y-axis of a bar chart: its largest value at the top, zero at the bottom.
  function Axis({top, height, children}) {
    return h("div", {style: {display: "flex", gap: "0.375rem", marginTop: "0.25rem"}},
      h("div", {"aria-hidden": "true", style: {display: "flex", flexDirection: "column", justifyContent: "space-between", alignItems: "flex-end",
        height, minWidth: "1.75rem", lineHeight: 1, fontSize: "0.7rem", color: "var(--color-muted-foreground)"}},
        h("span", null, top), h("span", null, "0")),
      h("div", {style: {flex: "1 1 auto", minWidth: 0}}, children));
  }

  // Bars per day, one small chart per series: readable at 320 px, and `summary` says it in words.
  function Chart({chart}) {
    const colors = ["var(--color-ok)", "var(--color-muted-foreground)"];
    return h("section", {"aria-label": chart.title, style: CARD},
      h("h3", {style: {fontWeight: 600, margin: "0 0 0.25rem"}}, chart.title),
      chart.series.length < 2 ? h("p", {style: {...WRAP, ...MUTED, margin: "0 0 0.5rem"}}, chart.summary) : null,
      chart.series.map((series, index) => {
        const top = Math.max(1, ...series.values);
        const total = series.values.reduce((a, b) => a + b, 0);
        return h("figure", {key: series.name, style: {margin: "0 0 0.75rem"}},
          h("figcaption", {style: {display: "flex", justifyContent: "space-between", ...MUTED}},
            h("span", null, series.name), h("strong", {style: figures}, total)),
          h(Axis, {top, height: "4rem"}, h("div", {role: "img", "aria-label": `${series.name}: ${series.values.join(", ")}`,
            style: {display: "flex", alignItems: "flex-end", gap: "2px", height: "4rem"}},
            series.values.map((value, day) => h("div", {key: day, title: `${chart.labels[day]}: ${value}`,
              style: {flex: "1 1 0", minWidth: 0, height: `${Math.max(2, (value / top) * 100)}%`,
                background: colors[index % colors.length], borderRadius: "2px 2px 0 0", opacity: value ? 1 : 0.3}})))),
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

  function Arrow({to, title}) {
    const go = useGo();
    return h("a", {href: to, "aria-label": `${title}: details`, onClick: (e) => { e.preventDefault(); go(to); },
      style: {marginLeft: "auto", color: "var(--color-muted-foreground)", textDecoration: "none"}}, "↗");
  }

  function Head({title, to, children}) {
    return h("h3", {style: {display: "flex", alignItems: "baseline", gap: "0.5rem", fontWeight: 600, margin: "0 0 0.5rem"}},
      h("span", null, title), children,
      to ? h(Arrow, {to, title}) : null);
  }

  function Chips({sources}) {
    const worst = sources.some((x) => x.state === "missing") ? "missing" : sources.some((x) => x.state === "stale") ? "stale" : "fresh";
    const [tone] = FRESH[worst];
    const oldest = sources.filter((s) => s.read_at && s.state !== "missing")
      .sort((a, b) => Date.parse(a.read_at) - Date.parse(b.read_at))[0]?.age;
    const summary = worst === "fresh" ? (oldest ? `Oldest sample ${oldest}` : "Sample times unknown") : `${sources.filter((x) => x.state !== "fresh").length} of ${sources.length} sources not fresh`;
    return h("details", {style: MUTED},
      h("summary", {style: {cursor: "pointer", listStyle: "none", display: "inline-block", border: "1px solid var(--color-border)",
        borderRadius: "999px", padding: "0.125rem 0.625rem", minHeight: "1.5rem"}},
        h("span", {style: {color: TONES[tone].color}, "aria-hidden": "true"}, TONES[tone].mark), ` ${summary}`),
      h("div", {role: "list", style: {marginTop: "0.25rem"}}, sources.map((source) => h("div", {key: source.command, role: "listitem", style: WRAP},
        h("span", {style: {color: TONES[FRESH[source.state][0]].color}, "aria-hidden": "true"}, TONES[FRESH[source.state][0]].mark),
        ` ${source.name} (${source.command}): ${FRESH[source.state][1]}, ${source.age}${source.problem ? ", " + source.problem : ""}`))));
  }

  // A bar or square says its value on hover, keyboard focus and tap; the sentence of the last one is shown until another is chosen.
  function Readout({text}) {
    return h("p", {"aria-live": "polite", style: {...WRAP, ...MUTED, margin: "0.25rem 0 0", minHeight: "1.25rem"}}, text);
  }

  function Bars({slide}) {
    const [at, setAt] = React.useState(null);
    if (!slide.bars.length) return null;
    const top = slide.bar_top || Math.max(1, ...slide.bars);
    const titles = slide.bar_titles || [];
    const layers = slide.layers || [];
    const shown = at === null ? slide.bars.length - 1 : at;
    const say = (i) => titles[i] || String(slide.bars[i]);
    return h("div", null,
      h("div", {role: "list", "aria-label": `Bars: ${slide.bars.join(", ")}`, onMouseLeave: () => setAt(null),
        style: {display: "flex", alignItems: "flex-end", gap: "1px", height: "3rem", marginTop: "0.5rem"}},
        slide.bars.map((v, i) => h("div", {key: i, role: "listitem", tabIndex: 0, "aria-label": say(i), title: say(i),
          onMouseEnter: () => setAt(i), onFocus: () => setAt(i), onBlur: () => setAt(null), onClick: () => setAt(i),
          style: {flex: "1 1 0", minWidth: 0, height: `${Math.max(4, (v / top) * 100)}%`, display: "flex", flexDirection: "column-reverse",
            outline: i === shown ? "1px solid var(--color-foreground)" : "none", cursor: "pointer",
            background: layers.length ? "none" : "var(--color-ok)", opacity: v || layers.length ? 1 : 0.25, borderRadius: "1px 1px 0 0"}},
          layers.map((layer) => h("div", {key: layer.label, style: {height: `${v ? (layer.values[i] / v) * 100 : 0}%`, background: FILL[layer.tone]}})))),
      ),
      h("div", {"aria-hidden": "true", style: {display: "flex", justifyContent: "space-between", gap: "0.5rem", ...MUTED}},
        h("span", null, slide.bar_labels[0]), h("span", null, slide.bar_labels[1])),
      titles.length ? h(Readout, {text: say(shown)}) : null,
      layers.length ? h("div", {"aria-hidden": "true", style: {display: "flex", gap: "0.75rem", ...MUTED}},
        layers.map((layer) => h("span", {key: layer.label}, h("span", {style: {color: FILL[layer.tone]}}, "■ "), layer.label))) : null);
  }

  const FILL = {ok: "var(--color-ok)", warn: "var(--color-warn)", bad: "var(--color-bad)", neutral: "var(--color-muted-foreground)"};

  function Meters({meters}) {
    if (!meters.length) return null;
    const top = Math.max(1, ...meters.flatMap((m) => [m.value || 0, m.target || 0, m.stretch || 0]));
    const at = (v) => `${(v / top) * 100}%`;
    const tick = (v, label, strong) => h("span", {key: label, title: `${label} ${v}`, style: {position: "absolute", top: -2, bottom: -2, left: at(v),
      width: strong ? 2 : 1, background: "var(--color-foreground)", opacity: strong ? 0.9 : 0.5}});
    // A long duration or target used to squeeze the plot to zero width on phones.
    // Keep comparisons on the same scale, with the full track below each target.
    const targets = meters.some((m) => m.target != null);
    return h("div", {role: "list", style: {display: "grid", gap: targets ? "0.625rem" : "0.25rem", marginTop: "0.5rem", ...MUTED}},
      meters.map((m) =>
        h("div", {key: m.label, role: "listitem", style: {display: "grid", minWidth: 0, alignItems: "center",
          gridTemplateColumns: targets ? "auto minmax(0, 1fr)" : "minmax(0, 30%) minmax(0, 1fr) auto", gap: "0.25rem 0.5rem"}},
          h("span", {style: WRAP}, m.label),
          h("span", {style: {...WRAP, textAlign: "right", fontVariantNumeric: "tabular-nums", gridColumn: targets ? 2 : 3, gridRow: 1}}, m.text),
          h("span", {"aria-hidden": "true", style: {gridColumn: targets ? "1 / -1" : 2, position: "relative",
            height: "0.5rem", background: "var(--color-muted)", borderRadius: 2}},
            h("span", {style: {display: "block", height: "100%", width: at(m.value ?? 0), background: FILL[m.tone], borderRadius: 2}}),
            m.target ? tick(m.target, "target", true) : null, m.stretch ? tick(m.stretch, "stretch", false) : null))));
  }

  function Marks({marks}) {
    const [at, setAt] = React.useState(null);
    if (!marks.length) return null;
    const shown = at === null ? marks.length - 1 : at;
    return h("div", null,
      h("div", {role: "list", onMouseLeave: () => setAt(null),
        style: {display: "grid", gridTemplateColumns: "repeat(auto-fill, 0.875rem)", gap: 3, marginTop: "0.5rem"}},
        marks.map((m, i) => h("span", {key: i, role: "listitem", tabIndex: 0, "aria-label": m.title, title: m.title,
          onMouseEnter: () => setAt(i), onFocus: () => setAt(i), onBlur: () => setAt(null), onClick: () => setAt(i),
          style: {width: "0.875rem", height: "0.875rem", borderRadius: 2, cursor: "pointer", outline: i === shown ? "1px solid var(--color-foreground)" : "none",
            background: m.level ? `color-mix(in srgb, ${FILL[m.tone]} ${25 + m.level * 25}%, transparent)` : "var(--color-muted)"}}))),
      h(Readout, {text: marks[shown].title}));
  }

  function Gallery({tile, range, setRange}) {
    const view = tile.views.find((v) => v.label === range) || tile.views[0];
    const [at, setAt] = React.useState(0);
    const strip = React.useRef(null);
    const to = (i) => { setAt(i); strip.current?.scrollTo?.({left: i * (strip.current.clientWidth + 16), behavior: "auto"}); };
    // The strip is as tall as the slide in view, not the tallest one: hidden slides never stretch the card or its row.
    const [tall, setTall] = React.useState(null);
    React.useLayoutEffect(() => {
      const slide = strip.current?.children?.[at];
      if (!slide) return undefined;
      const measure = () => setTall(slide.offsetHeight || null);
      measure();
      if (typeof ResizeObserver === "undefined") return undefined;
      const watch = new ResizeObserver(measure);
      watch.observe(slide);
      return () => watch.disconnect();
    }, [at, view]);
    return h("section", {"aria-label": tile.title, style: {...CARD, minWidth: 0, display: "flex", flexDirection: "column"}},
      h("div", {style: {display: "flex", alignItems: "center", gap: "0.375rem", flexWrap: "wrap"}},
        h("h3", {style: {fontWeight: 600, margin: 0, flex: "1 1 auto"}}, tile.title, " ",
          h("span", {"aria-live": "polite", style: {...MUTED, fontWeight: 400}}, view.slides[at]?.name)),
        h(Info, {title: tile.title}, tile.definition)),
      tile.views.length > 1 ? h("div", {role: "group", "aria-label": `${tile.title} range`, style: {display: "flex", gap: "0.375rem", marginTop: "0.25rem"}},
        tile.views.map((v) => h("button", {key: v.label, type: "button", "aria-pressed": v.label === view.label, onClick: () => setRange(v.label),
          style: {...MUTED, whiteSpace: "nowrap", minHeight: "1.75rem", padding: "0 0.5rem", borderRadius: "999px", cursor: "pointer", color: "inherit",
            background: v.label === view.label ? "var(--color-muted)" : "transparent", border: "1px solid var(--color-border)"}}, v.label))) : null,
      h("div", {ref: strip, tabIndex: 0, "aria-label": `${tile.title} views, swipe or use the dots`,
        onScroll: (e) => { const w = e.target.clientWidth; if (w) setAt(Math.round(e.target.scrollLeft / (w + 16))); },
        style: {display: "flex", alignItems: "flex-start", overflowX: "auto", overflowY: "hidden", scrollSnapType: "x mandatory",
          scrollbarWidth: "none", gap: "1rem", flex: "0 0 auto", height: tall ?? "auto"}},
        view.slides.map((slide) => h("div", {key: slide.name, role: "group", "aria-label": slide.name,
          style: {flex: "0 0 100%", minWidth: 0, scrollSnapAlign: "start"}},
          h("p", {style: {fontSize: "1.25rem", fontWeight: 650, margin: "0.25rem 0", color: FACT[slide.state], ...WRAP}}, slide.value),
          h(Bars, {slide}), h(Meters, {meters: slide.meters}), h(Marks, {marks: slide.marks}),
          slide.lines.map((line, i) => h("p", {key: i, style: {...WRAP, ...MUTED, margin: "0.375rem 0 0"}}, line)),
          slide.details?.length ? h("details", {style: {...MUTED, marginTop: "0.375rem"}},
            h("summary", {style: {cursor: "pointer", minHeight: "1.75rem", display: "flex", alignItems: "center"}}, "How this is counted"),
            slide.details.map((line, i) => h("p", {key: i, style: {...WRAP, margin: "0.25rem 0 0"}}, line))) : null))),
      h("div", {role: "group", "aria-label": `${tile.title} views`, style: {display: "flex", justifyContent: "center", marginTop: "auto"}},
        view.slides.map((slide, i) => h("button", {key: slide.name, type: "button", "aria-pressed": i === at, "aria-label": slide.name, title: slide.name,
          onClick: () => to(i), style: {width: "1.75rem", height: "1.75rem", border: 0, background: "none", cursor: "pointer", padding: 0, color: "inherit"}},
          h("span", {"aria-hidden": "true", style: {display: "inline-block", width: 8, height: 8, borderRadius: 4, background: "currentColor", opacity: i === at ? 1 : 0.3}})))));
  }

  function Galleries({tiles}) {
    const [range, setRange] = React.useState("7 d");
    return h("div", {style: {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(17rem, 100%), 1fr))", gap: "0.75rem"}},
      tiles.map((tile) => h(Gallery, {key: tile.key, tile, range, setRange})));
  }

  function Cellv({cell}) {
    return h("div", {style: {...WRAP, color: FACT[cell.state]}},
      h("div", {style: {fontWeight: 600, color: cell.state === "known" && cell.tone !== "neutral" ? TONES[cell.tone].color : undefined}},
        cell.state === "placeholder" ? h("span", {style: {fontWeight: 400, fontStyle: "italic"}}, cell.text) : cell.text),
      cell.detail ? h("div", {style: {...MUTED, fontWeight: 400}}, cell.detail) : null);
  }

  function Delivery({rows}) {
    const go = useGo();
    return h("div", {role: "list", "aria-label": "Delivery per product"},
      rows.map((row) => {
        const cells = [["Next release", row.next], ["Live", row.live]].filter(([, cell]) => cell);
        return h("div", {key: row.product, role: "listitem", style: {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(10rem, 1fr))",
          gap: "0.25rem 0.75rem", padding: "0.5rem 0", borderTop: "1px solid var(--color-border)"}},
          h("div", null, h("div", {style: {fontWeight: 600}}, row.product), h("div", {style: MUTED}, row.sub)),
          cells.map(([label, cell]) => h("div", {key: label},
            h("div", {style: {...MUTED, fontSize: "0.7rem"}}, cell.heading || label), h(Cellv, {cell}))),
          row.pulls.length ? h("ul", {"aria-label": `${row.product}: pull requests on their way`,
            style: {...MUTED, gridColumn: "1 / -1", listStyle: "none", margin: 0, padding: 0}},
            row.pulls.map((pull) => h("li", {key: pull.label, style: {display: "flex", gap: "0.5rem", minWidth: 0}},
              h("span", {style: {flex: "0 0 6.5rem"}}, pull.state),
              pull.href ? h("a", {href: pull.href, onClick: (e) => { e.preventDefault(); go(pull.href); }, style: {...WRAP, color: "inherit"}}, pull.label)
                : h("span", {style: WRAP}, pull.label))),
            row.more ? h("li", null, `+${row.more} more`) : null) : null);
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

  // Memory is a bar in GB, never squares: a square means one core.
  function Memory({host}) {
    if (!host.memory.length) return h("span", {style: MUTED}, "size not reported");
    return h("div", {style: {minWidth: 0}},
      h("div", {role: "img", "aria-label": `Memory: ${host.memory_total}; ` + host.memory.map((m) => `${m.name} ${m.gb} GB ${STATE_WORD[m.state]}`).join(", "),
        style: {display: "flex", gap: 2, height: "1.5rem", maxWidth: "32rem"}},
        host.memory.map((m) => h("div", {key: m.name, title: `${m.name}: ${m.gb} GB, ${STATE_WORD[m.state]}`,
          style: {flex: `${m.gb} 1 0`, minWidth: 0, borderRadius: 3, overflow: "hidden", boxSizing: "border-box", display: "flex", alignItems: "center",
            justifyContent: "center", ...SQUARE[m.state]}},
          h("span", {style: {fontSize: "0.7rem", whiteSpace: "nowrap", background: "var(--color-card)", borderRadius: 3, padding: "0 0.25rem"}},
            `${Math.round(m.gb * 10) / 10} GB`)))),
      h("div", {style: {...MUTED, fontSize: "0.75rem", marginTop: "0.125rem"}}, host.memory_total));
  }

  const SERIES = [["available", "var(--color-muted-foreground)", 0.18, "VM slots open"],
    ["used", "var(--color-ok)", 0.45, "VMs up"], ["busy", "var(--color-ok)", 1, "VMs in a job"]];
  const PRESSURE = [["pressure_warn", "var(--color-warn)", 0.6, "memory pressure warn"],
    ["pressure_critical", "var(--color-bad)", 1, "critical"]];
  const share = (value) => `${Math.round((value || 0) * 100)} %`;

  // The Mac's CPU busy as a line through the middle of each quarter hour: 0 at the bottom, 100 % at the top.
  // It breaks where no sample has it: a point without CPU, or a quarter hour sm has no point for (Mac asleep, sampler down).
  const known = (value) => value !== null && value !== undefined;
  function cpuPath(bars, top) {
    let path = "", last = null;
    for (const b of bars) {
      if (!known(b.p.cpu_busy)) { last = null; continue; }
      const y = (top - (Math.min(100, Math.max(0, b.p.cpu_busy)) / 100) * top).toFixed(3);
      path += last !== null && b.x === last + 1 ? `L${b.x + 0.45} ${y}` : `M${b.x + 0.1} ${y}L${b.x + 0.45} ${y}`;
      last = b.x;
    }
    return path;
  }
  // Where the CPU figures come from: measured idle, load per core (older samples) or both.
  function cpuSource(bars) {
    const from = new Set(bars.filter((b) => known(b.p.cpu_busy)).map((b) => b.p.cpu_from));
    if (from.size === 1 && from.has("load")) return " (from load)";
    return from.has("load") || from.has("mixed") ? " (partly from load)" : "";
  }

  // VM slots over the last 24 h: the frame is what was open for a job, the light area VMs up, the dark one VMs in a job.
  // Over them the Mac's CPU busy line, under them a strip of its memory pressure (height: share of the quarter hour).
  function History({host, end}) {
    const points = host.history;
    if (!points.length) return h("p", {style: {...MUTED, margin: "0.25rem 0 0"}}, "No history yet: this host or this sm does not report it.");
    const span = 96, top = Math.max(1, ...points.map((p) => p.slots));
    const first = end - span * 900e3;
    const bars = points.map((p) => ({x: Math.floor((Date.parse(p.at) - first) / 900e3), p})).filter((b) => b.x >= 0 && b.x <= span);
    const mean = (key) => bars.length ? (bars.reduce((a, b) => a + b.p[key], 0) / bars.length).toFixed(1) : "0";
    const summary = `Average of ${mean("available")} slots open: ${mean("used")} VMs up, ${mean("busy")} in a job.`;
    const load = bars.length ? host.load : "";  // sm's 24 h figures only beside a chart that shows that window
    const cpu = bars.some((b) => b.p.cpu_busy !== null && b.p.cpu_busy !== undefined);
    const pressure = bars.some((b) => b.p.pressure_warn !== null && b.p.pressure_warn !== undefined);
    const tip = (p) => `${clock(p.at)}: ${p.available} open, ${p.used} up, ${p.busy} busy`
      + (p.cpu_busy !== null && p.cpu_busy !== undefined ? `; CPU ${Math.round(p.cpu_busy)} %${{load: " (load)", mixed: " (partly load)"}[p.cpu_from] || ""}` : "")
      + (p.pressure_warn !== null && p.pressure_warn !== undefined ? `; pressure warn ${share(p.pressure_warn)}, critical ${share(p.pressure_critical)}` : "");
    const rect = (key, fill, opacity) => bars.map((b) => h("rect", {key: key + b.x, x: b.x, width: 0.9, y: top - b.p[key], height: b.p[key], fill, opacity},
      h("title", null, tip(b.p))));
    const line = cpu ? cpuPath(bars, top) : "";
    const cpuLine = line ? [
      h("path", {key: "halo", d: line, fill: "none", stroke: "var(--color-card)", strokeWidth: 4, vectorEffect: "non-scaling-stroke", strokeLinejoin: "round"}),
      h("path", {key: "cpu", d: line, fill: "none", stroke: "var(--color-foreground)", strokeWidth: 1.5, vectorEffect: "non-scaling-stroke",
        strokeLinejoin: "round"})] : null;
    const strip = pressure ? h("svg", {viewBox: `0 0 ${span + 1} 1`, preserveAspectRatio: "none", "aria-hidden": "true",
      style: {width: "100%", height: "0.625rem", display: "block", marginTop: 2}},
      bars.filter((b) => b.p.pressure_warn !== null && b.p.pressure_warn !== undefined).map((b) => {
        const warn = b.p.pressure_warn || 0, critical = b.p.pressure_critical || 0;
        return h("g", {key: b.x}, h("title", null, tip(b.p)),
          h("rect", {x: b.x, width: 0.9, y: 0, height: 1, fill: "var(--color-muted-foreground)", opacity: 0.12}),
          warn ? h("rect", {x: b.x, width: 0.9, y: 1 - warn - critical, height: warn, fill: PRESSURE[0][1], opacity: PRESSURE[0][2]}) : null,
          critical ? h("rect", {x: b.x, width: 0.9, y: 1 - critical, height: critical, fill: PRESSURE[1][1], opacity: PRESSURE[1][2]}) : null);
      })) : null;
    const swatch = (key, label, style) => h("span", {key, style: {display: "inline-flex", alignItems: "center", gap: "0.25rem"}},
      h("span", {"aria-hidden": "true", style: {display: "inline-block", ...style}}), label);
    return h("figure", {style: {margin: "0.5rem 0 0"}},
      h(Axis, {top, height: "4rem"},
        h("svg", {viewBox: `0 0 ${span + 1} ${top}`, preserveAspectRatio: "none", role: "img",
          "aria-label": `${host.name}, last 24 h. ${summary}${load ? " " + load : ""}`,
          style: {width: "100%", height: "4rem", display: "block", borderBottom: "1px solid var(--color-border)"}},
          SERIES.map(([key, fill, opacity]) => rect(key, fill, opacity)), cpuLine),
        strip),
      h("div", {"aria-hidden": "true", style: {display: "flex", justifyContent: "space-between", ...MUTED}},
        h("span", null, clock(first)), h("span", null, clock(first + 43200e3)), h("span", null, clock(end))),
      h("div", {style: {display: "flex", flexWrap: "wrap", gap: "0.25rem 0.75rem", ...MUTED}},
        SERIES.map(([key, fill, opacity, label]) => swatch(key, label, {width: 10, height: 10, borderRadius: 2, background: fill, opacity})),
        cpu ? swatch("cpu", `Host CPU busy, 0 to 100 %${cpuSource(bars)}`,
          {width: 14, height: 0, borderTop: "2px solid var(--color-foreground)"}) : null,
        pressure ? PRESSURE.map(([key, fill, opacity, label]) => swatch(key, label, {width: 10, height: 10, borderRadius: 2, background: fill, opacity})) : null),
      h("figcaption", {style: {...WRAP, ...MUTED}}, summary, load ? " " + load : null,
        host.hint ? h(More, {label: "How to read this chart"}, host.hint) : null));
  }

  function Runners({glance, detail, end}) {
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
        host.cores.length || host.memory.length ? h("div", {style: {display: "grid", gridTemplateColumns: "4.5rem minmax(0, 1fr)", gap: "0.375rem 0.5rem", marginTop: "0.25rem", alignItems: "start"}},
          h("span", {style: MUTED}, "cores"), host.cores.length ? h(Squares, {boxes: host.cores, size}) : h("span", {style: MUTED}, "size not reported"),
          h("span", {style: MUTED}, "memory"), h(Memory, {host})) : null,
        detail ? h("div", {role: "list", "aria-label": `${host.name} VMs`}, host.vms.map((vm) => h("div", {key: vm.name, role: "listitem",
          style: {display: "flex", flexWrap: "wrap", gap: "0 0.5rem", paddingTop: "0.25rem"}},
          h("strong", {style: {flex: "0 0 3.5rem"}}, vm.name), h("span", {style: {...WRAP, flex: "1 1 10rem"}}, `${STATE_WORD[vm.state]}: ${vm.text}`),
          vm.detail ? h("span", {style: {...WRAP, ...MUTED, flexBasis: "100%", paddingLeft: "4rem"}}, vm.detail) : null))) : null,
        detail && (host.history?.length || host.cores.length) ? h(History, {host, end}) : null)));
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
    if (!events.length) return h("p", {style: MUTED}, "No deployments to show.");
    return h("div", {role: "list"}, events.map((event, i) => {
      const when = utcStamp(event.at);
      const body = [h("time", {key: "w", dateTime: event.at, title: new Date(event.at).toLocaleString(),
          style: {...MUTED, minWidth: "6rem", fontVariantNumeric: "tabular-nums"}}, when),
        h("span", {key: "t", style: {color: TONES[event.tone].color}}, `${TONES[event.tone].mark} `), h("span", {key: "x", style: WRAP}, event.text)];
      const style = {display: "flex", gap: "0.5rem", padding: "0.25rem 0", color: "inherit", textDecoration: "none"};
      return h("div", {key: i, role: "listitem"}, event.href
        ? h("a", {href: event.href, onClick: (e) => { e.preventDefault(); go(event.href); }, style}, body)
        : h("div", {style}, body));
    }));
  }

  function clock(value) {
    return new Date(value).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", hour12: false});
  }

  // What is next, each with when: the clock time and how long from now.
  function NextTable({rows}) {
    const go = useGo();
    const when = (eta) => {
      if (!eta) return ["—", "no ETA"];
      const at = new Date(eta), left = Math.round((at - Date.now()) / 60000);
      const utc = at.toISOString();
      const sameDay = utc.slice(0, 10) === new Date(Date.now()).toISOString().slice(0, 10);
      const rest = left < 1 ? "now" : left < 60 ? `in ${left} min` : `in ${Math.floor(left / 60)} h ${left % 60} min`;
      return ["≈ " + (sameDay ? utc.slice(11, 16) + " UTC" : utcStamp(eta)), rest];
    };
    return h("table", {style: {width: "100%", borderCollapse: "collapse", textAlign: "left"}},
      h("thead", null, h("tr", {style: MUTED}, h("th", {scope: "col", style: {fontWeight: 400, width: "7rem"}}, "ETA"), h("th", {scope: "col", style: {fontWeight: 400}}, "What"))),
      h("tbody", null, rows.map((row, i) => { const [at, left] = when(row.eta); return h("tr", {key: i, style: {borderTop: "1px solid var(--color-border)", verticalAlign: "top"}},
        h("td", {style: {padding: "0.375rem 0.5rem 0.375rem 0"}}, h("div", {style: {fontWeight: 600, ...(row.eta ? {} : MUTED)}}, at), h("div", {style: MUTED}, left)),
        h("td", {style: {...WRAP, padding: "0.375rem 0"}},
          h("a", {href: row.href, onClick: (e) => { e.preventDefault(); go(row.href); }, style: {color: "inherit", textDecoration: "none"}},
            h("strong", null, row.label), ` · ${row.value}`),
          row.detail ? h("div", {style: {...WRAP, ...MUTED, color: row.tone === "neutral" ? MUTED.color : TONES[row.tone].color}}, row.detail) : null)); })));
  }

  const accent = "var(--color-primary, var(--color-ok))";
  const border = "1px solid var(--color-border)";
  const ink = "var(--color-foreground)";
  const small = {...MUTED, fontSize: "0.8rem", lineHeight: 1.4};
  const figures = {fontVariantNumeric: "tabular-nums", letterSpacing: "-0.03em", lineHeight: 1.1};
  const button = {cursor: "pointer", color: "inherit", background: "transparent", borderRadius: "0.625rem", minHeight: 44};
  const stages = [["beads", "Issues"], ["worktrees", "Worktrees"], ["prs", "PRs"], ["rcs", "RCs"], ["releases", "Releases"]];
  const workers = [["agents", "Agents"], ["subagents", "Subagents"]];

  function Trend({trend, controls, caption}) {
    const {values, labels, target, label, unit} = trend;
    const [anchor, pin] = React.useState(null);
    const [hover, preview] = React.useState(null);
    const ids = trend.ids || labels;
    const point = ids.indexOf(hover ?? anchor);
    const setPoint = (index) => {
      preview(null);
      pin(index == null || index === values.length - 1 ? null : ids[index]);
    };
    const slider = React.useRef(null);
    const i = point < 0 ? values.length - 1 : point;
    const current = values[i];
    const peak = Math.max(1, target || 0, ...values.filter(Number.isFinite));
    const known = values.some(Number.isFinite);
    const duration = trend.unit === "min";
    const color = trend.key === "bugs" ? "var(--color-warn)" : trend.key === "releases" ? "var(--color-ok)" : accent;
    const describe = (index) => labels[index] + " · " + (values[index] == null ? "Unknown" :
      duration ? minutes(values[index]) : values[index] + " " + unit);
    const frame = {"aria-label": label, style: {...WRAP, padding: "0.875rem", border, borderRadius: "0.75rem"}};
    if (duration && values.length === 1) {
      return h("section", frame, controls || h("strong", {style: {fontSize: "0.9rem"}}, label),
        h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "baseline", gap: 8, marginTop: 6}},
          h("strong", {style: {...figures, fontSize: "1.65rem"}}, minutes(current)),
          h("span", {style: small}, "1 sample")),
        h("div", {style: small}, caption(i)));
    }
    return h("section", frame,
      h("div", {style: {display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 6, flexWrap: "wrap"}},
        controls || h("strong", {style: {fontSize: "0.9rem"}}, label),
        target != null ? h("span", {style: small}, "Goal ", target, trend.key === "rcs" ? "/h" : "") : null),
      h("div", {style: {display: "flex", gap: 8, alignItems: "baseline", flexWrap: "wrap", marginBlock: "0.35rem"}},
        h("strong", {style: {...figures, fontSize: "1.65rem"}}, current == null ? "—" : duration ? minutes(current) : current),
        h("span", {style: small}, current == null ? "Unknown" : duration ? (i === values.length - 1 ? "latest" : "selected") :
          trend.key === "bugs" ? "open" : i === values.length - 1 ? "last hour" : "that hour"),
        h("span", {style: {...small, marginLeft: "auto"}}, duration ? values.length + " samples" : values.length + (trend.key === "bugs" ? " d trend" : " h trend"))),
      known ? h("div", {ref: slider, role: "slider", tabIndex: 0, "aria-label": label + " history", "aria-valuemin": 0,
        "aria-valuemax": values.length - 1, "aria-valuenow": i, "aria-valuetext": describe(i),
        onKeyDown: (event) => {
          const index = {ArrowLeft: i - 1, ArrowDown: i - 1, ArrowRight: i + 1, ArrowUp: i + 1, Home: 0, End: values.length - 1}[event.key];
          if (typeof index === "number") { event.preventDefault(); setPoint(Math.max(0, Math.min(values.length - 1, index))); }
          else if (event.key === "Escape") setPoint(null);
        },
        onPointerLeave: (e) => { if (e.pointerType === "mouse") preview(null); },
        style: {display: "flex", alignItems: "end", height: 56, position: "relative", borderBottom: border, cursor: "crosshair"}},
        target > 0 ? h("div", {"aria-hidden": true, style: {position: "absolute", bottom: (target / peak * 90) + "%",
          width: "100%", borderTop: "1px dashed var(--color-muted-foreground)"}}) : null,
        values.map((value, j) => h("span", {key: j, title: describe(j), "aria-hidden": true,
          onPointerMove: (e) => { if (e.pointerType === "mouse") preview(ids[j]); }, onPointerDown: () => setPoint(j),
          style: {display: "flex", alignItems: "end", flex: 1, height: "100%", justifyContent: "center",
            background: i === j ? "var(--color-muted)" : "transparent"}},
          h("span", {style: {display: "block", height: value == null ? "100%" : Math.max(4, value / peak * 90) + "%",
            borderRadius: "3px 3px 0 0", width: "76%", background: value == null ? "none" : color,
            borderLeft: value == null ? border : undefined, opacity: i === j ? 1 : value === 0 ? 0.35 : 0.7}})))) :
        h("p", {style: {...small, minHeight: 56, margin: 0}}, "No verified observations"),
      h("div", {style: {...small, marginTop: 4, display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto", alignItems: "center", gap: 4}},
        caption ? caption(i) : h("span", {style: WRAP}, trend.key === "bugs" ? "As of " : "Hour ending ", labels[i]),
        h("button", {type: "button", onClick: () => {
          setPoint(null); slider.current?.focus();
        }, style: {...button, ...small, textDecoration: "underline", display: i < values.length - 1 ? "inline" : "none"}}, "Latest")));
  }

  const stagesAndAgents = [...stages, ...workers];
  const keyOf = (item) => [item.repo, item.id, item.bead, item.pr, item.branch, item.agent].join("|");
  const related = (a, b) => Boolean(
    (a.previous_rc && a.previous_rc === b.id && b.target === b.id) ||
    (b.previous_rc && b.previous_rc === a.id && a.target === a.id) ||
    (a.bead && a.bead === b.bead) ||
    (a.agent && (a.agent === b.agent || a.agent === b.parent)) || (a.parent && a.parent === b.agent) ||
    (a.repo && a.repo === b.repo && ((a.pr && a.pr === b.pr) ||
      (a.target && a.target === b.target))));
  const shortName = (repo) => repo && ({"heinzel": "Core", "heinzel-plugins": "Plugins", "steuermaschine": "SM"}[repo.split("/").pop()] || repo.split("/").pop());

  const utcStamp = (at) => new Date(at).toLocaleDateString([], {month: "short", day: "numeric", timeZone: "UTC"})
    + " " + new Date(at).toISOString().slice(11, 16) + " UTC";
  function minutes(n) {
    if (n < 1) return n + " min";
    const tenths = Math.round(n * 10) / 10;
    if (tenths < 60) return tenths + " min";
    const total = Math.round(n);
    const hours = Math.floor(total / 60);
    if (hours < 24) return hours + " h" + (total % 60 ? " " + (total % 60) + " min" : "");
    return Math.floor(hours / 24) + " d" + (hours % 24 ? " " + (hours % 24) + " h" : "");
  }
  const stageName = (key) => stagesAndAgents.find(([id]) => id === key)?.[1];
  const routeName = (edge) => stageName(edge.source) + " → " + stageName(edge.destination);

  function SampleTime({start, end}) {
    const stamp = h("time", {dateTime: end}, utcStamp(end));
    if (!start) return stamp;
    const precise = (at) => new Date(at).toISOString().slice(0, 19).replace("T", " ") + " UTC";
    return h("details", {style: {...WRAP, fontVariantNumeric: "tabular-nums"}},
      h("summary", {"aria-label": "Show start and finish for " + utcStamp(end),
        style: {cursor: "pointer", minHeight: 44, paddingBlock: 12}}, stamp),
      [["Start", start], ["Finish", end]].map(([label, at]) => h("div", {key: label,
        style: {display: "flex", gap: "0 0.6rem", flexWrap: "wrap", justifyContent: "space-between"}},
        label, h("time", {dateTime: at, style: {color: ink}}, precise(at)))));
  }

  function SampleCaption({sample, flow, follow, destination, go}) {
    const {pr, repo, bead, label, at} = sample;
    const stage = pr && repo ? "prs" : bead ? "beads" : destination;
    const matches = (flow[stage]?.items || []).filter((item) =>
      pr && repo ? item.repo === repo && item.pr === pr :
      bead ? item.bead === bead || item.id === bead :
      (stage === "rcs" || stage === "releases") && item.id === label);
    const style = {...button, ...WRAP, textDecoration: "underline", fontWeight: 600, color: ink};
    const url = pr && repo && "https://github.com/" + repo + "/pull/" + pr;
    return h("div", {style: {...WRAP, display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0 0.75rem"}},
      matches.length === 1 ?
      h("button", {type: "button", "aria-label": "Inspect " + label, style, onClick: () => follow(stage, matches[0])}, label, " →") :
      url ? h("a", {href: url, style: {...style, display: "inline-flex", alignItems: "center"},
        onClick: (e) => { e.preventDefault(); go(url); }}, label, " ↗") : label,
      h(SampleTime, {start: sample.started_at, end: at}));
  }

  function Connection({edge, show, flow, follow}) {
    const [clock, selectClock] = React.useState(null);
    const series = [edge, ...(edge.intervals || []), edge.secondary].filter((interval) => interval?.samples?.length);
    const current = series.find((item) => item.label === clock) || series[0] || edge;
    const samples = current.samples || [];
    const controls = series.length > 2 ? h("select", {"aria-label": "Timing interval", value: current.label,
      style: {...button, fontWeight: 600, fontSize: "0.9rem", padding: "0 0.5rem", border, width: "100%", maxWidth: "100%", minWidth: 0,
        background: "var(--color-card)"}, onChange: (event) => selectClock(event.target.value)},
      series.map((item) => h("option", {key: item.label, value: item.label}, item.label))) : series.length > 1 ? h("div", {role: "group", "aria-label": "Timing interval",
      style: {display: "flex", flexWrap: "wrap", gap: 4, flex: 1}},
      series.map((item) => h("button", {type: "button", key: item.label,
        "aria-pressed": current === item, onClick: () => selectClock(item.label),
        style: {...button, ...WRAP, fontSize: "0.85rem", fontWeight: current === item ? 650 : 450,
          padding: "0.25rem 0.6rem", color: current === item ? ink : small.color,
          border: current === item ? border : "1px solid transparent", background: current === item ? "var(--color-muted)" : "transparent"}},
        item.label))) : null;
    const go = useGo();
    const tab = edge.destination === "prs" ? "pull-requests" : edge.destination === "worktrees" ? null : "releases";
    return h("section", {"aria-label": routeName(edge), style: {...WRAP, display: "grid", gap: 8}},
      h("div", {style: {display: "flex", alignItems: "center", flexWrap: "wrap", justifyContent: "space-between", gap: 6}},
        h("strong", null, routeName(edge)),
        h("button", {type: "button", onClick: () => show(edge.destination), style: {...button, ...small}},
          stageName(edge.destination), " →")),
      samples.length ? h(Trend, {controls,
        caption: (i) => h(SampleCaption, {sample: samples[i], flow, follow, destination: edge.destination, go}),
        trend: {label: current.label, key: edge.destination, unit: "min",
        ids: samples.map((s) => current.label + "|" + s.at + "|" + s.label),
        values: samples.map((s) => s.minutes < 1 ? s.minutes : Math.round(s.minutes * 10) / 10),
        labels: samples.map((s) => s.label + " · " + utcStamp(s.at))}}) : h("strong", {style: small}, edge.label),
      samples.length > 1 && current.median_minutes != null ? h("div", {style: {display: "flex", alignItems: "baseline", gap: 6}},
        h("strong", {style: figures}, minutes(current.median_minutes)), h("span", {style: small}, "sample median")) : null,
      edge.facts?.length && (current === edge || edge.destination === "prs") ? h("div", {role: "list"}, edge.facts.map((row) => h(Row, {key: row.label, row}))) : null,
      h("div", {style: small}, !samples.length && edge.source !== "beads" ? "No matched timings. " : "", current.note),
      h("div", {style: {...small, display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 8}},
        current.read_at ? h("time", {dateTime: current.read_at}, "Sampled ", utcStamp(current.read_at)) : null,
        tab ? h("button", {type: "button", onClick: () => go(BASE + tab), style: {...button, ...small, fontWeight: 600}},
          tab === "pull-requests" ? "Open merge queue ↗" : "Release stages ↗") : null));
  }

  // A short trace follows a selected connection, a verified association or a changed reading.
  // Never run a constant animation that could imply progress while a queue is stalled.
  function FlowBar({flow, selected, active, show, width, connections, edge, inspect}) {
    const root = React.useRef(null);
    const previous = React.useRef({});
    const stacked = width < 500;
    const condensed = !stacked && width < 695;
    // At center-pane widths, give the longer stage names more room while keeping the arrow targets at 44px.
    const columns = stacked ? "44px minmax(0, 1fr)" : condensed
      ? "minmax(0, 1fr) 44px minmax(0, 1.25fr) 44px minmax(0, 0.8fr) 44px minmax(0, 0.85fr) 44px minmax(0, 1.1fr)"
      : "repeat(4, minmax(0, 1fr) 44px) minmax(0, 1fr)";
    const linked = (key) => active && key !== selected ? (flow[key]?.items || []).filter((item) => related(active, item)).length : 0;
    const focus = edge ? edge.source + ":" + edge.destination : active ? keyOf(active) : selected;
    React.useEffect(() => {
      const current = Object.fromEntries(stagesAndAgents.map(([key]) => [key, flow[key]?.running ?? flow[key]?.count]));
      const prior = previous.current;
      previous.current = {current, focus};
      if (!root.current || !prior.current || globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
      const animations = [];
      for (const node of root.current.querySelectorAll("[data-flow-stage], [data-flow-link]")) {
        const {flowStage: key, flowLink: link} = node.dataset;
        const change = key && prior.current[key] !== current[key];
        const chosen = key && (edge ? edge.source === key || edge.destination === key : linked(key) || selected === key);
        if (!change && (prior.focus === focus || (!chosen && !(link && link === edge?.source)))) continue;
        const delay = change ? 0 : link ? 140 : key === edge?.destination || linked(key) ? 290 : 0;
        const frames = link ? [{transform: "translate" + (stacked ? "Y" : "X") + "(-6px)", opacity: 0.4},
          {transform: "translate" + (stacked ? "Y" : "X") + "(5px)"}, {transform: "none", opacity: 1}] :
          [{transform: "scale(1)"}, {transform: "scale(1.035)", backgroundColor: "var(--color-muted)"}, {transform: "scale(1)"}];
        if (node.animate) animations.push(node.animate(frames, {duration: 420, delay, easing: "ease-out"}));
      }
      return () => animations.forEach((animation) => animation.cancel());
    }, [focus, flow, stacked]);
    const pill = ([name, label]) => {
      const current = !edge && name === selected;
      const recent = name === "rcs" || name === "releases";
      const data = flow[name] || {};
      const peers = linked(name);
      const endpoint = edge && (edge.source === name || edge.destination === name);
      const worker = workers.some(([key]) => key === name);
      const running = worker && data.running != null;
      const total = worker ? data.running : data.count;
      const qualifier = running ? " running" : worker ? data.count == null ? " no report" : " unverified" : "";
      const scope = recent ? "24 h" : name === "worktrees" ? "assigned" : "open";
      const vertical = !worker && !stacked;
      const outline = current || peers || endpoint ? "1px solid " + accent : border;
      return h("button", {type: "button", key: name, "data-flow-stage": name, "aria-pressed": current, onClick: () => show(name), title: data.note,
        "aria-label": label + " " + (total ?? "unknown") + qualifier + (recent ? ", 24-hour view" : "") + (peers ? ", " + peers + " linked" : ""),
        style: {...button, ...WRAP, textAlign: "left", display: "flex", flexFlow: vertical ? "column" : "row", gap: 5,
          alignItems: vertical ? "start" : "center", justifyContent: "space-between", border: outline,
          color: ink, background: current ? "var(--color-muted)" : "var(--color-card)",
          padding: condensed && vertical ? "0.4rem 0.35rem" : "0.4rem 0.6rem",
          boxShadow: current ? "inset 0 -3px " + accent : undefined, flex: 1}},
        h("span", {style: {...small, color: current ? "inherit" : small.color}}, label,
          worker ? null : h("span", {style: {display: vertical ? "block" : "inline", whiteSpace: "nowrap"}},
            vertical ? scope : " · " + scope)),
        h("span", {style: {...WRAP, display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap"}},
          h("span", {style: small}, worker && !running ? qualifier.trim() : h("strong", {style: {...figures, color: ink, fontSize: worker ? "1rem" : "1.2rem"}}, total ?? "—"), worker && !running ? null : qualifier),
          peers ? h("span", {style: small}, peers, " linked") : null));
    };
    const connector = (key, index) => {
      const hop = connections.find((c) => c.source === key);
      if (!hop) return null;
      const pressed = edge?.source === key;
      const metric = hop.samples?.length ? hop : (hop.secondary || hop);
      const tooltip = routeName(hop) + " · " + metric.label + (metric.median_minutes != null ? " · median " + minutes(metric.median_minutes) : "");
      return h("button", {type: "button", onClick: () => inspect(pressed ? null : key), key: key + "-link",
        "aria-pressed": pressed, "aria-label": "Inspect " + routeName(hop), title: tooltip,
        style: {...button, padding: 0, display: "grid", placeItems: "center", fontSize: "1.125rem", fontWeight: 600,
          color: pressed ? ink : small.color, background: pressed ? "var(--color-muted)" : "transparent",
          alignSelf: "center", gridColumn: stacked ? 1 : 2 * index + 2,
          gridRow: stacked ? index + 1 + " / span 2" : 1}},
        h("span", {"data-flow-link": key, "aria-hidden": true, style: {display: "grid", placeItems: "center",
          width: 30, height: 30, borderRadius: "50%", border: pressed ? "1px solid currentColor" : border,
          color: pressed ? accent : "inherit", background: "var(--color-card)"}}, stacked ? "↓" : "→"));
    };
    return h("div", {ref: root, role: "group", "aria-label": "Delivery flow", style: {display: "grid", gap: 6, minWidth: 0}},
      h("div", {style: {display: "grid", gridTemplateColumns: columns, gap: stacked ? 4 : 0}},
        stages.flatMap((entry, index) => [
          h("div", {key: entry[0], style: {display: "flex", minWidth: 0,
            gridColumn: stacked ? 2 : 2 * index + 1, gridRow: stacked ? index + 1 : 1}}, pill(entry)),
          index < stages.length - 1 ? connector(entry[0], index) : null])),
      h("div", {style: {display: "grid", gridTemplateColumns: width < 348 ? "1fr" : "1fr 1fr", gap: 6}}, workers.map(pill)));
  }

  function Upcoming({rows, visible = []}) {
    const due = rows.filter((row) => row.eta && Date.parse(row.eta) > Date.now() &&
      !visible.some((item) => item.eta === row.eta && (row.value.split(",")[0] === item.id ||
        (item.repo && item.pr && row.label === shortName(item.repo) + " #" + item.pr)))).slice(0, 3);
    return due.length ? h("section", {"aria-label": "Upcoming", style: CARD},
      h(Head, {title: "Upcoming"}), h(NextTable, {rows: due})) : null;
  }

  function Factory({flow, trends, connections = [], next = []}) {
    const go = useGo();
    const board = React.useRef(null);
    const [width, resize] = React.useState(800);
    const [chart, switchChart] = React.useState("rcs");
    React.useLayoutEffect(() => {
      const node = board.current;
      if (!node || typeof ResizeObserver === "undefined") return;
      const measure = () => resize(node.clientWidth);
      measure();
      const observer = new ResizeObserver(measure);
      observer.observe(node);
      return () => observer.disconnect();
    }, []);
    const narrow = width < 720;
    const [selected, select] = React.useState("rcs");
    const [inspected, inspect] = React.useState(null);
    const edge = connections.find((c) => c.source === inspected);
    const [query, search] = React.useState("");
    const [expanded, expand] = React.useState(false);
    const [focus, choose] = React.useState(null);
    const destination = React.useRef(null);
    const following = React.useRef(false);
    React.useLayoutEffect(() => {
      if (following.current) destination.current?.focus();
      following.current = false;
    }, [selected, focus]);
    const stage = flow[selected] || {};
    const active = (stage.items || []).find((item) => keyOf(item) === focus);
    const all = stagesAndAgents;
    const blocked = (flow.prs?.items || []).filter((item) => item.action);
    const items = stage.items || [];
    const ordered = selected === "prs" ? [...blocked, ...items.filter((item) => !item.action)] : items;
    const matches = ordered.filter((item) => [...Object.values(item), ...(item.jobs || []).map((j) => j.name)]
      .join(" ").toLowerCase().includes(query.trim().toLowerCase()));
    const show = (name, id = null) => { inspect(null); select(name); search(""); expand(false); choose(id); };
    const follow = (name, item) => { following.current = true; show(name, keyOf(item)); expand(true); };
    const visible = expanded ? matches : matches.slice(0, 3);
    return h(React.Fragment, null, h("section", {ref: board, "aria-label": "Pipeline", style: {...CARD, ...WRAP, display: "grid", gap: "0.875rem"}},
      h("div", {style: {display: "flex", alignItems: "baseline", flexWrap: "wrap", gap: "0.5rem", justifyContent: "space-between"}},
        h("h2", {style: {margin: 0, fontSize: "1.15rem", fontWeight: 650}}, "Pipeline"),
        blocked.length ? h("button", {type: "button", onClick: () => follow("prs", blocked[0]), style: {
          ...button, ...small, padding: "0 0.625rem", border, fontWeight: 600, color: ink}},
          h("span", {"aria-hidden": true, style: {color: "var(--color-warn)"}}, "● "), blocked.length,
          blocked.length === 1 ? " PR action" : " PR actions", " →") : null),
      narrow ? h("div", {role: "group", "aria-label": "History", style: {display: "flex", gap: 4}},
        (trends || []).map((trend) => h("button", {type: "button", key: trend.key, onClick: () => switchChart(trend.key),
          "aria-pressed": chart === trend.key, title: trend.label, style: {...button, ...WRAP, fontSize: "0.8rem",
            flex: 1, border, background: chart === trend.key ? "var(--color-muted)" : "transparent"}},
          {rcs: "RCs per hour", releases: "Stable releases per hour", bugs: "Bugs"}[trend.key], " ", h("strong", null, trend.values.at(-1) ?? "—")))) : null,
      h("div", {style: {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(14rem, 100%), 1fr))", gap: "0.625rem"}},
        (trends || []).filter((trend) => !narrow || trend.key === chart).map((trend) => h(Trend, {key: trend.key, trend}))),
      h("div", {style: {...small, display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 6}},
        h("strong", {style: {color: ink}}, "Workflow"),
        h("span", null, "Select an arrow for timings")),
      h(FlowBar, {flow, selected, active: edge ? null : active, show, connections, edge, inspect, width}),
      edge ? h(Connection, {edge, key: edge.source, show, flow, follow}) : h(React.Fragment, null,
      h("div", {style: {display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap"}},
        h("div", {style: {...WRAP, flex: "1 1 11rem"}}, h("strong", null, all.find(([key]) => key === selected)[1]),
          h("div", {role: "status", style: small}, query ? matches.length + " matching items" :
            selected === "beads" && stage.features != null ? stage.features + " open features · Showing active work" : stage.note || "No details reported")),
        stage.items?.length > 3 || query ? h("input", {type: "search", placeholder: "Filter work", "aria-label": "Filter work",
          value: query, onChange: (event) => { search(event.target.value); choose(null); expand(false); },
          style: {...button, ...WRAP, cursor: "text", border, padding: "0.5rem 0.75rem", width: "min(14rem, 100%)"}}) : null),
      h("div", {style: {minWidth: 0}}, visible.map((item) => {
        const picked = item === active;
        const prUrl = item.pr && item.repo ? "https://github.com/" + item.repo + "/pull/" + item.pr : "";
        const evidence = item.action === "Fix failing checks" ? prUrl + "/checks" : prUrl;
        const links = picked ? all.flatMap(([key, label]) => key === selected ? [] :
          (flow[key]?.items || []).filter((peer) => related(item, peer)).map((peer) => [key, label, peer])) : [];
        const path = [item.repo && shortName(item.repo), item.bead && item.bead !== item.id && item.bead, item.branch && item.branch !== item.id && (!item.target || picked) && item.branch,
          item.pr && item.id !== "#" + item.pr && "PR #" + item.pr, item.parent && "From " + item.parent, item.seen && "Reported " + item.seen.slice(11, 16) + " UTC", item.agent && item.agent !== item.id && item.agent].filter(Boolean).join(" · ");
        const eta = item.eta && Date.parse(item.eta) > Date.now() ? item.timing + " ≈ " + utcStamp(item.eta) : "";
        const timing = !eta && (item.eta ? "Estimate elapsed" : item.timing !== item.state && item.timing);
        return h("div", {key: keyOf(item), style: {borderTop: border}},
          h("button", {type: "button", ref: picked ? destination : undefined, "aria-expanded": picked, onClick: () => choose(picked ? null : keyOf(item)),
            style: {...button, ...WRAP, display: "flex", alignItems: "center", gap: 10, textAlign: "left", width: "100%", padding: "0.5rem 0"}},
            h("span", {"aria-hidden": true, style: small}, picked ? "▾" : "▸"),
            h("span", {style: {...WRAP, flex: 1}}, h("strong", null, item.id), item.title && !item.target && !item.id.endsWith("/" + item.title) ? " · " + item.title : null,
              path ? h("span", {style: {...small, display: "block"}}, path) : null,
              eta ? h("time", {dateTime: item.eta, style: {...small, display: "block", color: ink}}, eta) : null),
            item.state || item.action || item.jobs?.length ? h("span", {style: {...small, maxWidth: "38%", overflowWrap: "anywhere",
              fontWeight: item.action ? 600 : 400, color: item.action ? ink : small.color}},
              item.action || (item.jobs?.length ? item.jobs.length + (item.jobs.length === 1 ? " job running" : " jobs running") : item.state)) : null),
          picked ? h("div", {style: {...small, padding: "0 0 0.625rem 1.25rem", display: "flex", gap: 6, flexWrap: "wrap"}},
            item.queued_at || timing ? h("div", {style: {width: "100%"}},
              [item.queued_at && "Queued " + utcStamp(item.queued_at), timing].filter(Boolean).join(" · ")) : null,
            item.timing_detail ? h("div", {style: {...small, width: "100%"}}, item.timing_detail) : null,
            prUrl ? h("a", {href: evidence, style: {...button, ...WRAP, display: "inline-flex", alignItems: "center", border, padding: "0.25rem 0.5rem"},
              onClick: (event) => { event.preventDefault(); go(evidence); }},
              evidence === prUrl ? "Open PR #" : "Checks for #", item.pr, " ↗") : null,
            item.merged_prs?.length ? h("div", {style: {width: "100%", ...WRAP}}, "Merged · ", item.merged_prs.map((pr) => {
              const [repo, number] = pr.split("#");
              const url = "https://github.com/" + repo + "/pull/" + number;
              return h("a", {key: pr, href: url, style: {...small, marginRight: 8, textDecoration: "underline"},
                onClick: (e) => { e.preventDefault(); go(url); }}, shortName(repo), " #", number);
            })) : null,
            item.jobs?.length ? h("ul", {style: {width: "100%", margin: 0, padding: 0}}, item.jobs.map((job, index) =>
              h("li", {key: index, style: {display: "flex", justifyContent: "space-between", gap: 8}}, job.name,
                job.minutes != null ? h("span", {style: figures}, job.minutes, " min") : null))) : null,
            links.length ? links.map(([key, label, peer]) => h("button", {type: "button", key: key + keyOf(peer),
              onClick: () => follow(key, peer), style: {...button, ...WRAP, border, padding: "0.25rem 0.5rem"}},
              item.previous_rc === peer.id ? "Last RC" : peer.previous_rc === item.id ? "Stable" : label, " · ", peer.id)) : item.jobs?.length || item.merged_prs?.length || prUrl || item.timing_detail ? null : "No recorded links to other stages") : null);
      }), !matches.length ? h("p", {style: {...small, margin: 0}}, query ? "No matching work" :
        stage.count === 0 ? "Nothing in this stage" : "No item details available") : null,
      matches.length > 3 ? h("button", {type: "button", "aria-expanded": expanded, onClick: () => { expand(!expanded); choose(null); },
        style: {...button, fontWeight: 600, fontSize: "0.875rem"}}, expanded ? "Show fewer" : "Show all " + matches.length) : null))),
      h(Upcoming, {rows: next, visible: edge ? [] : visible}));
  }

  function OverviewBody({page}) {
    const v = page.verdict;
    return h(React.Fragment, null,
      h("div", {style: {...WRAP, display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.375rem 0.75rem"}},
        h("p", {role: "status", style: {...WRAP, flex: "1 1 16rem", margin: 0}},
          ["bad", "warn"].includes(v.tone) ? h(Tone, {tone: v.tone}) : null, " ", v.sentence),
        h(Chips, {sources: page.sources}),
        v.details.map((d, i) => h("p", {key: i, style: {...WRAP, flexBasis: "100%", margin: 0}}, d))),
      page.flow ? h(Factory, {flow: page.flow, trends: page.trends, connections: page.connections, next: page.next})
        : h(Upcoming, {rows: page.next}),
      h("section", {"aria-label": "Delivery", style: CARD},
        h(More, {label: "Delivery by product"}, h(Delivery, {rows: page.delivery}))),
      h("section", {"aria-label": "Recent deployments", style: CARD}, h(Head, {title: "Recent deployments", to: BASE + "machines?part=deployments"}),
        h(EventList, {events: page.events.slice(0, 3)})));
  }

  function EventsBody({page}) {
    const events = page.events;
    return h("section", {"aria-label": "Deployments", style: CARD},
      h(Head, {title: "Deployments"}, h("span", {style: MUTED}, events.length + " most recent")),
      h(Chips, {sources: page.sources}),
      h(EventList, {events: events.slice(0, 8)}),
      events.length > 8 ? h(More, {label: (events.length - 8) + " earlier deployments"}, h(EventList, {events: events.slice(8)})) : null);
  }

  function ControlBody({page}) {
    const hostPart = (offer) => page.parts.find((part) => part.label === "Runner " + offer.host);
    const parts = page.parts.filter((part) => part.label !== "Readings" && !page.offers.some((offer) => hostPart(offer) === part));
    return h(React.Fragment, null,
      h("section", {"aria-label": "VMs offered", style: CARD},
        h(Head, {title: "VMs offered", to: BASE + "machines"},
          h(Info, {title: "VMs offered"}, "Offered slots include running jobs. A gate can prevent starting new VMs.")),
        h("p", {role: "status", style: {...WRAP, margin: "0.25rem 0 0.5rem", fontWeight: 600}}, page.consequence),
        page.offers.map((offer) => {
          const part = hostPart(offer);
          const note = [offer.note, part?.detail].filter(Boolean).join(" · ");
          const counts = [known(offer.free) ? offer.free + " free" : "Free unknown",
            known(offer.busy) ? offer.busy + " busy" : "", known(offer.offered) ? offer.offered + " offered" : ""];
          return h("div", {key: offer.host, style: {display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.25rem 0.75rem",
            padding: "0.5rem 0", borderTop: border}},
            h("strong", {style: {flex: "1 1 4rem"}}, offer.host),
            h("span", {style: {...WRAP, ...small, color: offer.tone === "neutral" ? ink : TONES[offer.tone].color}},
              counts.filter(Boolean).join(" · ")),
            note ? h("span", {style: {...WRAP, ...MUTED, flexBasis: "100%", color: part?.tone === "warn" ? TONES.warn.color : MUTED.color}}, note) : null);
        })),
      h(Section, {section: {title: "Coordination", rows: parts}}),
      h(Chips, {sources: page.sources}));
  }

  // One line per host: a colour and a dash pattern, so no line depends on colour alone.
  const LINES = [["var(--color-series-2, #2a78a8)", ""], ["var(--color-series-3, #b07c10)", "7 3"],
    ["var(--color-series-4, #6a4fa3)", "2 3"], ["var(--color-series-1, #a64028)", "9 3 2 3"], ["var(--color-series-5, #1f9a5c)", "1 4"]];
  const lineOf = (index) => LINES[index % LINES.length];
  const PLOT = {height: 148, left: 46, right: 8, top: 18, bottom: 20};
  const quantity = (value, unit) => unit === "ms" && value >= 1000 ? `${(value / 1000).toFixed(2)} s`
    : `${value.toFixed(value >= 100 ? 0 : value >= 10 || unit === "ms" ? 1 : 2)} ${unit}`;
  // The next round number above the largest value: 1, 2, 2.5 or 5 times a power of ten.
  const roundUp = (value) => {
    const unit = 10 ** Math.floor(Math.log10(value));
    return [1, 2, 2.5, 5, 10].map((n) => n * unit).find((n) => n >= value);
  };
  const tickText = (value, unit) => unit === "ms" && value >= 1000 ? `${value / 1000} s` : `${+value.toPrecision(3)} ${unit}`;

  function LineSample({index}) {
    const [color, dash] = lineOf(index);
    return h("svg", {width: 26, height: 10, viewBox: "0 0 26 10", "aria-hidden": "true", style: {flex: "0 0 auto"}},
      h("line", {x1: 1, x2: 25, y1: 5, y2: 5, stroke: color, strokeWidth: 2.5, strokeDasharray: dash || undefined}));
  }

  // The drawing alone; PerformanceCard around it holds the selection. A null point breaks the line: nothing is bridged.
  function Plot({view, unit, releases, start, end, width, picked}) {
    const {height, left, right, top, bottom} = PLOT;
    const points = view.lines.flatMap((line) => line.points.filter((p) => known(p.value)));
    const calm = points.filter((p) => !p.high_load);
    // Samples at high load may leave the scale (drawn at its top edge): one spike must not flatten every other line.
    const peak = roundUp(Math.max(...(calm.length ? calm : points).map((p) => p.value), 0.01) * 1.05);
    const x = (at) => left + ((at - start) / (end - start)) * (width - left - right);
    const y = (value) => top + (1 - Math.min(1, value / peak)) * (height - top - bottom);
    const floor = height - bottom;
    const label = {fontSize: 11, fill: "var(--color-muted-foreground)"};
    const day = (at) => new Date(at).toISOString();
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const tick = (at) => view.hours <= 24 ? day(at).slice(11, 16) : `${months[+day(at).slice(5, 7) - 1]} ${+day(at).slice(8, 10)}`;
    let free = width + 6;  // version labels from the newest back, each only where it does not touch the next one
    const marks = releases.filter((r) => Date.parse(r.at) > start && Date.parse(r.at) <= end).reverse().map((release) => {
      const at = x(Date.parse(release.at)), wide = release.version.length * 6.2;
      const from = Math.min(at - wide / 2, width - wide - 2);
      const fits = from > left && from + wide + 6 < free;
      if (fits) free = from;
      return h("g", {key: release.version + release.at, "data-release": release.version},
        h("line", {x1: at, x2: at, y1: top - 3, y2: floor, stroke: "var(--color-muted-foreground)", strokeWidth: 1, strokeDasharray: "1 3"}),
        fits ? h("text", {x: from, y: 11, ...label}, release.version) : null);
    });
    return h("svg", {width, height, viewBox: `0 0 ${width} ${height}`, "aria-hidden": "true", style: {display: "block"}},
      [0, 0.5, 1].map((part) => h("g", {key: part},
        h("line", {x1: left, x2: width - right, y1: y(peak * part), y2: y(peak * part), stroke: "var(--color-border)", strokeWidth: 1}),
        h("text", {x: left - 5, y: y(peak * part) + 4, textAnchor: "end", ...label}, part ? tickText(peak * part, unit) : "0"))),
      [0, 0.5, 1].map((part) => h("text", {key: "t" + part, x: left + part * (width - left - right), y: height - 5,
        textAnchor: part === 0 ? "start" : part === 1 ? "end" : "middle", ...label}, tick(start + part * (end - start)))),
      marks,
      picked == null ? null : h("line", {x1: x(picked), x2: x(picked), y1: top, y2: floor, stroke: "var(--color-foreground)", strokeWidth: 1}),
      view.lines.map((line, index) => {
        const [color, dash] = lineOf(index);
        let path = "", open = false;
        const dots = [];
        line.points.forEach((p, i) => {
          if (!known(p.value)) { open = false; return; }
          const at = [x(Date.parse(p.at)), y(p.value)];
          path += `${open ? "L" : "M"}${at[0].toFixed(1)} ${at[1].toFixed(1)}`;
          const alone = !open && !known(line.points[i + 1]?.value);
          open = true;
          // A dot closes the line on both sides of a gap, so a gap never looks like one more dash.
          const edge = (i > 0 && !known(line.points[i - 1].value)) || (i + 1 < line.points.length && !known(line.points[i + 1].value));
          if (p.high_load || alone || edge) dots.push(h("circle", {key: i, cx: at[0], cy: at[1], r: p.high_load ? 3 : 2.25, strokeWidth: 1.5, stroke: color,
            fill: p.high_load ? "var(--color-card)" : color, "data-high-load": p.high_load || undefined}));
        });
        return h("g", {key: line.host, "data-line": line.host},
          h("path", {d: path, fill: "none", stroke: color, strokeWidth: 2, strokeDasharray: dash || undefined, strokeLinejoin: "round"}), dots);
      }));
  }

  function PerformanceCard({metric, range, releases, until}) {
    const frame = React.useRef(null);
    const [width, resize] = React.useState(320);
    const [picked, pick] = React.useState(null);
    React.useLayoutEffect(() => {
      const node = frame.current;
      if (!node || typeof ResizeObserver === "undefined") return undefined;
      const measure = () => resize(node.clientWidth || 320);
      measure();
      const watch = new ResizeObserver(measure);
      watch.observe(node);
      return () => watch.disconnect();
    }, []);
    const view = metric.ranges.find((r) => r.label === range) || metric.ranges[0];
    const end = Date.parse(until), start = end - view.hours * 3600e3;
    const times = [...new Set(view.lines.flatMap((l) => l.points.filter((p) => known(p.value)).map((p) => Date.parse(p.at))))].sort((a, b) => a - b);
    const enough = times.length > 0;
    const at = picked !== null && times.includes(picked) ? picked : null;
    const reach = (end - start) / 200;
    const pointAt = (line) => line.points.filter((p) => known(p.value) && Math.abs(Date.parse(p.at) - at) <= reach)[0];
    const nearest = (event) => {
      const box = event.currentTarget.getBoundingClientRect();
      const wanted = start + ((event.clientX - box.left - PLOT.left) / (box.width - PLOT.left - PLOT.right)) * (end - start);
      pick(times.reduce((best, t) => Math.abs(t - wanted) < Math.abs(best - wanted) ? t : best, times[0]));
    };
    const move = (event) => {
      const i = at === null ? times.length - 1 : times.indexOf(at);
      const to = {ArrowLeft: i - 1, ArrowDown: i - 1, ArrowRight: i + 1, ArrowUp: i + 1, Home: 0, End: times.length - 1}[event.key];
      if (typeof to === "number") { event.preventDefault(); pick(times[Math.max(0, Math.min(times.length - 1, to))]); }
      else if (event.key === "Escape") pick(null);
    };
    const rows = metric.now.map((now, index) => {
      const line = view.lines[index], point = at === null ? null : pointAt(line);
      if (at !== null) return {now, value: point ? quantity(point.value, metric.unit) : "no sample", note: point?.high_load ? "at high load" : now.change || now.note ? "\u00a0" : "", quiet: !point};
      const few = line.points.length ? "" : `not enough data for a line (${line.samples} of 3 samples)`;
      return {now, value: now.text, note: [now.note, few].filter(Boolean).join(" \u00b7 "), quiet: !known(now.value), change: now.change};
    });
    const words = rows.map((r) => `${r.now.host} ${r.value}${r.note ? " " + r.note : ""}`).join(", ");
    return h("section", {"aria-label": metric.label, style: {...CARD, minWidth: 0}},
      h("div", {style: {display: "flex", alignItems: "center", gap: 6}},
        h("h3", {style: {...WRAP, fontWeight: 600, margin: 0, flex: 1}}, metric.label), h(Info, {title: metric.label}, metric.definition)),
      h("div", {ref: frame, style: {minWidth: 0, minHeight: PLOT.height}}, enough
        ? h("div", {role: "slider", tabIndex: 0, "aria-label": `${metric.label}, last ${view.label}`, "aria-valuemin": 0,
          "aria-valuemax": times.length - 1, "aria-valuenow": at === null ? times.length - 1 : times.indexOf(at),
          "aria-valuetext": `${at === null ? "Now" : utcStamp(at)}: ${words}`, onKeyDown: move, onPointerDown: nearest,
          onPointerMove: (e) => { if (e.pointerType === "mouse") nearest(e); }, onPointerLeave: (e) => { if (e.pointerType === "mouse") pick(null); },
          onBlur: () => pick(null), style: {cursor: "crosshair", touchAction: "pan-y"}},
          h(Plot, {view, unit: metric.unit, releases, start, end, width, picked: at}))
        : h("p", {style: {...MUTED, display: "grid", placeItems: "center", textAlign: "center", height: PLOT.height, margin: 0}},
          `Not enough data in ${view.label}: a line needs 3 samples of a host.`)),
      h("div", {style: {...small, marginTop: 2}}, at === null ? "Now" : `${utcStamp(at)}${view.hours > 24 ? ", median around it" : ""}`),
      h("div", {role: "list"}, rows.map((row, index) => h("div", {key: row.now.host, role: "listitem", style: {display: "flex", flexWrap: "wrap",
        alignItems: "center", gap: "0 0.5rem", padding: "0.25rem 0", borderTop: border}},
        h(LineSample, {index}), h("span", {style: {...WRAP, flex: "1 1 4rem"}}, row.now.host),
        h("strong", {style: {fontVariantNumeric: "tabular-nums", fontWeight: row.quiet ? 400 : 600, color: row.quiet ? MUTED.color : ink}}, row.value),
        row.note ? h("span", {style: {...WRAP, ...small, flexBasis: "100%"}}, row.note) : null,
        row.change ? h("span", {style: {...WRAP, ...small, flexBasis: "100%", color: row.now.tone === "neutral" ? small.color : TONES[row.now.tone].color}},
          row.now.tone === "neutral" ? null : h("span", {"aria-hidden": "true"}, row.now.tone === "warn" ? "\u25b2 " : "\u25bc "), row.change) : null))));
  }

  function PerformanceBody({page}) {
    const [range, setRange] = React.useState("7 d");
    const v = page.verdict;
    const labels = page.metrics[0]?.ranges.map((r) => r.label) || [];
    const hours = page.metrics[0]?.ranges.find((r) => r.label === range)?.hours || 0;
    const shown = page.releases.filter((r) => Date.parse(r.at) > Date.parse(page.until) - hours * 3600e3);
    return h(React.Fragment, null,
      h("div", {style: {...CARD, display: "flex", flexDirection: "column", gap: "0.375rem"}},
        h("p", {role: "status", style: {...WRAP, fontSize: "1.125rem", fontWeight: 600, margin: 0}}, h(Tone, {tone: v.tone}), " ", v.sentence),
        page.problem?.fix ? h("p", {style: {...WRAP, margin: 0}}, page.problem.fix) : null,
        v.details.map((line, i) => h("p", {key: i, style: {...WRAP, ...MUTED, margin: 0}}, line)),
        h(Chips, {sources: page.sources})),
      page.metrics.length ? h("section", {"aria-label": "Hosts and range", style: {...CARD, display: "grid", gap: "0.625rem"}},
        h("div", {role: "list", "aria-label": "Hosts", style: {display: "flex", flexWrap: "wrap", gap: "0.375rem 1.25rem"}},
          page.hosts.map((host, index) => h("span", {key: host.host, role: "listitem", style: {...WRAP, display: "inline-flex", alignItems: "center", gap: 6}},
            h(LineSample, {index}), h("strong", null, host.host),
            h("span", {style: small}, [host.version ? `hz ${host.version}` : "version unknown", {dev: "Dev", beta: "Beta", stable: "Stable"}[host.channel]].filter(Boolean).join(" \u00b7 "))))),
        h("div", {role: "group", "aria-label": "Range", style: {display: "flex", gap: 6}}, labels.map((label) => h("button", {key: label, type: "button",
          "aria-pressed": label === range, onClick: () => setRange(label), style: {...button, ...figures, letterSpacing: 0, padding: "0 1rem", border,
            fontWeight: label === range ? 600 : 400, background: label === range ? "var(--color-muted)" : "transparent"}}, label))),
        h("p", {style: {...WRAP, ...small, margin: 0}}, "Dotted verticals: a new version on a host. Hollow points: measured at high load, not compared. "
          + "Dots at a break: no sample between them. Lower is better. Times in UTC.")) : null,
      page.metrics.length ? h("div", {style: {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(19rem, 100%), 1fr))", gap: "0.75rem"}},
        page.metrics.map((metric) => h(PerformanceCard, {key: metric.key, metric, range, releases: page.releases, until: page.until}))) : null,
      shown.length ? h("section", {"aria-label": "Versions", style: CARD},
        h(More, {label: `New versions in ${range} (${shown.length})`}, h("div", {role: "list"}, [...shown].reverse().map((release) =>
          h(Row, {key: release.version + release.at, row: {label: release.version, value: release.hosts.join(", "), tone: "neutral", detail: `first sampled ${utcStamp(release.at)}`}}))))) : null);
  }

  // One bar per day from zero. A day without data is an empty column with a dot under it, never a zero; a day far above the
  // others is cut at the top edge and marked. Dashed: the target. Dotted: the day the process changed.
  const DAYS = {height: 64, base: 6};
  const STATUS = {met: "●", missed: "▲"};
  function DayBars({measure, marks}) {
    const [at, setAt] = React.useState(null);
    const {days, top, target_value: target} = measure;
    const changed = (day) => marks.filter((mark) => mark.day === day.day).map((mark) => mark.text);
    const say = (day) => day.text + changed(day).map((text) => `. Changed: ${text}`).join("");
    const last = days.length - 1, shown = at === null ? last : at;
    const plot = DAYS.height - DAYS.base;
    const move = (event) => {
      const to = {ArrowLeft: shown - 1, ArrowRight: shown + 1, Home: 0, End: last}[event.key];
      if (typeof to === "number") { event.preventDefault(); setAt(Math.max(0, Math.min(last, to))); }
      else if (event.key === "Escape") setAt(null);
    };
    return h("div", {style: {marginTop: "auto", paddingTop: "0.5rem"}},
      h("div", {style: {display: "flex", gap: "0.375rem"}},
        h("div", {"aria-hidden": "true", style: {display: "flex", flexDirection: "column", justifyContent: "space-between", alignItems: "flex-end",
          height: plot, lineHeight: 1, fontSize: "0.6875rem", minWidth: "2.75rem", color: MUTED.color, whiteSpace: "nowrap", ...figures, letterSpacing: 0}},
          h("span", null, measure.top_text), h("span", null, "0")),
        h("div", {role: "slider", tabIndex: 0, "aria-label": `${measure.name}, per day`, "aria-valuemin": 0, "aria-valuemax": last, "aria-valuenow": shown,
          "aria-valuetext": say(days[shown]), onKeyDown: move, onBlur: () => setAt(null), onMouseLeave: () => setAt(null),
          style: {position: "relative", flex: "1 1 auto", minWidth: 0, height: DAYS.height, display: "flex", gap: 2, cursor: "pointer"}},
          days.map((day, i) => {
            const cut = known(day.value) && day.value > top;
            const tall = known(day.value) ? Math.max(1.5, Math.min(1, day.value / top) * plot) : 0;
            return h("div", {key: day.day, title: say(day), onMouseEnter: () => setAt(i), onClick: () => setAt(i), "data-day": day.day, "data-gap": known(day.value) ? undefined : true,
              style: {position: "relative", flex: "1 1 0", minWidth: 0, height: DAYS.height, borderLeft: changed(day).length ? "1px dotted var(--color-foreground)" : "1px solid transparent"}},
              known(day.value) ? h("div", {style: {position: "absolute", left: 0, right: 0, bottom: DAYS.base, height: tall, borderRadius: "2px 2px 0 0",
                background: "var(--color-foreground)", opacity: i === shown ? 0.9 : 0.4,
                clipPath: cut ? "polygon(0 6px, 50% 0, 100% 6px, 100% 100%, 0 100%)" : undefined}})
                : h("div", {style: {position: "absolute", left: "50%", bottom: 0, width: 3, height: 3, marginLeft: -1.5, borderRadius: 2, background: MUTED.color}}));
          }),
          h("div", {"aria-hidden": "true", style: {position: "absolute", left: 0, right: 0, bottom: DAYS.base, borderTop: border}}),
          known(target) && target > 0 ? h("div", {"aria-hidden": "true", "data-target": target, style: {position: "absolute", left: 0, right: 0,
            bottom: DAYS.base + Math.min(1, target / top) * plot, borderTop: "1.5px dashed var(--color-foreground)", pointerEvents: "none"}}) : null)),
      h("p", {"aria-live": "polite", style: {...WRAP, ...small, margin: "0.125rem 0 0", minHeight: "1.25rem"}}, at === null ? days[last].text : say(days[at])));
  }

  function MeasureTile({measure, marks}) {
    const m = measure, tone = TONES[m.tone] || TONES.neutral;
    const line = [m.target ? `Target ${m.target}` : null, m.trend_text || null].filter(Boolean).join(" · ");
    const under = [m.window, m.slowest].filter(Boolean).join(" · ");
    const listed = m.cases.length + m.more_cases;
    return h("section", {"aria-label": m.name, style: {...CARD, minWidth: 0, display: "flex", flexDirection: "column"}},
      h("div", {style: {display: "flex", alignItems: "flex-start", gap: 6}},
        h("h4", {style: {...WRAP, fontWeight: 600, margin: 0, flex: 1}}, m.name), m.definition ? h(Info, {title: m.name}, m.definition) : null),
      h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "baseline", gap: "0 0.625rem"}},
        h("strong", {style: {fontSize: "1.5rem", lineHeight: 1.3, fontVariantNumeric: "tabular-nums", fontWeight: m.known ? 650 : 400, color: m.known ? ink : MUTED.color}}, m.text),
        h("span", {style: {color: tone.color, whiteSpace: "nowrap"}}, STATUS[m.status] || m.tone === "warn" ? h("span", {"aria-hidden": "true"}, `${STATUS[m.status] || "▲"} `) : null, m.status)),
      line ? h("p", {style: {...WRAP, margin: 0, fontSize: MUTED.fontSize}}, line) : null,
      under ? h("p", {style: {...WRAP, ...MUTED, margin: 0}}, under) : null,
      m.note ? h("p", {style: {...WRAP, ...MUTED, margin: "0.125rem 0 0"}}, m.note) : null,
      m.days.some((day) => known(day.value)) ? h(DayBars, {measure: m, marks}) : null,
      listed || m.next_step ? h(More, {label: !listed ? "Next step" : `${m.next_step ? "Next step and cases" : "Cases"} (${listed})`},
        m.next_step ? h("p", {style: {...WRAP, margin: "0 0 0.25rem"}}, m.next_step) : null,
        h("div", {role: "list"}, m.cases.map((item, i) => h(Row, {key: i, row: {label: item.label, value: item.value, detail: item.detail, href: item.href, tone: "neutral"}}))),
        m.more_cases ? h("p", {style: {...MUTED, margin: 0}}, `${m.more_cases} more in sm status --releases`) : null) : null);
  }

  // One bar: the parts of the way to a build in order; the longest is solid, the others are quiet. The list says the numbers.
  function TimeBar({parts}) {
    const timed = parts.filter((part) => part.minutes > 0);
    if (!timed.length) return null;
    const shade = (part) => part.longest ? "var(--color-foreground)" : "color-mix(in srgb, var(--color-foreground) 32%, transparent)";
    return h("section", {"aria-label": "Where the time of a build goes", style: CARD},
      h("div", {style: {display: "flex", alignItems: "flex-start", gap: 6}},
        h("h3", {style: {...WRAP, fontWeight: 600, margin: 0, flex: 1}}, "Where the time of a build goes"),
        h(Info, {title: "the parts"}, "Median minutes of each part over the last 7 days, in order. The first two are counted per pull request, the others per build, "
          + "so together they are not exactly the lead time.")),
      h("div", {role: "img", "aria-label": parts.map((part) => `${part.name} ${part.text}`).join(", "),
        style: {display: "flex", gap: 2, height: "1.5rem", margin: "0.5rem 0"}},
        timed.map((part) => h("div", {key: part.name, title: `${part.name}: ${part.text}`, style: {flex: `${part.minutes} 1 0`, minWidth: 2, borderRadius: 2, background: shade(part)}}))),
      h("div", {role: "list", style: {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(15rem, 100%), 1fr))", gap: "0.125rem 1.5rem"}},
        parts.map((part) => h("div", {key: part.name, role: "listitem", style: {display: "flex", gap: "0.5rem", alignItems: "baseline", minWidth: 0, fontWeight: part.longest ? 600 : 400}},
          h("span", {style: WRAP}, part.name), h("span", {style: {...WRAP, marginLeft: "auto", fontVariantNumeric: "tabular-nums"}}, part.text)))));
  }

  // What each version cost, newest first: this is the table people come for, so it is open and needs no chart.
  function TokenVersions({versions}) {
    const go = useGo(), first = 8;
    const cell = {...WRAP, fontVariantNumeric: "tabular-nums", textAlign: "right"};
    const grid = {display: "grid", gridTemplateColumns: "minmax(0, 1.5fr) minmax(0, 1fr) minmax(0, 1.2fr)", gap: "0 0.75rem", alignItems: "baseline"};
    const quiet = (text) => text === "no data" || text === "not known" ? MUTED.color : ink;
    const change = (v) => v.since ? h("p", {key: `since-${v.version}`, role: "note", style: {...WRAP, ...small, margin: 0, padding: "0.375rem 0", borderTop: "1px dotted var(--color-foreground)"}},
      h("span", {"aria-hidden": "true"}, "\u2191 "), v.since, ".") : null;
    const row = (v) => h(React.Fragment, {key: v.version}, change(v), h("div", {role: "row", style: {...grid, padding: "0.375rem 0", borderTop: border}},
      h("span", {role: "cell", style: WRAP}, v.href ? h("a", {href: v.href, onClick: (e) => { e.preventDefault(); go(v.href); }, style: {color: "inherit", fontWeight: 600}}, v.version) : h("strong", null, v.version),
        h("span", {style: {...small, display: "block"}}, `${v.kind} · ${v.changes}`)),
      h("span", {role: "cell", style: {...cell, color: quiet(v.cutting)}}, v.cutting),
      h("span", {role: "cell", style: {...cell, color: quiet(v.contents)}}, v.contents)));
    return h("section", {"aria-label": "Tokens per version", style: CARD},
      h("div", {style: {display: "flex", alignItems: "flex-start", gap: 6}},
        h("h4", {style: {...WRAP, fontWeight: 600, margin: 0, flex: 1}}, "Tokens per version"),
        h(Info, {title: "tokens per version"}, "Contents: the work on the pull requests in it, whenever it was done, as far as agents name them. "
          + "It is not known when they name fewer than half of its changes.")),
      h("p", {style: {...WRAP, ...MUTED, margin: "0 0 0.25rem"}}, "Cutting is all coordination between the version before and this one, work on the process itself included."),
      h("div", {role: "table", "aria-label": "Tokens per version"},
        h("div", {role: "row", style: {...grid, ...small, padding: "0.25rem 0"}}, h("span", {role: "columnheader"}, "Version"),
          h("span", {role: "columnheader", style: {textAlign: "right"}}, "Cutting"), h("span", {role: "columnheader", style: {textAlign: "right"}}, "Contents")),
        versions.slice(0, first).map(row)),
      versions.length > first ? h(More, {label: `${versions.length - first} older versions`}, h("div", {role: "table", "aria-label": "Older versions"}, versions.slice(first).map(row))) : null);
  }

  function TokenUse({tokens, marks}) {
    if (tokens.gap) return h("p", {style: {...WRAP, ...MUTED, margin: 0}}, `No data: ${tokens.gap}.`);
    const tile = (measure) => h(MeasureTile, {key: measure.key, measure, marks});
    return h(React.Fragment, null,
      h("div", {style: TILES}, tokens.headline.map(tile)),
      tokens.versions.length ? h(TokenVersions, {versions: tokens.versions}) : null,
      h("section", {"aria-label": "More on tokens", style: CARD},
        [tokens.split, tokens.unattributed].filter(Boolean).map((line, i) => h("p", {key: i, style: {...WRAP, ...MUTED, margin: 0}}, line)),
        tokens.measures.length ? h(More, {label: `More measures (${tokens.measures.length})`}, h("div", {style: TILES}, tokens.measures.map(tile))) : null,
        tokens.issues.length ? h(More, {label: `Most expensive issues of the week (${tokens.issues.length})`}, h("div", {role: "list"}, tokens.issues.map((issue) =>
          h(Row, {key: issue.label, row: {label: issue.label, value: issue.tokens, detail: issue.detail, tone: "neutral"}})))) : null,
        tokens.weights ? h(More, {label: "How tokens are counted"}, h("p", {style: {...WRAP, ...MUTED, margin: 0}},
          `Millions of tokens, ${tokens.weights}. From Claude Code's records on the Mac that runs sm: numbers only, never what was said. Other tools are not in them.`)) : null));
  }

  const TILES = {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(17rem, 100%), 1fr))", gap: "0.75rem"};
  function Measures({page}) {
    const go = useGo(), m = page.measures;
    const title = (text, more) => h("div", {style: {display: "flex", flexWrap: "wrap", alignItems: "baseline", gap: "0 0.75rem", marginTop: "0.25rem"}},
      h("h3", {style: {fontWeight: 600, fontSize: "1.125rem", margin: 0}}, text), more ? h("span", {style: {...WRAP, ...MUTED}}, more) : null);
    return h(React.Fragment, null,
      h("section", {"aria-label": "Channels", style: {...CARD, display: "grid", gap: "0.625rem"}},
        h("p", {role: "status", style: {...WRAP, fontWeight: 600, margin: 0}}, h(Tone, {tone: page.tone}), " ", page.headline),
        m.channels.length ? h("div", {role: "list", style: {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(7rem, 100%), 1fr))", gap: "0.625rem 1rem"}},
          h("div", {role: "listitem"}, h("div", {style: MUTED}, "Builds in the last hour"), h("strong", {style: {fontSize: "1.25rem"}}, m.builds_text)),
          m.channels.map((channel) => h("div", {key: channel.name, role: "listitem", style: WRAP},
            h("div", {style: MUTED}, channel.name),
            channel.href ? h("a", {href: channel.href, onClick: (e) => { e.preventDefault(); go(channel.href); }, style: {fontSize: "1.25rem", fontWeight: 650, color: "inherit"}}, channel.version)
              : h("span", {style: {fontSize: "1.25rem", color: channel.version ? undefined : MUTED.color}}, channel.version || "none yet"),
            channel.age || channel.note ? h("div", {style: MUTED}, [channel.age ? `${channel.age} old` : "", channel.note].filter(Boolean).join(" · ")) : null))) : null,
        m.problem?.fix ? h("p", {style: {...WRAP, margin: 0}}, m.problem.fix) : null,
        m.channels.length ? null : h("p", {style: {...WRAP, ...MUTED, margin: 0}}, m.verdict.sentence),
        h(Chips, {sources: [m.source]})),
      m.results.length ? title("Results", m.verdict.sentence) : null,
      m.verdict.details.map((line, i) => h("p", {key: i, style: {...WRAP, color: TONES.warn.color, margin: 0}}, line)),
      m.results.length ? h("div", {style: TILES}, m.results.map((measure) => h(MeasureTile, {key: measure.key, measure, marks: m.marks}))) : null,
      h(TimeBar, {parts: m.parts}),
      m.levers.length ? title("Levers", "what moves the results") : null,
      m.levers.length ? h("div", {style: TILES}, m.levers.map((measure) => h(MeasureTile, {key: measure.key, measure, marks: m.marks}))) : null,
      m.tokens ? title("Tokens", "approximate") : null,
      m.tokens ? h(TokenUse, {tokens: m.tokens, marks: m.marks}) : null,
      m.results.length ? h("p", {style: {...WRAP, ...MUTED, margin: 0}}, "Bars: one per day (Europe/Berlin). Dashed: the target. A dot instead of a bar: no data. "
        + "A pointed bar goes beyond the scale. Dotted: a change of the process.") : null,
      m.results.length ? title("Release now") : null);
  }

  function PageBody({page}) {
    return h(React.Fragment, null,
      page.measures ? h(Measures, {page}) : h("div", {style: {...CARD, display: "flex", flexDirection: "column", gap: "0.25rem"}},
        h("p", {role: "status", style: {...WRAP, fontSize: "1.125rem", fontWeight: 600, margin: 0}},
          h(Tone, {tone: page.tone}), " ", page.headline),
        page.summary ? h("p", {style: {...WRAP, ...MUTED, margin: 0}}, page.summary) : null,
        page.problem?.fix ? h("p", {style: {...WRAP, margin: 0}}, page.problem.fix) : null),
      page.next?.length ? h(Upcoming, {rows: page.next}) : null,
      page.runners ? h("section", {"aria-label": "Hosts", style: CARD},
        h(Head, {title: "Hosts, VMs and the last 24 h"}, h(Info, {title: "Hosts"}, h(Legend, {caption: page.runners.caption}),
          "Chart, per quarter hour: grey is the slots open for a job, light green VMs up, dark green VMs in a job; "
          + "the line is the host's CPU busy (0 to 100 %), the strip under it its memory pressure (amber warn, red critical; height: share of the quarter hour).")),
        h(Runners, {glance: page.runners, detail: true, end: Date.parse(page.read_at) || Date.now()})) : null,
      page.chart ? h(Chart, {chart: page.chart}) : null,
      page.sections.filter((section) => !(page.runners?.hosts.length && section.title === "VMs"))
        .map((section) => h(Section, {key: section.title, section})),
      page.delivery?.length ? h("section", {"aria-label": "Delivery", style: CARD}, h(More, {label: "Delivery by product"}, h(Delivery, {rows: page.delivery}))) : null,
      page.tiles?.length ? h(Galleries, {tiles: page.tiles}) : null);
  }

  // Four former tabs on one page; an old address opens at its part.
  function MachinesBody({page, part}) {
    const parts = React.useRef({});
    React.useEffect(() => { if (part) parts.current[part]?.scrollIntoView?.({block: "start"}); }, [part]);
    const heading = (name, text) => h("h3", {ref: (node) => { parts.current[name] = node; }, style: {fontWeight: 600, fontSize: "1.125rem", margin: "0.5rem 0 0", scrollMarginTop: "0.5rem"}}, text);
    return h(React.Fragment, null, h(PageBody, {page: page.runners}),
      heading("coordination", "Coordination"), h(ControlBody, {page: page.fleet}),
      heading("performance", "How fast hz answers"), h(PerformanceBody, {page: page.performance}),
      heading("deployments", "What went live"), h(EventsBody, {page: {events: page.events, sources: page.event_sources}}));
  }

  // No flow: say why and what to do; an sm that cannot tell it yet still gets the older Overview below.
  function NoFlow({page}) {
    return h(React.Fragment, null, h("section", {"aria-label": "The flow", style: {...CARD, display: "grid", gap: "0.25rem"}},
      h("p", {role: "status", style: {...WRAP, fontSize: "1.125rem", fontWeight: 600, margin: 0}}, page.problem?.message || "sm sent no flow yet."),
      page.overview ? h("p", {style: {...WRAP, margin: 0}}, "So this page cannot know yet where each change stands, how long a step takes and who works on what. "
        + "It shows no times in their place; below is what this sm does report.") : null,
      page.problem?.fix ? h("p", {style: {...WRAP, ...MUTED, margin: 0}}, page.problem.fix) : null),
      page.overview ? h(OverviewBody, {page: page.overview}) : null);
  }

  return function SmPage({data, loading, flowing, visible = true}) {
    const location = useLocation();
    const tab = location.pathname.slice(BASE.length).split("/")[0] || "flow";
    const title = (TABS.find(([name]) => name === tab) || [tab, "Steuermaschine"])[1];
    const top = React.useRef(null);
    // The app keeps its scroll position across routes; a tab opens at its top, or at the part its address names.
    const part = new URLSearchParams(location.search).get("part");
    React.useEffect(() => { if (!part) top.current?.scrollIntoView?.({block: "start"}); }, [tab, part, location.search]);
    // A bookmark or a widget of the last minor still names an old slug: replace it in the history with its new tab.
    if (RENAMED[tab]) return h(sdk.router.Navigate, {to: BASE + RENAMED[tab] + (RENAMED[tab].includes("?") ? location.search.replace("?", "&") : location.search), replace: true});
    let body;
    if (!data) body = h("p", {role: "status", style: MUTED}, loading ? "Asking sm…" : "No answer from sm yet.");
    else if (tab === "flow") body = data.flow ? h(Flow, {page: data, visible}) : h(NoFlow, {page: data});
    else if (tab === "machines") body = data.runners ? h(MachinesBody, {page: data, part}) : null;
    else body = h(PageBody, {page: data});
    return h("section", {ref: top, "aria-label": `Steuermaschine: ${title}`,
      style: flowing ? {} : {display: "flex", flexDirection: "column", height: "100%", minHeight: 0}},
      h("div", {style: {padding: "0.75rem 0.75rem 0", display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.5rem"}},
        h("div", {style: {flex: "1 0 auto", maxWidth: "100%"}}, h(sdk.PaneTitle, null, "Steuermaschine")),
        data?.plugin_version ? h("span", {style: {...MUTED, whiteSpace: "nowrap"}, title: "Version of the heinzel-sm plugin"}, `v${data.plugin_version}`) : null,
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
