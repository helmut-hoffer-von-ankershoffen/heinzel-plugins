# Changelog

## 0.6.4

- In **Settings → Issues**, expert Beads options stay out of the way when another tracker is selected. If you have
  saved Beads settings, you can still find them in Expert mode.

## 0.6.3

- When you pick Issues for suggestions before setting it up, Heinzel points you to the Issues tracker settings on the
  Mac that receives your suggestions.
- In **Settings → Issues**, connect an existing Beads folder or reuse the one you saved before, then see whether Issues
  is set up.

## 0.6.2

- A change you put away stays away. It could come back as still kept on this Mac, when it was just being handed to the
  tracker at that moment.

## 0.6.1

- An open report always says who has it, or that nobody has it yet; where this Mac cannot see who works, it says so.
- Its place is told in the same line the top of the page counts: "It is 3rd of the 197 that wait", further back "It is
  one of the 197 that wait". **Details** keeps the exact place.
- A suggestion that waits says how soon suggestions are usually begun, once five were begun in the last 30 days.
- A picture you just sent shows in its report, also on a tracker with hundreds of reports of yours, where it was only
  named before.
- Beside **Do this next** stands what it does, before you press it.
- Fewer words only a programmer knows: "Finished, in no version yet" for what was "On main", and "Sent along" for
  "Goes along". "Part" is read like "Element" in what "Suggest a change" sends.

## 0.6.0

- In Settings you pick the **Tracker** from a list instead of typing its name: None, Beads and each installed
  connector, with half a line on what it is. **Other** takes the name of one that is not installed; one you chose that
  is not installed now stays chosen and shows there.
- An installed connector can bring its own settings as fields under **Other trackers**. Until one does, only expert
  mode shows that row, for it holds nothing but raw tables. What is in your configuration stays as it is.
- The Beads settings say when they are used and what they need, and a folder you empty there is no longer taken for the
  folder Heinzel runs in.

## 0.5.0

- You hear of what you asked for, once each: work on it began, it is done, a version has it, and it is on your Mac.
  Several at once are one notice, and a click opens the report.
- "Suggest a change" in Heinzel can file here, with its picture, once you choose Issues as your tracker. It answers at
  once, also while the tracker is in use, and says "Not planned" where that is so, never "Done". Choosing it is up to
  you: installing Issues changes no tracker you use. It needs a Heinzel that can offer a tracker without using it.
- A finished report says first **what was done**, or why it was closed, in the words of whoever closed it. The notice
  says it too, and so does Heinzel where it shows how your suggestions stand.
- After **Open again** a report still says when and as what it had been done, and it stands where it stood before.
- A suggestion shows your words once, and below them, apart, where you pointed.
- A place in the line says what it is: "4th in line" instead of a number, and "3 others come first" on the report. What
  is set aside says so.
- An open report never covers the column with its row, and what you can do with it stays in sight while you read.
- The small signs say in words what they mean when the mouse rests on them.
- An open report reads "Not started yet" everywhere, on Today and in the command line too, where it said "Received".
  Today shows first what is being worked on.
- What waits for a tracker that you moved goes along also when you asked for more after the move, or left a link at the
  old place. A new tracker at the old place never gets it. When the old one is gone for good, the Issues page and
  `hz setup issues` show the words of what waits, and you can put it away and pick another tracker.
- Two pictures of the same name are kept as two.

## 0.4.0

- The Issues page shows the work itself: **Now** (who is on it, since when and how far it is), **Next** in the order
  it is taken, and **Done** in the last 14 days with the version you can have it in. Your own come first.
- Asking is one line at the top, "What should be different?". What kind it is, whether you can still use it, and a
  picture open only once you have typed something; the last two are up to you.
- A click opens a report beside the list: what was asked, its pictures, what happened so far and a field for a note.
  **Do this next** moves it to the front, **Not needed any more** closes it, **Open again** takes that back.
- What you ask for is kept on your computer first and shows at once, even while the tracker does not answer; it goes
  there by itself. One that the tracker refuses goes back, says why, and offers to try again.
  The page counts these at the top, and a click on the number shows them, until you try again or put them away.
  When you move the tracker folder, pick its new place: what waits goes along.
