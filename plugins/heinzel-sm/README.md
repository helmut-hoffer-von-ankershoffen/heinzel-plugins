# heinzel-sm

See how Heinzel itself is made, in Heinzel: what is being worked on, what is finished, and where every change is; in one
sentence on Today, in the Mac's menu bar and on the iPhone, and on five tabs. Every fact comes from [steuermaschine](https://pypi.org/project/steuermaschine/) (`sm`), the
tool that ships Heinzel, through its own JSON output. The tabs only read. Issues and tickets are Heinzel's Tracker
(the heinzel-issues plugin), not a tab here.

You can also [write to the one who builds](#you-write-to-the-one-who-builds): one of your Heinzels hands on what you
write, and the answer comes back into its chat.

It is a developer plugin, not part of any profile: install it on purpose on each Mac that should show it
(`hz system plugin add heinzel-sm`). The iPhone app shows that Mac's workspace, so the cards follow you there.

```bash
hz sm flow        # every change under way: its station, time, worker, and what is stuck and why
hz sm factory     # hourly Core publications, work links, agent reports, open bugs and runner waits
hz sm releases    # the release in flight, its next step, the last published, accepted and live versions
hz sm queue       # each queued pull request with its reason, main's CI and the main-red advice
hz sm activity    # pull requests merged and opened, open ones by state, issue flow and the oldest P0 or P1
hz sm runners     # self-hosted runners, VM hosts, jobs, waits and the 7-day speed gain
hz sm performance # hz response times, memory and CPU per host, against the previous version
```

Use `hz sm factory --json` or the read-only MCP tool `sm_factory` for hourly publications and the links between work,
agents and pull requests. The helm wheel in the header opens Flow. The helm wheel in the footer
has the colour and the words of the sentence every tab begins with; behind it stand what is out of order in the parts,
the queue and the Core release. Today and the footer detail show the current candidate, its stage and elapsed time,
its TestFlight status, and the last accepted version. A publication estimate appears when at least three earlier
candidates have measured request-to-publication times.

Optional release notices are off by default. Enable Release Notices in SM settings for a timestamped notice when a Core
version passes its live check. Repeat checks of the same version are quiet. The first reading and each return after a
gap establish a new baseline.
Opening a notice takes you to Releases. The plugin never changes the release or queue.

## You write to the one who builds

A Heinzel that hands on what you write to the one who builds hz: usually an AI in a terminal, the coordinator. It is no
AI itself and uses none. Give the job to one Heinzel of yours: open its settings, choose “The coordinator” as its AI,
and write to it. This needs an hz that takes tasks from outside (`hz heinzel task-give`); an older one shows the choice,
but does not let you take it.

Within about ten seconds you read where your words are:

| You read | It means |
| --- | --- |
| Got it, the answer comes here. | The coordinator has read it. |
| It waits on the line, the coordinator is busy. | Somebody was there less than 15 minutes ago, and has not read it yet. |
| Nobody has been there since 14:02, your words are kept. If it can't wait, write in the Claude chat. | The same words are handed over as soon as somebody comes. |

It says this in the language of your message, German or English; when a message such as "ok" does not tell, in the one of
your last five. Write as many messages as you like: none is lost and none counts twice, also when hz starts again in
between. The answer comes later as a message of its own, word for word, with the beginning of your message above it. A
notice tells you, without a word of the answer; from 23:00 to 07:00 it waits for the morning, unless you wrote within the
15 minutes before or the coordinator says that it is urgent. If nobody has fetched your words for five minutes, one
notice says so. The notices need hz's background service.

**You can call it back.** What you stop is handed over only with the mark that you stopped it and that nobody may act on
it without asking you. A message you take back is not handed over any more. If somebody has it already, they are told
within half a minute while they wait, and with their next command at the latest. hz lets you stop or take back a message
until the sentence under it stands there; after that, write a new one.

**Pictures go along**: the coordinator gets them as a file on this Mac. Of any other file only its name gets there, and
the sentence under your message says so.

Only what you type into this chat counts as yours. What came through a link, a shared page, a terminal or another
program is handed over as a hint, never as an order. Jobs, cards and other Heinzels are not handed on at all.

### For the one who builds

```bash
hz sm line-wait --take --named Aster   # take the line over and wait; ends when there is something to read
hz sm line-got 12 --line 4 --wish      # I have message 12, and it is a wish: it goes into sm's list, once
hz sm line-got 13 --line 4 --no-wish   # I have it, and there is nothing to do but to answer
hz sm line-got 14 --line 4 --nothing-owed   # I have it, and it needs no answer, such as a thanks
hz sm line-say 12 - --line 4 < answer.txt   # the answer, from stdin; --urgent sends its notice at night, too
hz sm line-say 15 16 17 - --line 4 < answer.txt   # one answer to several messages of one chat
hz sm line-wait --line 4               # wait again with the same number
hz sm line-status                      # who holds the line, what is open, which answer does not stand in the chat
```

Give the answer on stdin. Words in the command itself, `hz sm line-say 12 "It is live." --line 4`, can be read by every
other user of this Mac while it runs. `--wish` hands the person's words to `sm doc ask` in just that way, for sm takes
them in no other yet.

Each has `--json`. No MCP tool belongs to them, and no Heinzel can call them. Whoever took the line over last holds it;
the one before is told to stop, and nothing it says counts any more.

| Exit | Means |
| --- | --- |
| 0 | There are messages; an answer can't be shown (`why` is `not-shown`); it is done; the answer stands in the chat |
| 1 | Refused, with the reason in one sentence |
| 2 | A wrong call, with what is missing |
| 3 | Somebody else took the line over: stop here |
| 4 | hz has been gone for ten minutes; said once for each outage |
| 75 | Nothing came in the time; or the answer is kept, and the next wait brings it |

A message is open until somebody says `line-got` or `line-say`. Whoever only fetched it and then ended has not had it:
it comes again, marked `again`. After a crash, use `line-wait --take`, not the old number. A message you wrote to
another AI that then failed becomes an open `typed` message once the chat has this option. After `--take`, `owed` names
what somebody had and never answered, with its wish and how that stands, and each wish that is not in sm's list yet,
also an answered one. `--wish` runs `sm doc ask` and is the only thing the plugin writes into sm; when sm breaks off in
between, it is not run a second time, and the command says that you should look. When sm is only busy (exit 75), nothing
was written, and the next `--wish` asks again. Until then `line-status` and, after `--take`, `owed` name the message as
a wish that is not in sm's list, also when it has its answer; one you stopped or took back is dropped.

`mark` says that the person has called a message back: "stopped by the person: do not act on it, ask" or "taken back by
the person: do not act on it". `--wish` is refused for such a one. When that happens to a message you have, `changed`
names it once, in a wait that ends for it or with your next `line-got` or `line-say`; if it is a wish by then, take it
off sm's list yourself. Only a stop by the person counts: an hz that ends in the middle of a turn is none.

`pictures` has the path of each picture. They come with the turn of their own message, so one that was written while an
earlier message was being answered may follow later, in `changed`.

An answer hz can't show is no secret. When hz ends while the Heinzel gives an answer out, it is given again, half a
minute after the first try and five minutes after the second. If the third is cut off as well, the wait ends and names
the answer with its number, its code and the reason; say it again, also in the same words. It also names one that hz
refuses for more than a minute, for example because the chat has another AI now, or holds back for more than ten; that
one is tried on while somebody waits. Each holder hears it once, and a new one after `--take` always.

### What is kept, and where

Everything stands in the folder `sm-line` in hz's state folder (`hz system info` names it), readable by you alone, the
pictures in `pictures` in it. The plugin sends it nowhere; whoever waits reads it, and an AI in a terminal sends what it
reads to its company. It stays until you delete that folder, also what you took back and what you delete in the chat; do
that only while nobody waits. Whoever can run programs as you on this Mac can read it and take the line over: the name
they give proves nothing.

`line.jsonl` is one JSON object a line, only ever added to. Each has `v` (1), `at` (UTC) and `kind`; a reader passes over
what it does not know.

| `kind` | Fields | Written when |
| --- | --- | --- |
| `taken` | `line`, `by` | somebody takes the line over |
| `chat` | `chat`, `after` | a chat is new to the line; what stands there up to the place `after` does not count |
| `message` | `n`, `chat`, `id`, `seq`, `heinzel`, `said_at`, `came`, `text`, `files` | you wrote; `came` is `typed`, or `link`, `page`, `command` for a hint |
| `handed` | `n` (a list), `line` | messages were shown to the one who builds |
| `got` | `n`, `line`, `wish`, `owed` | they have it; `owed` is there, and false, when it needs no answer |
| `ended` | `n`, `how` | hz's turn for a message has its end: `replied`, `stopped` by you, or `withdrawn`, taken back by you |
| `kept` | `n`, `pictures` | pictures came with it; for each what you called it, and its name in `pictures` |
| `wish` | `n`, `stage` | `asking` before `sm doc ask` runs, `asked` after it, `busy` when sm wrote nothing |
| `said` | `n`, `k`, `code`, `line`, `text`, `urgent`, `also` | an answer is kept; `code` is its own, `also` the other messages it answers |
| `given` | `code`, `try`, `task` | hz has it as a task; three tries at most |
| `asked` | `code`, `turn` | the Heinzel gives it out in this turn |
| `shown` | `code` | hz's own record of the chat has the whole reply of such a turn |
| `lost` | `code` | the third try was cut off, too: it is given up |
| `unshown` | `code`, `line`, `why` | this holder has heard that it does not stand in the chat |
| `told` | `key` | a notice went out |
| `gone`, `back` | `since`; none | a wait ended as hz was gone; hz is there again |

Beside it lie `lock`, held for each write, and `waiting`, held for as long as somebody waits; its time is the last sign
of them.

## The card on Today, and the tabs

The **How hz is made** card shows which release is in progress and how far it has come. Open it for the full Flow
view. The footer shows the same release and keeps the last accepted version separate.

One page with five tabs, each its own route under `/plugins/sm/`.

| Tab | Shows |
| --- | --- |
| `flow` | How it goes, in one sentence; a living picture of every change on its way to your Macs; what you asked for and about when it is there; what is new for you; what else is worked on; speed and quality |
| `issues` | How many issues came and went, how urgent the open ones are, the issues closed on each of the last 7 days, and the history of the bugs |
| `pull-requests` | What needs somebody and whom; the line from work to the program; what got in, by the hour or by the day; behind one sentence each: how long it takes, the program now, every pull request with its reason |
| `releases` | What is on its way, the version on Dev and Stable (and on Beta once it has one), the test versions of the last 24 hours or 7 days |
| `machines` | How many test machines work and which Mac waits, and for what; the test on each place; the last 24 hours of every Mac; behind one sentence each: jobs, what runs behind the scenes, how fast hz answers, what went live |

The former addresses `overview`, `deployments`, `runners`, `fleet` and `performance` lead to the tab, and the part of
it, that took their place.

The card is offered in the Mac's menu bar window too. The tabs need nothing from Heinzel beyond plugin SDK 1.

## Where the facts come from

The tabs, the card and the commands above them only read. One command writes: `sm doc ask`, for `hz sm line-got --wish`.

| Subject | sm commands (read only, `--format json`) |
| --- | --- |
| Flow | `sm flow`, `sm flow --hours 168`, `sm flow --history` |
| Releases | `sm status --releases`, `sm why`, `sm release`, `sm why VERSION` |
| Merge queue | `sm why`, `sm queue list`, `sm why main`; while main is red also `sm work list` and `sm work stats --by worktree`, to see whether somebody mends it and since when |
| Activity and factory history | `sm status --activity` |
| Factory assignments | `sm work stats --by worktree`, `sm work agents list` |
| Factory PR and release links | `sm queue list`, `sm release`, `sm why`, `sm status --metrics` |
| Runners | `sm status --runners` |
| Performance | `sm status --performance` |

Each answer is reused for five minutes (`cache_seconds`; the activity statistics for `stats_cache_seconds`), so a phone
and a Mac looking at the same card run `sm` once. An older answer is shown at once while a fresh one is read.

When something is missing, the card says so in words instead of failing: `sm` not found (with the install command),
`sm` without a Heinzel project, `gh` not installed or signed out (`gh auth login`), `sm` busy or too slow, an `sm`
too old for a command ("Needs sm ≥ the version with --activity") or no snapshot yet.

## Every Mac runs its own sm

The plugin calls the local `sm --format json ...` on every Mac; nothing goes over ssh. Which Mac writes is not the
plugin's business: `driver` in `config/hosts.toml` says, and `hz sm runners` shows this Mac's role ("This host: Air · CI
runner · controller: Mini"). The Merge queue card and the Pull requests tab say when each pull request is expected on
main; how long the whole queue takes stands behind "How long it takes". A pull request "waits for a Mac" when only Mac
tests are left, none of them runs and no Mac is free; how many jobs are before it needs an sm whose `sm status --runners`
lists `jobs_waiting`. The Machines tab has one row per Mac of `hosts.toml` with the job in each of its VM slots. A job is
named after the change it belongs to, where `sm flow` ties the VM to one (a worker with the key `vm:<VM name>`) or exactly
one change has its pull request or branch. An empty slot says why it is empty, a Mac that did not answer says so, and a Mac
whose VMs start from an older image than the newest is marked. The page calls a VM a test machine and a slot a place. The
chart shows the places open and in use on every Mac over the last 24 hours; "Details" says how busy its processor was and
when memory was short.

## The flow

Every tab begins with the same sentence and the same clock. **24 hours** or **7 days** is chosen once, at the top; the
sentence and every number follow it, on all five tabs, and the browser remembers it. A number that does not depend on it
says "now".

The sentence is one judgement (`_first.py`). **Red** means that something is stuck: hz does not pass its own tests,
nothing gets in, or no test version passed. It says since when, whether somebody mends it, and what waits for that:
"Stuck since 10:47: hz does not pass its own tests. An agent is on it since 10:55. When it is mended is not known yet.
Until it is mended, the 4 changes being tested cannot get in." If nobody is on it, that is red, too. Who mends it comes
from sm alone: a pull request in the queue that repairs main, or an issue somebody has taken that says main is red or
names the failed run or its commit. Since when is the time that issue was assigned, and only if main was red by then.
While main's tests run again, the sentence says when they are usually through. Where sm cannot tell, it says that. The
picture has a red barrier at the place where these changes stand still. **Amber** means that something waits for you,
that somebody holds everything back, that a change is stuck and nobody is on it, that a change stands still for more
than a day, or that the newest test version failed. **Green** is all else, with how many changes came to your Macs.
On a good day it says all the same what got worse, the two worst things at most: "Today goes well, but slower than in
the days before, and more bugs were found." "Slower" is said only when no way to the Macs got faster; else it says
which one is slower: "a begun change takes longer". What a number prints alike did not get worse.

"Waits for you" is only what no program can do, such as a sign-in that ended. "Stuck" is a change that does not go on by
itself; beside it stands whether an agent looks at it or nobody is on it. What is stuck in the picture and has nobody is
what the first sentence counts. A begun change on which no agent of this Mac works is not called stuck, as sm does not
see the agents of the other Macs; the page says just that. Nor are the pull requests of a robot that updates packages:
for seven days they stand as "6 automatic updates, taken in together", after that they count as stuck. sm does not name
the author, so the page goes by the branch (`dependabot/`), or by the robot's fixed title ("Bump the web group with 9
updates") when sm knows no branch, no issue and nobody who asked for it.

**The picture** shows every change as one sign on its way: not begun, being built, being reviewed, being tested, next test
version, on your Macs. A seventh step, out for everybody, is there only once a stable version of hz holds a change of the
time. Under each number stand a few words that say why; a click opens the step. A test version that failed is in the
picture while it is the newest; once a later one passed, it stays as a red mark in the bar of the day. One play lets the
day run again; with reduced motion the bar can be drawn by hand. One line under the picture says what the signs of the
changes mean, the other signs are explained behind the (i).

A Mac has the newest test version when the version sm last measured there is that one or a later one. It does not have it
when sm looked after that version had passed its tests and saw an older one. Between the two nobody knows, and the page
says "seen on 2 of your 3 Macs".

**What you asked for** is the first list: each wish, where it is, and about when it is there. That time is the usual time
of the steps before it and of a test version, rounded up to ten minutes. While hz does not pass its own tests, or when a
step takes far longer than usual, there is no time. A change that goes on after a part of it came to your Macs is called
"Second part".

**New for you** has three lines at most, in the words the builder wrote for a person (`says` in `sm flow`); the plugin
never makes up such a sentence. **Finished** says one time, the one from which a change can be used on your Macs, and the
same sum as the sentence and the picture. A repair without such words is called "Mended: ". Upkeep that nobody would
notice stands only behind "all".

**The numbers** are six cards, each with how it stands against the 7 days before, its goal and its curve over the chosen
time. A gap in a curve is a time nobody recorded. The name of a card opens the longer past. **The (i)** beside a number
says where it comes from and when it was read, what is counted, how it is worked out and what is missing. **A test version
is called by its time**, "Test version of 14:43". Its number stands where its details are.

The same number on two tabs is the same function (`_truth.py`): how many changes wait, the longest step, how long it takes
to get in, what got in, day by day too, what came to your Macs, and the state of a test version. Where the queue and the flow disagree, the one
that was there last is right: a change that got in no longer waits, and a pull request that only carries others is no
change.

An unknown stays unknown, and what sm could not read stands under the sentence. The page reads once a minute and does
nothing while it is hidden. An sm without `sm flow --hours` has no 7 days yet, and the page says so. With an sm that has
no `sm flow` the tab says that and shows the older Overview below.

## The factory report

`hz sm factory` and the older Overview share these observations.

Select **RCs** and open the current version for its release PR, observed jobs and timing.
The GitHub publication estimate adds the median **RC request → GitHub** interval to the
recorded UTC request. It requires three or more matched results among the four latest
Core versions. A new refresh cannot move the request time. If the estimate has passed,
the detail shows how late it is. Conflicting or stale reports and known blockers suppress
the estimate. PyPI availability and acceptance are separate milestones.
The same timing and evidence are in `flow.rcs.items[].eta` and `timing_detail` in the
factory CLI and MCP response.

Select **PRs** to see failed checks, conflicts and outdated branches first. Select a release
to inspect running jobs. A job link requires the same Core repository, release branch and
open pull request. The **Beads** tab distinguishes open features from work currently assigned.
In `hz sm factory --json` or MCP, `flow.prs.items[].inspect_command` gives a read-only GitHub
check when the cause is known. Use `flow.beads.ready_command` to check tracker readiness before
starting a feature. An open feature may still have dependencies.

The **Agent factory** shows open beads, recorded worktrees and branches, open pull requests including drafts, and
Core release candidates and stable releases in flight or published in the latest 24-hour window. Bead details cover
building and review. Select a stage to inspect its rows, use **Filter work** to narrow them, and select a row to
follow recorded links to other stages. Links use bead IDs, agent assignments and reported parent IDs, or a PR number or release target in
the same repository. A branch name alone cannot establish a link.

Agent assignments come from sm. On builds that expose only routes, the Agents stage shows routes for beads in
building or review, with activity unverified. Subagents require explicit parent links from sm. When those links are
unavailable, the subagent total is unknown. A dash indicates an unknown total, and partial sources may still
provide individual rows.

The publication charts count Core RCs and stable releases separately in hourly buckets over 24 hours, ending at
the activity observation in UTC. The RC goal is four per hour. Open bugs shows 14 daily totals across all priorities
for open, in-progress and blocked bugs, with a goal of zero. Unknown samples appear as gaps. Hover, tap or focus
a chart and use the arrow keys, Home and End to inspect an observation. Select a bar to keep it in view across
refreshes while it remains in the sample. **Latest** returns to the current reading.

It refreshes every minute while open, using each source's normal cache or snapshot cadence. The source labels
give the age and availability of each report. In snapshot mode, the producer includes the read-only worktree and
agent reports.

Select an arrow between stages, then an interval if more than one has measurements. Each history keeps up to
24 observations in completion order. SM records new assignments as work begins. An undated assignment stays
unknown. Matching an assignment to an opened PR requires an unambiguous repository and branch and no conflicting
bead evidence. Older producers can still show queue entry to merge for PRs matched by repository and number.

RC durations require an explicit request and a matching GitHub publication. A completed PyPI upload can also
be timed from publication. The last candidate and stable publication must share a Core version. This interval
does not establish which changes shipped. A missing interval stays empty.

In `hz sm factory --json` and `sm_factory`, `connections[].samples` contains each observation's label, timestamp and
duration in minutes. An additional clock, when present, has its own samples, median and source time in
`connections[].secondary`. Adjacent summaries use their own labelled populations. Estimates on `flow.prs.items[].eta`
require a current green main, an eligible PR and a unique, unexpired forecast. Refreshing a snapshot preserves its
absolute deadline. The workflow briefly highlights selections, recorded links and changes to counts. The operating
system's reduced motion preference disables these transitions.

**Releases** shows what is on its way, the channels and the test versions of the chosen time. The goals, the tokens and
where the time goes are in `hz sm releases`; sm computes them (`sm status --releases`). **Issues** contains
quality history. Swipe or choose a dot to inspect other measures. Open a disclosure for the full list of jobs,
PRs or events. **Machines** distinguishes a host's offered slots, VMs already in jobs and free capacity,
and says where hz does not update itself, why and since when (`hosts[].updates` of `sm status --performance`).
Unreachable hosts do not contribute free slots.

Optionally a Mac can read snapshots instead of asking sm on every read, because sm needs gh and gh keeps its token in
the login keychain, which only the person's own session can open:

```bash
hz sm producer-install   # a launchd agent in your session, with local reads of the workers and the flow every minute
hz sm snapshot           # run a full round by hand
hz sm producer-remove    # stop it; the files stay
```

The producer runs a full round every five minutes and honors refresh requests from bead writes, coalescing
requests within a minute. It reuses fresh activity statistics for `sm.stats_cache_seconds` (ten minutes by default).
Between rounds it runs only `sm work agents list` and `sm flow`, two local reads, with package downloads disabled. Worker
reports still expire ten minutes after the worker reported. Scheduled rounds are disabled with
`sm.read_from = "sm"` or when another Mac produces the snapshots. Run `hz sm producer-install` once
after updating to pick up the new launchd schedule.

Each answer is written atomically to `~/Library/Caches/heinzel-sm/<command>.json` as
`{format, generated_at, command, exit_code, data | error}`
(`sm.read_from = "auto"` switches to them once the agent is installed). Every card shows how old its facts are, and
after `sm.stale_minutes` (15 by default) it shows **stale**. Slow statistics have an additional
`sm.stats_cache_seconds` allowance.

One producer serves every Mac, so GitHub is asked once. Install it on one Mac (best the one that drives the queue)
and on every other Mac name that one; its files are then read over SSH (key-based, `ssh NAME true` must work):

```bash
hz system config set sm.snapshot_host build-mac
```

## What a Mac needs

- **Every Mac:** `sm` with its Heinzel plugin (`uv tool install steuermaschine --with steuermaschine-heinzel`;
  without it the plugin runs `uvx --from steuermaschine --with steuermaschine-heinzel sm`), `gh` signed in, and a
  Heinzel project for sm. The smallest `~/.config/steuermaschine/config.toml` the read commands work with:

  ```toml
  [project]
  name = "heinzel"
  plugin = "heinzel"

  [github]
  repo = "OWNER/heinzel"

  [heinzel]
  queue_records_dir = "/Users/YOU/Code/RECORDS"          # a checkout of the records repository (notes, tickets)
  coord_document = "/Users/YOU/Code/RECORDS/AGENTS.md"   # its tracking document
  ```

  Without `queue_records_dir`, `sm why` and `sm queue list` fail; without `coord_document`, `sm work list` fails.
  `queue_records_dir` is a checkout of the management repository: its `config/hosts.toml` names the Macs and the driver.
  No Core checkout is needed for the read commands.

Under launchd hz's PATH is short: the plugin also looks in `~/.local/bin`, `/opt/homebrew/bin` and `/usr/local/bin`.

## Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `sm.executable` | empty | Path to `sm`; empty: `sm` on PATH, else `uvx --from steuermaschine --with steuermaschine-heinzel sm` |
| `sm.read_from` | `auto` | `snapshots`, `sm` (run sm on every read) or `auto` (snapshots once this Mac runs the producer) |
| `sm.snapshot_dir` | `~/Library/Caches/heinzel-sm` | Where the producer writes |
| `sm.snapshot_host` | empty | SSH name of the Mac whose snapshots this Mac reads (same `snapshot_dir`); empty: its own |
| `sm.stale_minutes` | `15` | After how many minutes a card says its facts are stale |
| `sm.runner_label` | `heinzel-mac` | The self-hosted runner label whose running jobs the Machines tab lists, together with `LABEL-ci` and `LABEL-release`. Counts cover the sampled repository. Jobs labelled only for a host are outside this family. |
| `sm.cache_seconds` | `300` | How long one `sm` answer is reused |
| `sm.stats_cache_seconds` | `600` | How long the activity statistics are reused |

`hz system doctor` reports which `sm` the plugin found.

<!-- screenshots:start -->
## Screenshots

<img src="docs/assets/screenshots/flow-tab.png" alt="The Flow tab: how it goes in one sentence, every change as one sign on its way to your Macs, then what you asked for and what is new — a made-up day" width="960">

The Flow tab: how it goes in one sentence, every change as one sign on its way to your Macs, then what you asked for and what is new — a made-up day

<img src="docs/assets/screenshots/flow-over-time.png" alt="Flow over 7 days: one switch at the top, and every number with its curve and its target; a click goes further back — made-up data" width="960">

Flow over 7 days: one switch at the top, and every number with its curve and its target; a click goes further back — made-up data

<img src="docs/assets/screenshots/flow-story.png" alt="The way of one change: its steps with their real times, and since when it can be used — a made-up day" width="960">

The way of one change: its steps with their real times, and since when it can be used — a made-up day

<img src="docs/assets/screenshots/phone-flow.png" alt="On a phone the line runs from top to bottom, and everything on it is a finger high — a made-up day" width="960">

On a phone the line runs from top to bottom, and everything on it is a finger high — a made-up day

<img src="docs/assets/screenshots/releases-tab.png" alt="The Releases tab: what is on its way, the version on each channel, and the test versions of a day — fictional sm answers" width="960">

The Releases tab: what is on its way, the version on each channel, and the test versions of a day — fictional sm answers

<img src="docs/assets/screenshots/today-sm.png" alt="Today shows the current release, its measured publication estimate, TestFlight and the last accepted version" width="960">

Today shows the current release, its measured publication estimate, TestFlight and the last accepted version

<img src="docs/assets/screenshots/machines-tab.png" alt="The Machines tab: what each Mac tests now, why one waits, where hz does not update itself, and the last 24 hours — fictional sm answers" width="960">

The Machines tab: what each Mac tests now, why one waits, where hz does not update itself, and the last 24 hours — fictional sm answers

<details>
<summary>Command line</summary>

<img src="docs/assets/screenshots/cli-queue.png" alt="The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers" width="960">

The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers

</details>

[Open the screenshot gallery](docs/assets/screenshots/index.html).
<!-- screenshots:end -->
