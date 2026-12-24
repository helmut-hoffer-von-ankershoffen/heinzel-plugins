// "What should be different?": one line; everything else about a report opens below it only once something is typed.
import {KEPT} from "./words.js";
import {encodeFile, guessKind, sendValues, takesFiles, USABLE} from "./sending.js";

const FILES = "image/png,image/jpeg,text/plain,.png,.jpg,.jpeg,.txt,.log,.md";

export default function createAsk(sdk, Icon) {
  const React = sdk.React, h = React.createElement;
  const {useId, useRef, useState} = React;
  return function Ask({submit}) {
    const id = useId(), chooser = useRef(null);
    const [text, setText] = useState(""), [file, setFile] = useState(null), [chosen, setChosen] = useState(null), [usable, setUsable] = useState(null);
    const [state, setState] = useState({busy: false, message: null, failed: false});
    const isOpen = Boolean(text.trim()), kind = chosen || guessKind(text);
    const send = async (event) => {
      event.preventDefault();
      if (!isOpen || state.busy) return;
      setState({busy: true, message: null, failed: false});
      try {
        const values = sendValues(text, chosen, usable);
        const sent = await submit("send", file ? {...values, ...(await encodeFile(file))} : values);
        setText(""); setFile(null); setChosen(null); setUsable(null);
        setState({busy: false, message: sent?.is_saved === false ? KEPT : "Received. It stands under Next.", failed: false});
      } catch (error) {
        const said = error?.message;
        setState({busy: false, message: said === "Cancelled" ? "Not sent; your text is still here." : said || "Not sent; your text is still here.", failed: said !== "Cancelled"});
      }
    };
    const choice = (label, options, value, set) => h("div", {role: "radiogroup", "aria-label": label, className: "hzi-segments"}, options.map(([name, words]) =>
      h("button", {key: name, type: "button", role: "radio", "aria-checked": value === name, onClick: () => set(name)}, words)));
    return h("form", {className: `hzi-ask${isOpen ? " is-open" : ""}`, onSubmit: send},
      h("div", {className: "hzi-ask-line"},
        h("label", {htmlFor: id, className: "hzi-hidden"}, "What should be different?"),
        h("textarea", {id, rows: isOpen ? 3 : 1, value: text, maxLength: 20000, placeholder: "What should be different?", onChange: (event) => { setText(event.target.value); if (state.message) setState({busy: false, message: null, failed: false}); }}),
        !isOpen && typeof sdk.startPointing === "function" ? h(sdk.Button, {type: "button", variant: "outline", onClick: () => sdk.startPointing(), "aria-label": "Point at it", title: "Point at it"}, h(Icon, {name: "point", size: 18}), h("span", {className: "hzi-wide"}, "Point at it")) : null,
        isOpen ? null : h("span", {className: "hzi-wide"}, h(sdk.Button, {type: "submit", disabled: true}, "Send"))),
      isOpen ? h("div", {className: "hzi-ask-more"},
        choice("What it is", [["feature", "Wish"], ["bug", "Bug"]], kind, setChosen),
        kind === "bug" ? h("span", {className: "hzi-usable"}, h("span", {className: "hzi-quiet"}, "Can you still use it?"), choice("Can you still use it?", USABLE, usable, setUsable)) : null,
        takesFiles(sdk) ? h(sdk.Button, {type: "button", variant: "outline", onClick: () => chooser.current?.click()}, h(Icon, {name: "clip", size: 18}), file ? file.name : "Add a picture") : null,
        h("input", {ref: chooser, type: "file", accept: FILES, hidden: true, "aria-label": "Picture or text file", onChange: (event) => setFile(event.target.files?.[0] ?? null)}),
        h("span", {className: "hzi-gap"}),
        h(sdk.Button, {type: "submit", disabled: state.busy}, state.busy ? "Sending" : "Send")) : null,
      state.message ? h("p", {role: state.failed ? "alert" : "status", className: state.failed ? "hzi-bad" : "hzi-quiet"}, state.message) : null);
  };
}
