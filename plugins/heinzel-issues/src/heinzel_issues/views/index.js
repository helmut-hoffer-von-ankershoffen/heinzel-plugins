// Issues: what is being worked on, what comes next, what got done and where one can have it. No bundler: React comes from
// the plugin SDK. Writes go through the view's declared actions (`submit(action, values)`), never past the app.
import createAsk from "./ask.js";
import createBoard from "./board.js";
import createLeft from "./left.js";
import createMarks from "./marks.js";
import createSetup from "./setup.js";

export default function createView(sdk) {
  if (sdk.abi !== 1) throw new Error("Issues requires Heinzel plugin SDK 1");
  const h = sdk.React.createElement;
  const {Icon} = createMarks(sdk.React);
  const Left = createLeft(sdk), Board = createBoard(sdk, createAsk(sdk, Icon), Left), Setup = createSetup(sdk, Left);
  const say = (words, role = "status") => h("section", {"aria-label": "Issues", className: "hzi"}, h("p", {role, className: "hzi-quiet"}, words));

  return function Issues({data, loading, submit}) {
    if (loading && !data) return say("Reading what is being worked on.");
    if (!data) return say("Issues cannot be shown here.");
    if (data.connection) {
      if (data.connection === "beads") return say("Beads is set up on this Mac.");
      if (data.connection === "other") return say("A different tracker is selected for Issues. To send suggestions through Issues, choose Beads as its tracker.");
      if (!data.can_set_up) return say("The owner can set up issue tracking on the connected Mac.");
      return h("section", {"aria-label": "Issue tracking setup", className: "hzi"}, h(Setup, {submit, revision: data.revision, savedFolder: data.saved_folder}));
    }
    if (!data.ready) return h("section", {"aria-label": "Issues", className: "hzi"}, h(Setup, {submit, problem: data.problem, waiting: data.waiting, refused: data.refused, left: data.left, folder: data.folder, labels: data.extra_labels}));
    return h("section", {"aria-label": "Issues"}, h(Board, {data, submit}));
  };
}
