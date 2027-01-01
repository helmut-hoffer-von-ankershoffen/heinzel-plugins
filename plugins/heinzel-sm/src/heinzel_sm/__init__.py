"""Watch Heinzel's changes flow from asked for to released through steuermaschine (sm), and the machines behind it.

Every fact comes from the local sm's own JSON (`--format json`), on every Mac. Reads are the commands in `READ_ONLY`
(`_sm.py`). Issues are Heinzel's Tracker (the heinzel-issues plugin), not a tab here. A missing or signed-out tool is a
readable widget state, never an error page.

Beside that stands the line (the files `_line*.py`): a Heinzel that hands on what you write to the one who
builds. Only that part writes: its own record in hz's state folder, and a wish into sm's list (`WRITES` in `_sm.py`).

One page per tab under `/plugins/sm/`; the view draws the tab bar, so the tabs need nothing from Core but ABI 1.
Tab slugs and words follow the sm glossary; a renamed tab keeps its old route as a redirect for one minor.
"""

import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from heinzel import (
    CardWidget,
    Check,
    DetailLine,
    JobInactive,
    Kernel,
    ListWidget,
    Module,
    Navigate,
    NavSettings,
    Notifications,
    Status,
    StatusItem,
)
from rich.markup import escape
from rich.table import Table

from heinzel_sm import (
    _connections,
    _control,
    _first,
    _flow_page,
    _flow_past,
    _flow_wire,
    _line_commands,
    _line_notices,
    _line_option,
    _machines,
    _measures,
    _notices,
    _overview,
    _pace,
    _performance,
    _present,
    _pulls,
    _rc_eta,
    _rc_status,
    _read,
    _snapshot,
    _stage,
    _today,
    _trains,
    _truth,
)
from heinzel_sm._facts import MINUTE, Reading, words
from heinzel_sm._flow_page import FlowDocument, FlowItem, FlowPage
from heinzel_sm._machines import Around, MachinesPage
from heinzel_sm._metrics import samples_words
from heinzel_sm._models import (
    Activity,
    ControlPlane,
    FactoryReport,
    First,
    Overview,
    Page,
    Queue,
    ReleaseGlance,
    ReleaseMeasures,
    Releases,
    Runners,
    SmSettings,
    Tone,
)
from heinzel_sm._performance import Performance
from heinzel_sm._pulls import PullsPage
from heinzel_sm._routes import RENAMED, ROUTES, TABS, TITLES
from heinzel_sm._sm import (
    Answer,
    Runner,
    SmClient,
    executable,
    missing,
)
from heinzel_sm._trains import ReleasesPage
from heinzel_sm._truth import Facts, Told

module = Module("sm", "Watch Heinzel releases, merge queue, activity and CI runners through sm.")
module.settings(SmSettings)


def _keeper(settings: SmSettings) -> Callable[[tuple[str, ...], Answer], None]:
    """Write each live answer to the snapshot folder; a folder that cannot be written changes nothing."""

    def keep(args: tuple[str, ...], answer: Answer) -> None:
        with suppress(OSError):
            _snapshot.save(_snapshot.directory(settings), args, answer.data, answer.problem, answer.read_at)

    return keep


TOLD = (("queue", "list"), ("why",), ("why", "main"), ("status", "--runners"), ("status", "--activity"))
"""What the numbers of more than one tab are made of, besides the flow."""


def _came(week: FlowDocument) -> FlowDocument:
    """The 7 days for the page: of the changes only those that came to the Macs, without their way."""
    since = week.as_of - _first.SPANS["week"]
    came = [one.model_copy(update={"trail": []}) for one in week.items if one.ready and one.ready > since]
    return week.model_copy(update={"items": came, "workers": []})


