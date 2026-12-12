"""The three subjects as Today widgets and as detail pages: pure functions of what sm answered."""

import re
from datetime import datetime

from heinzel import CardWidget, ChartRange, GraphicRow, GraphicWidget, ListEntry, ListWidget, Sparkline

from heinzel_sm._models import (
    Activity,
    Chart,
    Host,
    Job,
    Page,
    PageRow,
    PageSection,
    Problem,
    Queue,
    QueueItem,
    Releases,
    Runner,
    Runners,
    Series,
    ThisHost,
    Tone,
    Wait,
    host_image,
    image_note,
    newest_image,
)

TEXT = 80
VALUE = 16
DETAIL = 160
BODY = 280
LIST_ITEMS = 8
RECENT_JOBS = 20
CONCLUSION_TONES: dict[str, Tone] = {"success": "ok", "failure": "bad"}
NONE = "—"
RELEASES = "Heinzel releases"
QUEUE = "Merge queue"
RUNNERS = "CI runners"
ROLE_WORDS = {"runner-ci": "CI runner", "runner-release": "release runner"}
AVAILABILITY_TONES: dict[str, Tone] = {
    "idle": "ok",
    "online": "ok",
    "busy": "neutral",
    "gated": "warn",
    "offline": "bad",
}
MAIN_TONE: dict[str, Tone] = {"green": "ok", "red": "bad", "running": "neutral", "unknown": "warn"}


def clip(text: str, limit: int) -> str:
    """One line of at most `limit` characters; a cut ends in an ellipsis so it never reads as complete."""
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def _v(version: str | None) -> str:
    return f"v{version}" if version else NONE


UNKNOWN = "unknown"


def _known(value: Releases, version: str | None) -> str:
    """A version, or `unknown` when sm could not be read for it: never an older version in its place."""
    if version is None and value.unread:
        return UNKNOWN
    return _v(version)


def problem_card(title: str, problem: Problem) -> CardWidget:
    """A widget that says plainly why there is nothing to show, and what to do."""
    body = problem.message if problem.kind == "outdated" else f"{problem.message} {problem.fix or ''}".strip()
    return CardWidget(title=title, body=clip(body, BODY), tone="warn")


def problem_page(title: str, problem: Problem, commands: list[str]) -> Page:
    """A detail page that is only the problem."""
    if problem.kind == "outdated":
        return Page(title=title, headline=problem.message, tone="warn", commands=commands)
    return Page(title=title, headline=problem.message, tone="warn", problem=problem, commands=commands)


# Releases


def _release_tone(value: Releases) -> Tone:
    if value.blockers:
        return "bad"
    if value.unread or value.active or (value.published and value.live != value.published):
        return "warn"
    return "ok"


def _release_line(value: Releases) -> str:
    if value.active:
        return f"{_v(value.version)}: {value.phase or 'in flight'}"
    return "No release in flight"


def _live_tone(value: Releases) -> Tone:
    if value.live is None:
        return "warn" if value.unread else "neutral"
    return "ok" if value.live == value.published else "warn"


def releases_widget(value: Releases) -> GraphicWidget | CardWidget:
    """The release in flight, or the latest published version, with the next step and the three versions."""
    if value.problem is not None:
        return problem_card(RELEASES, value.problem)
    return GraphicWidget(
        label=RELEASES,
        value=clip(_v(value.version) if value.active else _known(value, value.published), VALUE),
        caption=clip(_release_line(value), TEXT),
        detail=clip(f"Next: {value.next}", DETAIL) if value.next else None,
        rows=[
            GraphicRow(label="Published", value=clip(_known(value, value.published), VALUE)),
            GraphicRow(label="Accepted", value=clip(_v(value.accepted), VALUE)),
            GraphicRow(label="Live", value=clip(_known(value, value.live), VALUE), tone=_live_tone(value)),
        ],
        tone=_release_tone(value),
    )


