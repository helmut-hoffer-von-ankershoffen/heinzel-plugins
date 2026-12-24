"""The Beads connector: items in a local Beads database, through the `bd` command line and its JSON output.

Beads keeps its database inside a folder (`.beads/` in a repository). The connector only runs `bd` in that folder,
on this machine; it never pushes, syncs or publishes anything. Items submitted through Issues carry a label, so a
shared database can hold other work that Issues does not show.
"""

import builtins
import getpass
import json
import mimetypes
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from heinzel import Attachment as FileRef
from heinzel import HeinzelError, Issue, Window
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from heinzel_issues._contract import Attachment, Task, TaskState, TrackerError
from heinzel_issues._identity import access
from heinzel_issues._outbox import LOST, HeldError, LostError, Turn, Write
from heinzel_issues._rows import details, labels_of, objects, text_of
from heinzel_issues._schema import Filing
from heinzel_issues._words import ATTACHMENT_NOTE, NEXT, NEXT_AT, NOT_PLANNED

REFUSED = "The tracker refused"
HELD = re.compile(r"\b(locked|workspace gate|held by)\b")
"""Words in which `bd` says that another program has the database open; "blocked" is another matter."""
UNANSWERED = "The tracker ended without an answer."
_HINT = re.compile(r"\s*\(use --[^)]*\)\s*$")
"""How `bd` tells its own users what to type; here nobody can."""
_ABSENT = re.compile(r"\bno issues? found\b")
"""Words in which `bd` says that there is no such item."""
UNNAMED = "unnamed."
"""How the id of a new report begins while nobody here knows how the ids of its tracker do."""
TIMEOUT = 30
"""Seconds one `bd` call may take."""
CARRY_TIMEOUT = 120
"""Seconds a write may take that nobody waits for."""
GOGC = "20"
"""`bd` is a Go program whose memory counts against the background job that runs it, so it collects garbage sooner
than Go's default of 100. A `GOGC` you set yourself wins."""
SETTLED = {"BD_NON_INTERACTIVE": "1", "NO_COLOR": "1", "BD_DISABLE_METRICS": "1"}
"""How every call runs: it asks nothing and reports nothing to the maker of `bd`."""
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
_LABEL = re.compile(r"^[a-z0-9][a-z0-9:_-]{0,40}$")
_NAME = re.compile(r"[^A-Za-z0-9._-]+")
FALLBACK_BD = ("/opt/homebrew/bin/bd", "/usr/local/bin/bd")

STATES: Mapping[str, TaskState] = {
    "open": TaskState.RECEIVED,
    "deferred": TaskState.RECEIVED,
    "pinned": TaskState.RECEIVED,
    "in_progress": TaskState.WORKING,
    "blocked": TaskState.WORKING,
    "hooked": TaskState.WORKING,
    "closed": TaskState.DONE,
}
"""Beads' built-in statuses; anything else (a custom status) counts as received until someone maps it."""


def reporter() -> str:
    """Who sends from this computer, as Beads records the actor: the login name."""
    try:
        return getpass.getuser()
    except (OSError, KeyError):
        return "heinzel-issues"


AUTHORS = ("human", "heinzel")
"""Who files through Issues; Beads records the author as `<by>/<principal>` (bead schema, `created_by`)."""


_PERSON = re.compile(rf"({'|'.join(AUTHORS)})/u-[0-9a-f]{{32}}")


def is_of_a_heinzel(created_by: str) -> bool:
    """Whether somebody with an identity of a Heinzel filed an item, or their Heinzel did: `human/u-...`."""
    return bool(_PERSON.fullmatch(created_by))


def author(by: str, actor: str) -> str:
    """The author Beads records for `actor` filing as `by`: `human/<principal>`."""
    return f"{by}/{actor}"


def authored(created_by: str | None, actor: str) -> bool:
    """Whether `actor` wrote an item: as recorded since the bead schema, or plainly before it."""
    return created_by == actor or created_by in {author(by, actor) for by in AUTHORS}


def is_id(key: str) -> bool:
    """Whether `key` can be the id of an item: nothing that `bd` could read as an option of its own."""
    return bool(_ID.fullmatch(key))


