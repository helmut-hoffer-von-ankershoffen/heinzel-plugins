// What is only on this computer while the tracker it is for is not in its folder: every word of it, and the way out.
import {GONE, leftWords, plural, quote} from "./words.js";

export default function createLeft(sdk) {
  const React = sdk.React, h = React.createElement, {useState} = React;

  function One({one, submit}) {
    const [problem, setProblem] = useState(null), {heading, text} = leftWords(one);
    const away = async () => {
      setProblem(null);
      try { await submit("dismiss", {name: one.name}, ...(GONE[one.what] ? [{summary: `${GONE[one.what]} is only here; its words are gone then.`}] : [])); }
      catch (error) { setProblem(error?.message === "Cancelled" ? null : error?.message || "It is still here."); }
    };
    return h("li", null, h("p", {className: "hzi-text"}, heading),
      text ? h("blockquote", {className: "hzi-asked hzi-left-words", tabIndex: 0}, text) : null,
      h(sdk.Button, {type: "button", variant: "outline", onClick: away}, "Put it away"),
      problem ? h("p", {role: "alert", className: "hzi-text hzi-bad"}, problem) : null);
  }

  return function Left({left, folder, hasForm = false, submit}) {
    const it = left.length === 1 ? "it" : "them";
    return h("section", {className: "hzi-refused", "aria-label": "Only on this Mac"},
      h("p", {role: "status", className: "hzi-text"}, h("span", {"aria-hidden": "true"}, "▲ "),
        `${plural(left.length, "change")} ${left.length === 1 ? "is" : "are"} kept on this Mac for the tracker that was in ${folder}. `,
        ...(hasForm ? ["Pick below the place it was moved to"] : ["Say with ", h("code", {key: "how"}, "hz setup issues"), " where it is now"]), `, or put it back, and it gets ${it}. If it is gone for good, put ${it} away.`),
      h("ul", {className: "hzi-left"}, left.map((one) => h(One, {key: one.name, one, submit}))));
  };
}