def _version_row(value: Releases, label: str, version: str | None, detail: str, tone: Tone) -> PageRow:
    """A version row; one sm could not read says so, with the reason, instead of naming an older version."""
    if version is None and value.unread:
        return PageRow(label=label, value=UNKNOWN, detail=f"Not read: {value.unread}", tone="warn")
    return PageRow(label=label, value=_v(version), detail=detail, tone=tone)


def releases_page(value: Releases) -> Page:
    """Everything sm says about the releases, on one page."""
    commands = ["sm why", "sm release", *([f"sm why {value.newest}"] if value.newest else [])]
    if value.problem is not None:
        return problem_page("Releases", value.problem, commands)
    flight = [
        PageRow(label="Version", value=_v(value.version)),
        PageRow(label="Phase", value=value.phase or "in flight"),
    ]
    flight += [PageRow(label="Blocker", value=blocker, tone="bad") for blocker in value.blockers]
    if value.next and value.next not in value.blockers:
        flight.append(PageRow(label="Next", value=value.next))
    return Page(
        title="Releases",
        headline=_release_line(value),
        tone=_release_tone(value),
        summary=f"Next: {value.next}" if value.next else None,
        read_at=value.read_at,
        commands=commands,
        sections=[
            PageSection(title="Release in flight", rows=flight if value.active else [], empty="No release in flight."),
            PageSection(
                title="Versions",
                rows=[
                    _version_row(value, "Published", value.published, "Tagged and released", "neutral"),
                    PageRow(label="Accepted", value=_v(value.accepted), detail="Release tail accepted"),
                    _version_row(value, "Live", value.live, "Running on the Mini", _live_tone(value)),
                ],
            ),
            PageSection(
                title=f"Stages of {_v(value.newest)}",
                rows=[
                    PageRow(label=stage.name, value=stage.result or NONE, detail=stage.end or None)
                    for stage in value.stages
                ],
                empty=f"Not read: {value.unread}" if value.unread else "sm reports no stages.",
            ),
            PageSection(
                title="From sm", rows=[PageRow(label="Note", value=note) for note in value.notes], empty="No notes."
            ),
        ],
    )


# This Mac


def _name(name: str) -> str:
    return name[:1].upper() + name[1:]


def this_host_line(host: ThisHost | None) -> str | None:
    """`This Mac: Air · CI runner · driver: Mini`, from sm's `this_host`; None when sm names none."""
    if host is None or not host.name:
        return None
    if not host.listed:
        return f"This Mac: {host.name} · not in config/hosts.toml (read-only)"
    roles = ", ".join(ROLE_WORDS.get(role, role) for role in host.roles) or "no role"
    who = "driver" if host.is_driver else f"driver: {_name(host.driver)}" if host.driver else "no driver named"
    return f"This Mac: {_name(host.name)} · {roles} · {who}"


def _summary(*parts: str | None) -> str | None:
    return " · ".join(part for part in parts if part) or None


# Merge queue


def _eta_words(value: Queue) -> str | None:
    eta = value.eta
    if eta is None or eta.total_minutes is None:
        return None
    after = " after the blocker clears" if eta.after_blockers else ""
    return f"all merged in about {_minutes(eta.total_minutes)}{after}"


def _stats_words(value: Queue) -> str | None:
    stats = value.stats
    if stats is None:
        return None
    median = (
        f" · median {_minutes(stats.queued_to_merged_median_minutes)} queued to merged"
        if stats.queued_to_merged_median_minutes
        else ""
    )
    return f"merged {stats.merged_24h} in 24 h, {stats.merged_7d} in 7 days{median}"


def _eta_of(value: Queue, key: str) -> str:
    found = next((item for item in value.eta.items if item.key == key), None) if value.eta else None
    return f"ETA {_minutes(found.minutes)}" if found and found.minutes is not None else ""