def flag(name: str, value: str) -> str:
    """One `--name=value` token: text a person typed can never be read by `bd` as an option of its own."""
    return f"{name}={value}"


def state_of(status: str) -> TaskState:
    """The plain state of a Beads status."""
    return STATES.get(status, TaskState.RECEIVED)


def checked_label(value: str) -> str:
    """A Beads label Issues may write.

    Raises:
        ValueError: If it has other characters or is too long.
    """
    if not _LABEL.fullmatch(value):
        msg = "a label is lowercase letters, digits, ':', '_' or '-', at most 41 characters"
        raise ValueError(msg)
    return value


class BeadsSettings(BaseModel):
    """Where the Beads database is and which items Issues owns."""

    model_config = ConfigDict(extra="forbid")

    path: Path | None = Field(
        default=None,
        title="Tracker folder",
        description="The folder that holds the `.beads` database, e.g. a private repository on this computer.",
    )
    label: str = Field(
        default="heinzel-issues",
        title="Label",
        description="The label Issues gives what you submit, and the items it shows.",
    )
    extra_labels: builtins.list[str] = Field(
        default_factory=builtins.list[str],
        max_length=8,
        title="More labels",
        description="Further labels every new report gets, e.g. the one a team's intake queue reads.",
    )
    bd: str = Field(default="bd", title="bd command", description="The `bd` program, by name or full path.")
    export: Path | None = Field(
        default=None,
        title="Export",
        description="The `tracker.json` that sm keeps; empty finds it beside sm's state on this computer.",
    )

    @field_validator("label")
    @classmethod
    def _check_label(cls, value: str) -> str:
        return checked_label(value)

    @field_validator("extra_labels")
    @classmethod
    def _check_labels(cls, value: builtins.list[str]) -> builtins.list[str]:
        return [checked_label(label) for label in value]

    @property
    def labels(self) -> builtins.list[str]:
        """Every label a new report gets: the Issues label first, each once."""
        return list(dict.fromkeys([self.label, *self.extra_labels]))


class _Row(BaseModel):
    """The fields of a `bd ... --json` row Issues reads; Beads adds more, which are ignored."""

    model_config = ConfigDict(extra="ignore")

    id: str
    title: str
    description: str = ""
    notes: str = ""
    status: str
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None
    started_at: datetime | None = None
    close_reason: str = ""
    external_ref: str = ""
    assignee: str | None = None
    labels: builtins.list[str] = Field(default_factory=builtins.list[str])
    created_by: str | None = None


