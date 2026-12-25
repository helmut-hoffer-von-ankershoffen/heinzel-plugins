# The task-tracking contract

Issues talks to a tracker only through `TaskTracker` in `heinzel_issues._contract`. A connector implements four
operations and maps the tracker's own statuses onto three states; everything else stays inside the connector.

| Operation | What it does |
|---|---|
| `submit(title, body, attachments, filing=None)` | Create an item from a person's report; it starts as `received`. `filing` (optional keyword) carries the bead schema's kind, priority, labels and metadata; a connector that does not take it is called without it. |
| `list()` | Every item submitted through Issues, newest first. |
| `get(task_id)` | One item by the tracker's id. |
| `changes(since)` | Items changed after `since` (all for `None`); the daemon's watch calls it every five minutes. |

Each returns `Task`s: `id`, `title`, `body`, `state` (`received`, `working`, `done`), the tracker's own `status`,
`created_at`, `updated_at`, `closed_at`, and `references`: text written by whoever works on the item (notes, links,
close reason) where pull request numbers are found. Never put the submitter's own text in `references`.
Optional: `started_at`, when someone started on it, and `attachments`, the names of the files sent with it; the
opened report shows both, in its history and under what was sent.

A connector raises `TrackerError` with a plain sentence that says what to do; Issues shows it as it is.

## Adding a connector

Register a factory in your package under the `heinzel_issues.connectors` entry point group:

```toml
[project.entry-points."heinzel_issues.connectors"]
linear = "harbor_linear.issues:connect"
```

The factory receives the settings table `issues.connectors.<name>` and returns a `TaskTracker`. People choose it in
Settings, where the list shows its name and your package's one-line description (at most 48 characters of it), or with
`issues.tracker = "linear"`. A connector that fails to load is skipped; a built-in name always wins. Loading it must ask
the tracker nothing: Settings does so to fill the list.

To have its settings as fields in Settings, register their pydantic model under the same name:

```toml
[project.entry-points."heinzel_issues.settings"]
linear = "harbor_linear.issues:Settings"
```

Each field needs a `title`; use text, numbers, switches, choices and lists of words. Settings shows what is set, not the
model's defaults, so let an empty field mean the default. The factory still gets the plain table and checks it itself.
Without a model the table can be set in the configuration file, and in the expert mode of Settings as text.

## The Beads connector

| Beads status | State |
|---|---|
| `open`, `deferred`, `pinned`, any custom status | Not started yet |
| `in_progress`, `blocked`, `hooked` | Being worked on |
| `closed` | Done |

It runs `bd create|list|show|update --json` in `issues.beads.path` with `BD_NON_INTERACTIVE=1`, labels every
report with `issues.beads.label`, lists only items with that label, and copies attachments to
`.beads/attachments/<id>/` next to the database, noting their path on the item.

Every new item follows the bead schema: one `bd create` with `--type --priority --labels --metadata --acceptance
--actor`. The vocabulary is `bead-schema.toml`: Issues ships a copy (`schema = 1`), and a newer one in the tracker
folder (higher `schema`) wins. A person's report carries the kind (question 2, preselected from the text), for a bug
the severity (question 3), `phase:idea`, repo `core`, the area of the surface it was sent from, a priority from the
severity (never above P1; P2 for a feature), `by=human`, `via=hz-issues`, `found_in` (the running hz) and
`inferred=incomplete`, because size and the bug headings need a reader: the next sweep completes it. A person's
report is never refused. A Heinzel agent passes the whole schema as `fields` (`ReportFields`: kind, priority,
labels, metadata, acceptance) and is filed as `by=heinzel`; anything missing or outside the vocabulary refuses the
finding, every problem in one message. Beads records the author as `human/<identity>` or `heinzel/<identity>`.

## Heinzel's Tracker contract

`Suggestions` implements core's `Tracker` protocol (ADR 0141) for what is suggested in Heinzel itself, over the same
database, copy and outbox as the page. It is registered with `automatic=False`, so it serves only once a person chose
it; a core without that argument gets no adapter.

