"""What was asked for and the tracker does not have yet: kept on this computer, written one at a time, never twice.

The tracker of a team can be held for a minute or two, while its copy is synced. A write therefore goes into this outbox
first, as a file of its own, and a worker carries it to the tracker. The person who asked waits for a moment only and
then goes on. A file is changed by one process at a time, so the app and the background service can both carry.

Only a reason the tracker itself gives is a refusal. When it ends without one, nobody knows whether it has the write:
the write stays, and the next try looks first. A write that cannot be carried at all is set aside with its reason, so
the ones behind it go on; it is never thrown away before the person said so. Once they did, it is not written again.

A new report gets its id here. The tracker refuses a second one with the same id, so a write that was cut off in the
middle can be tried again: either it is there already or it is made now. Every other write looks first.
"""

import contextlib
import fcntl
import hashlib
import json
import os
import secrets
import tempfile
import threading
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, NamedTuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from heinzel_issues._contract import TrackerError
from heinzel_issues._rows import details, labels_of, opened_again, text_of
from heinzel_issues._words import NEXT, NEXT_AT, NOT_PLANNED, REOPENED

type What = Literal["create", "note", "first", "drop", "reopen"]
type State = Literal["waiting", "trying", "done", "failed"]

PAUSES = (1.0, 2.0, 5.0, 10.0, 20.0)
"""Seconds between two tries while the tracker is held; the last one repeats."""
KEPT = timedelta(days=1)
"""How long a finished write is kept at least: every copy of the tracker that is shown anywhere has it by then."""
KEPT_MOST = timedelta(days=30)
"""How long it is kept when sm's export does not get newer than it."""
LOST = 5
"""How often the tracker may end without an answer before a write is given up."""
UNSAVED = "the report itself could not be saved"
"""Why something added to a new report was not tried: the tracker had refused the report."""

WHOSE = "tracker"
"""The file beside the writes that says which tracker they are for: the project's id, and the folder it lay in."""
PREFIX = "prefix"
"""The file beside the writes that says how the ids of that tracker begin."""
type Place = Literal["here", "gone", "another"]
"""Whether the tracker the writes are for lies in its folder now, nothing does, or another one."""


class HeldError(TrackerError):
    """The tracker is in use or did not answer: normal, the same write is tried again later."""


class LostError(TrackerError):
    """The tracker ended without an answer one can read: it may have the write, or not."""


class _PutAwayError(Exception):
    """The write in hand was put away, so it is not handed to the tracker."""


class Write(BaseModel):
    """One change the tracker is to get."""

    model_config = ConfigDict(extra="ignore")

    key: str = Field(description="The id of the item in the tracker.")
    what: What
    at: AwareDatetime = Field(description="When it was asked for.")
    actor: str = Field(description="Whom the tracker records for it.")
    title: str = ""
    text: str = Field(default="", description="The body of a new report, or the note.")
    notes: str = Field(default="", description="The notes a new report begins with: its files.")
    labels: list[str] = Field(default_factory=list[str])
    fields: dict[str, str] = Field(default_factory=dict[str, str])
    state: State = "waiting"
    tries: int = 0
    lost: int = Field(default=0, description="How often its outcome got lost; 0 again once the outcome is known.")
    only_for: str = Field(default="", description="Only if this principal wrote the item; empty for the owner.")
    seen: int = Field(default=0, description="How often the note stood there before the first try.")
    problem: str | None = Field(default=None, description="Why the tracker refused it.")
    ended_at: AwareDatetime | None = None
    row: dict[str, Any] | None = Field(default=None, description="The item as the tracker confirmed it.")


class Turn(NamedTuple):
    """What the one who carries a write has to do with the outbox."""

    remember: Callable[[], None]
    """Call it right before the tracker is changed: from then on the outcome may be unknown."""
    lock: int = -1
    """The open lock. A program that is given it keeps everybody else waiting, even when this process ends first."""


type Perform = Callable[[Write, Turn], dict[str, Any]]
"""Carry one write to the tracker and return the item as it is then."""


