"""Issues: what is being worked on, what comes next, what got done and where one can have it; and what should differ.

Behind it is any tracker with a connector for the task-tracking contract (`heinzel_issues._contract`); a local Beads
database is built in. What the page shows of it comes from the export sm keeps, else from the tracker itself; every
change goes through an outbox on this computer, so nobody waits for a tracker that is in use. It is also core's tracker
for what is suggested in Heinzel itself, once a person chose it: installing it never changes which tracker other plugins
use. Off until a tracker the person can reach, such as the team's management repository, is set up.
"""

import inspect
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from heinzel import (
    Check,
    ConfigEditor,
    CurrentUser,
    HeinzelError,
    Kernel,
    ListEntry,
    ListWidget,
    Module,
    Navigate,
    Notifications,
    Prompter,
    RunOperation,
    Status,
)
from pydantic import JsonValue
from rich.table import Table
from rich.text import Text

from heinzel_issues._adapter import Suggestions
from heinzel_issues._beads import BeadsSettings, BeadsTracker, state_of
from heinzel_issues._board import Act, Left
from heinzel_issues._choices import NONE, choices
from heinzel_issues._contract import ENTRY_POINTS, STATE_LABELS, Attachment, Task, TaskState, TaskTracker, TrackerError
from heinzel_issues._identity import authenticated
from heinzel_issues._releases import Release, ReleaseResolver, ReleaseSource, released_text
from heinzel_issues._schema import ReportFields, Vocabulary, report_fields, vocabulary
from heinzel_issues._service import (
    NOT_SET_UP,
    PAGE,
    ROUTE,
    SETUP,
    Asked,
    Board,
    Connection,
    IssuesService,
    IssuesSettings,
    Report,
    Reports,
    Step,
    Watched,
    upload,
)

module = Module("issues", "Report a problem or request something, and see when it is done and released.")
module.settings(IssuesSettings)
module.service(IssuesService)
module.nav(title="Issues", icon="inbox", sidebar=Navigate(path=PAGE), order=650)
module.action("requests", label="Issues", icon="inbox", effect=Navigate(path=PAGE), order=650)
WAITS: dict[str, Any] = {"automatic": False}
"""The tracker here serves only once a person chose it, so installing Issues takes away no other one."""
if inspect.signature(Module.provides).parameters.keys() >= WAITS.keys():  # a core that cannot say so gets no tracker
    module.provides("tracker", modes={"read", "write"}, **WAITS)(Suggestions)
VIEWS = Path(__file__).parent / "views"


PERSON = ("web", "cli")
"""Where a person acts: the board and its changes are no tool of an agent, so a Heinzel in a chat gets no new right."""


def _on_click() -> dict[str, Any]:
    """A small change that can be taken back is saved on the click; a core before 0.9.99 asks first (ADR 0186)."""
    known = inspect.signature(Module.operation).parameters
    return {"reversible": True, "consent": "click"} if "consent" in known else {}


KEPT_WORDS = "Kept, goes to the tracker by itself"
"""What a toast says after the click. Core says it whatever the answer was, so it is true either way."""
TOASTS = {
    "note": ("Adding the note", KEPT_WORDS, "Not added"),
    "first": ("Moving it to the front", KEPT_WORDS, "Not moved"),
    "reopen": ("Opening it", KEPT_WORDS, "Not opened"),
    "retry": ("Trying again", KEPT_WORDS, "Not saved"),
}
"""For each change that saves on the click: what is said meanwhile, after it, and when it failed."""


def _run(operation: str, *inputs: str, confirm: str) -> RunOperation:
    """An action of the page in plain words: its question and, where it saves on the click, its toast."""
    said = zip(("saving", "saved", "not_saved"), TOASTS.get(operation, ()), strict=False)
    known: dict[str, Any] = {name: words for name, words in said if name in RunOperation.model_fields}
    return RunOperation(operation=operation, inputs=inputs, confirm=confirm, show_command=False, **known)