class SmService:
    """One cached sm client per process: phone, Mac and menu bar views share each answer for five minutes."""

    def __init__(self, settings: SmSettings) -> None:
        """Nothing runs until a view asks; with snapshots, reads come from the producer's files."""
        self.settings = settings
        self.snapshots = _snapshot.Snapshots(settings) if reads_snapshots(settings) else None
        if self.snapshots is None:  # every answer is kept, so the next start has facts to show at once
            self.client = SmClient(settings, recall=_snapshot.Snapshots(settings), record=_keeper(settings))
        else:
            self.client = SmClient(settings, snapshots=self.snapshots)

    def _stale[M: Releases | Queue | Runners | Activity](self, value: M) -> M:
        return cast("M", value.model_copy(update={"stale_minutes": self.settings.stale_minutes}))

    def releases(self) -> Releases:
        """The release in flight and the last published, accepted and live versions."""
        stamp = now()
        result, activity = self._release_status(stamp)
        if result.problem:
            return result
        pace = _pace.headline(_pace.trends(activity))
        if (
            activity.usable
            and result.read_at
            and abs((activity.answer.read_at - result.read_at).total_seconds()) >= MINUTE
        ):
            pace += f" · {activity.answer.read_at:%H:%M %Z}"
        return result.model_copy(update={"pace": pace, "measures": self._measures(stamp)})

    def _release_status(self, stamp: datetime, *, glance: bool = False) -> tuple[Releases, Reading]:
        """Read the same release evidence for the tab, Today and the footer."""
        budget = self._stats_minutes()
        activity = Reading("Issues", "sm status --activity", self.client.read("status", "--activity"), stamp, budget)
        versions = _overview.recent_versions(activity.data) if activity.usable else ()

        why = self.client.read("why")
        release = self.client.read("release", wait=False) if glance else self.client.read("release")
        age = self.settings.stale_minutes
        current = Reading("Releases", "sm release", release, stamp, age)
        state = Reading("Release state", "sm why", why, stamp, age)
        forecast = None
        if current.usable and (current.data.get("candidate_requested_at") or current.data.get("candidate_pr")):
            stages = {v: answer for v in versions if (answer := self.client.saved("why", v))}
            retained = _overview.retained_rcs(self.client, activity)
            history = _connections.request_history(activity, stages, current.fresh_after, retained=retained)
            forecast = _rc_eta.forecast(current, state, activity, history)

        result = self._stale(
            _read.releases(
                self.client,
                metrics_since=current.fresh_after if glance else stamp - timedelta(minutes=budget),
                recent_versions=versions,
                forecast=forecast,
                sources=_read.ReleaseSources(state, current, glance),
            )
        )
        return (result if result.problem else _rc_status.releases(result, current)), activity

    def _release_glance(self) -> ReleaseGlance:
        stamp = now()
        result, _ = self._release_status(stamp, glance=True)
        return _present.release_glance(result, stamp)

    def _measures(self, stamp: datetime) -> ReleaseMeasures | None:
        """What `sm status --releases` measured; None with an sm that cannot, so the older figures stay."""
        answer = self.client.read(*_measures.ARGS)
        if answer.problem is not None and answer.problem.kind == "outdated":
            return None
        found = _measures.build(Reading("Release measures", _measures.COMMAND, answer, stamp, self._stats_minutes()))
        return found.model_copy(update={"parts": _truth.parts(self._flow_read())})

    def facts(self) -> Facts:
        """The answers more than one tab is made of, read at the same time and made to agree."""
        self._warm(_flow_page.ARGS, _flow_page.WEEK, _performance.ARGS)
        return _truth.agree(self._told(self._flow_read()), now())

    def _told(self, flow: FlowDocument | None) -> Told:
        """What sm says, as it was read."""
        week, now_only = self._flow_read(_flow_page.WEEK), "bugs_open"
        if flow and week and now_only in flow.measures:  # "now" and "7 days ago" are the same moments on either clock
            week = week.model_copy(update={"measures": week.measures | {now_only: flow.measures[now_only]}})
        macs = _today.macs(self.performance().hosts)
        return Told(flow, week, self._queue_read(), self.runners(), self._activity_read(), macs)

    def _warm(self, *more: tuple[str, ...]) -> None:
        """Ask all at once: an sm that is called for every answer needs seconds for each."""
        if self.snapshots is None:
            with ThreadPoolExecutor(max_workers=len(TOLD) + len(more)) as pool:
                for read in [pool.submit(self.client.read, *args) for args in (*TOLD, *more)]:
                    read.result()

    def queue(self) -> Queue:
        """The merge queue, its reasons and main's CI; without what has just got in."""
        return self.facts().queue

    def _queue_read(self) -> Queue:
        stamp = now()
        result = self._stale(_read.queue(self.client, as_of=stamp))
        if _present.is_stale(result.read_at, stamp, result.stale_minutes):
            return result.model_copy(update={"eta": None})
        return result

    def runners(self) -> Runners:
        """Self-hosted runners, jobs and the hosted macOS wait."""
        return self._stale(_read.runners(self.client, self.settings.runner_label))

    def _stats_minutes(self) -> int:
        return self.settings.stale_minutes + self.settings.stats_cache_seconds // MINUTE

    def activity(self) -> Activity:
        """Pull request and issue statistics and the 14-day trend."""
        value = self._activity_read()
        if value.problem:
            return value
        truth = self.facts().truth
        said = {"waiting": truth.waiting, "done_day": truth.done.get("day"), "done_week": truth.done.get("week")}
        return value.model_copy(update=said)

    def _activity_read(self) -> Activity:
        return _read.activity(self.client).model_copy(update={"stale_minutes": self._stats_minutes()})

    def overview(self) -> Overview:
        """The Overview: verdict, three numbers, delivery matrix, runner squares, next and events."""
        return _overview.build(self.client, self.settings, now(), observed_at=now)

    def flow(self) -> FlowPage:
        """Every change under way, where it stands and where it was in the window."""
        own = (_flow_page.ARGS, _flow_past.HOURS, _flow_past.DAYS)
        self._warm(*own, _flow_page.WEEK, _performance.ARGS, _measures.ARGS)
        answer, hours, days = (self.client.read(*args) for args in own)
        page = _flow_page.build(answer, now(), self.settings.stale_minutes)
        page = page.model_copy(update={"release_glance": self._release_glance()})
        if page.problem is not None and page.problem.kind == "outdated":
            return page.model_copy(update={"overview": self.overview()})
        if page.flow is None:
            return page
        told = self._told(page.flow)
        facts = _truth.agree(told, now())
        flow, history = facts.flow or page.flow, _flow_past.build(hours, days, facts.flow or page.flow)
        measures = self._measures(now())
        problems = [told.queue.problem, told.runners.problem, told.activity.problem]
        today = _today.build(problems, told.macs, measures.channels if measures else ())
        week = _came(told.week) if told.week else None
        found = {"flow": flow, "week": week, "truth": facts.truth, "today": today, "history": history}
        return page.model_copy(update=found)

    def _flow_read(self, args: tuple[str, ...] = _flow_page.ARGS) -> FlowDocument | None:
        """The flow while it is fresh: an old one no longer fits what the other reports say now."""
        page = _flow_page.build(self.client.read(*args), now(), self.settings.stale_minutes)
        return None if page.is_stale else page.flow

    def control(self) -> ControlPlane:
        """The Fleet: the VM slots per host and whether each part answers."""
        truth = self.facts().truth
        found = _control.build(self.client, self.settings, now(), truth.waiting)
        return found.model_copy(update={"first": truth.first.get("day"), "release_glance": self._release_glance()})

    def performance(self) -> Performance:
        """The Performance page: response times, memory and CPU of hz per host, over time."""
        answer = self.client.read(*_performance.ARGS)
        return _performance.build(_performance.reading(answer, now(), self.settings.stale_minutes))