| Method | What it does |
|---|---|
| `create` | A report as `submit` files one, by `human/<reporter>`, with the project and the given labels first. `fields` takes `type` (`feature` or `bug`) and refuses the rest. |
| `attach` | A PNG or JPEG of at most 3 MB, by its own bytes, beside the database and named in the notes. |
| `note` | One stamped note. |
| `issues_updated` | The items with the project's label and `from-hz` that changed in the window. |
| `claim`, `transition`, `close` | Not supported: that is for the page and for whoever does the work. |

`attach` and `note` take only an item labelled `from-hz` that the same actor sent. A write that the tracker cannot take
within 2.5 seconds stays in the outbox, and the key given out is the one it will have. While nothing here says how the
ids begin, `create` asks the tracker for up to 8 seconds; without an answer it takes nothing and says so.

`state` is one of these. `updated_at` also moves when the item got into a version, and when this computer first saw a
state that is older, because it came from another one:

| `state` | When | `closed_at` |
|---|---|---|
| `open`, `deferred` | nobody has begun it; `deferred` when it is set aside | empty |
| `in_progress`, `in_review` | somebody is on it; `in_review` from the review to the merge queue, as far as sm says so | empty |
| `blocked` | it does not move: sm says why, or the tracker calls it blocked | empty |
| `closed` | done; `released_in` says the version once there is one | when it was closed |
| `not planned` | closed as "Not needed any more", or in other words for it | when it was closed |
| `not saved` | the tracker refused it after the answer; it waits on the page to be sent again | when it was refused |

`outcome` is the close reason on one line, or why the tracker refused it. It is empty for an open item and for a reason
that says nothing ("Closed", "Done"), and left out where the running Heinzel has no such field.

## The page and its changes

`hz issues board` puts the page's three groups together from the rows of the tracker. For Beads they come from sm's
export (`tracker.json`, `format` 1) while it is at most 15 minutes old, else from `bd`; who works on what comes only
from `flow.json` beside the export. A connector for another tracker has no board yet; the page says so and offers the
form.

`submit`, `note`, `first`, `reopen` and `drop` write a file into an outbox under Heinzel's state folder before the
tracker is asked anything; one thread carries them to `bd`, oldest first and one at a time, and waits while the tracker
is in use. Every reader (the board, Today, `list` and `show`) lays what the copy it shows does not have yet over it; a
report says with `is_saved` whether the tracker has it like that.

Each tracker folder has an outbox of its own. The file `tracker` in it holds the `project_id` that Beads gave the
database (`.beads/metadata.json`) and the folder. A write is carried only while that project lies in the folder. When it
does not (the folder is gone, another tracker is in it, or a link leads to where it is) and the same project is set at
another place, its writes go along. Until then `board` lists them as `left`, with their words, and `dismiss` puts one
away. While something waits for the tracker before, nothing is taken for another one in the same folder; once nothing
does, that one starts with an empty outbox.

A new item gets its id before it is written, so carrying it twice makes one item. How the ids begin is what the tracker
said itself (`bd where`); until it was asked, it is how most items begin. While neither is known, the report has a first
name, `unnamed.` and five letters, and gets its id when it is carried. When the tracker refuses an id because its own
begin otherwise, it is asked, and the next report is right. Whether somebody may change an item that is not known here
is checked with the tracker's own words right before it is changed.

Only a reason that `bd` itself gives is a refusal. When `bd` was ended, or answered something else, nobody knows whether
the item was written, also when it ended with a plain line, which is passed on: the write stays, the next try looks for
the item first, and after five such tries it is set aside. What cannot be handed to `bd` at all is set aside at once.
Set aside means: the others go on, and the page shows the reason until the person tries it again or puts it away. What
was added to a new report that is set aside, such as the picture of a suggestion, goes with it both ways. Files
sent with a report are deleted only when the tracker refused it while the person waits.

An export or a flow from the future (a clock was set back) counts as none, and of a flow older than 15 minutes only the
version of finished work is used, also beside a fresh export.

"Do this next" sets priority 1, the label `next` and `next_at` (when it was pressed); "Not needed any more" closes with
exactly these words as the reason, and that reason is what tells "Not planned" from "Done".

"Open again" changes nothing about the priority, the age or `next`, so an item stands where it stood. `bd` forgets when
and why an item was closed once it is open again, so the metadata `reopened` keeps it: a JSON list with `done_at`,
`outcome`, `at` and `by`, the last five times.