def _main_line(value: Queue) -> str:
    if value.main is None:
        return "main CI unknown"
    if value.main.state == "running":
        return f"main CI running (last {value.main.last_completed})"
    return f"main CI {value.main.state}"


def _queue_tone(value: Queue) -> Tone:
    main = MAIN_TONE[value.main.state] if value.main else "warn"
    if main == "bad" or value.freeze or value.advice:
        return "bad" if main == "bad" else "warn"
    return "warn" if any(item.state != "queued" for item in value.items) else main


GREEN_FOR = re.compile(r"^green checks and unmerged for (?P<age>[^:]+): (?P<why>.+)$")
"""sm's usual reason opens with how long a green PR waits; a card puts that beside the PR so the cause stays visible."""


def _entry(item: QueueItem, eta: str = "") -> ListEntry:
    text, reason = " · ".join(part for part in (item.key, item.state, eta) if part), item.reason
    if match := GREEN_FOR.match(reason):
        text, reason = f"{text} · green {match['age']}", match["why"]
    return ListEntry(
        text=clip(text, TEXT),
        detail=clip(reason, TEXT) if reason else None,
        tone="neutral" if item.state == "queued" else "warn",
    )


def queue_widget(value: Queue) -> ListWidget | CardWidget:
    """Main's CI, the main-red advice and each queued pull request with its one-line reason."""
    if value.problem is not None:
        return problem_card(QUEUE, value.problem)
    entries = [
        ListEntry(
            text=clip("M" + _main_line(value)[1:], TEXT),
            detail=clip(", ".join(value.main.failing), TEXT) if value.main and value.main.failing else None,
            tone=MAIN_TONE[value.main.state] if value.main else "warn",
        )
    ]
    if value.freeze:
        entries.append(ListEntry(text="Merge freeze is on", tone="warn"))
    if value.advice:
        entries.append(ListEntry(text="Main-red advice", detail=clip(value.advice[0], TEXT), tone="warn"))
    if words := _eta_words(value):
        entries.append(
            ListEntry(text=clip(f"ETA: {words}", TEXT), detail=clip(_stats_words(value) or "", TEXT) or None)
        )
    entries += [_entry(item, _eta_of(value, item.key)) for item in value.items[: LIST_ITEMS - len(entries)]]
    if not value.items:
        entries.append(ListEntry(text="Nothing queued", tone="ok"))
    return ListWidget(title=clip(f"{QUEUE} · {len(value.items)} in it", TEXT), items=entries[:LIST_ITEMS])


def _eta_rows(value: Queue) -> list[PageRow]:
    rows: list[PageRow] = []
    if words := _eta_words(value):
        basis = value.eta.basis if value.eta else ""
        rows.append(PageRow(label="Queue", value=words, detail=basis or None))
    if value.stats is not None:
        rows.append(PageRow(label="Merged", value=_stats_words(value) or NONE))
        rows.append(PageRow(label="In queue", value=f"{value.stats.queued} queued, {value.stats.needs_work} need work"))
        rows += [PageRow(label="Blocker", value=blocker, tone="warn") for blocker in value.stats.blockers]
    return rows


