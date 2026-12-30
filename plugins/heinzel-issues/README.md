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
  A finished one says first what was done, in the words of whoever closed it.
  Whoever owns this Heinzel may do this with every report. Everybody else sees only their own and can only close
  them. A Heinzel in a chat has none of these buttons: it can send a report, and close one sent in the same name.
- **When the tracker does not answer:** what you ask for is kept on this computer before the tracker is asked
  anything. It shows at once, marked as saving, and goes to the tracker as soon as that answers; the app, the page and
  the command line say which of your reports are only here so far. If the tracker refuses something, the page shows
  the old state again, says why, and offers to try again or to put it away. A line at the top counts what was refused
  and opens it, until nothing of it is left.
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
- **Notices:** every five minutes the daemon looks what became of the things you asked for, and tells you once each when
  work on one began, when it is done, which version has it, and when the Heinzel you use has it. Several at once are one
  notice. Of what others asked for, or what is not planned, it tells nothing. The first check after turning Issues on
  only remembers what is there.
- **Suggest a change:** where Heinzel offers it, you point at something and say what should be different. That becomes a
  report here, with its picture. Choose Issues as your tracker for it: see [Trackers](#trackers).

In **Settings → Issues**, use the saved Beads folder or enter a folder on the connected Mac that contains a
Beads database. The app checks the folder before saving the connection. When nothing is set up, the Issues page also
asks for the tracker folder;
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

**Settings > Connectors > Issues** has all of it. **Tracker** is a list of None, Beads and every installed connector.
**Other** takes the name of one that is not installed; one that was chosen before stays chosen and shows there.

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

"Yours" is what you asked for yourself. Whoever owns this Heinzel also finds there what somebody wrote down for them
and what a person sent from outside this Heinzel, because the tracker does not tell such a person from the owner. What
another person of this Heinzel sent, or a Heinzel found by itself, is not "Yours".

What you change waits in a small folder under Heinzel's state folder, readable by you only, until the tracker has it,
and is kept there for a day longer. What the tracker refused stays until you try it again or put it away. As long as
something is only there, Issues does not let you pick another tracker, because nobody would see it any more. When you
moved the folder, pick its new place: what waits goes along. A new tracker at the old place gets nothing of it. When the
old one is gone for good, the Issues page and `hz setup issues` show the words of what waits, and you can put it away;
then you can pick another tracker. When you switch Issues off, `hz setup issues` says how much waits; it goes to the
tracker once you switch it on again.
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

Heinzel files what you suggest in it with the tracker you chose. To make that this one, pick **issues** as Tracker under
"Which connector serves what" in Settings, or run `hz system config set capabilities.tracker issues`. Issues never takes
that place by itself, so installing it never unbinds or replaces the tracker other plugins (GitHub, Atlassian) use. It
is in that list also before Issues is set up. Set up a tracker on the Issues page of the Mac that receives your
suggestions. A Heinzel that cannot let a tracker wait to be chosen does not get this one offered.

Chosen as the tracker, Issues takes new suggestions, pictures and notes, and says how each suggestion stands. It answers
at once: a tracker that is in use gets them when it is free. Whatever reads your tracker, such as a playbook, sees of
every suggestion for the project it asks for: the title, how it stands and since when, what was done and in which
version, the labels, who sent it and who works on it. It never sees the rest of the words, the pictures or the
notes, nor anything else of this tracker.

## Privacy

What you send stays in the tracker you chose. New Beads reports carry the authenticated workspace identity and the
configured labels. The page shows whoever owns this Heinzel the whole tracker and lets them change it. Everybody else
sees and closes only the reports created by their own identity, and `hz issues list`, `show` and `close` keep to one's
own reports for the owner too. Reports created by older versions remain visible to the installation owner under the
old local login; they are not reassigned. The current workspace sign-in identifies the installation owner, so devices
sharing that sign-in share the same identity; it does not yet distinguish individual people. Tracker administrators
with direct database access can modify the board independently of Issues. Reading and sending need your sign-in to the
app. Issues stores what it has already told you and the changes that still have to reach the tracker, under Heinzel's
state folder, readable by you only. Notices are local.

## Develop

From this directory: `make setup`, `make check-fast`, `make check`, `make build`, `make acceptance`. The
integration tests create a temporary Beads database and need `bd` installed; they are skipped without it.
