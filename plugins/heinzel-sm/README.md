# heinzel-sm

Watch Heinzel's releases, merge queue, activity and CI runners in Heinzel itself: on Today, in the Mac's menu
bar and on the iPhone. Every fact comes from [steuermaschine](https://pypi.org/project/steuermaschine/) (`sm`), the
tool that ships Heinzel, through its own JSON output. The plugin only reads. Issues and tickets are Heinzel's Tracker
(the heinzel-issues plugin), not a tab here.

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
agents and pull requests. The helm wheel in the header opens Flow. Focus the footer's helm wheel for runner or data problems, the merge queue, Core release and hourly publication counts. Inspect the Releases card on Today or in the Mac menu for the same pace.

Optional release notices are off by default. Enable Release Notices in SM settings for a timestamped notice when a Core
version passes its live check. Repeat checks of the same version are quiet. The first reading and each return after a
gap establish a new baseline.
Opening a notice takes you to Releases. The plugin never changes the release or queue.

## Today cards and tabs

One page with five tabs, each its own route under `/plugins/sm/`; each card's Open button goes to its tab.

| Tab | Shows | Card on Today |
| --- | --- | --- |
| `flow` | The living picture: every change from asked for to released, who works on it, what is stuck, the last 24 hours to play back | the footer item: active problems, queue, release and Core pace |
| `issues` | Per repository, a 14-day chart of merges and closed issues, open pull requests to tap through | Activity: open pull requests by state, merges today and open bugs |
| `pull-requests` | What is stuck and who has to move; the line from work to the merge queue to main; the merges of the last 24 hours; behind one sentence each: how long it takes, main, every pull request with sm's own reasons | Merge queue: main's CI, linked numbers and the next action |
| `releases` | What is on its way, the version on Dev, Beta and Stable, the release candidates of the last 24 hours; behind one sentence each: targets, where the time goes, levers, tokens, steps, products | Heinzel releases: phase, last-hour publications, stable and the latest accepted candidate |
| `machines` | How many cores work and which Mac waits, and for what; the job in each VM slot; the last 24 hours of every Mac; behind one sentence each: jobs, coordination, how fast hz answers, what went live | CI runners: online and busy, jobs now, the last 24 hours |

The former addresses `overview`, `deployments`, `runners`, `fleet` and `performance` lead to the tab, and the part of
it, that took their place.

The cards are offered in the Mac's menu bar window too. The tabs need nothing from Heinzel beyond plugin SDK 1.

## Where the facts come from

| Subject | sm commands (read only, `--format json`) |
| --- | --- |
| Flow | `sm flow`, `sm flow --history` |
| Releases | `sm status --releases`, `sm why`, `sm release`, `sm why VERSION` |
| Merge queue | `sm why`, `sm queue list`, `sm why main` |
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
whose VMs start from an older image than the newest is marked. The chart shows VM slots open, VMs up and VMs at work, the
processor and short memory of every Mac over the last 24 hours.

## The flow

The line runs from **Asked** over building, review, checks, merge queue, main and release candidate to **Released**.
Each change is one mark: a bug looks like a bug, a feature is a disc, a chore a ring; a second ring means you asked for
it, an exclamation mark that it is stuck. The river is as wide as the time work usually spends at a station, and the
slowest stretch says so. Agents and VMs stand below the change they work on; a release candidate is a train with its
changes aboard.

- **Open anything** with a click, a tap or Enter: its story in sentences, the time of each step against the usual one,
  why it is stuck, and its links. Escape closes.
- **Play the past** with the slider or the button, at 60 or 600 times the speed. After a longer absence the page says
  what happened since you looked and offers to play it.
- **Filter** by yours, bugs or stuck; search by words, number or version. From twelve changes on, a station stacks the
  rest behind a count that opens the list.
- **Keyboard:** arrows go along the line and into a station, Home and End to its ends. A screen reader gets the same as
  a list with the same sentences. On a phone the line runs down and the story comes from below. With reduced motion
  nothing glides.

- **The numbers** below say what they count and over which time. The switch **Now | Over time** shows them all as curves,
  for the last 24 hours, 7, 30 or 90 days, as far back as sm has records; the stations follow, with how many changes
  were there and how long they stayed. Point, tap or use the arrow keys to read a day. A gap is a time nobody recorded.
  The browser remembers the choice. An sm without `sm flow --history` has no switch.

"Usually" means that half of the changes that left a station in the last 24 hours stayed less; "faster" and "slower"
compare that with the 7 days before. An unknown stays unknown, and what sm could not read stands above the picture. The
page reads once a minute and does nothing while it is hidden. With an sm that has no `sm flow` the tab says so and shows
the older Overview below.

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

**Releases** shows the builds of the last hour, the channels Dev, Beta and Stable, eight results against their targets,
where the time of a build goes and five levers, then the release stages. sm computes every number (`sm status --releases`);
with an older sm the tab keeps the throughput, lead time and acceleration galleries. **Issues** contains
quality history. Swipe or choose a dot to inspect other measures. Open a disclosure for the full list of jobs,
PRs or events. **Machines** distinguishes a host's offered slots, VMs already in jobs and free capacity.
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

<img src="docs/assets/screenshots/flow-tab.png" alt="The Flow tab: every change from asked for to released, the slowest stretch, workers and release candidates — a made-up day" width="960">

The Flow tab: every change from asked for to released, the slowest stretch, workers and release candidates — a made-up day

<img src="docs/assets/screenshots/flow-over-time.png" alt="The numbers of Flow over time: every one as a curve, with its target and its gaps — a made-up month" width="960">

The numbers of Flow over time: every one as a curve, with its target and its gaps — a made-up month

<img src="docs/assets/screenshots/flow-story.png" alt="One click opens the story of a change: its way, the time of each step against the usual one, and its links — a made-up day" width="960">

One click opens the story of a change: its way, the time of each step against the usual one, and its links — a made-up day

<img src="docs/assets/screenshots/phone-flow.png" alt="On a phone the line runs down, and a tap opens the story from below — a made-up day" width="960">

On a phone the line runs down, and a tap opens the story from below — a made-up day

<img src="docs/assets/screenshots/releases-tab.png" alt="The Releases tab: what is on its way, the version on each channel, and the release candidates of a day — fictional sm answers" width="960">

The Releases tab: what is on its way, the version on each channel, and the release candidates of a day — fictional sm answers

<img src="docs/assets/screenshots/today-sm.png" alt="Releases, merge queue, CI runners and issues on Today — fictional sm answers" width="960">

Releases, merge queue, CI runners and issues on Today — fictional sm answers

<img src="docs/assets/screenshots/machines-tab.png" alt="The Machines tab: how many cores work, the job in each VM slot, why one waits, and the last 24 hours — fictional sm answers" width="960">

The Machines tab: how many cores work, the job in each VM slot, why one waits, and the last 24 hours — fictional sm answers

<details>
<summary>Command line</summary>

<img src="docs/assets/screenshots/cli-queue.png" alt="The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers" width="960">

The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers

</details>

[Open the screenshot gallery](docs/assets/screenshots/index.html).
<!-- screenshots:end -->
