# heinzel-sm

Watch Heinzel's releases, merge queue and CI runners in Heinzel itself: on Today, in the Mac's menu bar and on the
iPhone. Every fact comes from [steuermaschine](https://pypi.org/project/steuermaschine/) (`sm`), the tool that ships
Heinzel, through its own JSON output. The plugin only reads: it never runs an `sm` command that changes anything.

Install it on the Mac where `sm` and the GitHub CLI (`gh`) are installed and signed in. The iPhone app shows that
Mac's workspace, so the cards follow you there.

```bash
hz sm releases    # the release in flight, its next step, the last published, accepted and live versions
hz sm queue       # each queued pull request with its reason, main's CI and the main-red advice
hz sm runners     # self-hosted runners, jobs now, the last 24 hours and the hosted macOS queue wait
```

Add `--json` for scripts and agents.

## Today cards and pages

| Card | Shows | Its page |
| --- | --- | --- |
| Heinzel releases | Release phase and version, the next command or blocker, published, accepted and live | `/plugins/sm/releases`: the stages of the newest version and sm's notes |
| Merge queue | main's CI, the main-red advice, each pull request with its state and one-line reason | `/plugins/sm/queue`: every reason in full and the verdict |
| CI runners | Runners online and busy, jobs on the runner label now, the last 24 hours, the macOS queue wait | `/plugins/sm/runners`: every runner and job |

Each card's Open button goes to its page. The cards are offered in the Mac's menu bar window too.

## Where the facts come from

| Subject | sm commands (all read only, `--format json`) |
| --- | --- |
| Releases | `sm why`, `sm release`, `sm why VERSION` |
| Merge queue | `sm why`, `sm queue list`, `sm why main` |
| Runners | `sm status --runners` |

Each answer is reused for a minute (`cache_seconds`), so a phone and a Mac looking at the same card run `sm` once.
An older answer is shown at once while a fresh one is read.

When something is missing, the card says so in words instead of failing: `sm` not found (with the install command),
`gh` not installed or signed out (`gh auth login`), `sm` busy or too slow, or an `sm` without `status --runners`
("Needs sm ≥ the version with --runners").

## Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `sm.executable` | empty | Path to `sm`; empty: `sm` on PATH, else `uvx --from steuermaschine sm` |
| `sm.runner_label` | `mini-pro` | The self-hosted runner label whose running jobs the Runners page lists |
| `sm.cache_seconds` | `60` | How long one `sm` answer is reused |

`hz system doctor` reports which `sm` the plugin found.

<!-- screenshots:start -->
## Screenshots

<img src="docs/assets/screenshots/today-sm.png" alt="Releases, merge queue and CI runners on Today — fictional sm answers" width="960">

Releases, merge queue and CI runners on Today — fictional sm answers

<img src="docs/assets/screenshots/phone-today-sm.png" alt="The three cards on a phone, each with its Open button — fictional sm answers" width="960">

The three cards on a phone, each with its Open button — fictional sm answers

<img src="docs/assets/screenshots/releases-page.png" alt="The release in flight, the three versions and the stages of the newest — fictional sm answers" width="960">

The release in flight, the three versions and the stages of the newest — fictional sm answers

<img src="docs/assets/screenshots/phone-queue-page.png" alt="Every queued pull request with its reason, main&#x27;s CI and the advice on a phone — fictional sm answers" width="960">

Every queued pull request with its reason, main&#x27;s CI and the advice on a phone — fictional sm answers

<img src="docs/assets/screenshots/runners-page.png" alt="Self-hosted runners, jobs now, the last 24 hours and the macOS queue wait — fictional sm answers" width="960">

Self-hosted runners, jobs now, the last 24 hours and the macOS queue wait — fictional sm answers

<details>
<summary>Command line</summary>

<img src="docs/assets/screenshots/cli-queue.png" alt="The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers" width="960">

The merge queue in the terminal, read only from sm&#x27;s JSON — fictional sm answers

</details>

[Open the screenshot gallery](docs/assets/screenshots/index.html).
<!-- screenshots:end -->
