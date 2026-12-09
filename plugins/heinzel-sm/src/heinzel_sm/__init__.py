"""Watch Heinzel's releases, merge queue, activity, CI runners and beads through steuermaschine (sm).

Every fact comes from sm's own JSON (`--format json`). Reads are the commands in `READ_ONLY` (`_sm.py`); the only
writes are four bead commands (`sm work add|note|set priority|done`), each a private web operation that the app
confirms, showing the command, before it runs. It runs on the Mac where sm and gh are installed and signed in; a
missing or signed-out tool is a readable widget state, never an error page.

One page per tab under `/plugins/sm/`; the view draws the tab bar, so the tabs need nothing from Core but ABI 1.
"""

from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from heinzel import (
    CardWidget,
    Check,
    GraphicWidget,
    ListWidget,
    Module,
    Navigate,
    NavSettings,
    RunOperation,
    Status,
)
from pydantic import Field
from rich.table import Table

from heinzel_sm import _present, _read
from heinzel_sm._models import Activity, Beads, Page, Queue, Releases, Runners, SmSettings, WriteResult
from heinzel_sm._sm import Answer, SmClient, bead_add, bead_close, bead_note, bead_priority, executable, missing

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
        return _read.runners(self.client, self.settings.runner_label, self.settings.hosts)

    def activity(self) -> Activity:
        """Pull request and bead statistics and the 14-day trend."""
        return _read.activity(self.client)

    def beads(self) -> Beads:
        """The beads sm lists, and the choices the new-bead form offers."""
        return _read.beads(self.client)

    def write(self, args: list[str], stdin: str | None = None) -> WriteResult:
        """Run one bead write and say what it did; the bead reads are fresh afterwards."""
        return written(self.client.write(args, stdin))


def written(answer: Answer) -> WriteResult:
    """A write's answer in words: sm's refusal, or the bead it touched."""
    if answer.problem is not None:
        return WriteResult(ok=False, message=answer.problem.message)
    data = answer.data or {}
    bead = str(data.get("bead") or data.get("id") or "") or None
    return WriteResult(ok=True, message=str(data.get("message") or "Done."), bead=bead)


module.service(SmService)

TABS = ("releases", "queue", "activity", "runners", "beads", "chat")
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
    """Show pull requests merged and opened today and this week, open ones by state, and bead flow and backlog."""
    return service.activity()


@module.operation(audience="expert")
def beads(service: SmService) -> Beads:
    """List the beads sm reports, with the choices for a new one."""
    return service.beads()


@module.operation(audience="expert")
def activity_page(service: SmService) -> Page:
    """The Activity tab as data."""
    return _present.activity_page(service.activity())


@module.operation(audience="expert")
def chat_page() -> Page:
    """The Chat tab as data: a placeholder."""
    return _present.chat_page()


BeadId = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9.-]{1,63}$", description="The bead's id, e.g. `ab12`.")]
Words = Annotated[str, Field(min_length=1, max_length=2000)]
Priority = Annotated[int, Field(ge=0, le=3, description="0 is the most urgent.")]


# Bead writes: private, web only, never by an agent (agents use sm itself), and confirmed by the app before they run.
@module.operation(private=True, read_only=False, heads={"web"}, agents="never", audience="expert")
def bead_create(  # noqa: PLR0913, PLR0917 - the fields sm work add requires
    service: SmService,
    title: Annotated[str, Field(min_length=12, max_length=110)],
    kind: Literal["bug", "feature", "documentation", "test", "refactor", "chore"],
    priority: Priority,
    size: Literal["xs", "s", "m", "l"],
    repo: Literal["core", "plugin", "sm", "apple", "desktop", "site", "management"],
    area: Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]*(,[a-z][a-z0-9-]*){0,5}$", description="e.g. `ui`.")],
    description: Annotated[str, Field(min_length=1, max_length=8000)],
    severity: Literal["", "critical", "major", "minor", "trivial"] = "",
) -> WriteResult:
    """Create a bead with `sm work add`; a bug's description carries its steps, expected and actual as headings."""
    args = bead_add(
        title=title,
        kind=kind,
        priority=priority,
        size=size,
        repo=repo,
        area=area,
        severity=severity or None,
        now=datetime.now().astimezone(),
    )
    return service.write(args, stdin=description.strip())


@module.operation(private=True, read_only=False, heads={"web"}, agents="never", audience="expert")
def bead_comment(service: SmService, bead: BeadId, text: Words) -> WriteResult:
    """Add a dated note to a bead with `sm work note`."""
    return service.write(bead_note(bead, text))


@module.operation(private=True, read_only=False, heads={"web"}, agents="never", audience="expert")
def bead_reprioritize(service: SmService, bead: BeadId, priority: Priority, reason: Words) -> WriteResult:
    """Change a bead's priority with `sm work set ID priority=N WHY`."""
    return service.write(bead_priority(bead, priority, reason))


@module.operation(private=True, read_only=False, heads={"web"}, agents="never", audience="expert")
def bead_close_with(service: SmService, bead: BeadId, reason: Words) -> WriteResult:
    """Close a bead with `sm work done ID EVIDENCE`, the reason as its evidence."""
    return service.write(bead_close(bead, reason))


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


@module.widget(
    source="activity", name="activity", refresh="5m", order=653, menu_bar="medium", detail=ROUTES["activity"]
)
def activity_card(value: Activity) -> GraphicWidget | CardWidget:
    """Pull requests merged and opened, open ones by state, bead flow today and the oldest P0 or P1."""
    return _present.activity_widget(value)


VIEWS = Path(__file__).parent / "views"
BEAD_ACTIONS = {
    "create": RunOperation(
        operation="bead-create",
        inputs=("title", "kind", "priority", "size", "repo", "area", "description", "severity"),
    ),
    "comment": RunOperation(operation="bead-comment", inputs=("bead", "text")),
    "priority": RunOperation(operation="bead-reprioritize", inputs=("bead", "priority", "reason")),
    "close": RunOperation(operation="bead-close-with", inputs=("bead", "reason")),
}
"""The only writes: each runs after the app's confirmation, which shows the command with the values typed."""
for _name, _title, _source, _refresh in (
    ("releases", "Releases", "releases_page", 60),
    ("queue", "Merge queue", "queue_page", 60),
    ("activity", "Activity", "activity_page", 300),
    ("runners", "Runners", "runners_page", 60),
    ("beads", "Beads", "beads", 60),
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
        actions=BEAD_ACTIONS if _name == "beads" else None,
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
    """Whether sm can be found; it runs nothing (with `sm.remote`, ssh is checked when a view reads)."""
    if settings.remote:
        return [Check(name="sm", status=Status.UP, detail=f"sm on {settings.remote} over ssh")]
    command = executable(settings)
    if command is None:
        problem = missing(settings)
        return [Check(name="sm", status=Status.DEGRADED, detail=problem.message, fix=problem.fix or "")]
    return [Check(name="sm", status=Status.UP, detail=" ".join(command))]


__all__ = ["Activity", "Beads", "Page", "Queue", "Releases", "Runners", "SmService", "SmSettings", "module"]
