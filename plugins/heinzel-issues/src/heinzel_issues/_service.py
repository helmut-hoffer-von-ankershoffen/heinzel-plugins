"""Issues as a person sees them: what they sent, whether someone is on it, whether it is done and in which release."""

import base64
import binascii
import contextlib
import hmac
import inspect
import json
import logging
import os
import secrets
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from datetime import time as Time
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal, cast

from heinzel import (
    Config,
    ConfigEditor,
    HeinzelError,
    ModuleSettings,
    NoticeKind,
    Notifications,
    Settings,
)
from pydantic import AwareDatetime, BaseModel, Field, JsonValue, ValidationError

from heinzel_issues._beads import (
    BeadsSettings,
    BeadsTracker,
    author,
    authored,
    checked_label,
    is_id,
    is_of_a_heinzel,
    reporter,
    task_of,
)
from heinzel_issues._board import DONE_DAYS, Act, Facts, Item, Left, begins_in, beyond, board, items_of
from heinzel_issues._choices import NONE, AsFields
from heinzel_issues._contract import (
    STATE_LABELS,
    Attachment,
    Factory,
    Task,
    TaskState,
    TaskTracker,
    TrackerError,
    connectors,
)
from heinzel_issues._copy import LOOK_LIMIT, PATIENCE, Copy
from heinzel_issues._export import OLD, Export, Flow
from heinzel_issues._identity import Access, access
from heinzel_issues._news import LOOKED_BACK, Memory, Notice, Stand, look, notice
from heinzel_issues._outbox import HeldError, Laid, Outbox, Write, changed, on_their_own
from heinzel_issues._previews import kind_of, lacks, make, preview_of
from heinzel_issues._releases import PullRequest, Release, ReleaseResolver, ReleaseSource, released_text
from heinzel_issues._rows import details, labels_of, references_of, text_of
from heinzel_issues._schema import Filing, Kind, ReportFields, Usable, for_agent, for_person, vocabulary
from heinzel_issues._words import ATTACHMENT_NOTE, FROM_HZ, plain, stamped, unstamped

SECTION = "issues"
SETUP = "hz setup issues"
ROUTE = "/?panel=issues:requests"
PAGE = "/plugins/issues/board"
"""The page of its own; `?report=ID` opens one report on it."""
MAX_TEXT = 20_000
MAX_TITLE = 80
MAX_ATTACHMENTS = 4
MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
NOT_SET_UP = "Issue tracking is not set up."
SETUP_CHANGED = "Issue tracking settings changed. Open the setup form again to review them."
BUILTIN: Mapping[str, Factory] = {"beads": BeadsTracker.from_settings}
KEPT_HERE = "Kept on this Mac"
NOT_SENT = "Not sent"
"""What stands for the state of a new report that the tracker does not have: on its way there, or refused."""
CARRY_SECONDS = 45
"""How long the background check waits for writes that were left behind; the next one goes on."""
PREVIEWS_AT_ONCE = 20
NO_FILES = Config.empty()
"""Settings built in code, as tests do: there is no file to read again."""
logger = logging.getLogger("heinzel_issues")


def log_event(name: str, **fields: object) -> None:
    """One structured event: a stable `area.operation.step` name and fields, never what a person typed."""
    logger.info(name, extra={"event": name, **{key: value for key, value in fields.items() if value is not None}})


class IssuesSettings(ModuleSettings):
    """Which tracker holds what you report and request, and where releases are found."""

    tracker: str = Field(
        default=NONE,
        title="Tracker",
        description="Where your reports and requests go. Other takes the name of a connector that is not installed.",
        examples=["beads"],
        json_schema_extra={"x-options": {"source": "provider", "free": True}},
    )
    """Settings lists what is installed (`choices`); where nothing looks that up, it is a text field."""
    beads: BeadsSettings = Field(
        default_factory=BeadsSettings,
        title="Beads",
        description="Used only while the tracker is Beads. All it needs is the folder with the .beads database.",
        json_schema_extra={"x-expert": True, "x-when": {"key": "tracker", "values": ["beads"]}},
    )
    releases: list[ReleaseSource] = Field(
        default_factory=list[ReleaseSource],
        max_length=16,
        title="Releases",
        description="Local clones whose tags are releases, the main one first, to say which release shipped a fix.",
        json_schema_extra={"x-expert": True},
    )
    connectors: Annotated[dict[str, dict[str, JsonValue]], AsFields] = Field(
        default_factory=dict[str, dict[str, JsonValue]],
        title="Other trackers",
        description="Each is used only while it is the tracker.",
    )

    ignored_in_project: ClassVar[frozenset[str]] = frozenset({"tracker", "beads", "releases", "connectors"})
    """A project's hz.toml must not choose where your reports go, nor the program and folders they are read with."""

    def adapter_configured(self, capability: str, adapter: str) -> bool:
        """Check the selected tracker and its prerequisites without contacting it."""
        if (capability, adapter) != ("tracker", SECTION):
            return True
        return self.tracker == "beads" and self.has_beads()

    def has_beads(self) -> bool:
        """Check the local Beads folder and command without opening the database."""
        tracker = BeadsTracker(self.beads)
        try:
            _ = tracker.folder
            tracker.program()
        except TrackerError:
            return False
        return True


class Details(BaseModel):
    """What only experts and agents need: the tracker's own words and the work that shipped it."""

    tracker: str = Field(description="The connector, e.g. beads.")
    id: str = Field(description="The tracker's id of the item.")
    status: str = Field(description="The tracker's own status word.")
    pull_requests: list[PullRequest] = Field(description="Pull requests named in the tracker, with their release.")


class Step(BaseModel):
    """One moment in a report's history, in plain words."""

    label: str = Field(description="Sent, Being worked on, Done, or Released in 0.9.27.")
    at: AwareDatetime | None = Field(default=None, description="When it happened; none while it is not known.")