def queue_page(value: Queue) -> Page:
    """The queue with every reason in full, main's CI and the advice."""
    commands = ["sm why", "sm queue list", "sm why main"]
    if value.problem is not None:
        return problem_page(QUEUE, value.problem, commands)
    main: list[PageRow] = []
    if value.main is not None:
        main.append(PageRow(label="CI", value=_main_line(value), tone=MAIN_TONE[value.main.state]))
        if value.main.run is not None:
            main.append(PageRow(label="Run", value=str(value.main.run), detail=value.main.head or None))
        main += [PageRow(label="Failing", value=job, tone="bad") for job in value.main.failing]
    main.append(
        PageRow(label="Merge freeze", value="on" if value.freeze else "off", tone="warn" if value.freeze else "ok")
    )
    return Page(
        title=QUEUE,
        headline=f"{len(value.items)} in the queue · {_main_line(value)}",
        tone=_queue_tone(value),
        summary=_summary(this_host_line(value.this_host), value.verdict),
        read_at=value.read_at,
        commands=commands,
        sections=[
            PageSection(title="main", rows=main),
            *([PageSection(title="Expected and stats", rows=_eta_rows(value))] if value.eta or value.stats else []),
            PageSection(
                title="Main-red advice",
                rows=[PageRow(label="Advice", value=line, tone="warn") for line in value.advice],
                empty="No advice: main is not held red.",
            ),
            PageSection(
                title="Pull requests",
                rows=[
                    PageRow(
                        label=item.key,
                        value=item.state,
                        detail=" · ".join(part for part in (_eta_of(value, item.key), item.reason) if part) or None,
                        tone="neutral" if item.state == "queued" else "warn",
                    )
                    for item in value.items
                ],
                empty="Nothing is queued.",
            ),
        ],
    )


# Runners


def _minutes(value: float | None) -> str:
    if value is None:
        return NONE
    return f"{value * 60:.0f} s" if value < 1 else f"{value:.0f} min"


def _runners_tone(value: Runners) -> Tone:
    online = [runner for runner in value.runners if runner.status == "online"]
    if not online:
        return "bad"
    return "warn" if value.jobs_failed or len(online) < len(value.runners) else "ok"


def _runners_line(value: Runners) -> str:
    busy = sum(runner.busy for runner in value.runners)
    return f"{busy} busy · {len(value.jobs_now)} job{'s' if len(value.jobs_now) != 1 else ''} on {value.label} now"


def runners_widget(value: Runners) -> GraphicWidget | CardWidget:
    """Runners online and busy, jobs on the label now, the last 24 hours and the hosted macOS queue wait."""
    if value.problem is not None:
        return problem_card(RUNNERS, value.problem)
    online = sum(runner.status == "online" for runner in value.runners)
    return GraphicWidget(
        label=RUNNERS,
        value=clip(f"{online} of {len(value.runners)} online", VALUE),
        caption=clip(_runners_line(value), TEXT),
        rows=[
            GraphicRow(
                label="Last 24 h",
                value=clip(f"{value.jobs_total} jobs", VALUE),
                detail=clip(f"{value.jobs_failed} failed", VALUE),
                tone="warn" if value.jobs_failed else "ok",
            ),
            GraphicRow(
                label="macOS wait",
                value=clip(_minutes(value.macos_wait_median), VALUE),
                detail=clip(f"max {_minutes(value.macos_wait_max)}", VALUE),
            ),
        ],
        tone=_runners_tone(value),
    )


def _gain(hosted: float | None, own: float | None) -> str:
    if hosted is None or own is None:
        return NONE
    if own <= 0 or hosted <= own:
        return f"{_minutes(own)} vs {_minutes(hosted)} hosted"
    return f"{hosted / own:.1f}x faster ({_minutes(own)} vs {_minutes(hosted)})"


def _faster_tone(hosted: float | None, own: float | None) -> Tone:
    """Self-hosted against hosted: ok when ours is faster, attention when slower, info when unknown or equal."""
    if hosted is None or own is None or hosted == own:
        return "neutral"
    return "ok" if own < hosted else "warn"


def _speed_rows(value: Runners) -> list[PageRow]:
    hosted, own = value.speed_hosted, value.speed_self_hosted
    if hosted is None and own is None:
        return []
    return [
        PageRow(
            label="macOS job wait",
            value=_gain(hosted.wait_median_minutes if hosted else None, own.wait_median_minutes if own else None),
            detail="Median wait for a runner, self-hosted against hosted",
            tone=_faster_tone(hosted.wait_median_minutes if hosted else None, own.wait_median_minutes if own else None),
        ),
        PageRow(
            label="Full macOS run",
            value=_gain(hosted.run_median_minutes if hosted else None, own.run_median_minutes if own else None),
            detail=f"Median run time · {(own and own.runs) or 0} self-hosted, "
            f"{(hosted and hosted.runs) or 0} hosted runs",
            tone=_faster_tone(hosted.run_median_minutes if hosted else None, own.run_median_minutes if own else None),
        ),
    ]


