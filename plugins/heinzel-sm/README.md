# heinzel-sm

Watch Heinzel's releases, merge queue, activity and CI runners in Heinzel itself: on Today, in the Mac's menu
bar and on the iPhone. Every fact comes from [steuermaschine](https://pypi.org/project/steuermaschine/) (`sm`), the
tool that ships Heinzel, through its own JSON output. The plugin only reads. Issues and tickets are Heinzel's Tracker
(the heinzel-issues plugin), not a tab here.

It is a developer plugin, not part of any profile: install it on purpose on each Mac that should show it
(`hz system plugin add heinzel-sm`). The iPhone app shows that Mac's workspace, so the cards follow you there.

```bash
hz sm factory     # hourly Core publications, work links, agent reports, open bugs and runner waits
hz sm releases    # the release in flight, its next step, the last published, accepted and live versions
hz sm queue       # each queued pull request with its reason, main's CI and the main-red advice
hz sm activity    # pull requests merged and opened, open ones by state, issue flow and the oldest P0 or P1
hz sm runners     # self-hosted runners, VM hosts, jobs, waits and the 7-day speed gain
hz sm performance # hz response times, memory and CPU per host, against the previous version
```

Use `hz sm factory --json` or the read-only MCP tool `sm_factory` for the same observations as Overview.
The rocket in the header opens Overview. Focus the footer rocket for runner or data problems, the merge queue, Core release and hourly publication counts. Inspect the Releases card on Today or in the Mac menu for the same pace.

Optional release notices are off by default. Enable Release Notices in SM settings for a timestamped notice when a Core
version passes its live check. Repeat checks of the same version are quiet. The first reading and each return after a
gap establish a new baseline.
Opening a notice takes you to Releases. The plugin never changes the release or queue.

## Today cards and tabs

One page with eight tabs, each its own route under `/plugins/sm/`; each card's Open button goes to its tab.

| Card | Shows | Its tab |
| --- | --- | --- |
| Heinzel releases | Release phase, last-hour publication counts, stable and the latest accepted RC | `releases`: the stages of the newest version and sm's notes |
| Merge queue | Main CI, linked PR numbers and the next action | `pull-requests`: full titles, reasons and the verdict |
| Activity | Open pull requests by state, PRs merged today and open bugs, with daily trends | `issues`: per repository, a 14-day chart of merges and closed issues, open pull requests to tap through |
| CI runners | Runners online and busy, jobs on the runner label now, the last 24 hours, the macOS queue wait | `runners`: VMs per host, job history with durations, hosted against self-hosted waits, the 7-day speed gain |
| — | — | `overview`: Agent factory, delivery by product and recent events. `deployments` includes releases, merges, successful CI and failed jobs |
| Footer item | Active problems, queue, release, Core pace and the age of the evidence; opens Overview | `fleet`: the VMs each Mac offers (read only until sm can change it) and each part's state |
| — | — | `performance`: response times, memory and CPU of hz per host over 24 h, 7 d and 30 d, with version markers and the change against the previous version |

The cards are offered in the Mac's menu bar window too. The tabs need nothing from Heinzel beyond plugin SDK 1.

## Where the facts come from

| Subject | sm commands (read only, `--format json`) |
| --- | --- |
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
plugin's business: `driver` in `config/hosts.toml` says, and the header of the Queue and Runners tabs shows this Mac's
role ("This host: Air · CI runner · controller: Mini"). The Merge queue card and the Pull requests tab show the ETA (the whole queue and each pull
request) and the stats; the Runners tab lists every Mac of `hosts.toml` with its availability (online, idle, busy 2/2,
gated with the reason, offline) and the jobs on both labels `heinzel-mac` and `heinzel-mac-ci`.
Once sm reports them, it also shows each Mac's golden VM image and flags the ones behind the newest.
Cores are squares and memory is a bar in GB, in the sizes each Mac reports; the Runners tab adds both VM slots per Mac
and a chart of slots open, VMs up and VMs in a job over the last 24 hours.

## Overview and tabs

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

Overview refreshes every minute while open, using each source's normal cache or snapshot cadence. The source labels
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
with an older sm the tab keeps the throughput, lead time and acceleration galleries. **Activity** contains
quality history. Swipe or choose a dot to inspect other measures. Open a disclosure for the full list of jobs,
PRs or events. **Control** distinguishes a host's offered slots, VMs already in jobs and free capacity.
Unreachable hosts do not contribute free slots.

Optionally a Mac can read snapshots instead of asking sm on every read, because sm needs gh and gh keeps its token in
the login keychain, which only the person's own session can open:

```bash
hz sm producer-install   # a launchd agent in your session, with local worker reads every minute
hz sm snapshot           # run a full round by hand
hz sm producer-remove    # stop it; the files stay
```

The producer runs a full round every five minutes and honors refresh requests from bead writes, coalescing
requests within a minute. It reuses fresh activity statistics for `sm.stats_cache_seconds` (ten minutes by default).
Between rounds it runs only `sm work agents list`, a local read, with package downloads disabled. Worker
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
| `sm.runner_label` | `heinzel-mac` | The self-hosted runner label whose running jobs the Runners tab lists, together with `LABEL-ci` and `LABEL-release`. Counts cover the sampled repository. Jobs labelled only for a host are outside this family. |
| `sm.cache_seconds` | `300` | How long one `sm` answer is reused |
| `sm.stats_cache_seconds` | `600` | How long the activity statistics are reused |

`hz system doctor` reports which `sm` the plugin found.

<!-- screenshots:start -->
## Screenshots

<img src="docs/assets/screenshots/overview-tab.png" alt="The Pipeline shows hourly releases, open bugs and the work behind each stage — fictional sm answers" width="960">

The Pipeline shows hourly releases, open bugs and the work behind each stage — fictional sm answers

<img src="docs/assets/screenshots/phone-overview-tab.png" alt="The Overview tab on a phone — fictional sm answers" width="960">

The Overview tab on a phone — fictional sm answers

<img src="docs/assets/screenshots/releases-tab.png" alt="The Releases tab: channels, results against their targets, where the time goes and the levers — fictional sm answers" width="960">

The Releases tab: channels, results against their targets, where the time goes and the levers — fictional sm answers

<img src="docs/assets/screenshots/phone-releases-tab.png" alt="The Releases tab on a phone — fictional sm answers" width="960">

The Releases tab on a phone — fictional sm answers

<img src="docs/assets/screenshots/today-sm.png" alt="Releases, merge queue, CI runners and issues on Today — fictional sm answers" width="960">

Releases, merge queue, CI runners and issues on Today — fictional sm answers

<img src="docs/assets/screenshots/phone-today-sm.png" alt="The cards on a phone, each opening its own tab — fictional sm answers" width="960">

The cards on a phone, each opening its own tab — fictional sm answers

<img src="docs/assets/screenshots/runners-tab.png" alt="The Runners tab: each host&#x27;s cores, memory, VMs and last 24 hours of slots — fictional sm answers" width="960">

The Runners tab: each host&#x27;s cores, memory, VMs and last 24 hours of slots — fictional sm answers

<details>
<summary>Command line</summary>

<img src="docs/assets/screenshots/cli-queue.png" alt="The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers" width="960">

The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers

</details>

[Open the screenshot gallery](docs/assets/screenshots/index.html).
<!-- screenshots:end -->