class Report(BaseModel):
    """One report or request, in plain words."""

    title: str = Field(description="One line: what was sent.")
    body: str = Field(default="", description="The full text as it was sent.")
    attachments: list[str] = Field(default_factory=list[str], description="The names of the files sent with it.")
    history: list[Step] = Field(default_factory=list[Step], description="What happened so far, oldest first.")
    state: TaskState = Field(description="received, working or done.")
    is_saved: bool = Field(
        default=True,
        description="Whether the tracker has it as shown here; if not, it is kept on this computer and goes there.",
    )
    problem: str | None = Field(default=None, description="Why the tracker did not take this new report, if so.")
    can_close: bool = Field(default=False, description="Whether the authenticated creator can close this report.")
    status: str = Field(
        description="Not started yet, Being worked on, Done, or Released in 0.9.27 on 7 Nov 2026; Kept on this Mac or "
        "Not sent for a new report that the tracker does not have."
    )
    release: Release | None = Field(default=None, description="The release that shipped it; none until then.")
    submitted_at: AwareDatetime = Field(description="When it was sent.")
    updated_at: AwareDatetime | None = Field(default=None, description="When the tracker last changed it, if known.")
    done_at: AwareDatetime | None = Field(default=None, description="When it was done.")
    details: Details = Field(description="For experts and agents only; the app and the table leave it out.")


class Reports(BaseModel):
    """Everything sent through Issues, or why it cannot be shown."""

    ready: bool = Field(description="Whether a tracker is set up and answered.")
    problem: str | None = Field(default=None, description="Why nothing can be shown, in plain words.")
    fix: str | None = Field(default=None, description="The one step that fixes it, e.g. hz setup issues.")
    folder: str | None = Field(default=None, description="The tracker folder in use or last tried, to set it up.")
    sender: str = Field(default="", description="The tracker identity under which a new report is stored.")
    labels: list[str] = Field(default_factory=list[str], description="Every label a new report gets.")
    extra_labels: list[str] = Field(default_factory=list[str], description="The further labels set up for reports.")
    reports: list[Report] = Field(default_factory=list[Report], description="Newest first.")
    as_of: AwareDatetime | None = Field(default=None, description="When the tracker was read, where that is known.")
    is_old: bool = Field(default=False, description="Whether that is more than a quarter of an hour ago.")


class Board(BaseModel):
    """What is being worked on, what comes next and what got done; or why it cannot be shown."""

    ready: bool = Field(description="Whether a tracker is set up and answered.")
    problem: str | None = Field(default=None, description="Why nothing can be shown, in plain words.")
    fix: str | None = Field(default=None, description="The one step that fixes it, e.g. hz setup issues.")
    folder: str | None = Field(
        default=None,
        description="The tracker folder in use or last tried, to set it up.",
    )
    extra_labels: list[str] = Field(default_factory=list[str], description="The further labels set up for reports.")
    now: AwareDatetime | None = Field(default=None, description="When this was put together.")
    as_of: AwareDatetime | None = Field(default=None, description="When the tracker was read.")
    is_old: bool = Field(default=False, description="Whether that is more than a quarter of an hour ago.")
    running: str = Field(default="", description="The version of Heinzel that runs here.")
    waiting: int = Field(default=0, description="How many changes are still on their way to the tracker.")
    refused: int = Field(default=0, description="How many it refused; each stays until it is tried again or put away.")
    has_flow: bool = Field(
        default=False,
        description="Whether sm says who works on what now; not without its file, nor when that is old.",
    )
    begins_in: int | None = Field(
        default=None,
        description="Median minutes from asked to begun of what was suggested in Heinzel lately; none for too few.",
    )
    done_days: int = Field(default=DONE_DAYS, description="How many days back done reports are shown.")
    items: list[Item] = Field(default_factory=list[Item], description="Now, next and done, each in its order.")
    left: list[Left] = Field(
        default_factory=list[Left],
        description="Changes for a tracker that is not in its folder any more, or not yet again.",
    )


class Connection(BaseModel):
    """Setup status for Settings without disclosing paths or reading reports."""

    connection: Literal["needed", "beads", "other"]
    can_set_up: bool
    saved_folder: bool = False
    revision: str | None = None


class SetupChanged(TrackerError):
    """The settings changed since the owner saw the setup form."""


class Asked(BaseModel):
    """What became of a change you asked for."""

    id: str = Field(description="The tracker's id of the item.")
    is_saved: bool = Field(description="Whether the tracker has it; if not, it is kept here and gets there by itself.")


class Change(BaseModel):
    """A state change the watch noticed."""

    title: str
    status: str
    key: str


class Watched(BaseModel):
    """What one watch run did."""

    checked: bool = Field(description="Whether the tracker was asked.")
    changes: list[Change] = Field(default_factory=list[Change], description="State changes found.")
    noticed: int = Field(default=0, description="How many became notices.")