ACTIONS = {
    "connect": RunOperation(operation="connect", inputs=("path", "labels", "releases")),
    "send": _run("submit", "text", "file_name", "file_data", "kind", "usable", confirm="Send it"),
    "note": _run("note", "id", "text", confirm="Add the note"),
    "first": _run("first", "id", confirm="Do this next"),
    "reopen": _run("reopen", "id", confirm="Open again"),
    "drop": _run("drop", "id", confirm="Not needed any more"),
    "retry": _run("retry", "name", confirm="Try again"),
    "dismiss": _run("dismiss", "name", confirm="Put it away"),
}
FALLBACK = "Issues cannot be shown here."
module.view(
    VIEWS,
    abi=1,
    name="board",
    source="board",
    slot="page",
    route=PAGE,
    title="Issues",
    fallback=FALLBACK,
    refresh=30,
    actions=ACTIONS,
)
module.view(
    VIEWS,
    abi=1,
    name="setup",
    source="connection",
    title="Issue tracking",
    slot="settings",
    section="issues",
    fallback="Issue tracking settings are unavailable.",
    actions={
        "connect-tracker": RunOperation(
            operation="connect-tracker",
            inputs=("path", "revision"),
            confirm="Connect Issues",
            confirm_detail="Issues will use this Beads folder on the connected Mac.",
            show_command=False,
        )
    },
)
module.view(
    VIEWS,
    abi=1,
    name="requests",
    source="board",
    title="Issues",
    fallback=FALLBACK,
    order=650,
    refresh=30,
    actions=ACTIONS,
)


@module.options("issues.tracker")
def trackers(service: IssuesService) -> Mapping[str, str]:
    """The trackers Settings offers: what is installed; the name of another one can be typed."""
    return choices(service.factories())


def _render(result: Reports) -> Table | Text:
    if not result.ready:
        problem = str(result.problem)
        return Text(f"{problem} Run {result.fix}." if result.fix and result.fix not in problem else problem)
    if not result.reports:
        return Text('Nothing reported yet. Send something with hz issues submit "what happened".')
    at = result.as_of if result.is_old else None
    old = f"As of {at.astimezone():%d %b %Y %H:%M}: the tracker does not answer." if at else None
    table = Table("Report or request", "Status", "Sent", caption=old)
    for report in result.reports:
        table.add_row(Text(report.title), Text(report.status), f"{report.submitted_at:%d %b %Y}")
    return table


KEPT = "Kept on this Mac, goes to the tracker as soon as it answers."


def _render_one(report: Report) -> Text:
    if report.problem:
        return Text(f"{report.title}\n{report.status}: {report.problem}")
    return Text(f"{report.title}\n{report.status if report.is_saved else KEPT}")


def _render_board(result: Board) -> Table | Text:
    if not result.ready:
        return Text(str(result.problem))
    table = Table("", "Issue", "Kind", "Id")
    for item in result.items:
        table.add_row(item.group.capitalize(), Text(item.title), item.kind or "", item.id)
    return table


def _fail(error: TrackerError) -> HeinzelError:
    return HeinzelError(str(error))


@module.operation(name="list", private=True, render=_render, audience="everyday")
def list_(service: IssuesService, current: CurrentUser) -> Reports:
    """Show what you reported or requested: not started yet, being worked on, or done and in which release."""
    with authenticated(current):
        return service.overview()


@module.operation(name="board", private=True, render=_render_board, heads=PERSON, audience="everyday")
def board_(service: IssuesService, current: CurrentUser) -> Board:
    """Show what is being worked on, what comes next, and what got done and where you can have it."""
    with authenticated(current):
        return service.board()


@module.operation(read_only=False, private=True, render=_render_one, audience="everyday")
def submit(
    service: IssuesService,
    current: CurrentUser,
    text: str,
    attachment: list[Path] | None = None,
    file_name: str = "",
    file_data: str = "",
    kind: Literal["", "bug", "feature"] = "",
    usable: Literal["", "no", "workaround", "looks"] = "",
    fields: str = "",
) -> Report:
    """Report a problem or request something; optional attachments are PNG, JPEG or text files.

    The app sends one attached file as its name and base64 content (`file_name`, `file_data`); in a terminal,
    name files with `--attachment`. `kind` says whether something is wrong (`bug`) or wanted (`feature`); left out,
    it is read from the text. For a bug, `usable` says whether you can still use it: `no`, with a `workaround`, or
    it only `looks` wrong. A Heinzel agent filing its own finding passes the whole bead schema as `fields`, a JSON
    object with kind, priority, labels, metadata and acceptance; it is refused when anything is missing.

    Raises:
        HeinzelError: If it cannot be sent; the message says why.
    """
    try:
        service.refresh()
        uploads = [upload(file_name, file_data)] if file_data else []
        given = report_fields(fields) if fields else None
        with authenticated(current):
            surface = current.context().authentication
            return service.submit(
                text,
                attachment or [],
                uploads=uploads,
                kind=kind or None,
                usable=usable or None,
                fields=given,
                surface=surface,
            )
    except TrackerError as error:
        raise _fail(error) from None


def _render_asked(result: Asked | dict[str, Any]) -> Text:
    asked = Asked.model_validate(result)  # a core from 0.9.99 on hands over plain data (ADR 0186)
    return Text("Saved." if asked.is_saved else KEPT)