class BeadsTracker:
    """`TaskTracker` over one local Beads database."""

    name = "beads"

    def __init__(self, settings: BeadsSettings) -> None:
        """Check nothing yet: a missing folder or program is reported when Issues is used, in plain words."""
        self._settings = settings

    @classmethod
    def from_settings(cls, table: Mapping[str, Any]) -> "BeadsTracker":
        """Build from the `issues.beads` settings table.

        Raises:
            TrackerError: If the table is not valid.
        """
        try:
            return cls(BeadsSettings.model_validate(dict(table)))
        except ValidationError as error:
            msg = f"The Beads settings are not valid: {error.errors()[0]['msg']}"
            raise TrackerError(msg) from None

    @property
    def folder(self) -> Path:
        """The configured folder, checked to hold a Beads database.

        Raises:
            TrackerError: If no folder is set or it has no `.beads` database.
        """
        path = self._settings.path
        if path is None:
            msg = "No tracker folder is set."
            raise TrackerError(msg)
        folder = path.expanduser()
        if not (folder / ".beads").is_dir():
            msg = f"{folder} has no .beads database; pick the folder that holds it."
            raise TrackerError(msg)
        return folder

    @property
    def attachments(self) -> Path:
        """Where the files sent with reports lie, a folder for each."""
        return self.folder / ".beads" / "attachments"

    @property
    def label(self) -> str:
        """The label that marks an item as a report sent through Issues."""
        return self._settings.label

    def program(self) -> str:
        """The `bd` program to run.

        Raises:
            TrackerError: If it cannot be found.
        """
        found = shutil.which(self._settings.bd)
        if found is None and self._settings.bd == "bd":
            found = next((path for path in FALLBACK_BD if os.access(path, os.X_OK)), None)
        if found is None:
            msg = "The Beads program is not installed on this computer; Issues needs it to reach the tracker."
            raise TrackerError(msg)
        return found

    def submit(
        self, title: str, body: str, attachments: Sequence[Attachment] = (), filing: Filing | None = None
    ) -> Task:
        """Create an open item with the Issues label and `filing`'s schema fields in one `bd create`.

        Attachments are copied next to the database.

        Raises:
            TrackerError: If `bd` fails.
        """
        caller = access()
        if not caller.can_write:
            raise TrackerError("This credential cannot submit a report.")
        labels = [*self._settings.labels, *(filing.labels if filing else ())]
        actor = author(filing.by, caller.actor) if filing else caller.actor
        row = self._one(self.run(self.create_args(title, labels, actor, filing), stdin=body or title))
        if not authored(row.created_by, caller.actor) or self._settings.label not in row.labels:
            raise TrackerError("The tracker did not confirm the report owner.")
        if attachments:
            saved = [self.save_attachment(row.id, attachment) for attachment in attachments]
            note = "\n".join(f"{ATTACHMENT_NOTE}{path}" for path in saved)
            task_id = row.id
            row = self._one(
                self.run(["update", task_id, flag("--append-notes", note), "--json", flag("--actor", actor)])
            )
            mine = authored(row.created_by, caller.actor)
            if row.id != task_id or not mine or self._settings.label not in row.labels:
                raise TrackerError("The tracker did not confirm the report owner.")
        return _task(row)

    def prefix(self) -> str:
        """What every id of this tracker begins with, before the `-`; nobody may wait for it, a push holds it up too.

        Raises:
            LostError: If `bd` does not say it this time.
            TrackerError: If it refuses to.
        """
        found = self.raw(["where", "--json"]).get("prefix")
        if not isinstance(found, str) or not _ID.fullmatch(found):
            raise LostError("The tracker does not say how its ids begin.")
        return found

    def everything(self, limit: float = TIMEOUT) -> tuple[builtins.list[dict[str, Any]], builtins.list[str]]:
        """Every item with its links, and the ids of those that can begin, in their order.

        Raises:
            TrackerError: If `bd` fails or answers in another shape.
        """
        rows = _objects(self.run(["list", "--all", "--limit", "0", "--json"], timeout=limit))
        ready = _objects(self.run(["ready", "--limit", "0", "--json"], timeout=limit))
        return rows, [str(row.get("id")) for row in ready]

    def carry(self, write: Write, turn: Turn) -> dict[str, Any]:
        """Bring one write of the outbox into the tracker, or find that it is there already; the item afterwards.

        Raises:
            HeldError: If the tracker is in use or its folder is not there now; the same write can be tried again.
            TrackerError: If the tracker refuses it.
        """
        try:
            return self._carry(write, turn)
        except TrackerError:
            path = self._settings.path
            if path and (path.expanduser() / ".beads").is_dir():
                raise
            raise HeldError("The tracker folder is not there at the moment.") from None

    def _carry(self, write: Write, turn: Turn) -> dict[str, Any]:
        if write.key.startswith(UNNAMED):
            first, write.key = write.key, f"{self.prefix()}-{write.key.removeprefix(UNNAMED)}"
            write.notes = write.notes.replace(f"/{first}/", f"/{write.key}/")
        if write.what == "create":
            return self._carry_create(write, turn)
        row = self.look(write.key)
        if row is None or (write.only_for and not authored(text_of(row, "created_by"), write.only_for)):
            msg = f"There is no item {write.key}."  # someone else's item and an unknown id read the same
            raise TrackerError(msg)

        def change(*args: str) -> dict[str, Any]:
            _begin(write, turn)
            return self.raw([*args, "--json", flag("--actor", write.actor)], CARRY_TIMEOUT, keep=turn.lock)

        is_closed = row.get("status") == "closed"
        match write.what:
            case "note":
                count = text_of(row, "notes").count(write.text)
                if write.tries and count > write.seen:
                    return row
                write.seen = write.seen if write.tries else count
                return change("update", write.key, flag("--append-notes", write.text))
            case "first":
                if is_closed:
                    raise TrackerError("It is closed by now; open it again first.")
                wake = ["--status=open", "--defer="] if row.get("status") == "deferred" else []
                if write.tries and details(row).get(NEXT_AT) == write.at.isoformat():
                    return row
                moved = flag("--set-metadata", f"{NEXT_AT}={write.at.isoformat()}")
                return change("update", write.key, "--priority=1", flag("--add-label", NEXT), moved, *wake)
            case "drop":
                # `--force`: what it waited for does not matter any more.
                reason = flag("--reason", NOT_PLANNED)
                return row if is_closed else change("close", write.key, "--force", reason)
            case _:
                return change("update", write.key, "--status=open", *_unmoved(row)) if is_closed else row

    def _carry_create(self, write: Write, turn: Turn) -> dict[str, Any]:
        args = ["create", flag("--id", write.key), flag("--title", write.title), "--body-file", "-"]
        args += [flag("--labels", ",".join(write.labels)), *create_flags(write.fields)]
        args += [flag("--notes", write.notes)] if write.notes else []
        args += ["--json", flag("--actor", write.actor)]
        if write.tries and (row := self._filed(write)):  # the last try was cut off after the tracker had it
            return row
        _begin(write, turn)
        first = self.attachments / f"{UNNAMED}{write.key.rpartition('-')[2]}"
        if first.is_dir():  # its files were kept before its id was known
            try:
                first.rename(self.attachments / write.key)
            except OSError as error:
                msg = f"Its files could not be kept: {error.strerror}."
                raise TrackerError(msg) from None
        try:
            return self.raw(args, CARRY_TIMEOUT, write.text or write.title, keep=turn.lock)
        except (HeldError, LostError):
            raise
        except TrackerError as error:
            if "already exists" not in str(error) or (row := self._filed(write)) is None:
                raise
            return row

    def _filed(self, write: Write) -> dict[str, Any] | None:
        """The new report `write` as the tracker has it already; None when it does not.

        Raises:
            TrackerError: If something else has its id.
        """
        row = self.look(write.key)
        if row and (row.get("title") != write.title or row.get("created_by") != write.actor):
            raise TrackerError("Another report has this id; send it again.")
        return row

    def look(self, key: str, limit: float = TIMEOUT) -> dict[str, Any] | None:
        """The item `key` as the tracker has it now; None when it has none.

        Raises:
            TrackerError: If `bd` does not say.
        """
        if not is_id(key):
            return None  # it could read as an option of `bd`
        try:
            row = self.raw(["show", key, "--json"], limit)
        except (HeldError, LostError):
            raise
        except TrackerError as error:
            if _ABSENT.search(str(error)):
                return None
            raise
        return row if row.get("id") == key else None  # `bd` also takes a part of an id

    @staticmethod
    def create_args(title: str, labels: Sequence[str], actor: str, filing: Filing | None = None) -> builtins.list[str]:
        """The `bd create` call for a report: the title and the actor only ever as the value of their own flag.

        With `filing`, its type, priority, metadata and acceptance criteria go into the same call (bead schema 4.3).
        """
        head = ["create", flag("--title", title), "--body-file", "-", flag("--labels", ",".join(dict.fromkeys(labels)))]
        return [*head, *create_flags(filing.fields() if filing else {}), "--json", flag("--actor", actor)]

    def mine(self, row: "_Row") -> bool:
        """Whether Issues may show the item: it carries the Issues label and this person sent it.

        A shared database holds other work and other people's reports; neither is ever read out through Issues.
        """
        current = access()
        return self._settings.label in row.labels and (
            authored(row.created_by, current.actor) or (current.legacy_owner and row.created_by == reporter())
        )

    def tasks(self, rows: Sequence[Mapping[str, Any]]) -> builtins.list[Task]:
        """This person's reports among items as the export has them, newest first."""
        found = [row for item in rows if self._settings.label in labels_of(item) and (row := _known(item))]
        return sorted((_task(row) for row in found if self.mine(row)), key=lambda task: task.created_at, reverse=True)

    def labelled(self) -> builtins.list[dict[str, Any]]:
        """Every item with the Issues label, done ones included.

        Raises:
            TrackerError: If `bd` fails.
        """
        return _objects(self.run(["list", "--all", "--limit", "0", "--label", self._settings.label, "--json"]))

    def list(self) -> builtins.list[Task]:
        """Every report of this person, done ones included, newest first.

        Raises:
            TrackerError: If `bd` fails.
        """
        return self.tasks(self.labelled())

    def owned(self, task_id: str) -> "_Row":
        """The item `task_id`, if it is one of this person's reports.

        Raises:
            TrackerError: If the id is malformed or unknown, it is not a report of this person, or `bd` fails.
        """
        if not is_id(task_id):
            msg = f"{task_id!r} is not an item id."
            raise TrackerError(msg)
        try:
            rows = self.rows(["show", task_id, "--json"])
            rows = [row for row in rows if row.id == task_id and self.mine(row)]
        except TrackerError as error:
            if not str(error).startswith(REFUSED):
                raise
            rows = []  # an unknown id and someone else's item read the same
        if len(rows) != 1:
            msg = f"There is no item {task_id}."
            raise TrackerError(msg)
        return rows[0]

    def get(self, task_id: str) -> Task:
        """One item by id.

        Raises:
            TrackerError: If the id is malformed, unknown or `bd` fails.
        """
        return _task(self.owned(task_id))

    def close_own(self, task_id: str) -> Task:
        """Close a new report only when the authenticated principal created it.

        Legacy OS-user rows remain readable by the installation owner but are never closed here.
        """
        caller = access()
        actor = caller.actor
        if not caller.can_write:
            raise TrackerError("This credential cannot close a report.")
        row = self.owned(task_id)
        if not authored(row.created_by, actor):
            raise TrackerError(f"There is no item {task_id}.")
        if row.status == "closed":
            return _task(row)
        closed = self._one(
            self.run(["close", task_id, flag("--reason", NOT_PLANNED), "--json", flag("--actor", actor)])
        )
        if (
            closed.id != task_id
            or not authored(closed.created_by, actor)
            or not self.mine(closed)
            or closed.status != "closed"
        ):
            raise TrackerError("The tracker did not confirm the report was closed.")
        return _task(closed)

    def changes(self, since: datetime | None) -> builtins.list[Task]:
        """Items with the Issues label changed after `since`; all of them for None.

        Raises:
            TrackerError: If `bd` fails.
        """
        if since is None:
            return self.list()
        return self._rows(
            ["list", "--all", "--label", self._settings.label, "--updated-after", since.isoformat(), "--json"]
        )

    def save_attachment(self, task_id: str, attachment: Attachment) -> str:
        """Copy `attachment` next to the database, under `.beads/attachments/<id>/`; the path relative to the folder.

        Raises:
            TrackerError: If it cannot be saved.
        """
        name = _NAME.sub("-", Path(attachment.name).name).strip(".-") or "attachment"
        relative = Path(".beads") / "attachments" / task_id / name
        target = self.folder / relative
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(attachment.content)
        except OSError as error:
            msg = f"The attachment {name} could not be saved: {error.strerror}."
            raise TrackerError(msg) from None
        return relative.as_posix()

    def _rows(self, args: builtins.list[str]) -> builtins.list[Task]:
        tasks = [_task(row) for row in self.rows(args) if self.mine(row)]
        return sorted(tasks, key=lambda task: task.created_at, reverse=True)

    def row(self, args: builtins.list[str], stdin: str | None = None) -> _Row:
        """The one item a `bd ... --json` call answers with.

        Raises:
            TrackerError: If `bd` fails or confirms no item.
        """
        return self._one(self.run(args, stdin))

    def rows(self, args: builtins.list[str]) -> builtins.list[_Row]:
        """The items a `bd ... --json` call lists.

        Raises:
            TrackerError: If `bd` fails or answers in another shape.
        """
        return _parse(self.run(args))

    def raw(
        self, args: builtins.list[str], timeout: float = TIMEOUT, stdin: str | None = None, *, keep: int = -1
    ) -> dict[str, Any]:
        """The one object a `bd ... --json` call answers with, whole.

        Raises:
            TrackerError: If `bd` fails or confirms no item.
        """
        found = _objects(self.run(args, stdin, timeout, keep=keep))
        if not found:
            raise LostError("The tracker did not confirm the item.")
        return found[0]

    def _one(self, output: str) -> _Row:
        try:
            data = json.loads(output)
            return _Row.model_validate(data[0] if isinstance(data, list) else data)
        except (json.JSONDecodeError, ValidationError, IndexError, KeyError):
            msg = "The tracker did not confirm the item; open Issues again in a moment to see it."
            raise TrackerError(msg) from None

    def run(
        self, args: builtins.list[str], stdin: str | None = None, timeout: float = TIMEOUT, *, keep: int = -1
    ) -> str:
        """Run `bd` with `args` in the folder, non-interactively; its standard output.

        The open file `keep`, a lock, is handed on, so it is held for as long as `bd` runs.

        Raises:
            HeldError: If the database is in use or did not answer in time.
            LostError: If it ended without saying why; a write may have reached the database.
            TrackerError: If it cannot start or refuses.
        """
        environment = {"GOGC": GOGC, **os.environ, **SETTLED}
        folder = self.folder  # a missing database is what setup fixes; say that before a missing program
        program = self.program()
        try:
            done = subprocess.run(  # noqa: S603 - a fixed program and argument list, no shell
                [program, *args],
                cwd=folder,
                input=stdin,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=environment,
                check=False,
                pass_fds=(keep,) if keep >= 0 else (),
            )
        except subprocess.TimeoutExpired:
            msg = f"The tracker did not answer within {timeout:.0f} seconds."
            raise HeldError(msg) from None
        except OSError as error:
            msg = f"The tracker could not be started: {error.strerror}."
            raise TrackerError(msg) from None
        if done.returncode != 0:
            reason, last = _reason(done.stdout, done.stderr), (done.stderr.strip().splitlines() or [""])[-1]
            if HELD.search(reason or last):
                raise HeldError("The tracker is in use at the moment; try again in a minute or two.")
            if reason is None or done.returncode < 0:
                # A plain line may be why it refused, or the last one before it broke off: it is only passed on.
                is_said = done.returncode == 1 and last
                raise LostError(f"The tracker says: {_HINT.sub('', last)[:200]}" if is_said else UNANSWERED)
            msg = f"{REFUSED}: {reason[:200]}"
            raise TrackerError(msg)
        return done.stdout