def _wait_row(label: str, wait: Wait | None) -> PageRow:
    if wait is None:
        return PageRow(label=label, value=NONE)
    return PageRow(
        label=label,
        value=f"median {_minutes(wait.median_minutes)}",
        detail=f"p90 {_minutes(wait.p90_minutes)} · {wait.jobs or 0} jobs",
    )


def _job_row(job: Job) -> PageRow:
    took = _minutes(job.minutes)
    waited = f"waited {_minutes(job.wait_minutes)}" if job.wait_minutes is not None else ""
    where = job.runner or job.label
    return PageRow(
        label=job.job,
        value=job.conclusion or NONE,
        detail=" · ".join(part for part in (job.repo, where, job.started, took if took != NONE else "", waited) if part)
        or None,
        tone=CONCLUSION_TONES.get(job.conclusion, "neutral"),
    )


STALE_REGISTRATION = "offline, stale registration"
STALE_WHY = (
    "GitHub still lists this runner, but its VM is gone (drained, finished or restarted); "
    "the host's supervisor removes it at its next start"
)


def _runner_row(runner: Runner) -> PageRow:
    """One GitHub runner registration; an offline one is a leftover of an ended VM, never a busy runner."""
    labels = " · ".join(part for part in (runner.host, ", ".join(runner.labels)) if part)
    if runner.status != "online":
        busy = " (GitHub still marks it busy)" if runner.busy else ""
        return PageRow(
            label=runner.name,
            value=STALE_REGISTRATION,
            detail=f"{STALE_WHY}{busy}" + (f" · {labels}" if labels else ""),
            tone="warn",
        )
    return PageRow(label=runner.name, value="busy" if runner.busy else "idle", detail=labels or None, tone="ok")


def _host_row(host: Host, latest: str) -> PageRow:
    """One Mac: its availability and why (online, idle, busy, gated with the reason, offline)."""
    state = host.availability or "online"
    roles = ", ".join(ROLE_WORDS.get(role, role) for role in host.roles)
    busy = f" {host.busy_slots}/{host.slots}" if state == "busy" and host.busy_slots is not None and host.slots else ""
    why = "; ".join(host.reasons or ([host.error] if host.error else []))
    image, behind = host_image(host, latest)
    parts = [roles, f"{host.slots} slots" if host.slots else "", image, why, *host.warnings]
    tone = AVAILABILITY_TONES.get(state, "neutral")
    return PageRow(
        label=host.name,
        value=state + busy + (" · old image" if behind else ""),
        detail=" · ".join(part for part in parts if part) or None,
        tone="warn" if behind and tone != "bad" else tone,
    )