class IssuesService:
    """Connects the configured tracker and the release lookup; nothing runs until it is asked."""

    def __init__(self, settings: IssuesSettings, hz: Settings, config: Config = NO_FILES) -> None:
        """Remember where the watch keeps what it has already seen, and which files hold the settings."""
        self.settings = settings
        self._config = config
        self._setup_key = secrets.token_bytes(32)
        self._state = hz.state_dir
        self._memory = hz.state_dir / "issues" / "news.json"
        self._tracker: TaskTracker | None = None
        self._copy: Copy | None = None
        self.resolver = ReleaseResolver(settings.releases)
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)
        self.factories: Callable[[], Mapping[str, Factory]] = lambda: connectors(BUILTIN)

    @property
    def enabled(self) -> bool:
        """Whether a tracker is chosen at all."""
        return self.settings.tracker != NONE

    def use(self, settings: IssuesSettings) -> None:
        """Work with `settings` from now on; the tracker and the release lookup are built again when they differ."""
        if settings == self.settings:
            return
        self.settings = settings
        self._tracker, self._copy = None, None
        self.resolver = ReleaseResolver(settings.releases)

    def refresh(self) -> None:
        """Follow the settings files as they are now, so setting Issues up in the app needs no restart.

        The app and the daemon are separate programs; each sees the other's change at its next use. Settings built
        in code (no file exists) and files that are invalid right now leave the current settings in place.
        """
        if not any(file.exists for file in self._config.files):
            return
        try:
            self.use(self._config.reread().settings(IssuesSettings, SECTION))
        except (HeinzelError, ValidationError):
            return

    def connection(self) -> Connection:
        """Check whether the chosen tracker has the local prerequisites to run."""
        self.refresh()
        can_set_up = access().can_write
        if self.enabled and self.settings.tracker != "beads":
            return Connection(connection="other", can_set_up=can_set_up)
        saved = self.settings.has_beads()
        if saved and self.enabled:
            return Connection(connection="beads", can_set_up=can_set_up)
        return Connection(
            connection="needed",
            can_set_up=can_set_up,
            saved_folder=can_set_up and saved,
            revision=self._setup_revision() if can_set_up else None,
        )

    def _setup_revision(self) -> str:
        """Bind the form to the effective settings without revealing their values."""
        return hmac.digest(self._setup_key, self.settings.model_dump_json().encode(), "sha256").hex()

    def _check_setup(self, revision: str | None) -> None:
        """Refuse an outdated setup form, including one issued before a restart."""
        if revision is None:
            return
        if self._config.files:
            try:
                reread = self._config.reread()
                # Config.reread keeps its cached values when every file disappeared. Setup needs today's values.
                current = Config.empty() if reread is self._config else reread
                self.use(current.settings(IssuesSettings, SECTION))
            except (HeinzelError, ValidationError):
                raise SetupChanged(SETUP_CHANGED) from None
        if not hmac.compare_digest(self._setup_revision().encode(), revision.encode()):
            raise SetupChanged(SETUP_CHANGED)

    def connect_tracker(self, editor: ConfigEditor, path: str | None, revision: str) -> None:
        """Connect the chosen or saved Beads folder with the owner's existing options."""
        self.refresh()
        if not access().can_write:
            raise TrackerError("This credential cannot change issue tracking.")
        self._check_setup(revision)
        use_saved = path is None
        if path is None:
            saved = self.settings.beads.path
            if saved is None or not self.settings.has_beads():
                raise TrackerError("Choose a tracker folder first.")
            path = str(saved)
        try:
            self.connect(editor, path, ", ".join(self.settings.beads.extra_labels), revision=revision)
        except SetupChanged:
            raise
        except TrackerError:
            if not use_saved:
                raise
            msg = "The saved Beads folder could not be connected. Check it on the connected Mac or choose a folder."
            raise TrackerError(msg) from None

    def connect(
        self, editor: ConfigEditor, path: str, labels: str = "", releases: str = "", *, revision: str | None = None
    ) -> Reports:
        """Send reports to the Beads database in the folder `path`, after checking that it answers.

        `labels` are all the further labels for every new report (empty: none) and `releases` are git clones whose
        tags are releases (empty: keep what is set); both are lists separated by commas or spaces.

        Raises:
            TrackerError: If the folder has no Beads database, `bd` does not answer, or a value is not valid.
        """
        self.refresh()
        if not access().can_write:
            raise TrackerError("This credential cannot change issue tracking.")
        self._check_setup(revision)
        folder = _folder(path, "The tracker folder")
        if not (folder / ".beads").is_dir():
            msg = f"{folder} has no Beads database (a .beads folder). Pick the folder that holds it."
            raise TrackerError(msg)
        try:
            extra = [checked_label(label) for label in _words(labels)]
            beads = BeadsSettings.model_validate(
                {**self.settings.beads.model_dump(), "path": folder, "extra_labels": extra}
            )
        except ValueError as error:
            msg = f"That label cannot be used: {str(error).splitlines()[-1].strip()}."
            raise TrackerError(msg) from None
        clones = [_folder(clone, "A release clone") for clone in _words(releases)]
        for clone in clones:
            if not clone.is_dir():
                msg = f"{clone} is not a folder on this computer."
                raise TrackerError(msg)
        sources = [ReleaseSource(path=clone) for clone in clones] or self.settings.releases
        BeadsTracker(beads).list()  # the database and the bd program answer, before anything is saved
        self._check_setup(revision)
        self.leave(folder)
        self._check_setup(revision)
        try:
            editor.write(f"{SECTION}.beads", beads.model_dump(mode="json", exclude_none=True))
            if clones:
                editor.write(f"{SECTION}.releases", [source.model_dump(mode="json") for source in sources])
            editor.write(f"{SECTION}.tracker", "beads")
        except HeinzelError as error:
            raise TrackerError(str(error)) from None
        self.use(self.settings.model_copy(update={"tracker": "beads", "beads": beads, "releases": sources}))
        self.copy().learn()  # so the first report needs to ask nothing
        log_event("issues.connect.outcome", operation="connect", tracker="beads", outcome="ok")
        return self.overview()

    def leave(self, folder: Path) -> None:
        """Make sure that nothing for the folder used so far is still only here when another one, `folder`, is chosen.

        Raises:
            TrackerError: Saying how much is; from then on nobody would see it, nor carry it.
        """
        self.refresh()
        before = self.settings.beads.path
        if before is None or before.expanduser().resolve() == folder.resolve():
            return
        outbox = self._outbox()
        is_gone = outbox.place != "here"
        if not is_gone and self.enabled:
            self.copy().carrier.settle(PATIENCE)
        left = _left(outbox)
        if not left or outbox.moves_to(folder):
            return
        is_or_was = "that was in" if is_gone else "in"
        msg = f"{left} only on this Mac, for the tracker {is_or_was} {before}. "
        if is_gone:
            msg += f"{folder} holds another one. Pick the place it was moved to, or put it back first. "
            msg += "If it is gone for good, put away on the Issues page what waits; its words are lost then."
        else:
            msg += "" if self.enabled else "Pick that folder again first. "
            msg += "Wait until it has them, or put away on the Issues page what it refused; then pick another folder."
        raise TrackerError(msg)

    def only_here(self) -> str:
        """In one sentence what the tracker does not have yet, for whoever switches Issues off; empty for nothing."""
        left = _left(self._outbox()) if self.settings.beads.path else ""
        it = "it goes" if left.startswith("1 ") else "they go"
        return f"{left} kept on this Mac; {it} to the tracker once that is switched on again." if left else ""

    def stranded(self) -> list[Left]:
        """What is only here while the tracker it is for is not in its folder, with all its words."""
        if self.settings.beads.path is None or (outbox := self._outbox()).place == "here":
            return []
        return [
            Left(
                name=name,
                what=write.what,
                item=None if write.what == "create" else write.key,
                title=write.title,
                text=beyond(write.title, unstamped(write.text) if write.what == "note" else write.text),
            )
            for name, write in outbox.left
        ]

    def give_up(self, shown: Sequence[Left]) -> None:
        """Forget what was `shown` to whoever sets Issues up, and nothing else.

        Raises:
            TrackerError: If that is not what waits any more; then nothing is forgotten.
        """
        if self.stranded() != list(shown):
            raise TrackerError("What waits has changed meanwhile, so nothing was put away. Run it again to see it.")
        for left in shown:
            self._outbox().forget(left.name)

    def _outbox(self) -> Outbox:
        """What waits for the folder that is set, whether that is there or not."""
        return Outbox(self._state, self.settings.beads.path or Path())

    def tracker(self) -> TaskTracker:
        """The configured connector.

        Raises:
            TrackerError: If none is set up or the named one is not installed.
        """
        if self._tracker is not None:
            return self._tracker
        name = self.settings.tracker
        if name == NONE:
            raise TrackerError(NOT_SET_UP)
        factories = self.factories()
        if name not in factories:
            msg = f"The tracker {name!r} is not installed; known: {', '.join(sorted(factories)) or 'none'}."
            raise TrackerError(msg)
        table: Mapping[str, Any] = (
            self.settings.beads.model_dump() if name == "beads" else self.settings.connectors.get(name, {})
        )
        self._tracker = factories[name](table)
        return self._tracker

    def overview(self) -> Reports:
        """Every report and request, newest first; or the reason there are none to show."""
        self.refresh()
        beads = self.settings.beads
        about: dict[str, Any] = {
            "folder": str(beads.path) if beads.path else None,
            "sender": access().actor if self.settings.tracker == "beads" else reporter(),
            "labels": beads.labels,
            "extra_labels": beads.extra_labels,
        }
        if not self.enabled:
            return Reports(ready=False, problem=NOT_SET_UP, fix=SETUP, **about)
        try:
            tracker = self.tracker()
            if not isinstance(tracker, BeadsTracker):
                return Reports(ready=True, reports=[self.report(task) for task in tracker.list()], **about)
            copy = self.copy()
            export, _ = copy.read(LOOK_LIMIT, again=True)
        except TrackerError as error:
            return Reports(ready=False, problem=str(error), fix=SETUP, **about)
        rows, laid = copy.laid_over(export)
        reports = [self.report(task, laid.get(task.id, ())) for task in tracker.tasks(rows)]
        is_old = export.age(self.clock()) > OLD
        return Reports(ready=True, reports=reports, as_of=export.taken_at, is_old=is_old, **about)

    def copy(self) -> Copy:
        """The Beads tracker as this computer knows it.

        Raises:
            TrackerError: If another tracker is set up, or its folder has no database.
        """
        tracker = self.tracker()
        if not isinstance(tracker, BeadsTracker):
            raise TrackerError("This tracker has no board.")
        if self._copy is None:
            self._copy = Copy(tracker, self.settings.beads.export, self._state, lambda: self.clock())
            self._copy.outbox.take_along()
        return self._copy

    def board(self) -> Board:
        """Every open report and what got done lately; or the reason there is nothing to show.

        The installation's owner sees the whole tracker; anybody else only their own reports.
        """
        self.refresh()
        beads = self.settings.beads
        about: dict[str, Any] = {
            "folder": str(beads.path) if beads.path else None,
            "extra_labels": beads.extra_labels,
        }
        about["left"] = _his(self.stranded(), self._outbox())
        if not self.enabled:
            return Board(ready=False, problem=NOT_SET_UP, fix=SETUP, **about)
        try:
            copy = self.copy()
            export, flow = copy.read()
        except TrackerError as error:
            only_here = _only_here(self._outbox()) if beads.path else {}
            return Board(ready=False, problem=str(error), fix=SETUP, **only_here, **about)
        return self._board(copy, export, flow, about)

    def _board(self, copy: Copy, export: Export, flow: Flow | None, about: Mapping[str, Any]) -> Board:
        caller, now, running = access(), self.clock(), version("heinzel")
        rows, laid = copy.laid_over(export)
        facts = Facts(
            rows=[row for row in rows if is_theirs(row, caller)],
            now=now,
            ready=export.ready,
            flow=flow,
            running=running,
            laid={
                key: [
                    write
                    for write in writes
                    # Why a change was refused is for whoever asked for it.
                    if write.state != "failed" or write.what == "create" or authored(write.actor, caller.actor)
                ]
                for key, writes in laid.items()
            },
            is_yours=lambda row: is_yours(row, caller),
            is_you=lambda actor: authored(actor, caller.actor),
            acts=lambda _row: may(caller),
            files=lambda row, yours: copy.files(row, with_previews=yours),
            release=self.released(copy.tracker.sent_here),
        )
        return Board(
            ready=True,
            now=now,
            as_of=export.taken_at,
            is_old=export.age(now) > OLD,
            running=running,
            has_flow=flow is not None and flow.is_fresh(now),
            items=board(facts),
            begins_in=begins_in(facts.rows, now),
            **_only_here(copy.outbox),
            **about,
        )

    def released(self, is_asked: Callable[[Mapping[str, Any]], bool]) -> Callable[[Mapping[str, Any]], str]:
        """Which release has a report, as a clone on this computer says; empty for one that `is_asked` leaves out."""

        def release(row: Mapping[str, Any]) -> str:
            if not self.settings.releases or not is_asked(row):
                return ""
            found = self.resolver.release(references_of(row))
            return found.version if found else ""

        return release

    def change(self, key: str, what: Act, text: str = "") -> Asked:
        """Change one report: a note, to the front, not needed any more, or open again.

        The change is kept on this computer before anybody asks the tracker anything. It answers when the tracker has
        it, or after a moment without it. Whether the caller may do that is checked here as far as the item is known,
        and again with the tracker's own words right before it is changed.

        Raises:
            TrackerError: If the caller may not do that, or the tracker refuses it at once; then nothing changed.
        """
        self.refresh()
        copy, caller, now = self.copy(), access(), self.clock()
        row = copy.item(key) if is_id(key) else None
        if not is_id(key) or not (row is None or is_theirs(row, caller)):
            msg = f"There is no item {key}."  # someone else's item and an unknown id read the same
            raise TrackerError(msg)
        if what not in may(caller):
            raise TrackerError("Only the owner of this Heinzel can do that.")
        said = plain(text).strip()
        if what == "note" and not said:
            raise TrackerError("Write the note first.")
        if len(said) > MAX_TEXT:
            msg = f"That is {len(said)} characters; at most {MAX_TEXT} fit in one note."
            raise TrackerError(msg)
        write = Write(
            key=str(row["id"]) if row else key,
            what=what,
            at=now,
            actor=author("human", caller.actor),
            text=stamped(said, now) if said else "",
            only_for="" if caller.legacy_owner else caller.actor,
        )
        return Asked(id=write.key, is_saved=self.carry(copy, write).state == "done")

    def carry(self, copy: Copy, write: Write, patience: float = PATIENCE) -> Write:
        """Keep a change and give the tracker `patience` seconds to take it; how it stands then. Logs no words of it.

        Raises:
            TrackerError: If the tracker refused it within that time; then nothing of it is kept.
        """
        started = time.monotonic()
        logged: dict[str, object] = {"operation": write.what, "tracker": self.settings.tracker}
        log_event("issues.change.start", **logged)
        try:
            result = copy.write(write, patience)
        except TrackerError:
            duration = round((time.monotonic() - started) * 1000)
            log_event("issues.change.outcome", **logged, outcome="failed", duration_ms=duration)
            raise
        duration = round((time.monotonic() - started) * 1000)
        outcome = "ok" if result.state == "done" else "waiting"
        log_event("issues.change.outcome", **logged, outcome=outcome, duration_ms=duration)
        return result

    def again(self, name: str, *, is_wanted: bool) -> Asked:
        """Try a change once more that the tracker refused, or put it away.

        What still waits can be put away too when the tracker it is for is not in its folder: it may never come back.

        Raises:
            TrackerError: If there is no such change of the caller, or its tracker is not there to try it.
        """
        self.refresh()
        outbox, caller = self._outbox(), access()
        write, is_here = dict(outbox.left).get(name), outbox.place == "here"
        if write is None or not caller.can_write or not (caller.legacy_owner or authored(write.actor, caller.actor)):
            raise TrackerError("That change is no longer here.")
        if write.state != "failed" and is_here:
            raise TrackerError("That change is no longer here.")
        if not is_wanted:
            for each in reversed(outbox.with_it(name)):  # the report last: what belongs to it is nothing without it
                outbox.forget(each)
            if not is_here:
                self._copy = None  # what is kept elsewhere for the tracker that lies here now can come along then
            return Asked(id=write.key, is_saved=False)
        if not is_here:
            raise TrackerError("The tracker it is for is not there.")
        copy = self.copy()
        for each in copy.outbox.with_it(name):  # the report first: as long as that is refused, so is the rest
            copy.outbox.again(each)
        copy.carrier.wake()
        result = copy.carrier.result(name, PATIENCE)
        if result and result.state == "failed":
            raise TrackerError(result.problem or "The tracker did not take it.")
        return Asked(id=write.key, is_saved=result is None or result.state == "done")

    def get(self, task_id: str) -> Report:
        """One report by its tracker id, with what is still on its way to the tracker.

        Raises:
            TrackerError: If it cannot be read.
        """
        self.refresh()
        tracker = self.tracker()
        if not isinstance(tracker, BeadsTracker):
            return self.report(tracker.get(task_id))
        if not is_id(task_id):
            msg = f"{task_id!r} is not an item id."
            raise TrackerError(msg)
        row, laid = self.copy().look(task_id) or ({}, ())
        if not (tasks := tracker.tasks([row])):
            msg = f"There is no item {task_id}."  # someone else's item and an unknown id read the same
            raise TrackerError(msg)
        return self.report(tasks[0], laid)

    def close(self, task_id: str) -> Report:
        """Close the authenticated creator's own new Beads report; one the tracker does not have yet, once it does."""
        self.refresh()
        tracker, caller = self.tracker(), access()
        if self.settings.tracker != "beads" or not isinstance(tracker, BeadsTracker):
            raise TrackerError("Closing is not available for this tracker.")
        copy = self.copy()
        task_id = copy.names(task_id)[-1]
        if any(
            write.key == task_id
            and write.what == "create"
            and write.state in {"waiting", "trying"}
            and authored(write.actor, caller.actor)
            for _, write in copy.outbox.all()
        ):
            self.change(task_id, "drop")
            return self.get(task_id)
        closed = tracker.close_own(task_id)
        # The copy the page reads does not have this yet, so it is remembered like every other change.
        now = self.clock()
        done = Write(key=task_id, what="drop", at=now, actor=caller.actor, state="done", ended_at=now)
        with contextlib.suppress(TrackerError):
            copy.outbox.add(done)
        return self.report(closed)

    def submit(  # noqa: PLR0913 - the person's three answers, the agent's fields and where it came from
        self,
        text: str,
        attachments: Sequence[Path] = (),
        uploads: Sequence[Attachment] = (),
        *,
        kind: Kind | None = None,
        usable: Usable | None = None,
        fields: ReportFields | None = None,
        surface: str | None = None,
    ) -> Report:
        """Send a report or request to the tracker; for Beads through the outbox, so none is lost while it is held.

        `uploads` are files that arrive as content, as the app sends them, and follow the same rules as paths. A
        person answers at most `kind` (something wrong, or wanted) and, for a bug, `usable`; a Heinzel agent gives
        the whole schema as `fields` and is refused when any of it is missing. `surface` is how the caller signed in.

        Logs `issues.submit.start` and one `issues.submit.outcome` with the tracker, attachment count, outcome and
        duration; never the text.

        Raises:
            TrackerError: If the text is empty or too long, an attachment is refused, or the tracker fails.
        """
        self.refresh()
        if self.settings.tracker == "beads" and not access().can_write:
            raise TrackerError("This credential cannot submit a report.")
        started = time.monotonic()
        logged: dict[str, object] = {"operation": "submit", "tracker": self.settings.tracker}
        log_event("issues.submit.start", **logged, attachments=len(attachments) + len(uploads))
        try:
            files = [*map(read_attachment, attachments), *uploads]
            report = self._submit(text, files, lambda body: self.filing(body, kind, usable, fields, surface))
        except TrackerError:
            # No message: a tracker's refusal may quote what was typed.
            duration = round((time.monotonic() - started) * 1000)
            log_event("issues.submit.outcome", **logged, outcome="failed", duration_ms=duration)
            raise
        duration = round((time.monotonic() - started) * 1000)
        log_event("issues.submit.outcome", **logged, outcome="ok", duration_ms=duration, state=report.state.value)
        return report

    def filing(
        self, body: str, kind: Kind | None, usable: Usable | None, fields: ReportFields | None, surface: str | None
    ) -> Filing:
        """What the bead carries besides the text, from the tracker folder's vocabulary or the one Issues ships.

        Raises:
            TrackerError: If an agent's `fields` are incomplete or outside the vocabulary.
        """
        words = vocabulary(self.settings.beads.path)
        return for_agent(words, body, fields) if fields else for_person(words, body, kind, usable, surface)

    def _submit(self, text: str, files: Sequence[Attachment], filed: Callable[[str], Filing]) -> Report:
        body = plain(text).strip()
        if not body:
            msg = "Say what happened or what you would like."
            raise TrackerError(msg)
        if len(body) > MAX_TEXT:
            msg = f"That is {len(body)} characters; at most {MAX_TEXT} fit in one report."
            raise TrackerError(msg)
        if len(files) > MAX_ATTACHMENTS:
            msg = f"At most {MAX_ATTACHMENTS} attachments fit in one report."
            raise TrackerError(msg)
        filing, tracker = filed(body), self.tracker()
        if isinstance(tracker, BeadsTracker):
            return self._file(tracker, body, files, filing)
        if takes(tracker.submit, "filing"):
            submit = cast("Callable[..., Task]", tracker.submit)
            return self.report(submit(title_of(body), body, files, filing=filing))
        return self.report(tracker.submit(title_of(body), body, files))

    def _file(self, tracker: BeadsTracker, body: str, files: Sequence[Attachment], filing: Filing) -> Report:
        """Give a new report its id, keep its files and the report here, and let the outbox carry it."""
        copy = self.copy()
        key = copy.new_key()
        saved = [tracker.folder / tracker.save_attachment(key, file) for file in files]
        for path in saved:
            make(path)
        refs = [path.relative_to(tracker.folder).as_posix() for path in saved]
        write = Write(
            key=key,
            what="create",
            at=self.clock(),
            actor=author(filing.by, access().actor),
            title=title_of(body),
            text=body,
            notes="\n".join(f"{ATTACHMENT_NOTE}{ref}" for ref in refs),
            labels=list(dict.fromkeys([*self.settings.beads.labels, *filing.labels])),
            fields=filing.fields(),
        )
        try:
            result = copy.write(write)
        except TrackerError:
            for name in copy.names(key):  # the person still has the text and the files
                for path in (tracker.attachments / name / path.name for path in saved):
                    preview_of(path).unlink(missing_ok=True)
                    path.unlink(missing_ok=True)
            raise
        laid = [Laid(key, result.what, result.state, result.problem)]
        return self.report(task_of(result.row or changed({}, result)), laid)

    def report(self, task: Task, laid: Sequence[Laid] = ()) -> Report:
        """A task in plain words, with its release once it shipped, and whether the tracker has it like this."""
        release = self.resolver.release(task.references) if task.state == TaskState.DONE else None
        status = released_text(release) if release else STATE_LABELS[task.state]
        new = next((write for write in laid if write.what == "create" and write.state != "done"), None)
        if new:
            status = NOT_SENT if new.state == "failed" else KEPT_HERE
        return Report(
            title=task.title,
            body=task.body,
            attachments=list(task.attachments),
            history=history(task, release),
            state=task.state,
            can_close=task.can_close,
            is_saved=new is None and all(write.state in {"done", "failed"} for write in laid),
            problem=new.problem if new else None,
            status=status,
            release=release,
            submitted_at=task.created_at,
            updated_at=task.updated_at,
            done_at=task.closed_at,
            details=Details(
                tracker=self.settings.tracker,
                id=task.id,
                status=task.status,
                pull_requests=self.resolver.pull_requests(task.references),
            ),
        )

    def watch(self, notifications: Notifications | None) -> Watched:
        """Look at what became of the person's requests since the last check, and record one notice for all of it.

        The first check only remembers what is there, so turning Issues on does not flood you with old news.

        Raises:
            TrackerError: If the tracker fails; the daemon reports the run as failed.
        """
        self.refresh()
        if not self.enabled:
            return Watched(checked=False)
        started = time.monotonic()
        self._keep_up()
        fields: dict[str, object] = {"operation": "watch", "tracker": self.settings.tracker}
        log_event("issues.watch.start", **fields)
        try:
            result = self._watch(notifications)
        except HeldError:  # normal; the next check looks again and nothing is missed
            log_event("issues.watch.outcome", **fields, outcome="held")
            return Watched(checked=False)
        except TrackerError as error:
            duration = round((time.monotonic() - started) * 1000)
            log_event("issues.watch.outcome", **fields, outcome="failed", duration_ms=duration, error=str(error))
            raise
        duration = round((time.monotonic() - started) * 1000)
        log_event(
            "issues.watch.outcome",
            **fields,
            outcome="ok",
            duration_ms=duration,
            changes=len(result.changes),
            noticed=result.noticed,
        )
        return result

    def _keep_up(self) -> None:
        """Carry what an app that was closed left behind, and make the previews that are missing."""
        if not isinstance(self.tracker(), BeadsTracker):
            return
        copy = self.copy()
        copy.carrier.settle(CARRY_SECONDS)
        copy.prepare()
        export, _ = copy.export()
        caller = access()
        mine = [row for row in export.rows if is_yours(row, caller)] if export else []
        missing = [path for row in mine for path in copy.sent_with(row) if lacks(path)]
        for path in missing[:PREVIEWS_AT_ONCE]:
            make(path)

    def _watch(self, notifications: Notifications | None) -> Watched:
        memory = _read(self._memory)
        stands, as_of = self._stands(memory)
        news, after = look(stands, memory, self.clock(), as_of)
        _write(self._memory, after)
        with contextlib.suppress(OSError):
            self._memory.with_name("watch.json").unlink(missing_ok=True)  # an older version's, with titles in it
        said = [Change(title=piece.stand.title, status=piece.lead, key=piece.key) for piece in news]
        is_told = bool(news) and notifications is not None and _tell(notifications, notice(news))
        return Watched(checked=True, changes=said, noticed=len(news) if is_told else 0)

    def noticed(self) -> dict[str, datetime]:
        """When this computer first saw each request as it stands now, which can be long after it came to that."""
        return {key: known.changed_here for key, known in _read(self._memory).known.items() if known.changed_here}

    def _stands(self, memory: Memory) -> tuple[list[Stand], datetime]:
        """How everything the person asked for stands, and until when nothing of it is missing."""
        tracker, now = self.tracker(), self.clock()
        if isinstance(tracker, BeadsTracker):
            return self._stands_of_beads(tracker, memory, now)
        since = memory.looked_at - timedelta(minutes=2) if memory.looked_at else None
        tasks = {task.id: task for task in tracker.changes(since)}
        # A release does not change an item, so what is done and in none yet is looked at every time.
        unreleased = {key for key, known in memory.known.items() if known.is_done and not known.version} - set(tasks)
        if unreleased:
            tasks |= {task.id: task for task in tracker.list() if task.id in unreleased}
        return [self._stand(task) for task in tasks.values()], now

    def _stand(self, task: Task) -> Stand:
        is_done = task.state == TaskState.DONE
        release = self.resolver.release(task.references) if is_done else None
        return Stand(
            id=task.id,
            title=task.title,
            asked_at=task.created_at,
            began=task.state == TaskState.WORKING,
            is_done=is_done,
            version=release.version if release else "",
            is_released=release is not None,
            state=task.state.value,
            turn=task.closed_at if is_done else None,
        )

    def _stands_of_beads(self, tracker: BeadsTracker, memory: Memory, now: datetime) -> tuple[list[Stand], datetime]:
        """The same from sm's export and flow; without a fresh export only for what was sent through Issues."""
        copy = self.copy()
        export, flow = copy.export()
        if export is None or export.age(now) > OLD:
            as_of = memory.looked_at or now
            export = Export(path=None, taken_at=now, rows=tracker.labelled(), ready=None)
        else:
            as_of = export.taken_at
        rows, caller = copy.laid_over(export)[0], access()
        mine = [row for row in rows if is_yours(row, caller)]
        release = self.released(copy.tracker.sent_here)
        facts = Facts(rows=mine, now=now, flow=flow, running=version("heinzel"), release=release)
        return [_stand_of(item) for item in items_of(facts, LOOKED_BACK)], as_of


