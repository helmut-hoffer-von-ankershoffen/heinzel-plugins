// One report beside the list: what was asked, the pictures sent with it, its way in plain words, a note, what one can do.
import {history, KEPT, KINDS, listed, notTaken, quote, story, tie, time, TITLES, WAY, when} from "./words.js";

const STATIONS = {asked: "Asked", building: "Being built", review: "In review", checks: "In the checks", queue: "In the merge queue", main: "On main", candidate: "In a release candidate", released: "Released"};

/** What has words that are nowhere else once the tracker refused it. */
const GONE = {create: "This report", note: "This note"};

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
  const {useEffect, useId, useRef, useState} = React;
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

  /** The buttons of a report. One change at a time; why one was not saved stands under them. */
  function Acts({item, submit}) {
    const [state, setState] = useState({busy: null, problem: null});
    const ask = async (action, values, options) => {
      setState({busy: action, problem: null});
      try { await submit(action, values, options); setState({busy: null, problem: null}); }
      catch (error) { setState({busy: null, problem: isCancelled(error) ? null : error?.message || "That was not saved; nothing changed."}); }
    };
    const button = (action, words, variant, values, options) => h(sdk.Button, {key: action, type: "button", variant, disabled: holdsStill && Boolean(state.busy), onClick: () => ask(action, values, options)}, words);
    // Whoever may write a note is the owner, who alone may open it again.
    const own = {id: item.id}, can = (act) => item.acts.includes(act), refused = item.refused;
    const acts = [
      can("first") && item.place > 1 && refused?.what !== "first" ? button("first", "Do this next", "default", own) : null,
      can("drop") && refused?.what !== "drop" ? button("drop", "Not needed any more", "outline", own, {summary: `${quote(item.title)} is closed.${can("note") ? " You can open it again." : ""}`}) : null,
      can("reopen") && refused?.what !== "reopen" ? button("reopen", "Open again", "outline", own) : null,
    ].filter(Boolean);
    return h(React.Fragment, null,
      refused ? h("div", {role: "alert", className: "hzi-refused"}, h("p", {className: "hzi-text"}, h("span", {"aria-hidden": "true"}, "▲ "), notTaken(refused)),
        refused.text ? h("blockquote", {className: "hzi-asked"}, refused.text) : null,
        h("div", {className: "hzi-buttons"}, button("retry", "Try again", "default", {name: refused.name}), button("dismiss", "Put it away", "outline", {name: refused.name}, GONE[refused.what] ? {summary: `${GONE[refused.what]} is only here; its words are gone then.`} : undefined))) : null,
      state.problem ? h("p", {role: "alert", className: "hzi-text hzi-bad"}, state.problem) : null,
      acts.length ? h("div", {className: "hzi-acts"}, acts) : null);
  }

  function Body({item, now, isKnown, submit}) {
    const facts = [["Id", item.id], ["Status", item.status], ["Priority", Number.isFinite(item.priority) ? `P${item.priority}` : null], ["Pull request", item.pull_request ? `#${item.pull_request}` : null], ["Labels", item.labels.join(", ")]].filter(([, value]) => value);
    const shown = item.pictures.filter((picture) => picture.data), named = [...item.pictures.filter((picture) => !picture.data).map((picture) => picture.name), ...item.files];
    return h(React.Fragment, null,
      item.saving ? h("p", {role: "status", className: "hzi-text hzi-quiet"}, h("span", {className: "hzi-dot", "aria-hidden": "true"}), KEPT) : null,
      h("p", {className: "hzi-text"}, tie(story(item, now, isKnown))),
      item.stuck ? h("p", {className: "hzi-text hzi-warn"}, h("span", {"aria-hidden": "true"}, "▲ "), `Stuck: ${item.stuck}.`) : null,
      item.body ? h("blockquote", {className: "hzi-asked"}, item.body) : null,
      item.is_cut ? h("p", {className: "hzi-text hzi-quiet"}, "Some of the text is left out here; the tracker has all of it.") : null,
      shown.length ? h("div", {className: "hzi-pictures"}, shown.map((picture) => h("img", {key: picture.name, src: picture.data, alt: `Sent with it: ${picture.name}`}))) : null,
      named.length ? h("p", {className: "hzi-text hzi-quiet"}, `Sent with it: ${named.join(", ")}`) : null,
      h(History, {steps: history(item), now}),
      item.notes.length ? h("ul", {className: "hzi-notes", "aria-label": "Notes"}, item.notes.map((note, index) => h("li", {key: index}, note.text, note.at ? h("span", {className: "hzi-quiet"}, ` ${when(time(note.at), now)}`) : null))) : null,
      item.acts.includes("note") ? h(NoteField, {key: item.id, item, submit}) : null,
      h(Acts, {key: `acts-${item.id}`, item, submit}),
      h("details", {className: "hzi-details"}, h("summary", null, "Details"), h("dl", null, facts.map(([name, value]) => h(React.Fragment, {key: name}, h("dt", null, name), h("dd", null, value))))));
  }

  /** `chosen` is `{list}` or `{id}`. */
  return function Report({chosen, items, now, isKnown, isSheet, isInside, canGoBack, onGo, onBack, onClose, submit}) {
    const box = useRef(null), title = useRef(null);
    const item = chosen.id ? items.find((entry) => entry.id === chosen.id) : null;
    const list = chosen.list ? listed(items, chosen.list) : null;
    const name = item ? item.title : list ? TITLES[chosen.list] : "No longer there";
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
      item ? h(Body, {item, now, isKnown, submit}) : list ? h("ul", {className: "hzi-rows"}, list.map((entry) => h("li", {key: entry.id}, h(Row, {item: entry, now, onOpen: () => onGo({id: entry.id})})))) : h("p", {className: "hzi-quiet"}, "It is not on the board any more."));
    if (!isSheet) return panel;
    const sheet = h("div", {className: "hzi-over"}, h("div", {className: "hzi-shade", "aria-hidden": "true", onClick: onClose}), panel);
    return sdk.ReactDOM?.createPortal ? sdk.ReactDOM.createPortal(sheet, document.body) : sheet;
  };
}