@module.job(resident=True, name="release-notices")
def release_notices(service: SmService, kernel: Kernel) -> JobInactive | None:
    """Optionally notify once when a new Core version is verified live on the Mini."""
    notifications = kernel.resolve(Notifications) if kernel.provides(Notifications) else None
    return _notices.watch(service.settings, service.client, notifications)


def now() -> datetime:
    """The time cards and pages are aged against; documentation capture fixes it."""
    return datetime.now(UTC)


def reads_snapshots(settings: SmSettings) -> bool:
    """Snapshots when asked for, or (`auto`) once this Mac runs the producer or names the Mac that does."""
    if settings.read_from == "snapshots" or (settings.read_from == "auto" and settings.snapshot_host):
        return True
    return settings.read_from == "auto" and _snapshot.agent_path().exists()


def snapshot_round(settings: SmSettings, *, run: Runner = subprocess.run, scheduled: bool = False) -> list[str]:
    """Write a full report on demand, or refresh the reports due on this producer wake.

    A Mac that reads another Mac's snapshots (`snapshot_host`) runs none, even with its agent still installed.
    """
    if settings.snapshot_host or (scheduled and settings.read_from == "sm"):
        return []
    folder = _snapshot.directory(settings)
    with _snapshot.producer_lock(folder, wait=not scheduled) as acquired:
        mode = _snapshot.producer_round(folder, now(), scheduled=scheduled) if acquired else None
        if mode is None:
            return []
        return _write_snapshots(settings, folder, run=run, workers_only=mode == "workers")


