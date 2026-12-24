# Issues

What is being worked on, what comes next, what got done, and where can you have it: one page, and you steer from it.
You never see the tracker behind it: no statuses of its own, no ids, no pull requests, unless you open the details.

It is not installed, bundled or recommended by default: it needs a Beads database you can write to (today the
private management repository). Add it with `hz system plugin add issues --confirm`. It needs Heinzel 0.9.94 or newer.
Until a tracker is set up the Issues page shows **Issue tracking is not set up** with a short form, never an error.
Everything after that happens in the app; no step needs a terminal.

## Use it

- **Ask:** the line at the top, **What should be different?**, and **Send**. Once you type, the page also asks whether
  something is wrong or you would like something (chosen from what you typed), whether you can still use it, and
  offers a picture or a text file (PNG, JPEG or text, up to 2 MiB). An answer is never needed to send.
- **See:** **Now** says who is on it, since when and how far it is; **Next** stands in the order it is taken; **Done**
  holds the last 14 days with the version you can have it in. Your own come first in each. A side panel and a phone
  show the three below each other, with Done folded. Filter by All, Yours, Bugs or Wishes, or search.
- **Steer:** a click opens a report beside the list: what was asked, its pictures, what happened so far, and a field for
  a note. **Do this next** moves it to the front, **Not needed any more** closes it, and **Open again** takes that back.
  Whoever owns this Heinzel may do this with every report, everybody else only with their own; a Heinzel in a chat
  can do none of it.
- **When the tracker is in use:** a change shows at once, marked as saving, and is written as soon as the tracker is
  free. If it is refused, the page shows the old state again, says why, and offers to try again.
- **On Today:** your open reports.
- **In a terminal:**

  ```sh
  hz issues board
  hz issues submit "The footer clock jumps by a pixel every minute"
  hz issues submit "Here is what I saw" --attachment shot.png
  hz issues submit "Saving crashes" --kind bug --usable workaround
  hz issues list
  ```

  `hz issues list --json` adds the details for agents and experts: the tracker, its id and status, and each pull
  request with its release. `hz issues show <id>` shows one.
- **Notices:** every five minutes the daemon looks for changes and tells you when a report is being worked on, is
  done, and when it is released. The first check after turning Issues on only remembers what is there.

When nothing is set up, the app says **Issue tracking is not set up** and asks for the tracker folder;
`hz issues list` says the same and names `hz setup issues`.

<!-- screenshots:start -->
## Screenshots

<img src="docs/assets/screenshots/issues-board.png" alt="The Issues page with a made-up tracker: what is being worked on, what comes next, what got done and where one can have it" width="960">

The Issues page with a made-up tracker: what is being worked on, what comes next, what got done and where one can have it

<img src="docs/assets/screenshots/issues-report.png" alt="One made-up report beside the list, in dark mode: what was asked, the picture sent with it, its way so far, a note and what one can do" width="960">

One made-up report beside the list, in dark mode: what was asked, the picture sent with it, its way so far, a note and what one can do

<img src="docs/assets/screenshots/issues-ask.png" alt="Asking for something takes one line; what kind it is and whether one can still use it open below once something is typed" width="960">

Asking for something takes one line; what kind it is and whether one can still use it open below once something is typed

<img src="docs/assets/screenshots/phone-issues.png" alt="The same made-up reports on a phone, one group below the other and Done folded" width="960">

The same made-up reports on a phone, one group below the other and Done folded

<img src="docs/assets/screenshots/today-open-reports.png" alt="Your open made-up reports on Today, in dark mode; done ones leave the list" width="960">

Your open made-up reports on Today, in dark mode; done ones leave the list

<details>
<summary>Command line</summary>

<img src="docs/assets/screenshots/cli-board.png" alt="The same made-up board through the real command line" width="960">

The same made-up board through the real command line

</details>

[Open the screenshot gallery](docs/assets/screenshots/index.html).
<!-- screenshots:end -->

## Set it up

In the app, open **Issues**, enter the folder that holds the Beads database and press **Set up issue tracking**.
Issues checks that the database answers before it saves anything, and works at once, without a restart. Under
**More options** you can name more labels for every new report (emptying the field clears them) and git clones
whose tags are releases.

In a terminal, `hz setup issues` asks the same. Or set it directly:

```toml
[issues]
tracker = "beads"

[issues.beads]
path = "~/Code/team-board"   # the folder with the .beads database
label = "heinzel-issues"      # what Issues gives each report, and the items it shows
extra_labels = ["intake"]     # optional: more labels for every new report, e.g. the one your team's queue reads

# export = "~/.local/state/steuermaschine/harbor/tracker.json"  # optional: sm's copy; empty finds it by itself

[[issues.releases]]
path = "~/Code/harbor"        # a clone on this computer; read, never fetched
names = ["core"]              # how notes name it: "core #12"
ref = "origin/main"
tags = "v*"
```

`hz system doctor` reports Issues as up while it is off, and as down with the reason when a chosen tracker does
not answer.

## Where the page gets it from

If sm looks after the tracker, it keeps a copy of it on this computer (`tracker.json`) and says beside it who works on
what (`flow.json`). The page reads these two files, so it never waits for the tracker. When there is no such copy, or it
is older than 15 minutes, the page asks the tracker itself and says "As of 13:05" if all it has is old. Without
`flow.json` it does not know who works on something or how far it is, and leaves that out.

On a tracker that several people share, "Yours" shows whoever owns this Heinzel every report a person asked for, not
only their own, because the tracker tells people from Heinzels but not the owner from other people.

What you change waits in a small folder under Heinzel's state folder, readable by you only, until the tracker has it.
A picture you sent gets a small preview beside it (at most 900 pixels wide and 60 KB); the page loads only previews.

## How "Released in" is found

Whoever works on a report notes the pull request in the tracker: `Fixed in #562`, `gh-562`, `plugins #38` or a
pull request link. Issues finds the merge commit whose subject ends in `(#562)` on the configured branch, then the
oldest release tag matching the pattern that contains it. A report with several pull requests is released when the
last of them is. The clone is only read; keep it fetched as you normally do.

## Trackers

Beads is built in: Issues runs `bd ... --json` in the configured folder, on this computer, and never syncs,
pushes or publishes. Other trackers (Linear, Jira, GitHub issues, cards in git) plug in behind the same contract,
described in [docs/CONTRACT.md](docs/CONTRACT.md), without a change to Issues or to Heinzel's core.

Issues writes to Beads through the methods of Heinzel's `Tracker` contract (core ADR 0141): each write runs
`bd --actor`, and a claim is Beads' atomic `--claim`. It registers no `tracker` capability adapter, so installing it
never unbinds or replaces the tracker other plugins (GitHub, Atlassian) use.

## Privacy

What you send stays in the tracker you chose. New Beads reports carry the authenticated workspace identity and the
configured labels. For Beads, Issues lists, reads or closes reports created by that identity. Reports created by older
versions remain visible to the installation owner under the old local login, but cannot be closed from Issues; they
are not reassigned. The current workspace sign-in identifies the installation owner, so devices sharing that sign-in
share the same identity; it does not yet distinguish individual people. Tracker administrators with direct database
access can modify the board independently of Issues. Reading and sending need your sign-in to the app. Issues stores
only what it has already told you, under Heinzel's state folder, readable by you only. Notices are local.

## Develop

From this directory: `make setup`, `make check-fast`, `make check`, `make build`, `make acceptance`. The
integration tests create a temporary Beads database and need `bd` installed; they are skipped without it.