class Outbox:
    """The files of one tracker's writes, oldest first."""

    def __init__(self, state: Path, tracker: Path) -> None:
        """Below `state`, apart for every tracker folder, so none is ever written into another one."""
        name = hashlib.sha256(str(tracker.expanduser().resolve()).encode()).hexdigest()[:16]
        self.folder, self._tracker = state / "issues" / "outbox" / name, tracker.expanduser()

    def add(self, write: Write) -> str:
        """Keep `write`; its name. It is on the disk when this returns.

        Raises:
            TrackerError: If it cannot be kept here either, or would wait among those for another tracker.
        """
        name = f"{time.time_ns():020d}-{secrets.token_hex(3)}"
        try:
            self.own()
            self._write(name, write)
        except OSError as error:
            raise _not_kept(error) from None
        if self.get(name) is None:
            self.forget(name)
            raise TrackerError(
                "This could not be kept on this computer: it has characters that cannot be written down."
            )
        return name

    @property
    def place(self) -> Place:
        """What lies now in the folder of the tracker these writes are for."""
        now = project_of(self._tracker)
        if (project := self._project()) and project != now:
            return "another" if now else "gone"
        return "here" if (self._tracker / ".beads").is_dir() else "gone"

    @property
    def left(self) -> list[tuple[str, Write]]:
        """What the tracker does not have, by name: it waits, or was refused."""
        return [(name, write) for name, write in self.all() if write.state != "done"]

    def _project(self) -> str:
        """The id of the project these writes are for; empty while nobody said it."""
        try:
            return str(json.loads((self.folder / WHOSE).read_text(encoding="utf-8"))[0] or "")
        except (OSError, ValueError, TypeError, LookupError):
            return ""

    def own(self) -> None:
        """Write down which tracker the writes here are for: the one in the folder, once nothing waits for another.

        Raises:
            TrackerError: If something does.
            OSError: If it cannot be written down.
        """
        project, place = project_of(self._tracker), self.place
        if place == "another":
            if left := len(self.left):
                msg = f"{left} {'change is' if left == 1 else 'changes are'} still kept for the tracker that was in "
                msg += f"{self._tracker}; another tracker lies there now. "
                msg += "The Issues page shows what waits, and what you can do."
                raise TrackerError(msg)
            for name, write in self.all():
                if write.state == "done":  # never one that somebody else adds in this moment
                    self.forget(name)
            (self.folder / PREFIX).unlink(missing_ok=True)
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        whose, said = self.folder / WHOSE, json.dumps([project, str(self._tracker)])
        # A folder that is gone says no id: the one it had stays, or nobody could tell later where it was moved to.
        if not whose.is_file() or (project and whose.read_text(encoding="utf-8") != said):
            whose.write_text(said, encoding="utf-8")

    def moves_to(self, tracker: Path) -> bool:
        """Whether these writes are for `tracker`, whose folder was moved since."""
        return _is_moved(self.folder, tracker)

    def take_along(self) -> None:
        """Take over what was kept for this tracker before its folder was moved here."""
        try:
            self.own()
        except (OSError, TrackerError):
            return  # what waits here for another tracker must not get mixed with it
        for whose in self.folder.parent.glob(f"*/{WHOSE}"):
            if whose.parent != self.folder and _is_moved(whose.parent, self._tracker):
                for path in sorted(whose.parent.glob("*.json")):  # a report before the notes to it
                    with contextlib.suppress(OSError), _locked(whose.parent):  # another process was faster
                        path.rename(self.folder / path.name)

    def all(self) -> list[tuple[str, Write]]:
        """Every write with its name, oldest first; a file that cannot be read is left alone."""
        try:
            paths = sorted(self.folder.glob("*.json"))
        except OSError:
            return []
        return [(path.stem, write) for path in paths if (write := self.get(path.stem))]

    def get(self, name: str) -> Write | None:
        """One write, or None when it is gone or cannot be read."""
        try:
            return Write.model_validate_json((self.folder / f"{name}.json").read_bytes())
        except (OSError, ValidationError):
            return None

    def forget(self, name: str) -> None:
        """Remove a write that is done with; whoever has it in hand does not bring it back."""
        with contextlib.suppress(OSError), _locked(self.folder):
            (self.folder / f"{name}.json").unlink()

    def with_it(self, name: str) -> list[str]:
        """The write `name` and, for a new report that was refused, what was refused only because of that."""
        found = self.all()
        key = next((write.key for each, write in found if each == name and write.what == "create"), None)
        along = _with_their_report(found)
        return [name, *(each for each, write in found if each in along and write.key == key)]

    def again(self, name: str) -> bool:
        """Put a refused write back in line; whether there was one.

        Raises:
            TrackerError: If that cannot be written down here.
        """
        write = self.get(name)
        if write is None or write.state != "failed":
            return False
        try:
            return self._rewrite(
                name, write.model_copy(update={"state": "waiting", "problem": None, "ended_at": None, "lost": 0})
            )
        except OSError as error:
            raise _not_kept(error) from None

    @property
    def waits(self) -> bool:
        """Whether anything still has to reach the tracker."""
        return any(write.state in {"waiting", "trying"} for _, write in self.all())

    def flush(self, perform: Perform, now: Callable[[], datetime]) -> bool:
        """Carry everything that waits, one at a time and in order; False when some of it has to wait longer."""
        if not self.waits:
            return True
        with self._alone() as lock:
            if lock is None:
                return False
            for name, _ in self.all():
                write = self.get(name)  # it may have been put away since
                if write and write.state in {"waiting", "trying"} and not self._carry(name, write, perform, now, lock):
                    return False
        return True

    def _carry(self, name: str, write: Write, perform: Perform, now: Callable[[], datetime], lock: int) -> bool:
        def remember() -> None:
            write.state, write.tries = "trying", write.tries + 1
            if not self._rewrite(name, write):
                raise _PutAwayError

        if any(
            other.key == write.key and other.what == "create" and other.state == "failed" for _, other in self.all()
        ):
            self._end(name, write, now, problem=UNSAVED)
            return True
        try:
            row = perform(write, Turn(remember, lock))
        except _PutAwayError:
            return True
        except HeldError:
            return False
        except LostError as error:
            write.lost += 1
            if write.lost <= LOST:
                self._rewrite(name, write)
                return False
            problem = str(error)
        except TrackerError as error:
            write.lost, problem = 0, str(error)
        except OSError:
            raise  # this computer cannot write it down: everything waits
        except Exception as error:  # noqa: BLE001 - one write must never keep the others from the tracker
            write.lost, problem = max(write.lost, 1), f"It cannot be handed to the tracker: {str(error)[:200]}"
        else:
            write.lost = 0
            self._end(name, write, now, row=row)
            return True
        self._end(name, write, now, problem=problem)
        return True

    def _end(
        self,
        name: str,
        write: Write,
        now: Callable[[], datetime],
        *,
        row: dict[str, Any] | None = None,
        problem: str | None = None,
    ) -> None:
        write.state, write.ended_at = "failed" if problem else "done", now()
        write.row, write.problem = row, problem
        self._rewrite(name, write)

    def tidy(self, taken_at: datetime | None, now: datetime) -> None:
        """Forget what the tracker has for long: a day at least, and as long as an export of `taken_at` lacks it.

        What the tracker refused stays until the person tries it again or puts it away: its words are nowhere else.
        """
        for name, write in self.all():
            if write.state != "done" or write.ended_at is None:
                continue
            age, is_lacking = now - write.ended_at, taken_at is not None and write.ended_at >= taken_at
            if age > KEPT_MOST or (age > KEPT and not is_lacking):
                self.forget(name)

    def _rewrite(self, name: str, write: Write) -> bool:
        """Write down anew how a write stands, unless it was put away; whether it is still there."""
        with _locked(self.folder):
            if not (self.folder / f"{name}.json").exists():
                return False
            self._write(name, write)
        return True

    def _write(self, name: str, write: Write) -> None:
        descriptor, temporary = tempfile.mkstemp(dir=self.folder, prefix=".")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                json.dump(write.model_dump(mode="json"), file)
                file.flush()
                os.fsync(file.fileno())
            Path(temporary).replace(self.folder / f"{name}.json")
        except OSError:
            Path(temporary).unlink(missing_ok=True)
            raise

    @contextlib.contextmanager
    def _alone(self) -> Generator[int | None]:
        """One carrier at a time on this computer.

        Yields:
            The open lock, or None while another one carries.
        """
        descriptor = os.open(self.folder / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                yield None
                return
            yield descriptor
        finally:
            os.close(descriptor)


@contextlib.contextmanager
def _locked(folder: Path) -> Generator[None]:
    """Nobody else removes or rewrites a write in `folder` meanwhile; held for a moment only, never while carrying."""
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def project_of(tracker: Path) -> str:
    """The id Beads gave the database in the folder `tracker`; it stays when that is moved. Empty without one."""
    try:
        said = json.loads((tracker.expanduser() / ".beads" / "metadata.json").read_text(encoding="utf-8"))
        return str(said.get("project_id") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _is_moved(kept: Path, tracker: Path) -> bool:
    """Whether the writes in the folder `kept` are for `tracker`, which does not lie any more where it did.

    There may be nothing now, another tracker, or a link to where it is.
    """
    try:
        project, folder = json.loads((kept / WHOSE).read_text(encoding="utf-8"))
        if not project or project != project_of(tracker):
            return False
        return project_of(Path(folder)) != project or Path(folder).resolve() == tracker.expanduser().resolve()
    except (OSError, ValueError, TypeError):
        return False


def _not_kept(error: OSError) -> TrackerError:
    return TrackerError(f"This could not be kept on this computer: {error.strerror}.")


class Carrier:
    """The worker that empties an outbox beside the requests; it runs only while something waits."""

    def __init__(
        self, outbox: Outbox, perform: Perform, now: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        """Start nothing yet."""
        self.outbox = outbox
        self._perform, self._now = perform, now
        self._guard, self._called = threading.Lock(), threading.Event()
        self._thread: threading.Thread | None = None

    def wake(self) -> None:
        """Carry what waits now, in a thread of its own."""
        self._called.set()
        with self._guard:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="issues-outbox", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        failures = 0
        while True:
            self._called.clear()
            try:
                is_empty = self.outbox.flush(self._perform, self._now)
            except OSError:
                is_empty = False  # the disk is full or away: what waits stays where it is
            if is_empty:
                with self._guard:
                    if not self._called.is_set():
                        self._thread = None
                        return
                continue
            self._called.wait(PAUSES[min(failures, len(PAUSES) - 1)])
            failures += 1

    def ask(self, write: Write, patience: float) -> tuple[str, Write]:
        """Keep `write`, start carrying it and wait at most `patience` seconds for the tracker's answer."""
        name = self.outbox.add(write)
        self.wake()
        return name, self.result(name, patience) or write

    def result(self, name: str, patience: float) -> Write | None:
        """A write as it stands once it ended, or after `patience` seconds."""
        until = time.monotonic() + patience
        while True:
            found = self.outbox.get(name)
            if found is None or found.state in {"done", "failed"} or time.monotonic() >= until:
                return found
            time.sleep(0.03)

    def settle(self, patience: float) -> bool:
        """Carry what waits and give it at most `patience` seconds; whether nothing waits any more."""
        if self.outbox.waits:
            self.wake()
        until = time.monotonic() + patience
        while self.outbox.waits:
            if time.monotonic() >= until:
                return False
            time.sleep(0.1)
        return True


class Laid(NamedTuple):
    """What the board has to say about one write of an item."""

    name: str
    what: What
    state: State
    problem: str | None = None
    actor: str = ""
    text: str = ""
    """The words of a refused note."""


def _with_their_report(writes: Sequence[tuple[str, Write]]) -> frozenset[str]:
    """The names of what was refused only because the new report it belongs to was: it goes wherever that goes."""
    refused = {write.key for _, write in writes if write.what == "create" and write.state == "failed"}
    return frozenset(name for name, write in writes if write.problem == UNSAVED and write.key in refused)


def on_their_own(writes: Sequence[tuple[str, Write]]) -> list[Write]:
    """The writes without those that only wait for a refused report; for a person these are one with it."""
    along = _with_their_report(writes)
    return [write for name, write in writes if name not in along]


MISSING = "missing"
"""The status an item is shown with that only a refused change names: the tracker has none like it."""


def lay_over(
    rows: Sequence[Mapping[str, Any]], writes: Sequence[tuple[str, Write]], taken_at: datetime
) -> tuple[list[dict[str, Any]], dict[str, list[Laid]]]:
    """The items as they will be once everything that waits is written, and what the board says about these writes.

    A refused write changes nothing, so the item is shown as it was, with the reason. What exists nowhere else stays
    visible: a refused new report with everything added to it, and a note to an item that the tracker does not have.
    """
    along = _with_their_report(writes)
    found: dict[str, dict[str, Any]] = {str(row.get("id")): dict(row) for row in rows}
    laid: dict[str, list[Laid]] = {}
    written = [(name, write) for name, write in writes if write.state == "done" and write.ended_at is not None]
    for name, write in sorted(written, key=lambda pair: pair[1].ended_at or taken_at):
        if write.ended_at is None or write.ended_at < taken_at:
            continue
        known = found.get(write.key, {})
        after = changed(known, write) if write.row is None else write.row
        found[write.key] = {**{key: known[key] for key in _APART if key in known}, **after}
        laid.setdefault(write.key, []).append(Laid(name, write.what, write.state, actor=write.actor))
    for name, write in writes:
        if write.state == "done":
            continue
        before = found.get(write.key)
        if write.what == "create" or (before is not None and (write.state != "failed" or name in along)):
            found[write.key] = changed(before or {}, write)
        elif before is None and write.state == "failed":
            at = write.at.isoformat()
            found[write.key] = {
                "id": write.key,
                "title": write.key,
                "status": MISSING,
                "created_at": at,
                "updated_at": at,
                "created_by": write.actor,
            }
        if write.key in found and name not in along:
            text = write.text if write.what == "note" and write.state == "failed" else ""
            laid.setdefault(write.key, []).append(Laid(name, write.what, write.state, write.problem, write.actor, text))
    return list(found.values()), laid


_APART = ("dependencies", "comments", "parent")
"""What the tracker's answer to a write may leave out, so it is kept from before."""


def changed(row: Mapping[str, Any], write: Write) -> dict[str, Any]:
    """`row` as `write` makes it."""
    at = write.at.isoformat()
    after = {**row, "updated_at": at}
    metadata = details(row)
    labels = [label for label in labels_of(row) if label != NEXT]
    match write.what:
        case "create":
            return {
                "id": write.key,
                "title": write.title,
                "description": write.text,
                "notes": write.notes,
                "status": "open",
                "priority": int(write.fields.get("priority") or 2),
                "issue_type": write.fields.get("type") or "task",
                "labels": write.labels,
                "metadata": json.loads(write.fields.get("metadata") or "{}"),
                "created_at": at,
                "created_by": write.actor,
                "updated_at": at,
            }
        case "note":
            notes = text_of(row, "notes")
            after["notes"] = f"{notes}\n{write.text}" if notes else write.text
        case "first":
            after |= {"priority": 1, "labels": [*labels, NEXT], "metadata": {**metadata, NEXT_AT: at}}
        case "drop":
            after |= {"status": "closed", "closed_at": at, "close_reason": NOT_PLANNED}
        case "reopen":
            metadata = {**metadata, REOPENED: opened_again(row, write.at, write.actor)}
            after |= {"status": "open", "closed_at": None, "close_reason": "", "metadata": metadata}
    return after