def _write_snapshots(settings: SmSettings, folder: Path, *, run: Runner, workers_only: bool) -> list[str]:
    written_files: list[str] = []

    def record(args: tuple[str, ...], answer: Answer) -> None:
        written_files.append(_snapshot.save(folder, args, answer.data, answer.problem, answer.read_at).name)

    snapshots = _snapshot.Snapshots(settings)
    client = SmClient(settings, run=run, background=False, record=record, reuse=snapshots, offline=workers_only)
    if workers_only:
        client.read(*_flow_page.ARGS)
        client.read(*_flow_wire.AGENTS)
        return written_files
    reads = (
        lambda: _read.releases(client),
        lambda: _read.queue(client),
        lambda: _read.runners(client, settings.runner_label),
        lambda: _read.activity(client),
        lambda: client.read("status", "--metrics"),
        lambda: client.read(*_performance.ARGS),
        lambda: client.read(*_measures.ARGS),
        lambda: client.read(*_flow_page.ARGS),
        lambda: client.read(*_flow_page.WEEK),
        lambda: client.read(*_flow_past.HOURS),
        lambda: client.read(*_flow_past.DAYS),
        lambda: client.read(*_flow_wire.WORK),
        lambda: client.read(*_flow_wire.AGENTS),
    )
    with ThreadPoolExecutor(max_workers=len(reads)) as pool:
        for future in [pool.submit(read) for read in reads]:
            future.result()
    _read_release_stages(client, snapshots, settings)
    return sorted(set(written_files))


def _read_release_stages(client: SmClient, files: _snapshot.Snapshots, settings: SmSettings) -> None:
    """Refresh incomplete tails and keep the latest complete RC receipts fresh for forecasting."""
    answer = client.read("status", "--activity")
    stamp = now()
    budget = settings.stats_cache_seconds / MINUTE + settings.stale_minutes
    activity = Reading("Issues", "sm status --activity", answer, stamp, budget)
    publications = _connections.core_versions(activity)
    plain = _stage.promotions(activity.data) if activity.usable else {}
    refresh_after = stamp - timedelta(seconds=settings.stale_minutes * MINUTE - _snapshot.ROUND_SECONDS)
    for version in _overview.recent_versions(activity.data) if activity.usable else ():
        kept = Answer(*files.load(("why", version), stamp, retained=True))
        published = publications.get(version)
        if published and _stage.is_candidate(version, plain):
            complete = _connections.complete_rc(kept, version, published, stamp) and kept.read_at > refresh_after
        else:
            complete = published is not None and _overview.published_stage(kept, version, published, stamp)
        if not complete:
            client.read("why", version)


module.service(SmService)


def _measure_rows(measures: ReleaseMeasures, table: Table) -> None:
    """The channels, results, levers and time parts; every row names its target, or why it has no value."""
    table.add_row("[bold]Builds in the last hour[/bold]", measures.builds_text)
    for channel in measures.channels:
        table.add_row(
            channel.name, " · ".join(filter(None, (channel.version or "none yet", channel.age, channel.note)))
        )
    table.add_row("[bold]Results[/bold]", measures.verdict.sentence)
    for title, group in (("", measures.results), ("What moves them", measures.levers)):
        if title and group:
            table.add_row(f"[bold]{title}[/bold]", "")
        for m in group:
            target = f"target {m.target}, {m.status}" if m.target else m.status
            table.add_row(m.name, " · ".join(filter(None, (m.text, target, m.trend_text, m.window, m.note))))
    if (tokens := measures.tokens) is not None:
        table.add_row("[bold]Tokens (approximate)[/bold]", tokens.gap or tokens.split)
        for m in (*tokens.headline, *tokens.measures):
            table.add_row(m.name, " · ".join(filter(None, (m.text, m.trend_text, m.window, m.note))))
        for v in tokens.versions[:10]:
            table.add_row(v.version, f"cutting {v.cutting} · contents {v.contents} · {v.changes}")
        for issue in tokens.issues:
            table.add_row(issue.label, " · ".join(filter(None, (issue.tokens, issue.detail))))
    if measures.parts:
        table.add_row("[bold]Where the time goes[/bold]", ", ".join(f"{p.name} {p.text}" for p in measures.parts))


def render(page: Page) -> Table:
    """A page in the terminal: its headline, then each section's facts."""
    table = Table(page.title, page.headline)
    if page.problem is not None and page.problem.fix:
        table.add_row("Fix", page.problem.fix)
    if page.measures is not None:
        _measure_rows(page.measures, table)
    for section in page.sections:
        table.add_row(f"[bold]{section.title}[/bold]", "" if section.rows else section.empty or "")
        for row in section.rows:
            both = ", ".join(filter(None, (row.value, row.week)))
            table.add_row(row.label, both + (f" ({row.detail})" if row.detail else ""))
    return table


