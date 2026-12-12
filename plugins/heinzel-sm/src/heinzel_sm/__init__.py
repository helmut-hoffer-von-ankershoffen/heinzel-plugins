"""Watch Heinzel's releases, merge queue, activity and CI runners through steuermaschine (sm).

Every fact comes from the local sm's own JSON (`--format json`), on every Mac. Reads are the commands in `READ_ONLY`
(`_sm.py`); the plugin writes nothing. Issues are Heinzel's Tracker (the heinzel-issues plugin), not a tab here. A
missing or signed-out tool is a readable widget state, never an error page.

One page per tab under `/plugins/sm/`; the view draws the tab bar, so the tabs need nothing from Core but ABI 1.
"""

import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from heinzel import (
    CardWidget,
    Check,
    GraphicWidget,
    ListWidget,
    Module,
    Navigate,
    NavSettings,
    Status,
)
from rich.table import Table

from heinzel_sm import _overview, _present, _read, _snapshot
from heinzel_sm._models import Activity, Overview, Page, Queue, Releases, Runners, SmSettings
from heinzel_sm._sm import (
    Answer,
    Runner,
    SmClient,
    executable,
    missing,
)

module = Module("sm", "Watch Heinzel releases, merge queue, activity and CI runners through sm.")
module.settings(SmSettings)


class SmService:
    """One cached sm client per process: phone, Mac and menu bar views share each answer for a minute."""

    def __init__(self, settings: SmSettings) -> None:
        """Nothing runs until a view asks; with snapshots, reads come from the producer's files."""
        self.settings = settings
        self.snapshots = _snapshot.Snapshots(settings) if reads_snapshots(settings) else None
        self.client = SmClient(settings, snapshots=self.snapshots)

    def _stale[M: Releases | Queue | Runners | Activity](self, value: M) -> M:
        return cast("M", value.model_copy(update={"stale_minutes": self.settings.stale_minutes}))

    def releases(self) -> Releases:
        """The release in flight and the last published, accepted and live versions."""
        return self._stale(_read.releases(self.client))

    def queue(self) -> Queue:
        """The merge queue, its reasons and main's CI."""
        return self._stale(_read.queue(self.client))

    def runners(self) -> Runners:
        """Self-hosted runners, jobs and the hosted macOS wait."""
        return self._stale(_read.runners(self.client, self.settings.runner_label))

    def activity(self) -> Activity:
        """Pull request and ticket statistics and the 14-day trend."""
        return self._stale(_read.activity(self.client))

    def overview(self) -> Overview:
        """The Overview: verdict, three numbers, delivery matrix, runner squares, next and events."""
        return _overview.build(self.client, self.settings, now())


def now() -> datetime:
    """The time cards and pages are aged against; documentation capture fixes it."""
    return datetime.now(UTC)


def reads_snapshots(settings: SmSettings) -> bool:
    """Snapshots when asked for, or (`auto`) once this Mac runs the producer."""
    if settings.read_from == "snapshots":
        return True
    return settings.read_from == "auto" and _snapshot.agent_path().exists()


def snapshot_round(settings: SmSettings, *, run: Runner = subprocess.run) -> list[str]:
    """One producer round: every read-only command the cards need, run live, each answer written to its file."""
    folder = _snapshot.directory(settings)
    written_files: list[str] = []

    def record(args: tuple[str, ...], answer: Answer) -> None:
        written_files.append(_snapshot.save(folder, args, answer.data, answer.problem, answer.read_at).name)

    client = SmClient(settings, run=run, background=False, record=record, reuse=_snapshot.Snapshots(settings))
    reads = (
        lambda: _read.releases(client),
        lambda: _read.queue(client),
        lambda: _read.runners(client, settings.runner_label),
        lambda: _read.activity(client),
    )
    with ThreadPoolExecutor(max_workers=len(reads)) as pool:
        for future in [pool.submit(read) for read in reads]:
            future.result()
    return sorted(set(written_files))


module.service(SmService)

TABS = ("overview", "releases", "queue", "activity", "runners", "events", "chat")
ROUTES = {name: f"/plugins/sm/{name}" for name in TABS}
"""Each tab's page; a Today card's Open button goes to its own tab."""


def render(page: Page) -> Table:
    """A page in the terminal: its headline, then each section's facts."""
    table = Table(page.title, page.headline)
    if page.problem is not None and page.problem.fix:
        table.add_row("Fix", page.problem.fix)
    for section in page.sections:
        table.add_row(f"[bold]{section.title}[/bold]", "" if section.rows else section.empty or "")
        for row in section.rows:
            table.add_row(row.label, row.value + (f" ({row.detail})" if row.detail else ""))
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
    """Show pull requests merged and opened today and this week, open ones by state, and ticket flow and backlog."""
    return service.activity()


def render_overview(value: Overview) -> Table:
    """The Overview in the terminal: the verdict, the delivery matrix and the sources' freshness."""
    table = Table("Overview", value.verdict.sentence)
    for detail in value.verdict.details:
        table.add_row("Note", detail)
    for row in value.delivery:
        table.add_row(
            row.product, f"merged, not released: {row.merged.text}; next: {row.next.text}; live: {row.live.text}"
        )
    for source in value.sources:
        table.add_row(source.name, f"{source.state}, {source.age}")
    return table


@module.operation(render=render_overview, audience="everyday")
def overview(service: SmService) -> Overview:
    """Show what you can use now, the next release, three numbers, the delivery per product and the runners."""
    return service.overview()


