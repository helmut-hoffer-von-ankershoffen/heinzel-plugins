"""The three subjects as Today widgets and as detail pages: pure functions of what sm answered."""

import re

from heinzel import CardWidget, GraphicRow, GraphicWidget, ListEntry, ListWidget

from heinzel_sm._models import Page, PageRow, PageSection, Problem, Queue, QueueItem, Releases, Runners, Tone

TEXT = 80
VALUE = 16
DETAIL = 160
BODY = 280
LIST_ITEMS = 8
RECENT_JOBS = 20
NONE = "—"
RELEASES = "Heinzel releases"
QUEUE = "Merge queue"
RUNNERS = "CI runners"
MAIN_TONE: dict[str, Tone] = {"green": "ok", "red": "bad", "running": "neutral", "unknown": "warn"}


def clip(text: str, limit: int) -> str:
    """One line of at most `limit` characters; a cut ends in an ellipsis so it never reads as complete."""
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def _v(version: str | None) -> str:
    return f"v{version}" if version else NONE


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
    if value.active or (value.published and value.live != value.published):
        return "warn"
    return "ok"


def _release_line(value: Releases) -> str:
    if value.active:
        return f"{_v(value.version)}: {value.phase or 'in flight'}"
    return "No release in flight"


def _live_tone(value: Releases) -> Tone:
    if value.live is None:
        return "neutral"
    return "ok" if value.live == value.published else "warn"


def releases_widget(value: Releases) -> GraphicWidget | CardWidget:
    """The release in flight, or the latest published version, with the next step and the three versions."""
    if value.problem is not None:
        return problem_card(RELEASES, value.problem)
    return GraphicWidget(
        label=RELEASES,
        value=clip(_v(value.version) if value.active else _v(value.published), VALUE),
        caption=clip(_release_line(value), TEXT),
        detail=clip(f"Next: {value.next}", DETAIL) if value.next else None,
        rows=[
            GraphicRow(label="Published", value=clip(_v(value.published), VALUE)),
            GraphicRow(label="Accepted", value=clip(_v(value.accepted), VALUE)),
            GraphicRow(label="Live", value=clip(_v(value.live), VALUE), tone=_live_tone(value)),
        ],
        tone=_release_tone(value),
    )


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
                    PageRow(label="Published", value=_v(value.published), detail="Tagged and released"),
                    PageRow(label="Accepted", value=_v(value.accepted), detail="Release tail accepted"),
                    PageRow(label="Live", value=_v(value.live), detail="Running on the Mini", tone=_live_tone(value)),
                ],
            ),
            PageSection(
                title=f"Stages of {_v(value.newest)}",
                rows=[
                    PageRow(label=stage.name, value=stage.result or NONE, detail=stage.end or None)
                    for stage in value.stages
                ],
                empty="sm reports no stages.",
            ),
            PageSection(
                title="From sm", rows=[PageRow(label="Note", value=note) for note in value.notes], empty="No notes."
            ),
        ],
    )


# Merge queue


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


def _entry(item: QueueItem) -> ListEntry:
    text, reason = f"{item.key} · {item.state}", item.reason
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
    entries += [_entry(item) for item in value.items[: LIST_ITEMS - len(entries)]]
    if not value.items:
        entries.append(ListEntry(text="Nothing queued", tone="ok"))
    return ListWidget(title=clip(f"{QUEUE} · {len(value.items)} in it", TEXT), items=entries[:LIST_ITEMS])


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
        summary=value.verdict or None,
        read_at=value.read_at,
        commands=commands,
        sections=[
            PageSection(title="main", rows=main),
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
                        detail=item.reason or None,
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
    return NONE if value is None else f"{value:.0f} min"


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


def runners_page(value: Runners) -> Page:
    """Every runner, the jobs on the label now, the hosted macOS queue and the jobs of the last 24 hours."""
    commands = ["sm status --runners"]
    if value.problem is not None:
        return problem_page("Runners", value.problem, commands)
    return Page(
        title="Runners",
        headline=f"{sum(r.status == 'online' for r in value.runners)} of {len(value.runners)} online · "
        + _runners_line(value),
        tone=_runners_tone(value),
        read_at=value.read_at,
        commands=commands,
        sections=[
            PageSection(
                title="Self-hosted runners",
                rows=[
                    PageRow(
                        label=runner.name,
                        value="busy" if runner.busy else runner.status,
                        detail=", ".join(runner.labels) or None,
                        tone="ok" if runner.status == "online" else "bad",
                    )
                    for runner in value.runners
                ],
                empty="sm reports no self-hosted runner.",
            ),
            PageSection(
                title=f"Running now on {value.label}",
                rows=[
                    PageRow(
                        label=job.job, value=job.repo or NONE, detail=f"since {job.started}" if job.started else None
                    )
                    for job in value.jobs_now
                ],
                empty="Nothing is running there.",
            ),
            PageSection(
                title="Hosted macOS queue",
                rows=[
                    PageRow(
                        label="Waiting jobs", value=NONE if value.macos_queued is None else str(value.macos_queued)
                    ),
                    PageRow(label="Median wait", value=_minutes(value.macos_wait_median)),
                    PageRow(label="Longest wait", value=_minutes(value.macos_wait_max)),
                ],
            ),
            PageSection(
                title="Last 24 hours",
                rows=[
                    PageRow(
                        label="Jobs",
                        value=str(value.jobs_total),
                        detail=f"{value.jobs_succeeded} succeeded, {value.jobs_failed} failed, "
                        f"{value.jobs_cancelled} cancelled",
                        tone="warn" if value.jobs_failed else "ok",
                    ),
                    *[
                        PageRow(
                            label=job.job,
                            value=job.conclusion or NONE,
                            detail=" · ".join(
                                part
                                for part in (job.repo, job.label, job.started, _minutes(job.minutes))
                                if part and part != NONE
                            )
                            or None,
                            tone="ok"
                            if job.conclusion == "success"
                            else "bad"
                            if job.conclusion == "failure"
                            else "neutral",
                        )
                        for job in value.recent[:RECENT_JOBS]
                    ],
                ],
            ),
        ],
    )