def runners_page(value: Runners) -> Page:
    """Runners, VMs per host, the jobs now and of the last 24 hours, waits and the 7-day speed gain."""
    commands = ["sm status --runners"]
    if value.problem is not None:
        return problem_page("Runners", value.problem, commands)
    speed = _speed_rows(value)
    latest = newest_image(value.hosts, value.golden_latest)
    hosts = [
        PageSection(
            title=f"{host.name} · VMs",
            rows=[
                PageRow(
                    label=vm.name,
                    value=vm.job or "idle",
                    detail=" · ".join(
                        part
                        for part in (
                            f"up {_minutes(vm.age_minutes)}" if vm.age_minutes is not None else "",
                            image_note(vm.golden, latest)[0],
                        )
                        if part
                    )
                    or None,
                    tone="warn" if image_note(vm.golden, latest)[1] else "ok" if vm.job else "neutral",
                )
                for vm in host.vms
            ]
            + [
                PageRow(
                    label="Supervisor",
                    value=host.supervisor or NONE,
                    tone="ok" if host.supervisor == "up" else "bad" if host.supervisor == "down" else "neutral",
                ),
                *([PageRow(label="Not read", value=host.error, tone="warn")] if host.error else []),
                PageRow(label="Free disk", value=NONE if host.disk_gb is None else f"{host.disk_gb:.0f} GB"),
            ],
        )
        for host in value.hosts
    ]
    return Page(
        title="Runners",
        headline=f"{sum(r.status == 'online' for r in value.runners)} of {len(value.runners)} online · "
        + _runners_line(value),
        tone=_runners_tone(value),
        summary=this_host_line(value.this_host),
        read_at=value.read_at,
        commands=commands,
        sections=[
            *(
                [PageSection(title="Hosts", rows=[_host_row(host, latest) for host in value.hosts])]
                if value.hosts
                else []
            ),
            *([PageSection(title="Speed gain, last 7 days", rows=speed)] if speed else []),
            PageSection(
                title="Self-hosted runners",
                rows=[_runner_row(runner) for runner in value.runners],
                empty="sm reports no self-hosted runner.",
            ),
            *hosts,
            PageSection(
                title=f"Running now on {value.label} and {value.label}-ci",
                rows=[
                    PageRow(
                        label=job.job, value=job.repo or NONE, detail=f"since {job.started}" if job.started else None
                    )
                    for job in value.jobs_now
                ],
                empty="Nothing is running there.",
            ),
            PageSection(
                title="Waiting for a runner",
                rows=[
                    PageRow(
                        label="Hosted macOS now",
                        value=NONE if value.macos_queued is None else f"{value.macos_queued} waiting",
                        detail=f"median {_minutes(value.macos_wait_median)}, longest {_minutes(value.macos_wait_max)}",
                    ),
                    *(
                        [
                            _wait_row("Hosted, 7 days", value.wait_hosted),
                            _wait_row("Self-hosted, 7 days", value.wait_self_hosted),
                        ]
                        if value.wait_hosted or value.wait_self_hosted
                        else []
                    ),
                ],
            ),
            PageSection(
                title="Job history, last 24 hours",
                rows=[
                    PageRow(
                        label="Jobs",
                        value=str(value.jobs_total),
                        detail=f"{value.jobs_succeeded} succeeded, {value.jobs_failed} failed, "
                        f"{value.jobs_cancelled} cancelled",
                        tone="warn" if value.jobs_failed else "ok",
                    ),
                    *[_job_row(job) for job in value.recent[:RECENT_JOBS]],
                ],
            ),
        ],
    )


# Activity

ACTIVITY = "Activity"


def _p(value: Activity, priority: str) -> int:
    return value.open_by_priority.get(priority, 0)


def _urgent_line(value: Activity) -> str | None:
    urgent = value.oldest_urgent
    if urgent is None:
        return None
    age = f" · {urgent.age_days:.0f} d" if urgent.age_days is not None else ""
    return f"Oldest P{urgent.priority}: {urgent.title or urgent.id}{age}"


def _spark(name: str, days: list[float]) -> Sparkline | None:
    if not days:
        return None
    values: list[float | None] = list(days)
    return Sparkline(
        summary=clip(f"{name} per day over {len(days)} days: {sum(days):.0f} in all", TEXT),
        values=values,
        scale=ChartRange(low=0, high=max(*days, 1)),
    )


def _activity_tone(value: Activity) -> Tone:
    if _p(value, "P0"):
        return "bad"
    return "warn" if value.needs_work else "ok"