@module.operation(render=lambda value: render(_present.releases_page(value)), audience="everyday")
def releases(service: SmService) -> Releases:
    """Show the Core release in flight, its next command or blocker, and the last published, accepted, live versions."""
    return service.releases()


@module.operation(render=lambda value: render(_present.queue_page(value)), audience="everyday")
def queue(service: SmService) -> Queue:
    """Show the merge queue: each pull request's state and reason, main's CI and the main-red advice."""
    return service.queue()


@module.operation(render=lambda value: render(_present.runners_page(value)), audience="everyday")
def runners(service: SmService) -> Runners:
    """Show self-hosted runners, jobs on the runner label now, the last 24 hours and the hosted macOS wait."""
    return service.runners()


@module.operation(render=lambda value: render(_present.activity_page(value)), audience="everyday")
def activity(service: SmService) -> Activity:
    """Show PR activity today and over seven days, open PRs by state and issue flow."""
    return service.activity()


def render_factory(value: FactoryReport) -> Table:
    """Compact terminal view. JSON and MCP retain every timed sample and recorded link."""
    table = Table("Pipeline", value.verdict.sentence)
    for trend in value.trends:
        latest = trend.values[-1] if trend.values else None
        target = f" · goal {trend.target}" if trend.target is not None else ""
        table.add_row(trend.label, f"{latest if latest is not None else 'unknown'} {trend.unit}{target}")
    _factory_stages(value, table)
    if value.flow.beads.features is not None:
        table.add_row("Open features", f"{value.flow.beads.features} · {value.flow.beads.ready_command}")
    for item in value.flow.prs.items:
        if item.action:
            table.add_row(item.action, item.inspect_command)
    for name, wait in value.runner_waits.items():
        if wait.p90_minutes is not None:
            table.add_row(name, f"Runner wait p90 {wait.p90_minutes:g} min")
    for item in [*value.flow.agents.items, *value.flow.subagents.items]:
        parent = f" under {item.parent}" if item.parent else ""
        table.add_row(item.id + parent, " · ".join(filter(None, (item.state, item.title, item.bead, item.branch))))
    _factory_timings(value, table)
    return table


def _factory_stages(value: FactoryReport, table: Table) -> None:
    flow = value.flow
    for label, stage in (
        ("Open issues", flow.beads),
        ("Assigned worktrees", flow.worktrees),
        ("Open PRs", flow.prs),
        ("RCs · 24 h", flow.rcs),
        ("Releases · 24 h", flow.releases),
    ):
        count = str(stage.count) if stage.count is not None else "unknown"
        table.add_row(label, f"{count} · {stage.note}")
    for label, worker in (("Agents", flow.agents), ("Subagents", flow.subagents)):
        state = f"{worker.count} reported, running not verified" if worker.count is not None else "no report"
        if worker.running is not None:
            state = f"{worker.running} running"
        table.add_row(label, f"{state} · {worker.note}")


def _factory_timings(value: FactoryReport, table: Table) -> None:
    for link in value.connections:
        for timing in (link, link.secondary):
            if timing and timing.median_minutes is not None:
                table.add_row(timing.label, f"Median {words(timing.median_minutes)} · {len(timing.samples)} samples")
            elif timing and timing.samples:  # under three samples: the samples, never a median
                table.add_row(timing.label, samples_words([sample.minutes for sample in timing.samples]))
        for fact in link.facts:
            table.add_row(fact.label, fact.value)
    for row in value.next[:3]:
        eta = row.eta.strftime("ETA %d %b %H:%M %Z") if row.eta else ""
        table.add_row(row.label, " · ".join(filter(None, (row.value, eta, row.detail))))


@module.operation(render=render_factory, audience="everyday")
def factory(service: SmService) -> FactoryReport:
    """Inspect work and assignments, hourly RC and stable output, bug history, runner waits and blockers."""
    page = service.overview()
    return FactoryReport(
        verdict=page.verdict,
        flow=page.flow,
        connections=page.connections,
        trends=page.trends,
        next=page.next,
        sources=page.sources,
        runner_waits=page.runner_waits,
        read_at=page.read_at,
    )


