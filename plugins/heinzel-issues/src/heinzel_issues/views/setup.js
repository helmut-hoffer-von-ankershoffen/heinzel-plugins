// Setting Issues up in the app: the folder of the tracker, and under "More options" labels and release clones.
import {notSaved, onTheWay} from "./words.js";

export default function createSetup(sdk, Left) {
  const h = sdk.React.createElement;
  const { useState, useId } = sdk.React;
  const idle = { busy: false, message: null, failed: false };

  function Message({ state }) {
    if (!state.message) return null;
    return h("p", { role: state.failed ? "alert" : "status", className: state.failed ? "hzi-bad" : "hzi-muted" }, state.message);
  }

  return function Setup({ submit, problem, waiting, refused, left, folder, labels, revision, savedFolder }) {
    const id = useId();
    const [values, setValues] = useState({ path: folder || "", labels: (labels || []).join(", "), releases: "" });
    const [state, setState] = useState(idle);
    const field = (name, label, hint, required) => h("div", { className: "hzi-field" },
      h("label", { htmlFor: `${id}-${name}`, className: "hzi-label" }, label),
      h("input", {
        id: `${id}-${name}`, className: "hzi-input", type: "text", value: values[name], required,
        autoComplete: "off", spellCheck: false, "aria-describedby": `${id}-${name}-hint`,
        onChange: (event) => setValues({ ...values, [name]: event.target.value }),
      }),
      h("p", { id: `${id}-${name}-hint`, className: "hzi-muted hzi-hint" }, hint),
    );
    const save = async (action, sent) => {
      setState({ busy: true, message: "Checking the folder…", failed: false });
      try {
        await submit(action, sent);
        setState({ busy: false, message: "Issue tracking is set up.", failed: false });
      } catch (error) {
        setState({ busy: false, message: error?.message || "Not set up; nothing was saved.", failed: true });
      }
    };
    const connect = (event) => {
      event.preventDefault();
      const path = values.path.trim();
      if (!path) return;
      if (revision) return save("connect-tracker", {path, revision});
      // Labels always go along: what the field says is the whole list, so emptying it clears them.
      const sent = { path, labels: values.labels.trim() };
      if (values.releases.trim()) sent.releases = values.releases.trim();
      return save("connect", sent);
    };
    return h("form", { className: "hzi-form", onSubmit: connect, "aria-label": "Set up issue tracking" },
      h("p", { role: "status" }, problem || "Issue tracking is not set up."),
      left?.length ? h(Left, { left, folder, hasForm: true, submit }) : null,
      waiting && !left?.length ? h("p", { role: "status", className: "hzi-muted" }, onTheWay(waiting)) : null,
      refused && !left?.length ? h("p", { role: "status", className: "hzi-warn" }, `${notSaved(refused).words}${notSaved(refused).rest} You can try again once the tracker can be read.`) : null,
      savedFolder ? h(sdk.Button, { type: "button", variant: "default", disabled: state.busy, onClick: () => save("connect-tracker", {revision}) }, "Use saved Beads folder") : null,
      field("path", savedFolder ? "Use a different folder" : "Tracker folder", "Enter the path to the folder on the connected Mac that contains the .beads directory.", true),
      revision ? null : h("details", { className: "hzi-more" },
        h("summary", null, "More options"),
        field("labels", "More labels", "Labels every new report also gets, separated by commas. Leave empty for none.", false),
        field("releases", "Release clones", "Git clones whose tags are releases, separated by commas, to show which release shipped a report.", false),
      ),
      h(Message, { state }),
      h("div", { className: "hzi-actions" },
        h(sdk.Button, { type: "submit", variant: savedFolder ? "outline" : "default", disabled: state.busy || !values.path.trim() }, state.busy ? "Checking…" : "Set up issue tracking"),
      ),
    );
  };
}
