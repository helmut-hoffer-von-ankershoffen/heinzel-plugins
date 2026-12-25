// One report beside the list: what was asked, the pictures sent with it, its way in plain words, a note, what one can do.
import {GONE, history, KEPT, KINDS, listed, named as part, notTaken, once, ordinal, outcome, quote, story, tie, time, TITLES, WAY, when} from "./words.js";

const STATIONS = {asked: "Asked", building: "Being built", review: "In review", checks: "In the checks", queue: "Waiting to go into the code", main: "Added to the code", candidate: "In a release candidate", released: "Released"};

const LEAST = 256; // pixels a report beside the list has at least, however small the window is

/** Whether the person closed the question themselves: nothing to say about it. */
const isCancelled = (error) => error?.message === "Cancelled";

/** How far a report is on its way: one step per station, filled up to where it is. */
export function createWay(React) {
  const h = React.createElement;
  return function Way({station, isStuck}) {
    const reached = WAY.indexOf(station);
    if (reached < 0) return null;
    return h("span", {className: "hzi-way", role: "img", "aria-label": `${STATIONS[station]}: step ${reached + 1} of ${WAY.length}`},
      WAY.map((id, index) => h("span", {key: id, className: index < reached ? "is-past" : index === reached ? (isStuck ? "is-stuck" : "is-here") : undefined})));
  };
}

