# heinzel-sm

Watch Heinzel's releases, merge queue, activity, CI runners and beads in Heinzel itself: on Today, in the Mac's menu
bar and on the iPhone. Every fact comes from [steuermaschine](https://pypi.org/project/steuermaschine/) (`sm`), the
tool that ships Heinzel, through its own JSON output. The plugin reads; its only writes are four bead commands, each
run after you confirm it.

It is a developer plugin, not part of any profile: install it on purpose on each Mac that should show it
(`hz system plugin add heinzel-sm`). The iPhone app shows that Mac's workspace, so the cards follow you there.

```bash
hz sm releases    # the release in flight, its next step, the last published, accepted and live versions
hz sm queue       # each queued pull request with its reason, main's CI and the main-red advice
hz sm activity    # pull requests merged and opened, open ones by state, bead flow and the oldest P0 or P1
hz sm runners     # self-hosted runners, VM hosts, jobs, waits and the 7-day speed gain
```

Add `--json` for scripts and agents.

## Today cards and tabs

One page with six tabs, each its own route under `/plugins/sm/`; each card's Open button goes to its tab.

| Card | Shows | Its tab |
| --- | --- | --- |
| Heinzel releases | Release phase and version, the next command or blocker, published, accepted and live | `releases`: the stages of the newest version and sm's notes |
| Merge queue | main's CI, the main-red advice, each pull request with its state and one-line reason | `queue`: every reason in full and the verdict |
| Activity | Merged and opened today and this week, open pull requests ready, needing work or held, beads opened and closed today, open beads by priority and type, the oldest P0 or P1 | `activity`: per repository, a 14-day chart of merges and closed beads, open pull requests to tap through |
| CI runners | Runners online and busy, jobs on the runner label now, the last 24 hours, the macOS queue wait | `runners`: VMs per host, job history with durations, hosted against self-hosted waits, the 7-day speed gain |
| — | — | `beads`: list, search, filter by type, priority, repo and state, detail, and the writes below |
| — | — | `chat`: a placeholder |

The cards are offered in the Mac's menu bar window too. The tabs need nothing from Heinzel beyond plugin SDK 1.

## Bead writes

The Beads tab writes only through these `sm` commands; the app shows each one, with your words, and runs it only
when you confirm. Afterwards the tab reads sm again at once.

| Action | sm command |
| --- | --- |
| New bead | `sm work add -k KIND -p N --size S --repo R --area A [--sev SEV] --body-file - --via owner --source "owner DATE" --by human -- TITLE` (a bug's form asks for steps, expected and actual) |
| Comment | `sm work note -- ID TEXT` |
| Priority | `sm work set --by human -- ID priority=N WHY` |
| Close | `sm work done -- ID REASON` |

They are web-only operations of the paired app: no agent and no public API can call them.

## Where the facts come from

| Subject | sm commands (read only, `--format json`) |
| --- | --- |
| Releases | `sm why`, `sm release`, `sm why VERSION` |
| Merge queue | `sm why`, `sm queue list`, `sm why main` |
| Activity | `sm status --activity` |
| Runners | `sm status --runners [--host NAME]...` |
| Beads | `sm work list all` |

Each answer is reused for a minute (`cache_seconds`; the activity statistics for `stats_cache_seconds`), so a phone
and a Mac looking at the same card run `sm` once. An older answer is shown at once while a fresh one is read.

When something is missing, the card says so in words instead of failing: `sm` not found (with the install command),
`sm` without a Heinzel project, `gh` not installed or signed out (`gh auth login`), `sm` busy or too slow, an `sm`
too old for a command ("Needs sm ≥ the version with --activity"), no snapshot yet, or, with `sm.remote`, a Mac that
does not answer or does not accept this Mac's ssh key.

## Snapshots: one Mac asks sm, every Mac reads

sm needs gh, and gh keeps its token in the login keychain, which only the person's own session can open. So one Mac,
the one that drives Heinzel, runs a small producer, and every Mac reads what it writes:

```bash
hz sm producer-install   # on the driving Mac: a launchd agent in your session, `hz sm snapshot` once a minute
hz sm snapshot           # one round by hand
hz sm producer-remove    # stop it; the files stay
```

Each round runs the read-only commands above and writes each answer atomically to
`~/Library/Caches/heinzel-sm/<command>.json` as `{format, generated_at, command, exit_code, data | error}`. On that Mac
the plugin reads the files (`sm.read_from = "auto"` switches to them once the agent is installed), so sm's 40 to 100 s
answers never hold up a card. Every card shows how old its facts are, and after `sm.stale_minutes` (5) it says
**stale** and turns to attention.

On any other Mac set `sm.remote` to the driving Mac's ssh host alias: the plugin reads the same files with
`ssh -o BatchMode=yes HOST cat FILE`, so that Mac needs neither sm nor gh, only an ssh key the driving Mac accepts.
BatchMode never asks for a password, and the plugin holds no credentials.

Beads are the exception: `sm work list all` and the four writes run live (locally or over the same ssh), because bd
needs no gh and a change must show at once. After a write the plugin touches `refresh` in the snapshot folder, and the
agent runs a round right away.

## What a Mac needs

- **The driving Mac:** `sm` with its Heinzel plugin (`uv tool install steuermaschine --with steuermaschine-heinzel`;
  without it the plugin runs `uvx --from steuermaschine --with steuermaschine-heinzel sm`), `gh` signed in, and a
  Heinzel project for sm. The smallest `~/.config/steuermaschine/config.toml` the read commands work with:

  ```toml
  [project]
  name = "heinzel"
  plugin = "heinzel"

  [github]
  repo = "OWNER/heinzel"

  [heinzel]
  queue_records_dir = "/Users/YOU/Code/RECORDS"          # a checkout of the records repository (notes, beads)
  coord_document = "/Users/YOU/Code/RECORDS/AGENTS.md"   # its tracking document
  ```

  Without `queue_records_dir`, `sm why` and `sm queue list` fail; without `coord_document`, `sm work list` fails.
  Then `hz sm producer-install`.
- **Every other Mac:** `sm.remote = "HOST"` and an ssh key that HOST accepts without a prompt.

Under launchd hz's PATH is short: the plugin also looks in `~/.local/bin`, `/opt/homebrew/bin` and `/usr/local/bin`.

## Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `sm.executable` | empty | Path to `sm`; empty: `sm` on PATH, else `uvx --from steuermaschine --with steuermaschine-heinzel sm` |
| `sm.remote` | empty | ssh host alias of the Mac that runs the producer; its snapshots are read over ssh |
| `sm.read_from` | `auto` | `snapshots`, `sm` (run sm on every read) or `auto` (snapshots once this Mac runs the producer) |
| `sm.snapshot_dir` | `~/Library/Caches/heinzel-sm` | Where the producer writes, here and on `sm.remote` |
| `sm.stale_minutes` | `5` | After how many minutes a card says its facts are stale |
| `sm.runner_label` | `heinzel-mac` | The self-hosted runner label whose running jobs the Runners tab lists |
| `sm.hosts` | empty | VM hosts for the Runners tab (`--host NAME`, up to four) |
| `sm.cache_seconds` | `60` | How long one `sm` answer is reused |
| `sm.stats_cache_seconds` | `600` | How long the activity statistics are reused |

`hz system doctor` reports which `sm` the plugin found.

<!-- screenshots:start -->
## Screenshots

<img src="docs/assets/screenshots/today-sm.png" alt="Releases, merge queue, CI runners and activity on Today — fictional sm answers" width="960">

Releases, merge queue, CI runners and activity on Today — fictional sm answers

<img src="docs/assets/screenshots/phone-today-sm.png" alt="The cards on a phone, each opening its own tab — fictional sm answers" width="960">

The cards on a phone, each opening its own tab — fictional sm answers

<img src="docs/assets/screenshots/phone-activity-tab.png" alt="The Activity tab: today, this week and 14 days of merges and closed beads — fictional sm answers" width="960">

The Activity tab: today, this week and 14 days of merges and closed beads — fictional sm answers

<img src="docs/assets/screenshots/runners-tab.png" alt="The Runners tab: speed gain, VM hosts, waits and job history — fictional sm answers" width="960">

The Runners tab: speed gain, VM hosts, waits and job history — fictional sm answers

<img src="docs/assets/screenshots/phone-beads-tab.png" alt="The Beads tab: search, filters and the list — fictional sm answers" width="960">

The Beads tab: search, filters and the list — fictional sm answers

<img src="docs/assets/screenshots/phone-bead-detail.png" alt="One bead with its comment, priority and close actions — fictional sm answers" width="960">

One bead with its comment, priority and close actions — fictional sm answers

<img src="docs/assets/screenshots/phone-queue-page.png" alt="Every queued pull request with its reason, main&#x27;s CI and the advice on a phone — fictional sm answers" width="960">

Every queued pull request with its reason, main&#x27;s CI and the advice on a phone — fictional sm answers

<details>
<summary>Command line</summary>

<img src="docs/assets/screenshots/cli-queue.png" alt="The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers" width="960">

The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers

</details>

[Open the screenshot gallery](docs/assets/screenshots/index.html).
<!-- screenshots:end -->