def activity_widget(value: Activity) -> GraphicWidget | CardWidget:
    """PRs merged and opened today and this week, open PRs by state, ticket flow today and the oldest P0 or P1."""
    if value.problem is not None:
        return problem_card(ACTIVITY, value.problem)
    kinds = sorted(value.open_by_kind.items(), key=lambda item: -item[1])[:2]
    return GraphicWidget(
        label=ACTIVITY,
        value=clip(f"{value.merged_today} merged", VALUE),
        caption=clip(
            f"{value.opened_today} opened today · {value.merged_week} merged, {value.opened_week} opened this week",
            TEXT,
        ),
        detail=clip(_urgent_line(value) or "No open P0 or P1", DETAIL),
        rows=[
            GraphicRow(
                label="Merged/day",
                value=clip(f"{value.merged_week} week", VALUE),
                spark=_spark("Merged pull requests", [float(day.merged) for day in value.trend]),
            ),
            GraphicRow(
                label="Open PRs",
                value=clip(f"{value.ready} ready", VALUE),
                detail=clip(f"{value.needs_work} work, {value.held} held", VALUE),
                tone="warn" if value.needs_work else "ok",
            ),
            GraphicRow(
                label="Tickets today",
                value=clip(f"+{value.beads_opened_today} -{value.beads_closed_today}", VALUE),
                detail="opened, closed",
                spark=_spark("Closed tickets", [float(day.beads_closed) for day in value.trend]),
            ),
            GraphicRow(
                label="Open tickets",
                value=clip(f"P0 {_p(value, 'P0')} · P1 {_p(value, 'P1')}", VALUE),
                detail=clip(", ".join(f"{n} {kind}" for kind, n in kinds), VALUE) if kinds else None,
                tone="bad" if _p(value, "P0") else "neutral",
            ),
        ],
        tone=_activity_tone(value),
    )


def activity_page(value: Activity) -> Page:
    """Per-repository counts, the 14-day trend and the open pull requests to tap through."""
    commands = ["sm status --activity"]
    if value.problem is not None:
        return problem_page(ACTIVITY, value.problem, commands)
    urgent = value.oldest_urgent
    beads = [
        PageRow(
            label="Opened", value=f"{value.beads_opened_today} today", detail=f"{value.beads_opened_week} this week"
        ),
        PageRow(
            label="Closed", value=f"{value.beads_closed_today} today", detail=f"{value.beads_closed_week} this week"
        ),
        *[
            PageRow(label=f"Open {name}", value=str(count), tone="bad" if name == "P0" and count else "neutral")
            for name, count in sorted(value.open_by_priority.items())
        ],
        PageRow(
            label="Open by type",
            value=", ".join(
                f"{count} {kind}" for kind, count in sorted(value.open_by_kind.items(), key=lambda i: -i[1])
            )
            or NONE,
        ),
    ]
    if urgent is not None:
        beads.append(
            PageRow(
                label=f"Oldest P{urgent.priority}",
                value=urgent.title or urgent.id,
                detail=f"{urgent.id}" + (f" · {urgent.age_days:.0f} days open" if urgent.age_days is not None else ""),
                tone="bad" if urgent.priority == 0 else "warn",
            )
        )
    return Page(
        title=ACTIVITY,
        headline=f"{value.merged_today} merged and {value.opened_today} opened today",
        tone="bad" if _p(value, "P0") else "ok",
        summary=_urgent_line(value),
        read_at=value.read_at,
        commands=commands,
        chart=Chart(
            title="Last 14 days",
            summary=f"Merged pull requests {sum(d.merged for d in value.trend)}, closed tickets "
            f"{sum(d.beads_closed for d in value.trend)} over {len(value.trend)} days",
            labels=[day.date[5:] for day in value.trend],
            series=[
                Series(name="Merged PRs", values=[float(day.merged) for day in value.trend]),
                Series(name="Closed tickets", values=[float(day.beads_closed) for day in value.trend]),
            ],
        )
        if value.trend
        else None,
        sections=[
            PageSection(
                title="Pull requests",
                rows=[
                    PageRow(
                        label="Merged", value=f"{value.merged_today} today", detail=f"{value.merged_week} this week"
                    ),
                    PageRow(
                        label="Opened", value=f"{value.opened_today} today", detail=f"{value.opened_week} this week"
                    ),
                    PageRow(label="Ready", value=str(value.ready), tone="ok"),
                    PageRow(label="Needs work", value=str(value.needs_work), tone="warn" if value.needs_work else "ok"),
                    PageRow(label="Held", value=str(value.held)),
                ],
            ),
            PageSection(title="Tickets", rows=beads),
            PageSection(
                title="Per repository",
                rows=[
                    PageRow(
                        label=row.repo,
                        value=f"{row.merged_today} merged today, {row.merged_week} this week",
                        detail=f"PRs: {row.opened_today} opened today, {row.ready} ready, {row.needs_work} need work, "
                        f"{row.held} held · tickets: {row.beads_open} open, +{row.beads_opened_today} "
                        f"-{row.beads_closed_today} today",
                    )
                    for row in value.repos
                ],
                empty="sm reports no repository.",
            ),
            PageSection(
                title="Open pull requests",
                rows=[
                    PageRow(
                        label=f"{pr.repo} #{pr.number}",
                        value=pr.state or NONE,
                        detail=" · ".join(part for part in (pr.title, pr.why) if part) or None,
                        tone="ok" if pr.state == "ready" else "warn" if pr.state == "needs work" else "neutral",
                        href=pr.url if pr.url.startswith("https://") else None,
                    )
                    for pr in value.open_prs
                ],
                empty="No open pull request.",
            ),
        ],
    )