export default function createReport(sdk, {Mark, Icon, Row}) {
  const React = sdk.React, h = React.createElement;
  const {useEffect, useId, useLayoutEffect, useRef, useState} = React;
  // Where hz saves on the click, its toast says how that goes and offers to retry; the buttons need not wait for that.
  const holdsStill = !(Array.isArray(sdk.features) && sdk.features.includes("save-retry"));

  function History({steps, now}) {
    return h("ol", {className: "hzi-steps", "aria-label": "What happened"}, steps.map((step, index) =>
      h("li", {key: `${step.words}-${index}`}, h("span", null, step.words), h("span", {className: "hzi-quiet"}, when(time(step.at), now)))));
  }

  function NoteField({item, submit}) {
    const id = useId(), [text, setText] = useState(""), [state, setState] = useState(null);
    const send = async (event) => {
      event.preventDefault();
      if (!text.trim()) return;
      const sent = text;
      setState("saving");
      if (!holdsStill) setText(""); // it is on its way: a second press must not send it twice, and it comes back when it was not saved
      try { await submit("note", {id: item.id, text: sent}); if (holdsStill) setText(""); setState(null); }
      catch (error) { if (!holdsStill) setText((since) => since ? `${sent}\n${since}` : sent); setState(isCancelled(error) ? null : error?.message || "The note was not saved; it is still here."); }
    };
    return h("form", {className: "hzi-note", onSubmit: send},
      h("label", {htmlFor: id, className: "hzi-hidden"}, "Add a note"),
      h("textarea", {id, rows: text ? 3 : 1, value: text, maxLength: 20000, placeholder: "Add a note", onChange: (event) => setText(event.target.value)}),
      text.trim() ? h(sdk.Button, {type: "submit", variant: "outline", disabled: holdsStill && state === "saving"}, holdsStill && state === "saving" ? "Saving" : "Add") : null,
      state && state !== "saving" ? h("p", {role: "alert", className: "hzi-bad"}, state) : null);
  }

  /** A row of buttons that change a report: one change at a time, and why one was not saved. */
  function useChanges(submit) {
    const [state, setState] = useState({busy: null, problem: null});
    const ask = async (action, values, options) => {
      setState({busy: action, problem: null});
      try { await submit(action, values, options); setState({busy: null, problem: null}); }
      catch (error) { setState({busy: null, problem: isCancelled(error) ? null : error?.message || "That was not saved; nothing changed."}); }
    };
    const button = (action, words, variant, values, options) => h(sdk.Button, {key: action, type: "button", variant, disabled: holdsStill && Boolean(state.busy), onClick: () => ask(action, values, options)}, words);
    return [button, state.problem ? h("p", {role: "alert", className: "hzi-text hzi-bad"}, state.problem) : null];
  }

  /** What the tracker did not take, and the two ways on. */
  function Lost({refused, submit}) {
    const [button, problem] = useChanges(submit);
    return h("div", {role: "alert", className: "hzi-refused"}, h("p", {className: "hzi-text"}, h("span", {"aria-hidden": "true"}, "▲ "), notTaken(refused)),
      refused.text ? h("blockquote", {className: "hzi-asked"}, refused.text) : null,
      h("div", {className: "hzi-buttons"}, button("retry", "Try again", "default", {name: refused.name}), button("dismiss", "Put it away", "outline", {name: refused.name}, GONE[refused.what] ? {summary: `${GONE[refused.what]} is only here; its words are gone then.`} : undefined)),
      problem);
  }

  /** What one can do with a report: always in sight at the end of the box, however long the text is. */
  function Acts({item, submit}) {
    const [button, problem] = useChanges(submit);
    // Whoever may write a note is the owner, who alone may open it again.
    const own = {id: item.id}, can = (act) => item.acts.includes(act), refused = item.refused;
    const isFirstOffered = can("first") && item.place > 1 && refused?.what !== "first";
    const acts = [
      isFirstOffered ? button("first", "Do this next", "default", own) : null,
      can("drop") && refused?.what !== "drop" ? button("drop", "Not needed any more", "outline", own, {summary: `${quote(item.title)} is closed.${can("note") ? " You can open it again." : ""}`}) : null,
      can("reopen") && refused?.what !== "reopen" ? button("reopen", "Open again", "outline", own) : null,
    ].filter(Boolean);
    // Said before it is pressed: what it passes, that nothing starts at once, and that no button takes it back.
    const effect = isFirstOffered ? `“Do this next” ${item.status === "deferred" ? "ends the setting aside and " : ""}moves it ahead of everything else that waits; it starts when somebody is free, and no button moves it back.` : null;
    return acts.length ? h("div", {className: "hzi-acts"}, problem, effect ? h("p", {className: "hzi-quiet"}, effect) : null, acts) : null;
  }

  function Body({item, now, isKnown, total, begins, submit}) {
    const facts = [["Place in line", item.group === "next" && item.place ? `${ordinal(item.place)} of ${total}` : null], ["Id", item.id], ["Status", item.status], ["Priority", Number.isFinite(item.priority) ? `P${item.priority}` : null], ["Pull request", item.pull_request ? `#${item.pull_request}` : null], ["Labels", item.labels.join(", ")], ["Window", item.along.Window], ["Look", item.along.Look]].filter(([, value]) => value);
    const shown = item.pictures.filter((picture) => picture.data), named = [...item.pictures.filter((picture) => !picture.data).map((picture) => picture.name), ...item.files];
    const {Page, Version} = item.along, Element = item.along.Part || item.along.Element, {text} = once(item), ended = outcome(item);
    const along = [Page && `page ${quote(Page)}`, Element && Element !== Page && part(Page && Element.startsWith(`${Page}: `) ? Element.slice(Page.length + 2) : Element), Version && `version ${Version}`].filter(Boolean).join(", ");
    return h(React.Fragment, null,
      ended ? h("div", {className: "hzi-outcome"}, h("p", {className: "hzi-quiet"}, ended.heading), h("p", {className: "hzi-text"}, ended.words)) : null,
      item.refused ? h(Lost, {key: item.refused.name, refused: item.refused, submit}) : null,
      item.saving ? h("p", {role: "status", className: "hzi-text hzi-quiet"}, h("span", {className: "hzi-dot", "aria-hidden": "true"}), KEPT) : null,
      h("p", {className: "hzi-text"}, tie(story(item, now, isKnown, {total, begins}))),
      item.stuck ? h("p", {className: "hzi-text hzi-warn"}, h("span", {"aria-hidden": "true"}, "▲ "), `Stuck: ${item.stuck}.`) : null,
      text ? h("blockquote", {className: "hzi-asked"}, text) : null,
      item.is_cut ? h("p", {className: "hzi-text hzi-quiet"}, "This page leaves some of the text out; none of it is lost.") : null,
      shown.length ? h("div", {className: "hzi-pictures"}, shown.map((picture) => h("img", {key: picture.name, src: picture.data, alt: `Sent with it: ${picture.name}`}))) : null,
      named.length ? h("p", {className: "hzi-text hzi-quiet"}, `Sent with it, not shown here: ${named.join(", ")}`) : null,
      along ? h("p", {className: "hzi-quiet"}, `Sent along: ${along}`) : null,
      h(History, {steps: history(item), now}),
      item.notes.length ? h("ul", {className: "hzi-notes", "aria-label": "Notes"}, item.notes.map((note, index) => h("li", {key: index}, note.text, note.at ? h("span", {className: "hzi-quiet"}, ` ${when(time(note.at), now)}`) : null))) : null,
      item.acts.includes("note") ? h(NoteField, {key: item.id, item, submit}) : null,
      h("details", {className: "hzi-details"}, h("summary", null, "Details"), h("dl", null, facts.map(([name, value]) => h(React.Fragment, {key: name}, h("dt", null, name), h("dd", null, value))))),
      h(Acts, {key: `acts-${item.id}`, item, submit}));
  }

  /** Where the part of the page ends that scrolls around `box`: what reaches below is out of sight. */
  function edgeOf(box) {
    for (let around = box.parentElement; around; around = around.parentElement) if (/auto|scroll/.test(getComputedStyle(around).overflowY)) return Math.min(around.getBoundingClientRect().bottom, globalThis.innerHeight);
    return globalThis.innerHeight;
  }

  /** Make `box` as high as there is room below its top, so its end, where the buttons are, is always in sight. */
  function useRoom(box, isOn) {
    useLayoutEffect(() => {
      if (!isOn) return undefined;
      const fit = () => { if (box.current) box.current.style.maxHeight = `${Math.max(LEAST, Math.floor(edgeOf(box.current) - box.current.getBoundingClientRect().top - 12))}px`; };
      fit();
      const watch = new ResizeObserver(fit);
      watch.observe(box.current.parentElement || box.current);
      globalThis.addEventListener("scroll", fit, {capture: true, passive: true});
      globalThis.addEventListener("resize", fit);
      return () => { watch.disconnect(); globalThis.removeEventListener("scroll", fit, {capture: true}); globalThis.removeEventListener("resize", fit); };
    }, [isOn]);
  }

  /** `chosen` is `{list}` or `{id}`. */
  return function Report({chosen, items, now, isKnown, begins, isSheet, isInside, canGoBack, onGo, onBack, onClose, submit}) {
    const box = useRef(null), title = useRef(null);
    const item = chosen.id ? items.find((entry) => entry.id === chosen.id) : null;
    const list = chosen.list ? listed(items, chosen.list, now) : null;
    useRoom(box, !isSheet && !isInside);
    const name = item ? once(item).heading : list ? TITLES[chosen.list] : "Not on the board";
    const over = item ? [KINDS[item.kind] || "Issue", item.is_yours ? "yours" : ""].filter(Boolean).join(", ") : list ? `${list.length}` : "";
    useEffect(() => { title.current?.focus({preventScroll: true}); if (box.current) box.current.scrollTop = 0; }, [chosen.id, chosen.list]);
    const onKeyDown = (event) => {
      if (event.key === "Escape") { event.stopPropagation(); onClose(); return; }
      if (event.key !== "Tab" || !isSheet) return; // a sheet covers the page: the focus stays in it
      const all = [...box.current.querySelectorAll("button, summary, textarea")], first = all[0], last = all[all.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === title.current)) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    const button = (label, icon, onClick) => h("button", {type: "button", className: "hzi-icon", "aria-label": label, title: label, onClick}, h(Icon, {name: icon}));
    const panel = h("aside", {ref: box, role: "dialog", "aria-modal": isSheet || undefined, "aria-label": name, onKeyDown, className: `hzi hzi-panel ${isSheet ? "is-sheet" : isInside ? "is-inside" : "is-beside"}`},
      h("div", {className: "hzi-panel-head"}, canGoBack || isInside ? button("Back", "back", canGoBack ? onBack : onClose) : null, h("span", {className: "hzi-quiet"}, over), isInside ? null : button("Close", "close", onClose)),
      h("div", {className: "hzi-panel-title"}, item ? h(Mark, {kind: item.kind, isYours: item.is_yours, isStuck: Boolean(item.stuck), size: 26}) : null, h("h2", {ref: title, tabIndex: -1}, name)),
      item ? h(Body, {item, now, isKnown, total: listed(items, "next", now).length, begins, submit}) : list ? h("ul", {className: "hzi-rows"}, list.map((entry) => h("li", {key: entry.id}, h(Row, {item: entry, now, onOpen: () => onGo({id: entry.id})})))) : h("p", {className: "hzi-quiet"}, "If it was sent just now, it shows here within half a minute. What got done more than 14 days ago is not listed."));
    if (!isSheet) return panel;
    const sheet = h("div", {className: "hzi-over"}, h("div", {className: "hzi-shade", "aria-hidden": "true", onClick: onClose}), panel);
    return sdk.ReactDOM?.createPortal ? sdk.ReactDOM.createPortal(sheet, document.body) : sheet;
  };
}
