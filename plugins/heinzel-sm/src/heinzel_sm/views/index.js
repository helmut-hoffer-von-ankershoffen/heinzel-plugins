// The Steuermaschine pages: one route per tab (Overview, Releases, Queue, Activity, Runners, Events, Control Plane), each with its own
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
  ["runners", "Runners"], ["events", "Events"], ["control", "Control"],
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

  // Every tab is visible at any width: on a phone the bar wraps to a second line instead of scrolling tabs away.
  function Tabs({current}) {
    const navigate = useNavigate();
    return h("nav", {"aria-label": "Steuermaschine", style: {display: "flex", flexWrap: "wrap", gap: "0 0.125rem",
      padding: "0 0.5rem", minWidth: 0, borderBottom: "1px solid var(--color-border)"}},
      TABS.map(([name, label]) => {
        const isActive = name === current;
        return h("a", {key: name, href: BASE + name, "aria-current": isActive ? "page" : undefined,
          onClick: (event) => { event.preventDefault(); navigate(BASE + name); },
          style: {padding: "0.625rem 0.5rem", minHeight: "2.75rem", boxSizing: "border-box", whiteSpace: "nowrap",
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
      h("p", {style: {...WRAP, ...MUTED, margin: "0 0 0.5rem"}}, chart.summary),
      chart.series.map((series, index) => {
        const top = Math.max(1, ...series.values);
        const total = series.values.reduce((a, b) => a + b, 0);
        return h("figure", {key: series.name, style: {margin: "0 0 0.75rem"}},
          h("figcaption", {style: {display: "flex", justifyContent: "space-between", ...MUTED}},
            h("span", null, series.name), h("span", null, `${total} in ${series.values.length} days`)),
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
    return h("div", {role: "list", style: {display: "grid", gridTemplateColumns: "minmax(0, 6.5rem) 1fr auto", gap: "0.25rem 0.5rem",
      alignItems: "center", marginTop: "0.5rem", ...MUTED}},
      meters.map((m) => [
        h("span", {key: m.label + "l", role: "listitem", style: WRAP}, m.label),
        h("span", {key: m.label + "b", "aria-hidden": "true", style: {position: "relative", height: "0.5rem", background: "var(--color-muted)", borderRadius: 2}},
          h("span", {style: {display: "block", height: "100%", width: `${m.value === null ? 0 : (m.value / top) * 100}%`, background: FILL[m.tone], borderRadius: 2}}),
          m.target ? tick(m.target, "target", true) : null, m.stretch ? tick(m.stretch, "stretch", false) : null),
        h("span", {key: m.label + "v", style: {whiteSpace: m.target ? "normal" : "nowrap"}}, m.text)]));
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
    const tab = {acceleration: "releases", throughput: "releases", lead: "releases", quality: "activity"}[tile.key];
    return h("section", {"aria-label": tile.title, style: {...CARD, minWidth: 0, display: "flex", flexDirection: "column"}},
      h("div", {style: {display: "flex", alignItems: "center", gap: "0.375rem", flexWrap: "wrap"}},
        h("h3", {style: {fontWeight: 600, margin: 0, flex: "1 1 auto"}}, tile.title, " ",
          h("span", {"aria-live": "polite", style: {...MUTED, fontWeight: 400}}, view.slides[at]?.name)),
        h(Info, {title: tile.title}, tile.definition),
        h(Arrow, {to: BASE + tab, title: tile.title})),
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
    if (!points.length) return h("p", {style: {...MUTED, margin: "0.25rem 0 0"}}, "No history yet: this Mac or this sm does not report it.");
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
        h("span", null, clock(first)), h("span", null, clock(first + 43200e3)), h("span", null, "now")),
      h("div", {style: {display: "flex", flexWrap: "wrap", gap: "0.25rem 0.75rem", ...MUTED}},
        SERIES.map(([key, fill, opacity, label]) => swatch(key, label, {width: 10, height: 10, borderRadius: 2, background: fill, opacity})),
        cpu ? swatch("cpu", `Mac CPU busy, 0 to 100 %${cpuSource(bars)}`,
          {width: 14, height: 0, borderTop: "2px solid var(--color-foreground)"}) : null,
        pressure ? PRESSURE.map(([key, fill, opacity, label]) => swatch(key, label, {width: 10, height: 10, borderRadius: 2, background: fill, opacity})) : null),
      h("figcaption", {style: {...WRAP, ...MUTED}}, summary, load ? " " + load : null,
        host.hint ? h("span", {style: {display: "block", fontSize: "0.75rem", marginTop: "0.125rem"}}, host.hint) : null));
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
        h("div", {style: {display: "grid", gridTemplateColumns: "4.5rem minmax(0, 1fr)", gap: "0.375rem 0.5rem", marginTop: "0.25rem", alignItems: "start"}},
          h("span", {style: MUTED}, "cores"), host.cores.length ? h(Squares, {boxes: host.cores, size}) : h("span", {style: MUTED}, "size not reported"),
          h("span", {style: MUTED}, "memory"), h(Memory, {host})),
        detail ? h("div", {role: "list", "aria-label": `${host.name} VMs`}, host.vms.map((vm) => h("div", {key: vm.name, role: "listitem",
          style: {display: "flex", flexWrap: "wrap", gap: "0 0.5rem", paddingTop: "0.25rem"}},
          h("strong", {style: {flex: "0 0 3.5rem"}}, vm.name), h("span", {style: {...WRAP, flex: "1 1 10rem"}}, `${STATE_WORD[vm.state]}: ${vm.text}`),
          vm.detail ? h("span", {style: {...WRAP, ...MUTED, flexBasis: "100%", paddingLeft: "4rem"}}, vm.detail) : null))) : null,
        detail ? h(History, {host, end}) : null)));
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

  function clock(value) {
    return new Date(value).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", hour12: false});
  }

  // What is next, each with when: the clock time and how long from now.
  function NextTable({rows}) {
    const go = useGo();
    const when = (eta) => {
      if (!eta) return ["—", "no ETA"];
      const at = new Date(eta), left = Math.round((at - Date.now()) / 60000);
      const day = at.toDateString() === new Date().toDateString() ? "" : at.toLocaleDateString([], {weekday: "short"}) + " ";
      const rest = left < 1 ? "now" : left < 60 ? `in ${left} min` : `in ${Math.floor(left / 60)} h ${left % 60} min`;
      return [`≈ ${day}${clock(eta)}`, rest];
    };
    return h("table", {style: {width: "100%", borderCollapse: "collapse", textAlign: "left"}},
      h("thead", null, h("tr", {style: MUTED}, h("th", {scope: "col", style: {fontWeight: 400, width: "7rem"}}, "ETA"), h("th", {scope: "col", style: {fontWeight: 400}}, "What"))),
      h("tbody", null, rows.map((row, i) => { const [at, left] = when(row.eta); return h("tr", {key: i, style: {borderTop: "1px solid var(--color-border)", verticalAlign: "top"}},
        h("td", {style: {padding: "0.375rem 0.5rem 0.375rem 0"}}, h("div", {style: {fontWeight: 600, whiteSpace: "nowrap", ...(row.eta ? {} : MUTED)}}, at), h("div", {style: MUTED}, left)),
        h("td", {style: {...WRAP, padding: "0.375rem 0"}},
          h("a", {href: row.href, onClick: (e) => { e.preventDefault(); go(row.href); }, style: {color: "inherit", textDecoration: "none"}},
            h("strong", null, row.label), ` · ${row.value}`),
          row.detail ? h("div", {style: {...WRAP, ...MUTED, color: row.tone === "neutral" ? MUTED.color : TONES[row.tone].color}}, row.detail) : null)); })));
  }

  function OverviewBody({page}) {
    const v = page.verdict;
    return h(React.Fragment, null,
      h("div", {style: {...CARD, display: "flex", flexDirection: "column", gap: "0.375rem"}},
        h("p", {role: "status", style: {...WRAP, fontSize: "1.125rem", fontWeight: 600, margin: 0}}, h(Tone, {tone: v.tone}), " ", v.sentence),
        v.details.map((d, i) => h("p", {key: i, style: {...WRAP, ...MUTED, margin: 0}}, d)),
        h(Chips, {sources: page.sources})),
      h("section", {"aria-label": "Delivery", style: CARD}, h(Head, {title: "Delivery", to: BASE + "releases"}), h(Delivery, {rows: page.delivery})),
      h(Galleries, {tiles: page.tiles}),
      h("section", {"aria-label": "Next", style: CARD}, h(Head, {title: "Next"}), h(NextTable, {rows: page.next})),
      h("section", {"aria-label": "Events", style: CARD}, h(Head, {title: "Events", to: BASE + "events"}), h(EventList, {events: page.events.slice(0, 8)})),
      h("section", {"aria-label": "Runners", style: CARD}, h(Head, {title: "Runners", to: BASE + "runners"},
        h(Info, {title: "Runners"}, h(Legend, {caption: page.runners.caption}))), h(Runners, {glance: page.runners})));
  }

  function EventsBody({page}) {
    return h("section", {"aria-label": "Events", style: CARD}, h(Head, {title: "Events"}), h(EventList, {events: page.events}));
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
          h("strong", {style: {flex: "1 1 6rem"}}, offer.host),
          h("span", {style: {fontWeight: 650, fontSize: "1.25rem", whiteSpace: "nowrap"}},
            offer.offered === null ? "?" : `${offer.offered} of ${offer.most}`),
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
      page.runners ? h("section", {"aria-label": "Macs", style: CARD},
        h(Head, {title: "Macs, VMs and the last 24 h"}, h(Info, {title: "Macs"}, h(Legend, {caption: page.runners.caption}),
          "Chart, per quarter hour: grey is the slots open for a job, light green VMs up, dark green VMs in a job; "
          + "the line is the Mac's CPU busy (0 to 100 %), the strip under it its memory pressure (amber warn, red critical; height: share of the quarter hour).")),
        h(Runners, {glance: page.runners, detail: true, end: Date.parse(page.read_at) || Date.now()})) : null,
      page.next?.length ? h("section", {"aria-label": "Next", style: CARD}, h(Head, {title: "Next"}), h(NextTable, {rows: page.next})) : null,
      page.tiles?.length ? h(Galleries, {tiles: page.tiles}) : null,
      page.delivery?.length ? h("section", {"aria-label": "Delivery", style: CARD}, h(Head, {title: "Delivery"}), h(Delivery, {rows: page.delivery})) : null,
      page.chart ? h(Chart, {chart: page.chart}) : null,
      page.sections.filter((section) => !(page.runners?.hosts.length && section.title === "VMs"))
        .map((section) => h(Section, {key: section.title, section})));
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