def _stand_of(item: Item) -> Stand:
    """How something on the board stands, as the notices need it."""
    opened = item.reopened[-1].at if item.reopened else None
    return Stand(
        id=item.id,
        title=item.title,
        asked_at=item.asked_at,
        began=item.group == "now",
        is_done=item.group == "done" and item.where != "not_planned",
        version=item.version or "",
        is_released=item.where == "released",
        is_here=item.is_here,
        is_told=FROM_HZ in item.labels,
        outcome=item.outcome,
        state="not_planned" if item.where == "not_planned" else item.group,
        turn=item.since if item.group == "done" else opened,
    )


def _tell(notifications: Notifications, told: Notice) -> bool:
    notice_ = notifications.emit(
        NoticeKind.PLUGIN,
        told.title,
        told.body,
        route=f"{PAGE}?report={told.report}" if told.report else PAGE,
        command="hz issues board",
        key=told.key,
    )
    return notice_ is not None


def history(task: Task, release: Release | None) -> list[Step]:
    """What happened to a report so far, oldest first, in the words of its states."""
    steps = [Step(label="Sent", at=task.created_at)]
    if task.started_at is not None or task.state == TaskState.WORKING:
        steps.append(Step(label=STATE_LABELS[TaskState.WORKING], at=task.started_at))
    if task.state == TaskState.DONE:
        steps.append(Step(label=STATE_LABELS[TaskState.DONE], at=task.closed_at))
    if release is not None:
        steps.append(Step(label=f"Released in {release.version}", at=datetime.combine(release.date, Time(), UTC)))
    return steps