@module.operation(name="overview-page", audience="expert")
def overview_page(service: SmService) -> Overview:
    """The Overview tab as data."""
    return service.overview()


@module.operation(name="events-page", audience="expert")
def events_page(service: SmService) -> Overview:
    """The Events tab as data: releases that went live, newest first."""
    return service.overview()


@module.operation(audience="expert")
def activity_page(service: SmService) -> Page:
    """The Activity tab as data."""
    return _aged_page(_present.activity_page(value := service.activity()), value.stale_minutes)


@module.operation(audience="expert")
def chat_page() -> Page:
    """The Chat tab as data: a placeholder."""
    return _present.chat_page()


def _aged_page(page: Page, stale_minutes: int) -> Page:
    return _present.aged_page(page, now(), stale_minutes)


@module.operation(read_only=False, heads={"cli"}, agents="never", audience="expert")
def snapshot(settings: SmSettings) -> list[str]:
    """Run one snapshot round: the read-only sm commands, each answer written to the snapshot folder.

    The producer agent runs this once a minute; run it by hand to fill the folder at once.
    """
    return snapshot_round(settings)


@module.operation(name="producer-install", read_only=False, heads={"cli"}, agents="never", audience="expert")
def producer_install(settings: SmSettings) -> str:
    """Install the snapshot producer: a launchd agent in your session that runs `hz sm snapshot` once a minute.

    Install it on each Mac, in the session where gh is signed in; every Mac reads its own snapshots.
    """
    return str(_snapshot.install(settings))


@module.operation(name="producer-remove", read_only=False, heads={"cli"}, agents="never", audience="expert")
def producer_remove() -> bool:
    """Remove the snapshot producer agent; the snapshot files stay until the cache is cleared."""
    return _snapshot.remove()


@module.operation(audience="expert")
def releases_page(service: SmService) -> Page:
    """The Releases detail page as data."""
    return _aged_page(_present.releases_page(value := service.releases()), value.stale_minutes)


@module.operation(audience="expert")
def queue_page(service: SmService) -> Page:
    """The Merge queue detail page as data."""
    return _aged_page(_present.queue_page(value := service.queue()), value.stale_minutes)


@module.operation(audience="expert")
def runners_page(service: SmService) -> Page:
    """The Runners detail page as data."""
    return _aged_page(_present.runners_page(value := service.runners()), value.stale_minutes)


@module.widget(
    source="releases", name="releases", refresh="1m", order=650, menu_bar="medium", detail=ROUTES["releases"]
)
def releases_card(value: Releases) -> GraphicWidget | CardWidget:
    """The release phase and version, the next step, and the published, accepted and live versions."""
    return _present.aged(_present.releases_widget(value), value.read_at, now(), value.stale_minutes)


@module.widget(source="queue", name="merge-queue", refresh="1m", order=651, menu_bar="medium", detail=ROUTES["queue"])
def queue_card(value: Queue) -> ListWidget | CardWidget:
    """Main's CI, the main-red advice and the queued pull requests with their reasons."""
    return _present.aged(_present.queue_widget(value), value.read_at, now(), value.stale_minutes)


@module.widget(source="runners", name="runners", refresh="1m", order=652, menu_bar="medium", detail=ROUTES["runners"])
def runners_card(value: Runners) -> GraphicWidget | CardWidget:
    """Runners online and busy, jobs now, the last 24 hours and the hosted macOS queue wait."""
    return _present.aged(_present.runners_widget(value), value.read_at, now(), value.stale_minutes)


@module.widget(
    source="activity", name="activity", refresh="5m", order=653, menu_bar="medium", detail=ROUTES["activity"]
)
def activity_card(value: Activity) -> GraphicWidget | CardWidget:
    """Pull requests merged and opened, open ones by state, ticket flow today and the oldest P0 or P1."""
    return _present.aged(_present.activity_widget(value), value.read_at, now(), value.stale_minutes)


VIEWS = Path(__file__).parent / "views"
for _name, _title, _source, _refresh in (
    ("overview", "Overview", "overview_page", 60),
    ("releases", "Releases", "releases_page", 60),
    ("queue", "Merge queue", "queue_page", 60),
    ("activity", "Activity", "activity_page", 300),
    ("runners", "Runners", "runners_page", 60),
    ("events", "Events", "events_page", 60),
    ("chat", "Chat", "chat_page", 3600),
):
    module.view(
        VIEWS,
        abi=1,
        name=_name,
        source=_source.replace("_", "-"),
        slot="page",
        route=ROUTES[_name],
        title=_title,
        fallback=f"Run hz sm {_name} for the text view." if _name != "chat" else "Chat is not built yet.",
        refresh=_refresh,
    )

module.nav(
    title="Steuermaschine",
    icon="rocket",
    settings=NavSettings(sections=("sm",), group="computer"),
    sidebar=Navigate(path=ROUTES["overview"]),
    order=650,
)


@module.health
def tools(settings: SmSettings) -> list[Check]:
    """Whether sm can be found; it runs nothing."""
    command = executable(settings)
    if command is None:
        problem = missing(settings)
        return [Check(name="sm", status=Status.DEGRADED, detail=problem.message, fix=problem.fix or "")]
    return [Check(name="sm", status=Status.UP, detail=" ".join(command))]


__all__ = ["Activity", "Overview", "Page", "Queue", "Releases", "Runners", "SmService", "SmSettings", "module"]
