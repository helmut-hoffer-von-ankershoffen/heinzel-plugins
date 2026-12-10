// The Steuermaschine pages: one route per tab (Releases, Queue, Activity, Runners, Beads, Chat), each with its own
// source, and a tab bar drawn here with the SDK's router, so the tabs need nothing from Core beyond ABI 1.
// Every tab but Beads reads the same `Page` data (see _models.py). Beads reads `Beads` and writes only through the
// view's declared actions: `submit` makes the app ask first, showing the sm command, then refreshes this tab.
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
  ["runners", "Runners"], ["beads", "Beads"], ["chat", "Chat"],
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
const FIELD = {
  font: "inherit", color: "inherit", background: "var(--color-background, transparent)",
  border: "1px solid var(--color-border)", borderRadius: "0.5rem", padding: "0.5rem", minWidth: 0, width: "100%",
  boxSizing: "border-box", minHeight: "2.75rem",
};
const GRID = {display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(7.5rem, 1fr))", gap: "0.5rem"};
const PRIORITY_TONES = {0: "bad", 1: "warn"};
const PRIORITIES = ["0", "1", "2", "3"];
const BUG_BODY = (description, steps, expected, actual) =>
  `${description.trim()}\n\n## Steps to Reproduce\n\n${steps.trim()}\n\n## Expected\n\n${expected.trim()}\n\n## Actual\n\n${actual.trim()}`;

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

  function Footer({read_at, commands, writes}) {
    if (!commands.length) return null;
    return h("p", {style: {...WRAP, ...MUTED}},
      read_at ? `Read ${new Date(read_at).toLocaleString()} · ` : "",
      "From ", commands.join(", "), writes ? "; changes only after you confirm" : " (read only)");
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

  // Beads

  function Select({label, value, onChange, options}) {
    return h("label", {style: {display: "flex", flexDirection: "column", gap: "0.25rem", minWidth: 0}},
      h("span", {style: MUTED}, label),
      // WebKit draws a native select at its own small height; drawn plainly, it keeps the 44 px touch target.
      h("span", {style: {position: "relative", display: "block", minWidth: 0}},
        h("select", {value, onChange: (event) => onChange(event.target.value),
          style: {...FIELD, appearance: "none", WebkitAppearance: "none", paddingRight: "2rem"}},
          options.map(([v, text]) => h("option", {key: v, value: v}, text))),
        h("span", {"aria-hidden": "true", style: {position: "absolute", right: "0.75rem", top: "50%",
          transform: "translateY(-50%)", pointerEvents: "none", ...MUTED}}, "▾")));
  }

  function Text({label, value, onChange, multiline, required, hint}) {
    return h("label", {style: {display: "flex", flexDirection: "column", gap: "0.25rem", minWidth: 0}},
      h("span", {style: MUTED}, label, required ? " (required)" : ""),
      h(multiline ? "textarea" : "input", {value, required, "aria-label": label, rows: multiline ? 4 : undefined,
        onChange: (event) => onChange(event.target.value), style: FIELD}),
      hint ? h("span", {style: MUTED}, hint) : null);
  }

  function Result({result}) {
    if (!result) return null;
    return h("p", {role: "status", style: {...WRAP, margin: 0, color: result.ok ? "var(--color-ok)" : "var(--color-bad)"}},
      h("span", {"aria-hidden": "true"}, result.ok ? "● " : "■ "), result.message);
  }

  // `submit` asks the person first (the app's dialog shows the sm command); a cancel rejects with no change.
  function useWrite(submit) {
    const [busy, setBusy] = React.useState(false);
    const [result, setResult] = React.useState(null);
    async function write(action, values, done) {
      setBusy(true);
      setResult(null);
      try {
        const answer = await submit(action, values);
        setResult(answer && typeof answer === "object" ? answer : {ok: true, message: "Done."});
        if (answer?.ok !== false && done) done(answer);
      } catch (error) {
        setResult({ok: false, message: error?.message || "Not changed."});
      } finally {
        setBusy(false);
      }
    }
    return {busy, result, write};
  }

  function NewBead({data, submit, onClose}) {
    const [form, setForm] = React.useState({title: "", kind: "feature", priority: "2", size: "s", repo: "core",
      area: "", description: "", severity: "minor", steps: "", expected: "", actual: ""});
    const set = (name) => (value) => setForm({...form, [name]: value});
    const {busy, result, write} = useWrite(submit);
    const bug = form.kind === "bug";
    const ready = form.title.trim().length >= 12 && form.area.trim() && form.description.trim()
      && (!bug || (form.steps.trim() && form.expected.trim() && form.actual.trim()));
    function send(event) {
      event.preventDefault();
      if (!ready) return;
      const description = bug ? BUG_BODY(form.description, form.steps, form.expected, form.actual) : form.description.trim();
      void write("create", {title: form.title.trim(), kind: form.kind, priority: Number(form.priority), size: form.size,
        repo: form.repo, area: form.area.trim(), description, severity: bug ? form.severity : ""}, onClose);
    }
    const choices = (list) => list.map((c) => [c.value, c.label]);
    return h("form", {onSubmit: send, "aria-label": "New bead", style: {...CARD, display: "flex", flexDirection: "column", gap: "0.75rem"}},
      h("h3", {style: {fontWeight: 600, margin: 0}}, "New bead"),
      h(Text, {label: "Title", value: form.title, onChange: set("title"), required: true, hint: "12 to 110 characters"}),
      h("div", {style: GRID},
        h(Select, {label: "Type", value: form.kind, onChange: set("kind"), options: choices(data.kinds)}),
        h(Select, {label: "Priority", value: form.priority, onChange: set("priority"), options: PRIORITIES.map((p) => [p, `P${p}`])}),
        h(Select, {label: "Size", value: form.size, onChange: set("size"), options: choices(data.sizes)}),
        h(Select, {label: "Repo", value: form.repo, onChange: set("repo"), options: choices(data.repos)}),
        bug ? h(Select, {label: "Severity", value: form.severity, onChange: set("severity"), options: choices(data.severities)}) : null),
      h(Text, {label: "Area", value: form.area, onChange: set("area"), required: true, hint: "e.g. ui or ui,widget"}),
      h(Text, {label: "Description", value: form.description, onChange: set("description"), multiline: true, required: true}),
      bug ? h(Text, {label: "Steps to reproduce", value: form.steps, onChange: set("steps"), multiline: true, required: true}) : null,
      bug ? h(Text, {label: "Expected", value: form.expected, onChange: set("expected"), required: true}) : null,
      bug ? h(Text, {label: "Actual", value: form.actual, onChange: set("actual"), required: true}) : null,
      h(Result, {result}),
      h("div", {style: {display: "flex", gap: "0.5rem", flexWrap: "wrap"}},
        h(sdk.Button, {type: "submit", disabled: busy || !ready}, busy ? "Creating…" : "Create with sm work add"),
        h(sdk.Button, {type: "button", variant: "ghost", onClick: onClose}, "Cancel")));
  }

  function BeadActions({bead, submit}) {
    const [mode, setMode] = React.useState(null);
    const [text, setText] = React.useState("");
    const [priority, setPriority] = React.useState(String(bead.priority));
    const {busy, result, write} = useWrite(submit);
    const done = () => { setMode(null); setText(""); };
    function send(event) {
      event.preventDefault();
      if (!text.trim()) return;
      if (mode === "comment") void write("comment", {bead: bead.bead, text: text.trim()}, done);
      if (mode === "priority") void write("priority", {bead: bead.bead, priority: Number(priority), reason: text.trim()}, done);
      if (mode === "close") void write("close", {bead: bead.bead, reason: text.trim()}, done);
    }
    const priorityField = mode === "priority"
      ? h(Select, {label: "New priority", value: priority, onChange: setPriority, options: PRIORITIES.map((p) => [p, `P${p}`])})
      : null;
    const label = {comment: "Comment", priority: "Why this priority", close: "Reason for closing (the evidence)"};
    const open = bead.status !== "closed";
    return h("div", {style: {display: "flex", flexDirection: "column", gap: "0.5rem"}},
      h("div", {style: {display: "flex", gap: "0.5rem", flexWrap: "wrap"}},
        h(sdk.Button, {type: "button", variant: mode === "comment" ? "default" : "outline", onClick: () => setMode("comment")}, "Comment"),
        open ? h(sdk.Button, {type: "button", variant: mode === "priority" ? "default" : "outline", onClick: () => setMode("priority")}, "Priority") : null,
        open ? h(sdk.Button, {type: "button", variant: mode === "close" ? "default" : "outline", onClick: () => setMode("close")}, "Close") : null),
      mode ? h("form", {onSubmit: send, style: {display: "flex", flexDirection: "column", gap: "0.5rem"}},
        priorityField,
        h(Text, {label: label[mode], value: text, onChange: setText, multiline: true, required: true}),
        h("div", {style: {display: "flex", gap: "0.5rem", flexWrap: "wrap"}},
          h(sdk.Button, {type: "submit", disabled: busy || !text.trim()}, busy ? "Sending…" : "Send"),
          h(sdk.Button, {type: "button", variant: "ghost", onClick: done}, "Cancel"))) : null,
      h(Result, {result}));
  }

  function BeadDetail({bead, submit, onBack}) {
    const facts = [
      ["Priority", `P${bead.priority}`], ["Type", bead.kind], ["State", bead.status], ["Phase", bead.phase],
      ["Repo", bead.repo.join(", ")], ["Area", bead.area.join(", ")], ["Assignee", bead.assignee], ["Due", bead.due],
      ["Created", bead.created && new Date(bead.created).toLocaleString()],
    ].filter(([, value]) => value);
    return h(React.Fragment, null,
      h("div", null, h(sdk.Button, {type: "button", variant: "ghost", onClick: onBack}, "‹ All beads")),
      h("article", {"aria-label": bead.title, style: {...CARD, display: "flex", flexDirection: "column", gap: "0.5rem"}},
        h("p", {style: {...MUTED, margin: 0}}, bead.bead),
        h("h3", {style: {...WRAP, fontWeight: 600, fontSize: "1.125rem", margin: 0}}, bead.title),
        h("dl", {style: {display: "grid", gridTemplateColumns: "auto 1fr", gap: "0.25rem 0.75rem", margin: 0}},
          facts.flatMap(([name, value]) => [h("dt", {key: `${name}-t`, style: MUTED}, name),
            h("dd", {key: `${name}-d`, style: {...WRAP, margin: 0}}, value)])),
        bead.description ? h("p", {style: {...WRAP, whiteSpace: "pre-wrap", margin: 0}}, bead.description) : null,
        h(BeadActions, {bead, submit})),
      bead.notes.length ? h("section", {"aria-label": "Notes", style: CARD},
        h("h3", {style: {fontWeight: 600, margin: "0 0 0.25rem"}}, "Notes"),
        bead.notes.map((note, index) => h("p", {key: index, style: {...WRAP, margin: "0.5rem 0 0"}},
          note.at ? h("span", {style: MUTED}, `${new Date(note.at).toLocaleString()} · `) : null, note.text))) : null);
  }

  function BeadsBody({data, submit}) {
    const location = useLocation();
    const navigate = useNavigate();
    const params = new URLSearchParams(location.search);
    const chosen = params.get("bead");
    const [filter, setFilter] = React.useState({q: "", kind: "", priority: "", repo: "", status: "open"});
    const [adding, setAdding] = React.useState(false);
    const set = (name) => (value) => setFilter({...filter, [name]: value});
    const open = (id) => navigate(id ? `${BASE}beads?bead=${encodeURIComponent(id)}` : `${BASE}beads`);
    if (data.problem) return h(PageBody, {page: {title: "Beads", headline: data.problem.message, tone: "bad",
      problem: data.problem, sections: [], commands: ["sm work list all"], read_at: data.read_at}});
    const bead = chosen && data.beads.find((b) => b.bead === chosen);
    if (bead) return h(BeadDetail, {bead, submit, onBack: () => open(null)});
    const q = filter.q.trim().toLowerCase();
    const shown = data.beads.filter((b) =>
      (!q || `${b.bead} ${b.title} ${b.description}`.toLowerCase().includes(q))
      && (!filter.kind || b.kind === filter.kind)
      && (!filter.priority || String(b.priority) === filter.priority)
      && (!filter.repo || b.repo.includes(filter.repo))
      && (!filter.status || (filter.status === "open" ? b.status !== "closed" : b.status === filter.status)));
    const any = (list) => [["", "Any"], ...list];
    const states = [["open", "Not closed"], ["in_progress", "In progress"], ["blocked", "Blocked"], ["closed", "Closed"]];
    return h(React.Fragment, null,
      adding ? h(NewBead, {data, submit, onClose: () => setAdding(false)})
        : h("div", null, h(sdk.Button, {type: "button", onClick: () => setAdding(true)}, "New bead")),
      h("section", {"aria-label": "Filter beads", style: {...CARD, display: "flex", flexDirection: "column", gap: "0.5rem"}},
        h("label", {style: {display: "flex", flexDirection: "column", gap: "0.25rem"}},
          h("span", {style: MUTED}, "Search"),
          h("input", {type: "search", value: filter.q, onChange: (event) => set("q")(event.target.value),
            placeholder: "Title, id or text", style: FIELD})),
        data.complete ? h("div", {style: GRID},
          h(Select, {label: "Type", value: filter.kind, onChange: set("kind"), options: any(data.kinds.map((c) => [c.value, c.label]))}),
          h(Select, {label: "Priority", value: filter.priority, onChange: set("priority"), options: any(PRIORITIES.map((p) => [p, `P${p}`]))}),
          h(Select, {label: "Repo", value: filter.repo, onChange: set("repo"), options: any(data.repos.map((c) => [c.value, c.label]))}),
          h(Select, {label: "State", value: filter.status, onChange: set("status"), options: any(states)}))
          : h(Select, {label: "Priority", value: filter.priority, onChange: set("priority"), options: any(PRIORITIES.map((p) => [p, `P${p}`]))}),
        data.note ? h("p", {style: {...WRAP, ...MUTED, margin: 0}}, data.note) : null),
      h("section", {"aria-label": "Beads", style: CARD},
        h("h3", {style: {fontWeight: 600, margin: "0 0 0.25rem"}}, `${shown.length} of ${data.beads.length} beads`),
        shown.length ? h("div", {role: "list"}, shown.map((b) => h(Row, {key: b.bead, row: {
          label: `P${b.priority} · ${b.title}`,
          value: [b.kind, b.status, b.repo.join(", ")].filter(Boolean).join(" · ") || b.bead,
          detail: [b.bead, b.assignee && `@${b.assignee}`, b.due && `due ${b.due}`].filter(Boolean).join(" · "),
          tone: PRIORITY_TONES[b.priority] || "neutral",
          href: `${BASE}beads?bead=${encodeURIComponent(b.bead)}`}})))
          : h("p", {style: MUTED}, "No bead matches.")),
      h(Footer, {read_at: data.read_at, commands: ["sm work list all"], writes: true}));
  }

  return function SmPage({data, loading, flowing, submit}) {
    const location = useLocation();
    const tab = location.pathname.slice(BASE.length).split("/")[0] || "releases";
    const title = (TABS.find(([name]) => name === tab) || [tab, "Steuermaschine"])[1];
    const top = React.useRef(null);
    // The app keeps its scroll position across routes; a tab or a bead opens at its top.
    React.useEffect(() => { top.current?.scrollIntoView?.({block: "start"}); }, [tab, location.search]);
    let body;
    if (!data) body = h("p", {role: "status", style: MUTED}, loading ? "Asking sm…" : "No answer from sm yet.");
    else if (tab === "beads") body = h(BeadsBody, {data, submit});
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