def _left(outbox: Outbox) -> str:
    """How many changes the tracker does not have, as the beginning of a sentence; empty for none."""
    left = len(outbox.left)
    return f"{left} {'change is' if left == 1 else 'changes are'}" if left else ""


def _his(left: Sequence[Left], outbox: Outbox) -> list[Left]:
    """Those the caller may know of: their own, and the owner all."""
    caller, whose = access(), {name: write.actor for name, write in outbox.left}
    return [one for one in left if caller.legacy_owner or authored(whose.get(one.name), caller.actor)]


def _only_here(outbox: Outbox) -> dict[str, int]:
    """How many changes the caller may know of are on their way to the tracker, and how many it refused."""
    caller = access()
    count = {"waiting": 0, "refused": 0}
    for write in on_their_own(outbox.all()):
        is_own = authored(write.actor, caller.actor)
        if write.state in {"waiting", "trying"}:
            count["waiting"] += is_own or caller.legacy_owner
        elif write.state == "failed":  # as on the board: whoever asked, and the owner for a new report
            count["refused"] += is_own or (caller.legacy_owner and write.what == "create")
    return count


def is_yours(row: Mapping[str, Any], caller: Access) -> bool:
    """Whether the caller asked for an item: wrote it, or, as the owner, had it written or suggested it in Heinzel.

    What their Heinzel found by itself is not, nor what another person of this Heinzel sent. Who filed an item outside
    of a Heinzel is not told apart from the owner: the tracker says only that a person asked.
    """
    said, by = details(row), text_of(row, "created_by")
    if by in {caller.actor, author("human", caller.actor)}:
        return True
    is_their_heinzel = by == author("heinzel", caller.actor)
    if is_of_a_heinzel(by) and not is_their_heinzel:
        return False
    asked = said.get("via") == "owner" or said.get("by") == "human" or FROM_HZ in labels_of(row)
    return asked and (caller.legacy_owner or is_their_heinzel)