def render_overview(value: Overview) -> Table:
    """The Overview in the terminal: the verdict, the delivery matrix and the sources' freshness."""
    table = Table("Overview", value.verdict.sentence)
    for detail in value.verdict.details:
        table.add_row("Note", detail)
    for row in value.delivery:
        cells = [f"next: {row.next.text}"] if row.next else []
        if row.live and row.live.heading:  # not proven live: say what it is, and why
            cells.append(f"{row.live.heading.lower()}: {row.live.text} ({row.live.detail})")
        elif row.live:
            cells.append(f"live: {row.live.text}")
        table.add_row(row.product, "; ".join([*cells, row.sub]))
    for source in value.sources:
        table.add_row(source.name, f"{source.state}, {source.age}")
    return table


@module.operation(render=render_overview, audience="everyday")
def overview(service: SmService) -> Overview:
    """Show what you can use now, the next release, three numbers, the delivery per product and the runners."""
    return service.overview()


def _stands_still(item: FlowItem) -> tuple[str, str] | None:
    """Why a change does not go on, for the terminal; None for one that does."""
    if item.stuck:
        return "Stuck", escape(f"{item.title}: {item.stuck}")
    return ("Begun", escape(f"{item.title}: no agent on this Mac works on it")) if item.is_left else None


def render_flow(value: FlowPage) -> Table:
    """The flow in the terminal: each station with its count and time, then what is stuck and what is missing.

    Every word of sm is escaped: a title from the tracker is text, never Rich markup.
    """
    flow = value.flow
    if flow is None:
        table = Table("Flow", escape(value.problem.message) if value.problem else "")
        if value.problem is not None and value.problem.fix:
            table.add_row("Fix", escape(value.problem.fix))
        return table
    table = Table("Flow", f"as of {flow.as_of:%d %b %H:%M %Z}")
    if value.today is not None:
        if first := value.truth.first.get("day"):
            table.add_row(escape(_first.spoken(first)), escape(_first.after(first)))
        for need in value.today.needs:
            table.add_row("Needs you", escape(" ".join(filter(None, (need.says, need.how)))))
    for station in flow.stations:
        usual = "time unknown" if station.median_minutes is None else f"usually {words(station.median_minutes)}"
        count = "count unknown" if station.count is None else f"{station.count}"
        table.add_row(escape(station.title), count + ("" if station.id == "released" else f" · {usual}"))
    for row in filter(None, map(_stands_still, flow.items)):
        table.add_row(*row)
    for gap in flow.gaps:
        table.add_row("Missing", escape(gap))
    return table


@module.operation(render=render_flow, audience="everyday")
def flow(service: SmService) -> FlowPage:
    """Show every change under way from asked for to released: its station, time, worker, and what is stuck and why."""
    return service.flow()


def render_control(value: ControlPlane) -> Table:
    """The Fleet in the terminal: the verdict, each host's VM slots and each part."""
    table = Table("Fleet", value.verdict.sentence)
    for offer in value.offers:
        offered = "unknown" if offer.offered is None else f"{offer.offered} of {offer.most} VMs offered"
        available = f"{offer.free} free" if offer.free is not None else "free capacity unknown"
        busy = f"{offer.busy} busy" if offer.busy is not None else ""
        table.add_row(offer.host, " · ".join(part for part in (offered, available, busy, offer.note) if part))
    for part in value.parts:
        table.add_row(part.label, part.value)
    return table


@module.operation(render=render_control, audience="everyday")
def control(service: SmService) -> ControlPlane:
    """Show the VM slots each host offers to CI and release jobs, and the controller, queue, release and runners."""
    return service.control()


def render_performance(value: Performance) -> Table:
    """The Performance page in the terminal: each figure per host, with its change against the previous version."""
    table = Table("Performance", value.verdict.sentence)
    if value.problem is not None and value.problem.fix:
        table.add_row("Fix", value.problem.fix)
    for detail in value.verdict.details:
        table.add_row("Note", detail)
    for host in value.hosts:
        table.add_row(host.host, " \u00b7 ".join(filter(None, (f"hz {host.version or 'unknown'}", host.channel))))
    for metric in value.metrics:
        table.add_row(f"[bold]{metric.label}[/bold]", metric.definition)
        for row in metric.now:
            table.add_row(row.host, " \u00b7 ".join(filter(None, (row.text, row.note, row.change))))
    return table


@module.operation(render=render_performance, audience="everyday")
def performance(service: SmService) -> Performance:
    """Show hz response times and its services' memory and CPU per host, over time and against the last version."""
    return service.performance()


