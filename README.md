# Heinzelmännchen plugins

<!-- badges:start -->
[![CI](https://img.shields.io/github/actions/workflow/status/helmut-hoffer-von-ankershoffen/heinzel-plugins/ci.yml?branch=main&label=CI)](https://github.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/actions/workflows/ci.yml) [![Tooling coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/python-coverage-comment-action-data/endpoint.json)](https://github.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/tree/python-coverage-comment-action-data) [![CodeQL](https://img.shields.io/github/actions/workflow/status/helmut-hoffer-von-ankershoffen/heinzel-plugins/codeql.yml?branch=main&label=CodeQL)](https://github.com/helmut-hoffer-von-ankershoffen/heinzel-plugins/actions/workflows/codeql.yml) [![Python](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml) [![Quality Gate Status](https://img.shields.io/sonar/quality_gate/helmut-hoffer-von-ankershoffen_heinzel-plugins?server=https://sonarcloud.io&label=Quality%20Gate%20Status)](https://sonarcloud.io/summary/overall?id=helmut-hoffer-von-ankershoffen_heinzel-plugins) [![Security Rating](https://sonarcloud.io/api/project_badges/measure?project=helmut-hoffer-von-ankershoffen_heinzel-plugins&metric=security_rating)](https://sonarcloud.io/summary/overall?id=helmut-hoffer-von-ankershoffen_heinzel-plugins) [![License: MIT](https://img.shields.io/badge/license-MIT-brightgreen)](LICENSE)
<!-- badges:end -->

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/helmut-hoffer-von-ankershoffen/heinzel/main/docs/assets/hero-dark.svg">
    <img src="https://raw.githubusercontent.com/helmut-hoffer-von-ankershoffen/heinzel/main/docs/assets/hero-light.svg" alt="A small crowd of Heinzelmännchen helpers walking together" width="860">
  </picture>
</p>

**Less busywork. More good work.** Plugins for [Heinzelmännchen](https://github.com/helmut-hoffer-von-ankershoffen/heinzel),
the open-source crew of AI helpers that drafts your team's busywork and asks before anything leaves your machine: a world
clock, resource meters, weather, a theme with soundscapes, adapters for GitHub, Jira and Confluence, Google Workspace,
Zoom and Slack, and two plugins for the people who build Heinzel itself. Each one is its own project in
[`plugins/`](plugins/).

```sh
uvx heinzel@latest
```

[**Explore the plugin catalog**](https://heinzel.team/CATALOG/) · [Install guide](https://heinzel.team/guides/install/) · [Add a plugin](#install) · [Build your own](#add-a-plugin)

<table><tr><td width="96"><img src="https://raw.githubusercontent.com/helmut-hoffer-von-ankershoffen/heinzel/e6c2e707726741e28ecc9360a3683fc00e968dfb/docs/assets/website/helper-timekeeper.svg" width="72" alt="Pip, a young Heinzelmännchen with a blue hat and a question mark"></td><td>

**Pip:** "I find a time that works for everyone." Start with the World Clock below: it ships with the standard app.

</td></tr></table>

## See what the plugins add

[Explore the plugin catalog →](https://heinzel.team/CATALOG/) · [Install the standard app →](https://heinzel.team/guides/install/)

These are real plugin interfaces running with fictional demonstration data. Each catalog page includes its full
UI and CLI gallery; theme pages also list their optional soundscapes.

### Find a time that works across the team

[![Find overlap across Berlin, New York and Los Angeles while staying on Today — demonstration time](plugins/heinzel-clock/docs/assets/screenshots/world-clock.png)](https://heinzel.team/catalog/heinzel-clock-a8638667a9/)

Find overlap across Berlin, New York and Los Angeles while staying on Today — demonstration time · [Explore Clock →](https://heinzel.team/catalog/heinzel-clock-a8638667a9/)

<table><tr>
<td align="center" valign="top"><a href="https://heinzel.team/catalog/heinzel-clock-a8638667a9/"><img src="plugins/heinzel-clock/docs/assets/screenshots/team-overview.png" alt="Team working hours at a glance: Today, sidebar ticker and primary footer clock — demonstration time" height="300"></a><br><sub>Team working hours at a glance: Today, sidebar ticker and primary footer clock — demonstration time</sub></td>
<td align="center" valign="top"><a href="https://heinzel.team/catalog/heinzel-clock-a8638667a9/"><img src="plugins/heinzel-clock/docs/assets/screenshots/phone-world-clock.png" alt="The live globe and all three team clocks on a phone — fixed demonstration time" height="300"></a><br><sub>The live globe and all three team clocks on a phone — fixed demonstration time</sub></td>
</tr></table>

### Understand what is slowing this computer down

[![A quick CPU summary on Today, with three compact footer meters — demonstration values](plugins/heinzel-resource/docs/assets/screenshots/today-resources.png)](https://heinzel.team/catalog/heinzel-resource-c3ccd26ae0/)

A quick CPU summary on Today, with three compact footer meters — demonstration values · [Explore Resource →](https://heinzel.team/catalog/heinzel-resource-c3ccd26ae0/)

<table><tr>
<td align="center" valign="top"><a href="https://heinzel.team/catalog/heinzel-resource-c3ccd26ae0/"><img src="plugins/heinzel-resource/docs/assets/screenshots/resources-pane.png" alt="CPU, memory and scaled load in the expanded monitor — fictional demo workstation" height="300"></a><br><sub>CPU, memory and scaled load in the expanded monitor — fictional demo workstation</sub></td>
<td align="center" valign="top"><a href="https://heinzel.team/catalog/heinzel-resource-c3ccd26ae0/"><img src="plugins/heinzel-resource/docs/assets/screenshots/phone-resources.png" alt="Read CPU, memory and queued load on a phone — fictional demo workstation" height="300"></a><br><sub>Read CPU, memory and queued load on a phone — fictional demo workstation</sub></td>
</tr></table>

### See the weather before your next meeting or commute

[![Current weather and the coming days on Today — fictional Berlin forecast](plugins/heinzel-weather/docs/assets/screenshots/today-weather.png)](https://heinzel.team/catalog/heinzel-weather-d59846a40e/)

Current weather and the coming days on Today — fictional Berlin forecast · [Explore Weather →](https://heinzel.team/catalog/heinzel-weather-d59846a40e/)

<table><tr>
<td align="center" valign="top"><a href="https://heinzel.team/catalog/heinzel-weather-d59846a40e/"><img src="plugins/heinzel-weather/docs/assets/screenshots/weather-detail.png" alt="Inspect conditions, feels-like temperature and rain chance — fictional local forecast" height="300"></a><br><sub>Inspect conditions, feels-like temperature and rain chance — fictional local forecast</sub></td>
<td align="center" valign="top"><a href="https://heinzel.team/catalog/heinzel-weather-d59846a40e/"><img src="plugins/heinzel-weather/docs/assets/screenshots/phone-weather.png" alt="Weather and near forecast in the phone-sized Today view — fictional local forecast" height="300"></a><br><sub>Weather and near forecast in the phone-sized Today view — fictional local forecast</sub></td>
</tr></table>

### Make the whole app yours in light and dark

<table><tr>
<td align="center" valign="top" width="50%"><a href="https://heinzel.team/catalog/heinzel-theme-5e723a7d8a/"><img src="plugins/heinzel-theme/docs/assets/screenshots/theme-light.png" alt="The installed Heinzelmännchen theme on a representative local contract — light appearance" width="100%"></a><br><sub>The installed Heinzelmännchen theme on a representative local contract — light appearance</sub></td>
<td align="center" valign="top" width="50%"><a href="https://heinzel.team/catalog/heinzel-theme-5e723a7d8a/"><img src="plugins/heinzel-theme/docs/assets/screenshots/theme-dark.png" alt="The installed Heinzelmännchen theme on a representative local contract — dark appearance" width="100%"></a><br><sub>The installed Heinzelmännchen theme on a representative local contract — dark appearance</sub></td>
</tr></table>

[Explore the standard theme →](https://heinzel.team/catalog/heinzel-theme-5e723a7d8a/)

<details>
<summary>Command line</summary>

<img src="plugins/heinzel-clock/docs/assets/screenshots/cli-times.png" alt="The same team zones and working hours in the CLI — fixed fictional demonstration time" width="960">

The same team zones and working hours in the CLI — fixed fictional demonstration time

<img src="plugins/heinzel-resource/docs/assets/screenshots/cli-resources.png" alt="The same fictional CPU, memory and raw load measurements in the CLI" width="960">

The same fictional CPU, memory and raw load measurements in the CLI

<img src="plugins/heinzel-weather/docs/assets/screenshots/cli-forecast.png" alt="A concise three-day outlook through the real CLI — local fictional forecast" width="960">

A concise three-day outlook through the real CLI — local fictional forecast

</details>

Connectors and the example plugin have full galleries too. [Browse them all in the catalog →](https://heinzel.team/CATALOG/)

## The plugins

Each one is its own project in [`plugins/`](plugins/) with its own code, tests, version and releases.

- **[World Clock](https://heinzel.team/catalog/heinzel-clock-a8638667a9/) · [source](plugins/heinzel-clock)** — What time it is for everyone on the team, on a globe and in a footer clock. *In the standard app.* Add it with `hz system plugin add clock --confirm`.
- **[System Resources](https://heinzel.team/catalog/heinzel-resource-c3ccd26ae0/) · [source](plugins/heinzel-resource)** — CPU, memory and load meters, and a Today widget. *In the standard app.* Add it with `hz system plugin add resource --confirm`.
- **[Tailscale](https://heinzel.team/catalog/heinzel-tailscale-d13884e4ee/) · [source](plugins/heinzel-tailscale)** — Private sharing of the web app over your tailnet. Off until you turn it on. *In the standard app; needs the Tailscale client.* Add it with `hz system plugin add tailscale --confirm`.
- **[Heinzelmännchen theme](https://heinzel.team/catalog/heinzel-theme-5e723a7d8a/) · [source](plugins/heinzel-theme)** — The app's look in light and dark, and three soundscapes that start only when you press Play. *In the standard app.* Add it with `hz system plugin add theme --confirm`.
- **[Weather](https://heinzel.team/catalog/heinzel-weather-d59846a40e/) · [source](plugins/heinzel-weather)** — Weather now and for the coming days, keyless from Open-Meteo, with a heads-up when it changes. *Optional.* Add it with `hz system plugin add weather --confirm`.
- **[GitHub](https://heinzel.team/catalog/heinzel-github-2d8dc93d74/) · [source](plugins/heinzel-github)** — Pull requests and issues, read through your `gh` login. *Optional; needs `gh`.* Add it with `hz system plugin add github --confirm`.
- **[Atlassian](https://heinzel.team/catalog/heinzel-atlassian-4aefc9d27e/) · [source](plugins/heinzel-atlassian)** — Jira issues and Confluence pages, read through your `acli` login. *Optional; needs `acli`.* Add it with `hz system plugin add atlassian --confirm`.
- **[Google Workspace](https://heinzel.team/catalog/heinzel-google-49accfe7d6/) · [source](plugins/heinzel-google)** — Docs, Sheets, Drive, Calendar and Gmail, through the Google Workspace CLI. *Optional; needs `gws`.* Add it with `hz system plugin add google --confirm`.
- **[Zoom](https://heinzel.team/catalog/heinzel-zoom-af3d213754/) · [source](plugins/heinzel-zoom)** — Meetings and decisions, read from Zoom's meeting-summary emails through your mail adapter. *Optional; needs a mail adapter.* Add it with `hz system plugin add zoom --confirm`.
- **[Example](https://heinzel.team/catalog/heinzel-example-3a92941575/) · [source](plugins/heinzel-example)** — How a plugin is built: one module with an operation, settings and a health check. *Optional; for plugin authors.* Add it with `hz system plugin add example --confirm`.
- **[Slack](https://heinzel.team/catalog/heinzel-slack-fedf2def7c/) · [source](plugins/heinzel-slack)** — Slack as an extra place for notices, and for sharing a draft and getting a yes or no back. *Optional; for teams that use Slack. Still in development: acceptance against the released SDK is pending.* Add it with `hz system plugin add slack --confirm`.
- **[Issues](plugins/heinzel-issues)** — Report a problem or request something and see where it stands, in the app. *Optional; for the maintainers of Heinzel itself. It needs a Beads tracker you can write to.* Add it with `hz system plugin add issues --confirm`.
- **[Sm](plugins/heinzel-sm)** — Watch Heinzel's releases, merge queue and CI runners on Today and in the Mac's menu bar. *Optional; for developers who ship Heinzel with steuermaschine.* Add it with `hz system plugin add sm --confirm`.

The adapters for your tools run as you, through each vendor's own command-line login. `hz system doctor` lists
what is missing and the command that fixes it.

## Install

Plugins need Heinzelmännchen. One command installs the app with its default plugins (the first four above) and opens it:

```sh
uvx heinzel@latest
```

No uv yet? The guided installer sets it up first:

```sh
curl -LsSf https://heinzel.team/install.sh | sh
```

Supported on **macOS and Linux**; Windows may work, but is not supported. Details: the
[standard app installation guide](https://heinzel.team/guides/install/).

Add any other plugin from a second terminal. Without `--confirm` the command only previews what it would install:

```sh
hz system plugin add weather
hz system plugin add weather --confirm
```

## Work on one plugin

You need git, make and uv. No core checkout or sibling plugin environment is needed. The tooling's installation
policy and reviewed input boundaries are in [SECURITY_REVIEW.md](SECURITY_REVIEW.md). Coverage measures the shared
developer toolkit; each plugin enforces its own coverage gate in its owning checks.

```bash
make list
make check-fast NAME=resource
make check NAME=resource
make preview NAME=clock
make screenshots NAME=clock OPEN=1
make screenshots-check NAME=clock
make build NAME=clock
make acceptance NAME=clock
make release NAME=clock
```

Each project's lock selects its compatible released SDK. For a candidate SDK, add `CORE=/path/to/core.whl`.
CI can download a candidate wheel from an official Core Actions run with the `core_run` input or
`CORE_CANDIDATE_RUN` repository variable. It installs the artifact and never builds or tests Core.

`check-fast` runs owning lint and offline unit/integration tests. `check` runs the owning plugin's formatting, lint, spelling, strict mypy/Pyright, Python tests and coverage (at least
90%), plus its declared frontend checks. `acceptance` installs built core/plugin wheels into a separate environment
and runs the owning head and browser tests. Browser projects keep exact Node dependencies in
`tests/browser/package-lock.json`. Their explicit `browser:install` npm script installs all tested engines with the
locked `playwright-core` CLI; `browser:install-deps` declares matching Linux runner libraries installed visibly
by the shared `scripts/browser_dependencies.py` hook in owning CI, the guarded release build, and the
published standard-profile composition before their installed-wheel acceptance.

A browser test reaches its plugin's entry in the navigation with `navigationEntry` and an action of the top bar with
`topBarAction` (`src/heinzel_plugin_tools/browser/navigation.mjs`): on a phone Core keeps the entry in a drawer and most
actions under "More workspace actions".

Browser OS preparation inherits its owning workflow's existing job deadline
(15 minutes in owning CI, 20 minutes in release verification and composition),
as the original inline setup did. It adds no independent npm-process deadline;
all commands remain synchronous and failures stop verification.
Lifecycle scripts stay disabled. Local fixtures install browsers only, never OS packages,
and honor `PLAYWRIGHT_BROWSERS_PATH` for isolated cold-cache validation. Installer and isolated child share
one resolved cache, including Linux XDG and relative paths; `0` keeps browsers inside the owning locked package.
`release` checks and builds one plugin and prints its independent tag/artifacts.
It publishes nothing. The Release workflow previews by default; its explicit publish option creates that plugin's
tag, GitHub release and optional PyPI artifacts with build provenance. `make publish NAME=<name>` dispatches that
workflow from clean, current main. Public PyPI publication uses its protected environment and trusted publisher.

`preview` uses isolated application state under the owning `.preview/`. It preserves your normal configuration.
Restart after rebuilding loaded view assets; Ctrl-C stops the preview.

## Capture your plugin

Each plugin's `docs/screenshot-definition.json` is its hand-edited screenshot plan: scenes, captions and an optional
fixture bootstrap. `make screenshots NAME=<plugin> OPEN=1` captures the real UI and CLI deterministically with
Playwright against those fixture scenes, with fictional data only, and publishes the gallery, catalog metadata and
README block. No AI is involved: deterministic guards refuse any capture whose page text, title, URL, transcript or
caption contains a credential, a real email, a private path, hostname or IP, or a confidential term, and the pull
request diff shows the images for the normal review. `make screenshots-check NAME=<plugin>` checks freshness offline;
only the definition, its fixture and the plugin's UI assets are freshness inputs. See
[Screenshot authoring](docs/SCREENSHOT_AUTHORING.md) for scenes, guards and prepared interpreters.

## Add a plugin

Create the complete owning project with one command:

```bash
make new NAME=harbor
make check-fast NAME=harbor
make check NAME=harbor
make build NAME=harbor
make acceptance NAME=harbor
```

The minimal starter contains one operation and behavior test, installed acceptance and concise human/agent guides.
It adds only `plugins/heinzel-harbor/`, without a parent registration, copied workflow or embedded Git repository.
The new directory includes its own small Makefile: `cd plugins/heinzel-harbor` and use `make check-fast`,
`make check`, `make build` and `make publish` directly. Root `NAME=<owner>` commands are optional conveniences.
Use `make new NAME=harbor PRESET=contributions` when a richer example is useful.
Each Python operation becomes a CLI command, MCP tool and API operation.
`hz system plugin sdk <new-directory>` exports the versioned browser SDK and types for bundled views.
The starter's static view needs no JavaScript tooling.

The scaffold creates its independent dependency lock. After changing dependencies, refresh it:

```bash
make lock NAME=<distribution> CORE=<compatible-built-core-wheel>
make check NAME=<distribution> CORE=<compatible-built-core-wheel>
```

Commit both `requirements.lock` and `plugin-lock.json`. Checks enforce the lock's hashes and refuse changed
dependency inputs. A lock is valid by contract ([ADR 0003](docs/adr/0003-plugin-lock-valid-by-contract.md)): the
plugin declares one `core:plugin-api@N` (`@1` means pydantic 2 and rich 15) and a Core range; the lock must pin both
libraries inside those majors and satisfy the tested Core's own requirements. Without `CORE=`, checks test the newest
released Core in the range, not the one the lock was resolved against. A Core change the lock still satisfies needs
no relock; one it breaks fails with the relock command. Dependencies on concrete plugin implementations are rejected.

The lock is tooling, not shipped content and not a gallery input: a relock alone needs no version bump, changelog
section or release, and no recapture unless it adds or drops a locked distribution. A security relock relocks every
affected plugin in one pull request. It bumps a plugin (patch version and changelog section) only when the fixed version
is not already forced for its users: raise the floor of a declared dependency, or add a direct floor for a vulnerable
package that reaches users only through the plugin's own dependencies. A package that reaches users through Core is
fixed by Core's release. The merge releases every bumped plugin in one pass, and the galleries stay fresh. `Audit plugin
locks` audits every lock daily.

Plugins can add ordinary runtime and development dependencies in their own `pyproject.toml`, then regenerate their own
lock. This requires no core dependency change or sibling environment. Plugins may implement and consume public
interfaces, capabilities and lets from the SDK or an implementation-free contract package. Provider selection happens
through contracts and bindings. Declare versioned `requires` and `provides` contract identifiers in
`[tool.heinzel.plugin]` so the planner also selects affected consumers.

```bash
make plan BASE=origin/main
make plan CONTRACT=core:plugin-api@1 CORE=<candidate-core-wheel>
```

The work plan and command timings are visible in CI. Plugin-only changes select no core tests, core build or native
app jobs. A standalone external repository works equally: add its `heinzel-plugin` GitHub topic and a valid root
project. Core's catalog reads metadata automatically, including new plugin directories in configured source repos.
Commit and push hooks select the owning plugin and declared contract consumers through `hz-plugin check-changed
--git-hook`, including deleted paths. Unrelated changes are a no-op; shared-tooling changes still check tooling.

Caller-authored test manifests cannot establish which unchanged contract tests are affected. The hook therefore
requires every tracked test file for every owning plugin and consumer and still runs each full offline test directory;
setting `HZ_FOCUSED_PLUGIN_PUSH_MANIFEST` cannot narrow those checks. Leave it unset for the ordinary hook. A safe
focused route needs independently authenticated review and coverage evidence; a manifest alone is not that evidence.

## Custom public and private repositories

Plugins do not have to live here. Follow the
[custom plugin author guide](https://github.com/helmut-hoffer-von-ankershoffen/heinzel/blob/main/docs/PLUGIN_AUTHORING.md)
to scaffold a standalone repository with `hz system plugin new heinzel-harbor --defaults --data plugin_name=harbor`.
Its `make setup`, `check-fast`, `check`, `preview`, `build`, `acceptance`, `release` and `publish` commands use the
same versioned developer toolkit. No checkout of this repository or core is needed.

Choose `gh repo create ... --public` or `--private`; add topic `heinzel-plugin` for catalog discovery. Private
discovery and HTTPS Git installation use the installing person's `gh auth login`. A private plugin publishes to
private GitHub releases, never public PyPI. Public packages can choose GitHub-only publication with
`REGISTRY=github`; default public publication uses the distribution's PyPI trusted publisher. Every release is
immutable. `TAG=<distribution>/v<version> REGISTRY=pypi` resumes an existing public GitHub release after verifying
its original commit, digests and provenance, without rebuilding it.

Private repositories skip public advisory queries to keep private package names local. An owning
`tool.heinzel.plugin.audit_command` can run an internal audit tool; without it, private checks verify locks and
installed compatibility but do not run a vulnerability advisory audit. Set repository variable
`PRIVATE_ATTESTATIONS=true` only on a GitHub plan supporting private attestations. The author guide explains both
release paths and their prerequisites.

The toolkit is a development dependency, independently released as a GitHub wheel under `tools-v<version>`.
It has no plugin entry point and needs no additional PyPI publisher. Root `make tooling-check` checks the shared
toolkit; use `NAME=<owner>` for plugin commands. `make preflight NAME=<owner>` includes that plugin's full checks,
build, audit and installed acceptance. Toolkit tests do not run core's suite.

Toolkit 0.3.7 adds narrow presentation redaction for the normal tool-prepared owning interpreter. Its actual
verified project `.venv` prefix is shown as `/demo-profile/.venv` in rendered text and matching UI transcripts.
Every health row, status, error and remaining detail stays intact; SDK data and review gates are unchanged.
Unknown paths, lookalikes and traversal remain privacy failures. Advanced external `--python` captures retain their
prior scans without gaining this redaction authority. This does not promise that another private hostname or path
will pass review.

Toolkit 0.3.6 clarifies the existing scene policy consistently for source planning and independent privacy review:
at least two genuine, useful feature UI scenes plus CLI. Different meaningful states of one actual view or flow
qualify; separate routes are not required. Duplicate captures, caption-only changes, terminal substitutes and forged
HTML remain unacceptable. Source inventories, untrusted-story handling and every image/transcript/provenance/receipt
gate remain required. Prompt-contract tests check the instructions supplied to agents; they do not prove model
compliance or resistance to malicious artifact text.

Toolkit 0.3.5 binds a fixed `source-story.md` evidence file to each new format-2 screenshot review bundle.
The bounded UTF-8 story must match the source-analysis definition exactly before review and publication, and stays
with the published evidence. Surface analysis covers every entry point and generic Core UI, including approvals;
absence of a plugin Page does not establish terminal-only behavior. The story is untrusted evidence, never an
approval or instructions. Every image, transcript and existing privacy check still needs independent approval.
Read-only checks preserve ten exact pre-upgrade public galleries through closed whole-manifest pins, including their
original receipts. This narrowly replaces the initial blanket rejection of older bundles; it grants no new review or
publication permission and does not claim their source-story file was bundle-reviewed. Changed or unrecognized
historical evidence needs fresh source analysis, capture and review. See [keeping the gallery current](docs/SCREENSHOT_AUTHORING.md#keep-the-gallery-current).

Toolkit 0.3.4 runs its isolated capture children with Python `-I -B`, including the backend, fixture and installed
CLI entry points, and terminal wrapper. Imports cannot add bytecode files to the verified source inventory.
Spelling scans run relative to the owning project so exact verified vendor exclusions match; first-party files
remain checked. Vendor inventory checks, foreign commands and caller environments remain unchanged.

Toolkit 0.3.3 canonicalizes only its newly created private capture temporary directory before deriving demo
HOME and HZ paths. This avoids macOS temporary-directory aliases being rejected by physical, no-symlink approval
storage checks. User-supplied paths and plugin storage security checks remain unchanged.

Toolkit 0.3.2 runs the packaged PEP 723 capture and owning-setup scripts with `uv --no-project --no-cache`.
The script stays in its authenticated toolkit installation. Its pinned script dependencies use a fresh temporary
cache, independently of the consumer project; this avoids uv rejecting scripts installed inside its normal cache.
The owning `--project`, candidate `CORE`, dependency hashes, isolated demo profile and independent review gates are
unchanged. Capture dependencies may download again on each invocation. Toolkit regressions pin uv 0.13.7.

Toolkit 0.3.1 adds the [verified upstream implementation policy](docs/VERIFIED_VENDOR_POLICY.md), including
exact upstream wheel provenance, closed namespace projection and owning-wheel verification. The toolkit has no
core runtime dependency; plugins still declare and validate their own compatible core SDK and dependency locks.
An updated toolkit does not make an unreleased provider or SDK available.

## For maintainers

<details>
<summary>How the standard app is composed, and where the plugins came from</summary>

## Standard app

Only locally reviewed metadata can enroll a plugin in the `standard` profile. Topic discovery never enrolls defaults.
The composition workflow verifies an official core release and independently released plugin artifacts, runs
installed acceptance on those exact wheels, and proves installation into a fresh environment before publishing a
digest-pinned profile. It does not rebuild plugin releases. Enable the scheduled workflow only after the matching
SDK and default providers have been published and verified. When enabled, every fifteen minutes it checks for a newly published
SDK without a complete standard app, verifies GitHub/PyPI artifact identity, and composes the missing release.
The accepted SDK must first validate the current app lifecycle (`format=2`, independently of the plugin ABI `sdk=1`),
before any provider acceptance work. Legacy compositions remain immutable and are never relabeled as compatible.
An existing complete composition is a no-op. The public quick start is always `uvx heinzel@latest`; versions stay in
machine-readable release metadata and locks.
Clock, Resource, Tailscale and the Heinzelmännchen theme are included and active by default. Sharing stays off until
explicitly enabled. An unconfigured app uses its theme recommendation; saved theme choices stay authoritative and installation starts no playback.
User disable/removal choices survive a profile refresh. Minimal core has no plugin dependencies.

```bash
make profile CORE=<built-core-wheel>
```

This writes a local profile from already-built owning artifacts. The approved composition workflow produces the
release profile consumed automatically by `uvx heinzel@latest`. Plugin releases remain independent of app composition.

## Where the plugins came from

Clock, Tailscale, Atlassian, GitHub, Google and Zoom came from
[heinzel](https://github.com/helmut-hoffer-von-ankershoffen/heinzel), and Weather and Example from `heinzel-contrib`, which is retired.
Resource is the only built-in module that moved out of core; Sound, Theme and the other core modules remain there.
Earlier core history and attribution remain in the core repository; current plugin sources live here. Existing public distribution names stay
stable, and each plugin's version advances independently.

## Standard app discovery authority

The standard app composition workflow owns this repository's latest GitHub release designation. It serializes
publication, verifies the complete immutable artifact set, and explicitly publishes an `app-v` release as latest.
Plugin and toolkit releases explicitly use `--make-latest false`, so an independent plugin release cannot replace
the installation target. An older app retry does not supersede a newer app; unknown current app identity blocks
promotion. This requires the one governed composition writer and does not fence arbitrary out-of-band writers.

The installer resolves the public latest redirect to its canonical stable app tag, then verifies the immutable
profile and package identities/hashes. It needs no anonymous GitHub API quota or GitHub login for standard installation.
The bootstrap SDK version does not select the app version. Existing app tags encode their profile's `core_version`;
this repair does not introduce a new composition schema. See the Core [launcher decision](https://github.com/helmut-hoffer-von-ankershoffen/heinzel/blob/main/docs/adr/0110-one-versionless-launcher-installs-and-opens-the-standard-app.md).

</details>
