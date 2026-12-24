// Runs the page without a browser: a small React with state, refs and effects, and a person who types and clicks.
// `node view_harness.mjs VIEW SCENARIO` answers with what stands there after every step, and what was sent.
import {readFile} from "node:fs/promises";
import {pathToFileURL} from "node:url";

const [view, file] = process.argv.slice(2), scenario = JSON.parse(await readFile(file, "utf8"));
const calls = [], opened = [], hooks = new Map(), focused = [];
let at = null, isStale = false, effects = [], pointed = 0;

const hook = (make) => {
  const own = hooks.get(at.path) || hooks.set(at.path, []).get(at.path), index = at.next++;
  if (!own[index]) own[index] = make();
  return own[index];
};
const changed = (one, other) => !one || !other || one.length !== other.length || one.some((value, index) => !Object.is(value, other[index]));
const effect = (run, needs) => { const slot = hook(() => ({})); if (changed(slot.needs, needs)) { slot.needs = needs; effects.push(run); } };
const React = {
  Fragment: "fragment",
  createElement: (type, props, ...children) => ({type, props: props || {}, children: children.flat(Infinity)}),
  useId: () => hook(() => `id${hooks.size}`),
  useRef: (first) => hook(() => ({current: first})),
  useMemo: (make, needs) => { const slot = hook(() => ({})); if (changed(slot.needs, needs)) Object.assign(slot, {needs, value: make()}); return slot.value; },
  useState: (first) => { const slot = hook(() => ({value: first})); return [slot.value, (next) => { slot.value = typeof next === "function" ? next(slot.value) : next; isStale = true; }]; },
  useEffect: effect, useLayoutEffect: effect,
};
globalThis.ResizeObserver = class { observe() {} disconnect() {} };
globalThis.requestAnimationFrame = (run) => run();
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.innerHeight = 800;
globalThis.innerWidth = scenario.window ?? scenario.width ?? 1200;
globalThis.document = {activeElement: null, body: {}};

let params = new URLSearchParams(scenario.report ? {report: scenario.report} : {});
const router = {useSearchParams: () => [params, (next) => { params = next(params); isStale = true; }]};
const sdk = {abi: scenario.abi || 1, React, router, Button: "button", features: scenario.features || [], ...(scenario.canPoint ? {startPointing: (...given) => { pointed += 1 + given.length; }} : {})};

const draw = (node, path) => {
  if (!node || typeof node !== "object") return node;
  if (typeof node.type === "function") {
    const before = at, own = `${path}/${node.type.name}:${node.props.key ?? ""}`;
    at = {path: own, next: 0};
    const drawn = node.type(node.props);
    at = before;
    return draw(drawn, own);
  }
  const element = {clientWidth: scenario.width ?? 1200, isConnected: true, focus: () => focused.push(node.props["aria-label"] || node.type), querySelectorAll: () => [], querySelector: (what) => ({isConnected: true, focus: () => focused.push(what), scrollIntoView() {}}), getBoundingClientRect: () => ({top: 0, bottom: 800}), parentElement: null, style: {}, scrollTop: 0};
  if (node.props.ref) node.props.ref.current = element;
  return {...node, children: node.children.map((child, index) => draw(child, `${path}/${child?.props?.key ?? index}`))};
};
const all = (node, test, found = []) => {
  if (!node || typeof node !== "object") return found;
  if (test(node)) found.push(node);
  for (const child of node.children) all(child, test, found);
  return found;
};
const text = (node) => (typeof node === "string" || typeof node === "number" ? String(node) : !node || typeof node !== "object" || node.type === "title" ? "" : node.children.map(text).filter(Boolean).join(" "));
const tidy = (words) => words.replaceAll("\u00a0", " ").replace(/\s+/g, " ").replace(/ (?=[,.])/g, "").trim();
const name = (node) => node.props["aria-label"] || tidy(text(node));

let Page;
try { Page = (await import(pathToFileURL(view))).default(sdk); }
catch (error) { console.log(JSON.stringify({error: error.message})); process.exit(0); }
const submit = async (action, values, options) => {
  calls.push(options ? [action, values, options] : [action, values]);
  if (scenario.fail) throw new Error(scenario.fail);
  if (scenario.hangs) await new Promise(() => {}); // still on its way
  return scenario.answer; // what the operation said
};
let tree;
const settle = () => {
  let turns = 0;
  do {
    isStale = false; effects = [];
    tree = draw(React.createElement(Page, {data: scenario.data, loading: scenario.loading, submit}), "");
    for (const run of effects) run();
    if (++turns > 20) throw new Error("it never settles");
  } while (isStale);
};
const look = () => {
  const buttons = all(tree, (node) => node.type === "button" && !node.props.disabled);
  return {
    text: tidy(text(tree)),
    buttons: buttons.filter((node) => !node.props.role).map(name),
    checked: all(tree, (node) => node.props.role === "radio" && node.props["aria-checked"]).map(name),
    choices: all(tree, (node) => node.props.role === "radiogroup").map(name),
    alerts: all(tree, (node) => node.props.role === "alert").map((node) => tidy(text(node))),
    pictures: all(tree, (node) => node.type === "img").map((node) => node.props.src),
    fields: all(tree, (node) => ["input", "textarea"].includes(node.type)).map((node) => [node.props["aria-label"] || node.props.placeholder || node.props.id, node.props.value ?? null]),
    folded: all(tree, (node) => node.type === "details" && node.props.className === "hzi-group").map((node) => tidy(text(node.children[0]))),
    rows: all(tree, (node) => (node.props.className || "").startsWith("hzi-card ")).length,
    ways: all(tree, (node) => node.props.className === "hzi-way").length,
    report: params.get("report"),
    current: all(tree, (node) => node.props["aria-current"]).map((node) => tidy(text(node.children[1].children[0]))),
    signs: all(tree, (node) => node.type === "title").map((node) => node.children.join("")),
    last: all(tree, (node) => node.type === "aside").map((node) => tidy(text(node.children.flatMap((child) => child.type === "fragment" ? child.children : [child]).filter(Boolean).at(-1))))[0],
  };
};
const quiet = {preventDefault() {}, stopPropagation() {}};
const one = (test, words) => { const found = all(tree, test); if (!found.length) throw new Error(`nothing here is ${words}: ${tidy(text(tree)).slice(0, 400)}`); return found[0]; };

settle();
const seen = [look()];
for (const [what, words, value] of scenario.steps || []) {
  if (what === "click") await one((node) => ["button", "summary"].includes(node.type) && node.props.onClick && !node.props.disabled && name(node).startsWith(words), words).props.onClick(quiet);
  if (what === "type") one((node) => ["input", "textarea"].includes(node.type) && [node.props["aria-label"], node.props.placeholder].includes(words), words).props.onChange({target: {value}});
  if (what === "choose") one((node) => node.props.type === "file", words).props.onChange({target: {files: [new File([value], words, {type: "text/plain"})]}});
  if (what === "send") {
    const sent = one((node) => node.type === "form" && (!words || text(node).includes(words)), words || "a form").props.onSubmit(quiet);
    if (!scenario.hangs) await sent;
  }
  if (what === "key") one((node) => node.props.onKeyDown && name(node).startsWith(words), words).props.onKeyDown({...quiet, key: value});
  for (let turn = 0; turn < 5; turn += 1) await new Promise((done) => setTimeout(done, 0));
  settle();
  seen.push(look());
}
console.log(JSON.stringify({...seen.at(-1), first: seen[0], calls, pointed, focused}));