def _line(text: str, tone: Tone = "neutral") -> DetailLine:
    """One clipped detail line of the footer item."""
    return DetailLine(text=_present.clip(text, _present.TEXT), tone=tone)


HELD = {
    "gated": "with no room for new tests",
    "image": "with an old test machine",
    _control.HOST_PROBE_UNKNOWN: "out of reach",
}
"""Why a Mac tests nothing now, after its name."""


@module.status(source="control", name="health", order=650, refresh="1m", slots={"footer": True})
def health_item(value: ControlPlane) -> StatusItem:
    """The judgement every tab begins with, then what is out of order in the parts, then where things are."""
    first = value.first or First(lead=_first.UNKNOWN)
    wrong = [part for part in value.parts if part.tone in {"warn", "bad"}]
    tones: dict[str, Tone] = {part.label: part.tone for part in value.parts}
    alerts: list[DetailLine] = []
    for state, wording in [("missing", "No current reading for"), ("stale", "Stale reading for")]:
        names = [source.name for source in value.sources if source.state == state]
        if names:
            alerts.append(_line(f"{wording} {', '.join(names)}", tones.get("Readings", "warn")))
    groups: dict[str, list[str]] = {}
    for part in (part for part in wrong if part.label.startswith("Runner ")):
        issue = part.value if part.value in {"offline", "gated", _control.HOST_PROBE_UNKNOWN} else "image"
        groups.setdefault(issue, []).append(part.label.removeprefix("Runner "))
    for status, hosts in sorted(groups.items(), key=lambda group: group[0] != "offline"):
        label = "Mac" if len(hosts) == 1 else f"{len(hosts)} Macs"
        reason = f"{label} {HELD.get(status, status)}"
        text = f"{reason} · {', '.join(hosts)}"
        alerts.append(_line(text, "bad" if status == "offline" else "warn"))
    if not value.driver:
        alerts.append(_line("Nobody knows which Mac leads the others", "warn"))

    facts: list[DetailLine] = []
    known = [source for source in value.sources if source.state != "missing" and source.read_at]
    queue = value.queue
    if queue and "queue" not in queue and "pull request" not in queue:
        queue = queue if queue[0].isdigit() else f"Waiting to get in: {queue}"
    glance = value.release_glance
    release = value.release_live if glance and glance.lines else value.release
    for label, text in [("Merge queue", queue), ("Release", release)]:
        if known and text:
            tone = tones.get(label, "neutral")
            (alerts if tone in {"bad", "warn"} else facts).append(_line(text, tone))
    # A missing read's timestamp is the failed attempt. Only age actual evidence.
    observed = min((source.read_at for source in known if source.read_at), default=None)
    evidence = [_line(f"Oldest sample {_present.age_words(observed, now())}")] if observed else []
    release_lines = (
        [_line(text, glance.tone if i == 0 else "neutral") for i, text in enumerate(glance.lines)] if glance else []
    )
    space = 10 - len(evidence) - len(release_lines)
    lines = [*[*map(_line, _first.lines(first)), *alerts][:space], *release_lines, *facts]
    return StatusItem(
        text=_present.clip(f"{_present.MADE}: {_first.inside(first)}", _present.TEXT),
        icon="ship-wheel",
        presentation="icon",
        tone=_present.MOODS[first.mood],
        detail=[*lines[: 10 - len(evidence)], *evidence],
        effect=Navigate(path=ROUTES["flow"]),
    )


@module.operation(audience="expert")
def activity_page(service: SmService) -> Page:
    """The Issues tab as data."""
    page = _present.activity_page(value := service.activity())
    quality = [tile for tile in service.overview().tiles if tile.key == "quality"]
    found = {"tiles": quality, "truth": service.facts().truth}
    return _aged_page(page.model_copy(update=found), value.stale_minutes)


def _aged_page(page: Page, stale_minutes: int) -> Page:
    return _present.aged_page(page, now(), stale_minutes)


@module.operation(read_only=False, heads={"cli"}, agents="never", audience="expert")
def snapshot(settings: SmSettings, scheduled: bool = False) -> list[str]:
    """Run one snapshot round: the read-only sm commands, each answer written to the snapshot folder.

    Run by hand to fill the folder at once. The launchd agent uses `--scheduled` to refresh only reports that are due.
    """
    return snapshot_round(settings, scheduled=scheduled)


@module.operation(name="producer-install", read_only=False, heads={"cli"}, agents="never", audience="expert")
def producer_install(settings: SmSettings) -> str:
    """Install the launchd producer in your session for minute-by-minute workers and five-minute snapshots.

    Install it in the session where gh is signed in. One producer is enough: set `sm.snapshot_host` on the other Macs.
    """
    return str(_snapshot.install(settings))