def chat_page() -> Page:
    """The Chat tab, until the design of hz to sm to a Claude session is settled."""
    return Page(
        title="Chat",
        headline="Chat with sm is coming",
        summary="This tab will talk to sm through a Claude session; its design is being worked out.",
        commands=[],
    )


# How old the facts are


def age_words(read_at: datetime, now: datetime) -> str:
    """`just now`, `4 min ago` or `3 h ago`."""
    minutes = max(0, int((now - read_at).total_seconds() // 60))
    if minutes < 1:
        return "just now"
    return f"{minutes} min ago" if minutes < 90 else f"{minutes // 60} h ago"  # noqa: PLR2004


def is_stale(read_at: datetime | None, now: datetime, stale_minutes: int) -> bool:
    """Whether facts read at `read_at` are older than `stale_minutes`."""
    return read_at is not None and (now - read_at).total_seconds() > stale_minutes * 60


def aged[W: GraphicWidget | ListWidget | CardWidget](
    widget: W, read_at: datetime | None, now: datetime, stale_minutes: int
) -> W:
    """The card with the age of its facts; older than `stale_minutes`, it says stale and turns to attention."""
    if read_at is None or isinstance(widget, CardWidget):
        return widget
    words = age_words(read_at, now)
    if isinstance(widget, ListWidget):
        title = (
            f"Stale, {words} · {widget.title}" if is_stale(read_at, now, stale_minutes) else f"{widget.title} · {words}"
        )
        return widget.model_copy(update={"title": clip(title, TEXT)})
    if is_stale(read_at, now, stale_minutes):
        caption = f"Stale, from {words}" + (f" · {widget.caption}" if widget.caption else "")
        return widget.model_copy(update={"caption": clip(caption, TEXT), "tone": "warn"})
    caption = f"{widget.caption} · {words}" if widget.caption else words
    return widget.model_copy(update={"caption": clip(caption, TEXT)})


def aged_page(page: Page, now: datetime, stale_minutes: int) -> Page:
    """A page whose facts are stale says so above everything else."""
    if not is_stale(page.read_at, now, stale_minutes) or page.read_at is None:
        return page
    words = age_words(page.read_at, now)
    note = f"Stale: these facts are from {words}; the snapshot producer may have stopped."
    summary = f"{note} {page.summary}" if page.summary else note
    return page.model_copy(update={"tone": "warn" if page.tone != "bad" else "bad", "summary": summary})