- The command line says so too: `hz issues submit` answers "Kept on this Mac, goes to the tracker as soon as it
  answers" when the tracker does not have the report yet, and `--json` has `is_saved`. `hz issues list` says when it
  shows an old copy of the tracker; `--json` has `as_of` and `is_old`.
- "Yours" and "You asked for this" now mean the person who looks, not another person of the same Heinzel.
- The page reads the copy sm keeps of the tracker, when there is one, and says how old it is when it is old.
- With Heinzel 0.9.99 a note, "Do this next" and "Open again" save on the click, once you allow it.
- Needs Heinzel 0.9.94 or newer.

## 0.3.4

A project's `hz.toml` and a chat can no longer change where your reports go, nor the `bd` program and folders they are
read with. Set these in your own configuration or with `hz system config set`.

## 0.3.3

`bd` collects its garbage sooner (`GOGC=20` unless you set `GOGC`), so the five-minute check for news needs less
memory and stays within the background service's limit more easily.

## 0.3.2

The Issues card opens the Issues page from an Open button in its corner (Heinzel 0.9.78 and later; older cores show no button).

## 0.3.1

- The plugin-local `make` targets use the current plugin tools (0.4.2), so `make check-fast` no longer stops on
  an unsupported vendor manifest.

## 0.3.0

- Every report becomes a bead the team's schema accepts: kind, priority, `phase:idea`, repo, area, severity for a
  bug, and who sent it through which channel and on which version, in one `bd create`. The form asks whether
  something is wrong or wanted (preselected from the text) and, for a bug, whether you can still use it; never size
  or tags. What it cannot know is marked for the next sweep.
- A Heinzel agent files its own finding with the whole schema (`--fields`); an incomplete one is refused.
- The vocabulary comes from `bead-schema.toml`: a shipped copy, or a newer one in the tracker folder.

## 0.2.3

- Filter and sort reports, see sent and updated dates, and close your own new Beads reports.
- Bind new Beads reports to the authenticated workspace identity. Earlier reports remain visible to the workspace
  owner; they are not reassigned and cannot be closed from Issues.

## 0.2.2

- Give the Issues sidebar consistent horizontal spacing, including on narrow screens.

## 0.2.1

Requires Python 3.15; relocked.

## 0.2.0

Everything works in the app now; no step needs a terminal.

- Set up in the app: the Issues page asks for the folder with the Beads database, checks that it answers, and saves
  it (`connect`). Nothing is saved when the check fails. The app and the daemon follow the saved settings at their
  next use, without a restart.
- Open a report to read what you sent, the files you sent with it and its history: Sent, Being worked on, Done,
  Released in.
- Send a screenshot or a text file with a report from the app (up to 2 MiB), with Heinzel 0.9.45 or newer; the
  confirmation shows the file shortened. An older Heinzel offers text only.
- More labels: `issues.beads.extra_labels` (the "More labels" field in the setup form) gives every new report further
  labels, so a team's intake queue sees it.
- Your reports only: Issues lists and shows only items with the Issues label that were sent under your login name,
  and changes only items with the Issues label. `list` and `show` are private operations now, so they need your
  sign-in on the network interfaces.
- What you type can never be read by the tracker program as an option: every value goes as `--name=value`.
- The form says under which login name and with which labels a report is stored, before you send.
- The view opens no terminal any more: the `hz setup issues` and `hz issues submit` buttons are gone, and messages
  the app shows name no command.

## 0.1.1

Relock for Heinzel Core 0.9.40 (its AI extra adds pyjwt) and refresh the gallery.

## 0.1.0

- First release: report a problem or request something from the app or `hz issues submit`, and see it as
  Received, Being worked on or Done, with the release that shipped it.
- A task-tracking contract (submit, list, get, changes) with a built-in Beads connector; other trackers plug in
  through the `heinzel_issues.connectors` entry point.
- A notice when a report is being worked on, is done, or is released; open reports on Today.
- Send from the app: the view's form uses the typed-input `send` action (Heinzel 0.9.30+), confirmed before it
  runs; an older Heinzel gets the terminal command instead.
- Beads writes go through the methods of Heinzel's `Tracker` contract (core ADR 0141) with the sender as actor;
  no capability adapter is registered, so other trackers stay bound. Requires Heinzel 0.9.31.
- Opt-in only: in no standard set, and it says how to set it up until a reachable tracker is configured.
- Structured `issues.submit.*` and `issues.watch.*` log events, never with the typed text.