def is_theirs(row: Mapping[str, Any], caller: Access) -> bool:
    """Whether the caller may see an item at all: the owner every one, anybody else what they or a Heinzel sent."""
    return caller.legacy_owner or authored(text_of(row, "created_by"), caller.actor)


def may(caller: Access) -> frozenset[Act]:
    """What the caller may do with an item they see: the owner everything, anybody else only close it."""
    if not caller.can_write:
        return frozenset()
    return frozenset({"note", "first", "drop", "reopen"}) if caller.legacy_owner else frozenset({"drop"})


def _words(text: str) -> list[str]:
    return [word for word in text.replace(",", " ").split() if word]


def _folder(text: str, what: str) -> Path:
    folder = Path(plain(text).strip()).expanduser()
    if not folder.is_absolute():
        msg = f"{what} must be a full path, e.g. ~/Code/team-board."
        raise TrackerError(msg)
    return folder


def upload(name: str, data: str) -> Attachment:
    """A file the app sent as base64 text, under the same rules as a file from disk.

    Raises:
        TrackerError: If the text is not base64, or the file is too large or of another kind.
    """
    label = Path(plain(name).strip()).name or "attachment"
    try:
        content = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        msg = f"{label} did not arrive whole; attach it again."
        raise TrackerError(msg) from None
    return checked_attachment(label, content)