def _unmoved(row: Mapping[str, Any]) -> list[str]:
    """The flag that takes back that an item was moved to the front, where it was."""
    return [flag("--remove-label", NEXT)] if NEXT in labels_of(row) else []


def _reason(stdout: str, stderr: str) -> str | None:
    """Why `bd` refused: from its JSON answer, which some commands write as an error, else its line "Error: ...".

    None when it gave no reason itself: it was ended, or it broke off.
    """
    lines = stderr.strip().splitlines()
    for answer in (stdout, *lines[-1:]):
        try:
            table = cast("dict[str, Any]", json.loads(answer))
            failed = cast("list[dict[str, Any]]", table.get("failed") or [{}])
            return str(failed[0].get("error") or table["error"])
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            continue
    return next((line.removeprefix("Error:").strip() for line in reversed(lines) if line.startswith("Error")), None)


def _begin(write: Write, turn: Turn) -> None:
    """Say that the tracker is changed from here on, unless that got lost too often.

    Raises:
        TrackerError: If it was; the tracker has just said that it does not have the write.
    """
    if write.lost >= LOST:
        msg = f"The tracker ended {write.lost} times without an answer."
        raise TrackerError(msg)
    turn.remember()


def _objects(output: str) -> list[dict[str, Any]]:
    """The JSON objects of an answer.

    Raises:
        LostError: If it is no JSON.
    """
    try:
        data = json.loads(output or "[]")
    except json.JSONDecodeError:
        msg = "The tracker answered in a way Issues cannot read; the Beads program may be out of date."
        raise LostError(msg) from None
    return objects(data) or objects([data])