def _changed(service: IssuesService, current: CurrentUser, key: str, what: Act, text: str = "") -> Asked:
    try:
        with authenticated(current):
            return service.change(key, what, text)
    except TrackerError as error:
        raise _fail(error) from None


@module.operation(read_only=False, private=True, render=_render_asked, heads=PERSON, agents="never", **_on_click())
def note(service: IssuesService, current: CurrentUser, id: str, text: str) -> Asked:  # noqa: A002 - the tracker's word
    """Add a note to a report, for whoever works on it."""
    return _changed(service, current, id, "note", text)


@module.operation(read_only=False, private=True, render=_render_asked, heads=PERSON, agents="never", **_on_click())
def first(service: IssuesService, current: CurrentUser, id: str) -> Asked:  # noqa: A002 - the tracker's word
    """Do this next: move a report to the front of what waits."""
    return _changed(service, current, id, "first")


@module.operation(read_only=False, private=True, render=_render_asked, heads=PERSON, agents="never", **_on_click())
def reopen(service: IssuesService, current: CurrentUser, id: str) -> Asked:  # noqa: A002 - the tracker's word
    """Open a report again that was closed."""
    return _changed(service, current, id, "reopen")


@module.operation(read_only=False, private=True, render=_render_asked, heads=PERSON, agents="never")
def drop(service: IssuesService, current: CurrentUser, id: str) -> Asked:  # noqa: A002 - the tracker's word
    """Close a report because it is not needed any more; it can be opened again."""
    return _changed(service, current, id, "drop")


def _again(service: IssuesService, current: CurrentUser, name: str, *, is_wanted: bool) -> Asked:
    try:
        with authenticated(current):
            return service.again(name, is_wanted=is_wanted)
    except TrackerError as error:
        raise _fail(error) from None


@module.operation(read_only=False, private=True, render=_render_asked, heads=PERSON, agents="never", **_on_click())
def retry(service: IssuesService, current: CurrentUser, name: str) -> Asked:
    """Try a change again that the tracker did not take."""
    return _again(service, current, name, is_wanted=True)


@module.operation(read_only=False, private=True, render=_render_asked, heads=PERSON, agents="never")
def dismiss(service: IssuesService, current: CurrentUser, name: str) -> Asked:
    """Put away a change that the tracker did not take."""
    return _again(service, current, name, is_wanted=False)


@module.operation(read_only=False, private=True, render=_render)
def connect(
    service: IssuesService, editor: ConfigEditor, current: CurrentUser, path: str, labels: str = "", releases: str = ""
) -> Reports:
    """Set up issue tracking: send reports and requests to the Beads database in a folder on this computer.

    `labels` are all the further labels for every new report (empty: none), and `releases` are git clones whose
    tags are releases (empty: keep what is set); both are lists separated by commas.

    Raises:
        HeinzelError: If the folder has no Beads database or it does not answer; nothing is saved then.
    """
    try:
        with authenticated(current):
            return service.connect(editor, path, labels, releases)
    except TrackerError as error:
        raise _fail(error) from None


@module.operation(private=True, heads={"web"})
def connection(service: IssuesService, current: CurrentUser) -> Connection:
    """Say whether Issues is set up on this Mac."""
    with authenticated(current):
        return service.connection()


@module.operation(name="connect-tracker", read_only=False, private=True, heads={"web"}, agents="never")
def connect_tracker(
    service: IssuesService, editor: ConfigEditor, current: CurrentUser, revision: str, path: str | None = None
) -> Connection:
    """Use the Beads folder the owner chose or explicitly reuse the one they already saved."""
    try:
        with authenticated(current):
            service.connect_tracker(editor, path, revision)
            return service.connection()
    except TrackerError as error:
        raise _fail(error) from None


@module.operation(private=True, render=_render_one)
def show(service: IssuesService, current: CurrentUser, id: str) -> Report:  # noqa: A002 - the tracker's word for it
    """Show one of your reports or requests by its tracker id, with the tracker's details.

    Raises:
        HeinzelError: If it cannot be read.
    """
    try:
        with authenticated(current):
            return service.get(id)
    except TrackerError as error:
        raise _fail(error) from None


@module.operation(read_only=False, private=True, render=_render_one, audience="everyday")
def close(service: IssuesService, current: CurrentUser, id: str) -> Report:  # noqa: A002 - the tracker's word
    """Close a report created by the currently authenticated workspace identity."""
    try:
        with authenticated(current):
            return service.close(id)
    except TrackerError as error:
        raise _fail(error) from None