@module.operation(name="producer-remove", read_only=False, heads={"cli"}, agents="never", audience="expert")
def producer_remove() -> bool:
    """Remove the snapshot producer agent; the snapshot files stay until the cache is cleared."""
    return _snapshot.remove()


@module.operation(audience="expert")
def releases_page(service: SmService) -> ReleasesPage:
    """The Releases tab as data: the channels, what is on its way, and the test versions of a day."""
    facts = service.facts()
    page = _trains.build(service.releases(), service.overview().next, facts.flow, now())
    return page.model_copy(update={"truth": facts.truth})


@module.operation(audience="expert")
def queue_page(service: SmService) -> PullsPage:
    """The Pull requests tab as data: what waits to merge and why, how main is, and the merges of a day."""
    facts = service.facts()
    page = _present.queue_page(facts.queue)
    return _pulls.build(facts.queue, facts.pulls, page, facts.flow, now()).model_copy(
        update={"truth": facts.truth, "macs_do": _pulls.doing(service.runners(), now())}
    )


@module.operation(audience="expert")
def runners_page(service: SmService) -> Page:
    """The Runners detail page as data."""
    page = _present.runners_page(value := service.runners())
    drawn = None if value.problem else _overview.glance(value.hosts, value.golden_latest)
    return _aged_page(page.model_copy(update={"runners": drawn}), value.stale_minutes)


@module.operation(name="machines-page", audience="expert")
def machines_page(service: SmService) -> MachinesPage:
    """The Machines tab as data: Macs, VM slots and jobs, coordination, what went live, and how fast hz answers."""
    over, value, facts = service.overview(), service.runners(), service.facts()
    around = Around(
        services=service.control(),
        events=over.events,
        event_sources=over.sources,
        performance=service.performance(),
    )
    page = _machines.build(value, _present.runners_page(value).sections, facts.flow, now(), around)
    return page.model_copy(update={"truth": facts.truth})


@module.widget(
    source="flow",
    name="flow",
    replaces=("releases", "merge-queue", "runners", "issues"),
    refresh="1m",
    order=649,
    menu_bar="medium",
    detail=ROUTES["flow"],
)
def flow_card(value: FlowPage) -> CardWidget | ListWidget:
    """How hz is made, in the sentence the Flow tab begins with; a press opens that tab."""
    return _present.flow_widget(value)


VIEWS = Path(__file__).parent / "views"
SOURCES = {  # tab -> (the operation it reads, its hz sm command, refresh seconds); operations keep their names
    "flow": ("flow", "flow", 60),
    "issues": ("activity-page", "activity", 300),
    "pull-requests": ("queue-page", "queue", 60),
    "releases": ("releases-page", "releases", 60),
    "machines": ("machines-page", "runners", 120),
}
for _name, _tab in [*((tab, tab) for tab in TABS), *RENAMED.items()]:
    _source, _command, _refresh = SOURCES[_tab]
    module.view(  # an old slug draws nothing but a redirect to its new tab (views/index.js)
        VIEWS,
        abi=1,
        name=_name,
        source=_source,
        slot="page",
        route=ROUTES[_name],
        title=TITLES[_tab],
        fallback=f"Run hz sm {_command} for the text view.",
        refresh=_refresh,
    )

module.action("flow", label="Steuermaschine", icon="ship-wheel", effect=Navigate(path=ROUTES["flow"]), order=650)

module.nav(
    title="Steuermaschine",
    icon="ship-wheel",
    settings=NavSettings(sections=("sm",), group="computer"),
    sidebar=Navigate(path=ROUTES["flow"]),
    order=650,
)


_line_option.register(module)
_line_commands.register(module)
_line_notices.register(module)


@module.health
def tools(settings: SmSettings) -> list[Check]:
    """Whether sm can be found; it runs nothing."""
    command = executable(settings)
    if command is None:
        problem = missing(settings)
        return [Check(name="sm", status=Status.DEGRADED, detail=problem.message, fix=problem.fix or "")]
    return [Check(name="sm", status=Status.UP, detail=" ".join(command))]


__all__ = [
    "Activity",
    "ControlPlane",
    "FlowPage",
    "Overview",
    "Page",
    "Performance",
    "Queue",
    "Releases",
    "Runners",
    "SmService",
    "SmSettings",
    "module",
]