def _parse(output: str) -> list[_Row]:
    try:
        data = json.loads(output or "[]")
    except json.JSONDecodeError:
        msg = "The tracker answered in a way Issues cannot read; the Beads program may be out of date."
        raise TrackerError(msg) from None
    items = cast("list[object]", data if isinstance(data, list) else [data])
    try:
        return [_Row.model_validate(item) for item in items]
    except ValidationError:
        msg = "The tracker answered in a shape Issues does not know; the Beads program may be out of date."
        raise TrackerError(msg) from None


def _known(item: Mapping[str, Any]) -> _Row | None:
    """An item in the fields Issues reads; None when it has another shape."""
    try:
        return _Row.model_validate({key: value for key, value in item.items() if value is not None})
    except ValidationError:
        return None


def task_of(item: Mapping[str, Any]) -> Task:
    """A report from an item as the tracker, or the outbox, has it.

    Raises:
        TrackerError: If it has another shape.
    """
    row = _known(item)
    if row is None:
        raise TrackerError("The tracker answered in a shape Issues does not know.")
    return _task(row)


def _task(row: _Row) -> Task:
    references = "\n".join(part for part in (row.notes, row.external_ref, row.close_reason) if part)
    return Task(
        id=row.id,
        title=row.title,
        body=row.description,
        state=state_of(row.status),
        status=row.status,
        can_close=access().can_write and authored(row.created_by, access().actor) and row.status != "closed",
        created_at=row.created_at,
        updated_at=row.updated_at,
        closed_at=row.closed_at,
        started_at=row.started_at,
        attachments=tuple(Path(ref).name for ref in attachment_refs(row.notes)),
        references=references,
    )