@module.job(schedule="*/5 * * * *", name="watch", timeout="2m")
def watch(service: IssuesService, kernel: Kernel, current: CurrentUser) -> JsonValue:
    """Every five minutes, notice when a report is being worked on, is done, or is released."""
    notifications = kernel.resolve(Notifications) if kernel.provides(Notifications) else None
    try:
        with authenticated(current):
            return service.watch(notifications).model_dump(mode="json")
    except TrackerError as error:
        raise _fail(error) from None


def _detail_options() -> dict[str, Any]:
    """The Issues page as the widget's detail page (`detail`); a core before 0.9.78 shows no Open button."""
    return {"detail": ROUTE} if "detail" in inspect.signature(Module.widget).parameters else {}


@module.widget(source="list", order=650, **_detail_options())
def today(result: Reports) -> ListWidget | None:
    """Your open reports on Today, first what is being worked on; nothing while tracking is off or all is done."""
    if not result.ready:
        return None
    found = [report for report in result.reports if report.state != TaskState.DONE]
    open_ = sorted(found, key=lambda report: report.state != TaskState.WORKING)
    if not open_:
        return None
    return ListWidget(
        title="Your issues",
        items=[
            ListEntry(
                text=report.title,
                detail=report.status,
                tone="ok" if report.state == TaskState.WORKING else "neutral",
                effect=Navigate(path=ROUTE),
            )
            for report in open_[:8]
        ],
    )


@module.health
def tracking(service: IssuesService, current: CurrentUser) -> list[Check]:
    """Off is fine; a chosen tracker must answer."""
    if not service.enabled:
        return [Check(name="tracker", status=Status.UP, detail="off; set it up on the Issues page")]
    with authenticated(current):
        result = service.overview()
    if not result.ready:
        return [Check(name="tracker", status=Status.DOWN, detail=str(result.problem), fix=SETUP)]
    detail = f"{service.settings.tracker}: {len(result.reports)} reports and requests"
    return [Check(name="tracker", status=Status.UP, detail=detail)]


@module.setup(required=False)
def setup(settings: IssuesSettings, prompter: Prompter, editor: ConfigEditor, service: IssuesService) -> None:
    """Choose where reports and requests go, and where releases are found."""
    choice = prompter.choice("Where should reports and requests go?", [NONE, "beads"], default=settings.tracker)
    if choice == NONE:
        editor.write("issues.tracker", NONE)
        left = service.only_here()
        prompter.say(f"Issue tracking is off.{f' {left}' if left else ''}")
        return
    folder = settings.beads.path or Path.cwd()
    while True:
        answer = prompter.text("The folder with the .beads database", default=str(folder))
        folder = Path(answer).expanduser()
        if (folder / ".beads").is_dir():
            break
        prompter.say(f"{folder} has no .beads database; run bd init there first, or pick another folder.")
    lost: list[Left] = []
    try:
        service.leave(folder)
    except TrackerError as error:
        lost = service.stranded()
        prompter.say(f"{error}{'' if lost else ' Nothing was saved.'}")
        if not lost:
            return
        for one in lost:
            words = "\n".join(part for part in (one.title, one.text) if part) or ACTIONS[one.what].confirm
            prompter.say(f"“{words}”{f' for {one.item}' if one.item else ''}")
        it, its = ("it", "Its") if len(lost) == 1 else ("them", "Their")
        if not prompter.confirm(f"Put {it} away? {its} words are lost then.", default=False):
            prompter.say("Nothing was saved.")
            return
    clones = [str(source.path) for source in settings.releases]
    clone = prompter.text("A git clone whose tags are releases, empty to skip", default=clones[0] if clones else "")
    if not prompter.confirm(f"Send reports and requests to the Beads database in {folder}?"):
        prompter.say("Nothing was saved.")
        return
    try:
        if lost:
            service.give_up(lost)
        service.leave(folder)  # something may have come while the person was asked
    except TrackerError as error:
        prompter.say(f"{error} Nothing was saved.")
        return
    editor.write("issues.beads", {**settings.beads.model_dump(mode="json"), "path": str(folder)})
    if clone:
        editor.write("issues.releases", [{"path": str(Path(clone).expanduser())}])
    path = editor.write("issues.tracker", "beads")
    prompter.say(f"Saved to {path}.")


__all__ = [
    "ENTRY_POINTS",
    "NOT_SET_UP",
    "STATE_LABELS",
    "Asked",
    "Attachment",
    "BeadsSettings",
    "BeadsTracker",
    "Board",
    "IssuesService",
    "IssuesSettings",
    "Release",
    "ReleaseResolver",
    "ReleaseSource",
    "Report",
    "ReportFields",
    "Reports",
    "Step",
    "Suggestions",
    "Task",
    "TaskState",
    "TaskTracker",
    "TrackerError",
    "Vocabulary",
    "Watched",
    "module",
    "released_text",
    "state_of",
    "vocabulary",
]
