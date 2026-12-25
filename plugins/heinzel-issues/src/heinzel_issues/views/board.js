// The Issues page: one sentence, one line to ask for something, and three groups. A click opens one report beside them.
import createMarks from "./marks.js";
import createReport, {createWay} from "./report.js";
import {clock, groupOf, GROUPS, headline, line, listed, matches, mineFirst, notSaved, onTheWay, span, tie, time, where, whole} from "./words.js";

const NARROW = 640; // below it the groups stand one below the other and Done is folded
const BESIDE = 1000; // from this width on an open report stands beside all groups, below it beside the one with its row
const PHONE = 700; // a window below it is a phone: an open report comes up as a sheet; a narrow side panel shows it in place
const SHOWN = 8; // reports per group before "more" opens the whole list
const FILTERS = [["all", "All"], ["yours", "Yours"], ["bugs", "Bugs"], ["wishes", "Wishes"]];

export default function createBoard(sdk, Ask, Left) {
  const React = sdk.React, h = React.createElement;
  const {useEffect, useLayoutEffect, useMemo, useRef, useState} = React;
  const {Mark, Icon} = createMarks(React), Way = createWay(React);

  function useWidth() {
    const box = useRef(null), [width, setWidth] = useState(0);
    useLayoutEffect(() => {
      if (!box.current) return undefined;
      const read = () => setWidth(Math.floor(box.current?.clientWidth || 0));
      read();
      const watch = new ResizeObserver(read);
      watch.observe(box.current);
      return () => watch.disconnect();
    }, []);
    return [box, width];
  }

  /** One report as a row: its kind, its title, one line on where it stands. */
  function Row({item, now, onOpen, isChosen}) {
    const place = item.group === "done" ? where(item) : null, words = tie(line(item, now));
    return h("button", {type: "button", className: `hzi-card is-${item.group}`, "aria-current": isChosen || undefined, onClick: onOpen},
      h(Mark, {kind: item.kind, isYours: item.is_yours, isStuck: Boolean(item.stuck), size: 24}),
      h("span", {className: "hzi-card-text"},
        h("span", {className: "hzi-card-title"}, item.title),
        place ? h("span", {className: `hzi-where is-${place.tone}`}, h(Icon, {name: place.tone, size: 16}), h("span", null, place.words, place.more ? h("span", {className: "hzi-quiet"}, `, ${place.more}`) : null)) : null,
        words ? h("span", {className: "hzi-quiet"}, words) : null,
        item.saving ? h("span", {className: "hzi-quiet"}, h("span", {className: "hzi-dot", "aria-hidden": "true"}), "Saving") : null,
        item.refused ? h("span", {className: "hzi-warn"}, h("span", {"aria-hidden": "true"}, "▲ "), "Not saved") : null,
        item.stuck ? h("span", {className: "hzi-warn"}, h("span", {"aria-hidden": "true"}, "▲ "), `Stuck: ${item.stuck}`) : null,
        item.group === "now" && item.station ? h(Way, {station: item.station, isStuck: Boolean(item.stuck)}) : null));
  }
  const Report = createReport(sdk, {Mark, Icon, Row});

  function Group({name, items, now, isKnown, isFolded, isFiltered, chosen, onOpen}) {
    const {title, line: about, empty, unknown} = GROUPS[name], ordered = mineFirst(items), shown = ordered.filter((item, index) => index < SHOWN || item.id === chosen?.id);
    const mine = shown.filter((item) => item.is_yours), others = shown.filter((item) => !item.is_yours);
    const part = (label, rows) => (rows.length ? h(React.Fragment, null, mine.length && others.length ? h("h3", {className: "hzi-part"}, label) : null,
      h("ul", {className: "hzi-rows"}, rows.map((item) => h("li", {key: item.id}, h(Row, {item, now, isChosen: chosen?.id === item.id, onOpen: () => onOpen({id: item.id})}))))) : null);
    const head = h("span", {className: "hzi-group-head"}, h("h2", null, title), h("span", {className: "hzi-count"}, items.length), h("span", {className: "hzi-quiet"}, about));
    const body = h("div", {className: "hzi-group-body"}, part("Yours", mine), part("Everything else", others),
      items.length ? null : h("p", {className: "hzi-quiet"}, isFiltered ? "Nothing here matches." : isKnown ? empty : unknown || empty),
      ordered.length > shown.length ? h("button", {type: "button", className: "hzi-more-button", onClick: () => onOpen({list: name})}, `${ordered.length - shown.length} more`, h(Icon, {name: "go", size: 16})) : null);
    if (isFolded) return h("details", {className: "hzi-group"}, h("summary", null, head), body);
    return h("section", {className: "hzi-group", "aria-label": title}, head, body);
  }

  /** The filter, and the search: a field where there is room, on a phone an icon that opens it over the filter. */
  function Tools({isNarrow, filter, onFilter, search, onSearch}) {
    const [isOpen, setOpen] = useState(false), field = useRef(null), opener = useRef(null);
    const isSearching = isNarrow && (isOpen || Boolean(search));
    useEffect(() => { if (isOpen) field.current?.focus(); }, [isOpen]);
    const close = () => { onSearch(""); setOpen(false); requestAnimationFrame(() => opener.current?.focus()); };
    const input = () => h("input", {ref: field, type: "search", className: "hzi-search", value: search, placeholder: "Search", "aria-label": "Search issues", onChange: (event) => onSearch(event.target.value),
      onKeyDown: (event) => { if (isNarrow && event.key === "Escape") { event.stopPropagation(); close(); } }});
    if (isSearching) return h("div", {className: "hzi-tools"}, input(), h("button", {type: "button", className: "hzi-icon", "aria-label": "Close the search", onClick: close}, h(Icon, {name: "close"})));
    return h("div", {className: "hzi-tools"},
      h("div", {role: "radiogroup", "aria-label": "Show", className: "hzi-segments"}, FILTERS.map(([id, label]) => h("button", {key: id, type: "button", role: "radio", "aria-checked": filter === id, onClick: () => onFilter(id)}, label))),
      isNarrow ? h("button", {ref: opener, type: "button", className: "hzi-icon", "aria-label": "Search", title: "Search", onClick: () => setOpen(true)}, h(Icon, {name: "search"})) : input());
  }

  return function Board({data, submit}) {
    const [box, width] = useWidth(), [params, setParams] = sdk.router.useSearchParams();
    const [filter, setFilter] = useState("all"), [search, setSearch] = useState(""), [list, setList] = useState(null), from = useRef(null), stage = useRef(null);
    const items = useMemo(() => data.items.map(whole), [data.items]), now = time(data.now), report = params.get("report");
    const chosen = report ? {id: report} : list ? {list} : null;
    const isNarrow = width > 0 && width < NARROW, isBeside = Boolean(chosen) && !isNarrow, isInside = Boolean(chosen) && isNarrow && globalThis.innerWidth >= PHONE, isFiltered = filter !== "all" || Boolean(search.trim());
    const go = (next) => setParams((current) => { const found = new URLSearchParams(current); if (next) found.set("report", next); else found.delete("report"); return found; }, {replace: true, preventScrollReset: true});
    const open = (next) => { if (!chosen) from.current = document.activeElement?.tagName === "BUTTON" ? document.activeElement : null; if (next.list) { setList(next.list); go(null); } else go(next.id); };
    const close = () => {
      if (!from.current?.isConnected) from.current = stage.current?.querySelector("[aria-current]"); // Safari focuses what is around a clicked button
      setList(null); go(null);
      if (from.current && !isInside) from.current.focus({preventScroll: true});
    };
    // The panel showed the report in place of the list: back on it, one stands where one was.
    useEffect(() => { if (!chosen && from.current?.isConnected) from.current.focus(); }, [isInside]);
    const only = isBeside && width < BESIDE ? groupOf(chosen, items) : null;
    // The row stays in sight beside its report, also where the page came here by a link.
    useEffect(() => { if (isBeside) stage.current?.querySelector("[aria-current]")?.scrollIntoView({block: "nearest"}); }, [report, only, isBeside]);
    const found = useMemo(() => items.filter((item) => matches(item, filter, search)), [items, filter, search]);
    const isKnown = Boolean(data.has_flow), parts = headline(items, isKnown, now), yours = listed(items, "yours", now).length, lost = notSaved(data.refused), stranded = Boolean(data.left?.length);
    return h("div", {className: `hzi hzi-board${isInside ? " has-inside" : ""}`, ref: box},
      h("p", {className: "hzi-sentence", role: "status"}, parts.map((part, index) => h(React.Fragment, {key: index}, index ? " " : null,
        part.opens ? h("button", {type: "button", onClick: () => open({list: part.opens})}, part.words) : part.words, part.rest, index < parts.length - 1 ? "," : ".")),
        yours ? h(React.Fragment, null, " ", h("button", {type: "button", className: "hzi-aside", onClick: () => open({list: "yours"})}, `Done: ${yours} of yours`)) : null),
      h(Ask, {submit, isNarrow}),
      data.is_old ? h("p", {className: "hzi-text hzi-warn", role: "status"}, h("span", {"aria-hidden": "true"}, "▲ "), tie(`As of ${clock(time(data.as_of))}, ${span((now - time(data.as_of)) / 60_000)} ago: what changed since is not here.`)) : null,
      stranded ? h(Left, {left: data.left, folder: data.folder, submit}) : null,
      data.waiting && !stranded ? h("p", {className: "hzi-text hzi-quiet", role: "status"}, h("span", {className: "hzi-dot", "aria-hidden": "true"}), onTheWay(data.waiting)) : null,
      lost && !stranded ? h("p", {className: "hzi-text hzi-warn hzi-lost", role: "status"}, h("span", {"aria-hidden": "true"}, "▲ "), h("button", {type: "button", onClick: () => open({list: "refused"})}, lost.words), lost.rest) : null,
      width ? h("div", {ref: stage, className: `hzi-stage${isBeside ? " has-report" : ""}`},
        h("div", {className: "hzi-main"},
          h(Tools, {isNarrow: isNarrow || Boolean(only), filter, onFilter: setFilter, search, onSearch: setSearch}),
          h("div", {className: `hzi-groups${isNarrow ? " is-narrow" : only ? " is-one" : ""}`}, ["now", "next", "done"].filter((name) => !only || name === only).map((name) => h(Group, {key: name, name, items: listed(found, name), now, isKnown, isFiltered, chosen, onOpen: open, isFolded: isNarrow && name === "done" && !isFiltered})))),
        chosen ? h(Report, {chosen, items, now, isKnown, begins: data.begins_in, submit, isSheet: isNarrow && !isInside, isInside, canGoBack: Boolean(report && list), onGo: open, onBack: () => go(null), onClose: close}) : null) : null);
  };
}