FIELDS = ("type", "priority", "metadata", "acceptance")
"""The Beads fields a create takes besides title, body, labels and actor (ADR 0178)."""


def create_flags(fields: Mapping[str, str]) -> builtins.list[str]:
    """`bd create` flags for `fields`, each value only ever the value of its own flag; type `task` if none given."""
    given = {"type": "task", **fields}
    return [flag(f"--{name}", given[name]) for name in FIELDS if given.get(name)]


def attachment_refs(notes: str) -> builtins.list[str]:
    """The paths, relative to the tracker folder, of the files the notes name."""
    lines = (line.strip() for line in notes.splitlines())
    return [line.removeprefix(ATTACHMENT_NOTE).strip() for line in lines if line.startswith(ATTACHMENT_NOTE)]


class BeadsBoard:
    """Heinzel's `Tracker` contract (read and write, ADR 0141) over the same local Beads database.

    Issues uses it directly and registers no capability adapter, so installing Issues never changes the tracker other
    plugins are bound to.

    Every write runs `bd` with `--actor`, so Beads records who it was done for. A project is a label: `create` gives
    it to the new item and `issues_updated` lists the items that carry it. A claim is Beads' own atomic `--claim`,
    which refuses an item another actor holds.
    """

    def __init__(self, settings: BeadsSettings) -> None:
        """Run nothing yet, like the connector."""
        self._beads = BeadsTracker(settings)

    @property
    def beads(self) -> BeadsTracker:
        """The connector it writes through."""
        return self._beads

    def issues_updated(self, project: str, window: Window) -> builtins.list[Issue]:
        """Items labelled `project` updated within `window`, oldest first."""
        rows = self._call(
            self._beads.rows,
            ["list", "--all", "--label", project, "--updated-after", window.since.isoformat(), "--json"],
        )
        inside = [row for row in rows if window.since <= row.updated_at < window.until]
        return [self._issue(row) for row in sorted(inside, key=lambda row: row.updated_at)]

    def create(
        self,
        project: str,
        title: str,
        body: str,
        reporter: str,
        labels: builtins.list[str],
        *,
        fields: Mapping[str, str] | None = None,
    ) -> Issue:
        """Open an item labelled `project` and `labels`, created by `reporter`, with Beads `fields` in the same call.

        `fields` are `type`, `priority`, `metadata` (a JSON object of text values) and `acceptance` (ADR 0178); a
        field Beads has no flag for is refused, never dropped.

        Raises:
            HeinzelError: For a label or field Beads cannot take.
        """
        tags = list(dict.fromkeys([project, *labels]))
        for label in tags:
            if not _LABEL.fullmatch(label):
                msg = f"{label!r} cannot be a label."
                raise HeinzelError(msg)
        if unknown := sorted(set(fields or {}) - set(FIELDS)):
            msg = f"Beads takes no field {', '.join(unknown)}; it takes {', '.join(FIELDS)}."
            raise HeinzelError(msg)
        head = ["create", flag("--title", title), "--body-file", "-", flag("--labels", ",".join(tags))]
        args = [*head, *create_flags(fields or {}), "--json", flag("--actor", reporter)]
        return self._issue(self._call(self._beads.row, args, body or title))

    def claim(self, key: str, actor: str) -> Issue:
        """Beads' atomic claim: assigned to `actor` and in progress, or refused if another actor holds it."""
        return self._write(key, actor, ["update", key, "--claim"])

    def transition(self, key: str, state: str, actor: str, note: str | None = None) -> Issue:
        """Set the Beads status `state`, appending `note` to the item's notes if given."""
        if not _LABEL.fullmatch(state):
            msg = f"{state!r} is not a Beads status."
            raise HeinzelError(msg)
        notes = [flag("--append-notes", note)] if note else []
        return self._write(key, actor, ["update", key, "--status", state, *notes])

    def note(self, key: str, text: str, actor: str) -> Issue:
        """Append `text` to the item's notes."""
        return self._write(key, actor, ["update", key, flag("--append-notes", text)])

    def attach(self, key: str, name: str, data: bytes, media_type: str, actor: str) -> FileRef:
        """Save the file next to the database, privately, and name it in the item's notes."""
        self._known(key)
        try:
            path = self._beads.save_attachment(key, Attachment(name=name, content=data))
        except (TrackerError, ValidationError) as error:
            raise HeinzelError(str(error)) from None
        self._write(key, actor, ["update", key, flag("--append-notes", f"{ATTACHMENT_NOTE}{path}")])
        return FileRef(name=Path(path).name, media_type=media_type, size=len(data), ref=path)

    def close(self, key: str, actor: str, reason: str) -> Issue:
        """Close the item, saying why."""
        return self._write(key, actor, ["close", key, flag("--reason", reason)])

    def _known(self, key: str) -> None:
        """Only an item with the Issues label is ever changed; other work in the same database is never touched.

        Raises:
            HeinzelError: If the id is malformed, unknown or names other work in the same database.
        """
        if not _ID.fullmatch(key):
            msg = f"{key!r} is not a Beads item id."
            raise HeinzelError(msg)
        rows = self._call(self._beads.rows, ["show", key, "--json"])
        if not any(self._beads.label in row.labels for row in rows):
            msg = f"There is no item {key}."
            raise HeinzelError(msg)

    def _write(self, key: str, actor: str, args: builtins.list[str]) -> Issue:
        self._known(key)
        return self._issue(self._call(self._beads.row, [*args, "--json", flag("--actor", actor)]))

    def _call[T](self, run: Callable[..., T], *args: object) -> T:
        try:
            return run(*args)
        except TrackerError as error:
            raise HeinzelError(str(error)) from None

    def _issue(self, row: _Row) -> Issue:
        return Issue(
            key=row.id,
            title=row.title,
            url=f"beads:{row.id}",
            state=row.status,
            updated_at=row.updated_at,
            assignee=row.assignee or None,
            labels=row.labels,
            created_at=row.created_at,
            closed_at=row.closed_at,
            reporter=row.created_by or None,
            attachments=self._files(row.notes),
        )

    def _files(self, notes: str) -> builtins.list[FileRef]:
        files: builtins.list[FileRef] = []
        for ref in attachment_refs(notes):
            media_type = mimetypes.guess_type(ref)[0] or "application/octet-stream"
            try:
                size = (self._beads.folder / ref).stat().st_size
            except (OSError, TrackerError):
                size = 0
            files.append(FileRef(name=Path(ref).name, media_type=media_type, size=size, ref=ref))
        return files