def takes(method: Callable[..., object], keyword: str) -> bool:
    """Whether `method` takes `keyword`: a tracker written before the bead schema takes no fields."""
    try:
        return keyword in inspect.signature(method).parameters
    except (TypeError, ValueError):
        return False


def title_of(text: str) -> str:
    """The first line of a report, shortened to one line of at most 80 characters."""
    line = next((line.strip() for line in text.splitlines() if line.strip()), text.strip())
    return line if len(line) <= MAX_TITLE else line[: MAX_TITLE - 1].rstrip() + "…"


def read_attachment(path: Path) -> Attachment:
    """A PNG, JPEG or UTF-8 text file of at most 5 MiB.

    Raises:
        TrackerError: If it is not a regular file, too large, or of another kind.
    """
    try:
        if not path.is_file():
            msg = f"{path.name} is not a file."
            raise TrackerError(msg)
        if path.stat().st_size > MAX_ATTACHMENT_BYTES:
            msg = f"{path.name} is larger than 5 MiB."
            raise TrackerError(msg)
        content = path.read_bytes()
    except OSError as error:
        msg = f"{path.name} cannot be read: {error.strerror}."
        raise TrackerError(msg) from None
    return checked_attachment(path.name, content)


def checked_attachment(name: str, content: bytes) -> Attachment:
    """`content` as an attachment, if it is a PNG, a JPEG or UTF-8 text of at most 5 MiB.

    Raises:
        TrackerError: If it is too large or of another kind.
    """
    if len(content) > MAX_ATTACHMENT_BYTES:
        msg = f"{name} is larger than 5 MiB."
        raise TrackerError(msg)
    if kind_of(content) is None:
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            msg = f"{name} is not a PNG or JPEG image or a text file."
            raise TrackerError(msg) from None
    return Attachment(name=name[:120], content=content)


def _read(path: Path) -> Memory:
    try:
        return Memory.model_validate_json(path.read_bytes())
    except (OSError, ValidationError):
        return Memory()


def _write(path: Path, state: Memory) -> None:
    """Replace atomically, readable by you only; a failure loses the memory of one check, no more."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(state.model_dump(mode="json"), file)
        Path(temporary).replace(path)
    except OSError:
        return
