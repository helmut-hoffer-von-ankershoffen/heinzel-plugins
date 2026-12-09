"""Watch Heinzel's releases, merge queue and CI runners through steuermaschine (sm), read only.

Every fact comes from sm's own JSON (`--format json`); the plugin never runs an sm command that changes anything
(`READ_ONLY` in `_sm.py`). It runs on the Mac where sm and gh are installed and signed in; a missing or signed-out
tool is a readable widget state, never an error page.
"""

from pathlib import Path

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

from heinzel_sm import _present, _read
from heinzel_sm._models import Page, Queue, Releases, Runners, SmSettings
from heinzel_sm._sm import SmClient, executable, missing

module = Module("sm", "Watch Heinzel releases, the merge queue and CI runners through steuermaschine (sm).")
module.settings(SmSettings)


class SmService:
    """One cached sm client per process: phone, Mac and menu bar views share each answer for a minute."""

    def __init__(self, settings: SmSettings) -> None:
        """Nothing runs until a view asks."""
        self.settings = settings
        self.client = SmClient(settings)

    def releases(self) -> Releases:
        """The release in flight and the last published, accepted and live versions."""
        return _read.releases(self.client)

    def queue(self) -> Queue:
        """The merge queue, its reasons and main's CI."""
        return _read.queue(self.client)

    def runners(self) -> Runners:
        """Self-hosted runners, jobs and the hosted macOS wait."""
        return _read.runners(self.client, self.settings.runner_label)


module.service(SmService)

ROUTES = {name: f"/plugins/sm/{name}" for name in ("releases", "queue", "runners")}
"""Each subject's detail page; its Today card's Open button goes there."""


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


@module.operation(audience="expert")
def releases_page(service: SmService) -> Page:
    """The Releases detail page as data."""
    return _present.releases_page(service.releases())


@module.operation(audience="expert")
def queue_page(service: SmService) -> Page:
    """The Merge queue detail page as data."""
    return _present.queue_page(service.queue())


@module.operation(audience="expert")
def runners_page(service: SmService) -> Page:
    """The Runners detail page as data."""
    return _present.runners_page(service.runners())


@module.widget(
    source="releases", name="releases", refresh="1m", order=650, menu_bar="medium", detail=ROUTES["releases"]
)
def releases_card(value: Releases) -> GraphicWidget | CardWidget:
    """The release phase and version, the next step, and the published, accepted and live versions."""
    return _present.releases_widget(value)


@module.widget(source="queue", name="merge-queue", refresh="1m", order=651, menu_bar="medium", detail=ROUTES["queue"])
def queue_card(value: Queue) -> ListWidget | CardWidget:
    """Main's CI, the main-red advice and the queued pull requests with their reasons."""
    return _present.queue_widget(value)


@module.widget(source="runners", name="runners", refresh="1m", order=652, menu_bar="medium", detail=ROUTES["runners"])
def runners_card(value: Runners) -> GraphicWidget | CardWidget:
    """Runners online and busy, jobs now, the last 24 hours and the hosted macOS queue wait."""
    return _present.runners_widget(value)


VIEWS = Path(__file__).parent / "views"
for _name, _title, _source in (
    ("releases", "Releases", "releases_page"),
    ("queue", "Merge queue", "queue_page"),
    ("runners", "Runners", "runners_page"),
):
    module.view(
        VIEWS,
        abi=1,
        name=_name,
        source=_source.replace("_", "-"),
        slot="page",
        route=ROUTES[_name],
        title=_title,
        fallback=f"Run hz sm {_name} for the text view.",
        refresh=60,
    )

module.nav(
    title="Steuermaschine",
    icon="rocket",
    settings=NavSettings(sections=("sm",), group="computer"),
    sidebar=Navigate(path=ROUTES["releases"]),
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


__all__ = ["Page", "Queue", "Releases", "Runners", "SmService", "SmSettings", "module"]
