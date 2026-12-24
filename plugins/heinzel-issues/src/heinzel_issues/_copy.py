"""The tracker as this computer knows it: sm's export, or the tracker itself, and what is still on its way there."""

import contextlib
import secrets
import string
import threading
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from heinzel_issues._beads import TIMEOUT, UNNAMED, BeadsTracker, attachment_refs, is_id
from heinzel_issues._board import Files, Picture
from heinzel_issues._contract import TrackerError
from heinzel_issues._export import FLOW_FILE, OLD, Export, Flow, is_ahead, read_export, read_flow
from heinzel_issues._outbox import PREFIX, Carrier, HeldError, Laid, Outbox, Turn, Write, lay_over, project_of
from heinzel_issues._previews import is_picture, shown

ASK_LIMIT = 20
"""Seconds the tracker itself may take to list everything, when sm's export is missing or old."""
ASKED_AGAIN = timedelta(seconds=60)
"""How long its answer, or its silence, stands before it is asked again."""
LOOK_LIMIT = 5
"""Seconds the tracker may take to show one item or a list; then what is known here has to do."""
PATIENCE = 2.5
"""Seconds a person waits for a write at most; then it goes on without them and the board says so."""
SHIPPED = frozenset({"candidate", "released"})
"""Stations that stay true however old the flow is: what is in a version stays in it."""
_EVER = datetime.min.replace(tzinfo=UTC)
ENDED = frozenset({"done", "failed"})
_LETTERS = string.ascii_lowercase + string.digits


class Copy:
    """One tracker folder: read from what is already on this computer, written through the outbox."""

    def __init__(self, tracker: BeadsTracker, export: Path | None, state: Path, now: Callable[[], datetime]) -> None:
        """Read and start nothing yet."""
        self.tracker, self._named, self._now = tracker, export, now
        self._folder = tracker.folder
        self.outbox = Outbox(state, self._folder)
        self.carrier = Carrier(self.outbox, self._carry, now)
        self._guard = threading.Lock()
        self._read: tuple[tuple[object, ...], Export, Flow | None] | None = None
        self._asking: threading.Thread | None = None
        self._asked_at: datetime | None = None
        self._answer: Export | None = None
        self._silence = ""
        self._prefix = ""
        self._project = project_of(self._folder)

    def _forget_another(self) -> None:
        """Drop what a tracker said that lay in this folder before the one that does now."""
        if (project := project_of(self._folder)) and project != self._project:
            self._project, self._prefix, self._answer, self._asked_at = project, "", None, None

    def _carry(self, write: Write, turn: Turn) -> dict[str, Any]:
        """Hand `write` over, but only to the tracker it is for.

        Raises:
            HeldError: If that is not in its folder now.
        """
        if self.outbox.place != "here":
            raise HeldError("The tracker it is for is not in its folder at the moment.")
        return self.tracker.carry(write, turn)

    def export(self) -> tuple[Export | None, Flow | None]:
        """What sm wrote, read again only when one of its files changed; what claims to be from later is left out.

        Of a flow that is old it is only what cannot have changed since.
        """
        now = self._now()
        with self._guard:
            if self._read is None or self._read[0] != _state_of(self._read[1]):
                found = read_export(self.tracker.folder, self._named)
                self._read = (_state_of(found), found, read_flow(found)) if found else None
            if self._read is None:
                return None, None
            _, export, flow = self._read
        return None if is_ahead(export.taken_at, now) else export, _settled(flow, now) if flow else None

    def known(self) -> Export | None:
        """What this computer knows without asking the tracker: sm's export or the last answer, whichever is newer."""
        self._forget_another()
        found = [copy for copy in (self.export()[0], self._answer) if copy]
        return max(found, key=lambda copy: copy.taken_at, default=None)

    def read(self, patience: float = PATIENCE, *, again: bool = False) -> tuple[Export, Flow | None]:
        """Every item, with what sm says beside it: from the export while it is fresh, else from the tracker.

        The tracker's answer stands for a minute, unless it is to be asked `again`. Nobody waits longer than `patience`
        for it while there is something to show; it is there the next time then.

        Raises:
            TrackerError: If there is no export and the tracker does not answer.
        """
        export, flow = self.export()
        if export is None or export.age(self._now()) > OLD:
            self._ask(patience if self.known() else ASK_LIMIT * 2, again=again)
        found = self.known()
        if found is None:
            raise TrackerError(self._silence or "The tracker did not answer yet.")
        return found, flow

    def _ask(self, patience: float, *, again: bool) -> None:
        """Have the tracker say everything, beside the requests and only once at a time; wait `patience` for it."""
        now = self._now()
        with self._guard:
            is_due = again or self._asked_at is None or now - self._asked_at > ASKED_AGAIN
            if is_due and (self._asking is None or not self._asking.is_alive()):
                self._asked_at = now
                self._asking = threading.Thread(target=self._question, args=(now,), name="issues-copy", daemon=True)
                self._asking.start()
            asking = self._asking
        if asking:
            asking.join(patience)

    def _question(self, now: datetime) -> None:
        try:
            rows, ready = self.tracker.everything(ASK_LIMIT)
        except TrackerError as error:
            self._silence = str(error)
            return
        self._answer, self._silence = Export(path=None, taken_at=now, rows=rows, ready=ready), ""
        if not self._told():
            self.learn()

    def laid_over(self, export: Export) -> tuple[list[dict[str, Any]], dict[str, list[Laid]]]:
        """The items with everything on them that the tracker is still to get, which goes on its way now.

        What waits for another tracker that was in the same folder is not on them.
        """
        if self.outbox.place == "another":
            return [dict(row) for row in export.rows], {}
        kept, _ = self.export()
        self.outbox.tidy(kept.taken_at if kept else None, self._now())
        if self.outbox.waits:
            self.carrier.wake()
        return lay_over(export.rows, self.outbox.all(), export.taken_at)

    def item(self, key: str) -> Mapping[str, Any] | None:
        """One item as this computer knows it; None when it does not know it. The tracker is not asked."""
        found = self.known() or Export(path=None, taken_at=self._now(), rows=[], ready=None)
        return _named(self.laid_over(found)[0], self.names(key))

    def look(self, key: str) -> tuple[Mapping[str, Any], Sequence[Laid]] | None:
        """One item as the tracker has it now, else as it is known here, with what waits and what is said about that.

        Raises:
            TrackerError: If the tracker does not say, and nothing here knows it.
        """
        names, now, silence = self.names(key), self._now(), None
        found = Export(path=None, taken_at=now, rows=[], ready=None)
        try:
            row = self.tracker.look(names[-1], LOOK_LIMIT)
            found.rows.extend([row] if row else [])
        except TrackerError as error:
            silence, found = error, self.known() or found
        rows, laid = self.laid_over(found)
        item = _named(rows, names)
        if item is None and silence:
            raise silence
        return (item, laid.get(str(item.get("id")), ())) if item else None

    def sent(self, key: str) -> Mapping[str, Any] | None:
        """One item as the outbox alone knows it: what was asked for here lately, in the tracker already or not."""
        rows, _ = lay_over([], self.outbox.all(), _EVER)
        return _named(rows, self.names(key))

    def new_key(self) -> str:
        """An id for a new report, of the kind the tracker makes itself; it asks nobody.

        While nothing here says how the ids of this tracker begin, it is a name the tracker replaces when it gets it.
        """
        letters = "".join(secrets.choice(_LETTERS) for _ in range(5))
        begins = self._begins()
        return f"{begins}-{letters}" if begins else f"{UNNAMED}{letters}"

    def _begins(self) -> str:
        """How the ids of this tracker begin: as it said itself, else as most of its items do; empty if unknown."""
        known = self.known()
        return self._told() or (_prefix_of(known.rows) if known else "")

    def _told(self) -> str:
        """How the tracker itself said that its ids begin, or showed by taking a new one."""
        self._forget_another()
        if self.outbox.place == "another":
            return self._prefix  # what is written down here is about the one before
        if not self._prefix:
            with contextlib.suppress(OSError, ValueError):
                kept = (self.outbox.folder / PREFIX).read_text(encoding="utf-8").strip()
                self._prefix = kept if is_id(kept) else ""
        if not self._prefix:
            tried = [write for _, write in self.outbox.all() if write.what == "create" and write.state in ENDED]
            taken = [write for write in tried if not write.key.startswith(UNNAMED) and not _is_mismatch(write)]
            self.learn(_prefix_of([{"id": write.key} for write in taken]), asks=False)
        return self._prefix

    def learn(self, prefix: str = "", limit: float = TIMEOUT, *, asks: bool = True) -> None:
        """Remember how the ids begin, across restarts; without `prefix` the tracker is asked for `limit` seconds."""
        if not prefix and asks:
            with contextlib.suppress(TrackerError):
                prefix = self.tracker.prefix(limit)
        if not prefix or prefix == self._prefix:
            return
        self._prefix = prefix
        with contextlib.suppress(OSError, TrackerError):  # it is asked again
            self.outbox.own()
            (self.outbox.folder / PREFIX).write_text(prefix, encoding="utf-8")

    def prepare(self) -> None:
        """Ask how the ids begin unless the tracker has said so, before anybody has to wait for it."""
        if not self._told():
            self.learn(limit=LOOK_LIMIT)

    def names(self, key: str) -> tuple[str, ...]:
        """The id `key`, and the one the tracker gave the report since, if it had none here at first."""
        begins = self._begins() if key.startswith(UNNAMED) else ""
        return (key, f"{begins}-{key.removeprefix(UNNAMED)}") if begins else (key,)

    def write(self, write: Write, patience: float = PATIENCE) -> Write:
        """Keep `write` and give the tracker a moment to take it; how it stands then.

        Raises:
            TrackerError: If the tracker refused it within that moment; then nothing of it is kept.
        """
        first = write.key
        name, result = self.carrier.ask(write, patience)
        if first.startswith(UNNAMED) and not result.key.startswith(UNNAMED):
            self.learn(_prefix_of([{"id": result.key}]))
        if _is_mismatch(result):
            self.learn()  # most items begin otherwise than new ones do: the next one is right
        if result.state == "failed" and not result.lost:
            self.outbox.forget(name)
            raise TrackerError(result.problem or "The tracker did not take it.")
        return result

    def files(self, row: Mapping[str, Any], *, with_previews: bool) -> Files:
        """What was sent with an item: pictures, with their previews if asked for, and the names of other files."""
        pictures: list[Picture] = []
        others: list[str] = []
        for path in self.sent_with(row):
            if is_picture(path):
                pictures.append(Picture(name=path.name, data=(shown(path) or "") if with_previews else ""))
            else:
                others.append(path.name)
        return Files(pictures, others)

    def sent_with(self, row: Mapping[str, Any]) -> list[Path]:
        """The files an item's notes name, as far as they lie beside the database."""
        folder = self.tracker.folder
        home = (folder / ".beads" / "attachments").resolve()
        notes = row.get("notes")
        paths = [_resolved(folder / ref) for ref in attachment_refs(notes if isinstance(notes, str) else "")]
        return [path for path in paths if path and path.is_relative_to(home)]


def _resolved(path: Path) -> Path | None:
    """Where `path` leads; None for a name no file can have."""
    try:
        return path.resolve()
    except (OSError, ValueError, RuntimeError):
        return None


def _named(rows: Sequence[Mapping[str, Any]], names: Sequence[str]) -> Mapping[str, Any] | None:
    return next((row for row in rows if row.get("id") in names), None)


def _is_mismatch(write: Write) -> bool:
    """Whether the tracker refused a new report because its ids begin otherwise."""
    return "prefix mismatch" in (write.problem or "")


def _prefix_of(rows: Sequence[Mapping[str, Any]]) -> str:
    """How most ids begin, before the last `-`; empty when there are none."""
    begins = Counter(key.rpartition("-")[0] for row in rows if is_id(key := str(row.get("id"))))
    return next((prefix for prefix, _ in begins.most_common() if prefix), "")


def _state_of(export: Export) -> tuple[object, ...]:
    """What changes when sm writes either of its files."""
    if export.path is None:
        return ()
    found: list[object] = [export.path]
    for path in (export.path, export.path.with_name(FLOW_FILE)):
        try:
            state = path.stat()
        except OSError:
            found.append(None)
            continue
        found.append((state.st_mtime_ns, state.st_size, state.st_ino))
    return tuple(found)


def _settled(flow: Flow, now: datetime) -> Flow:
    """Of a flow that is old, only what cannot have changed since: where a finished change went."""
    if flow.is_fresh(now):
        return flow
    return Flow(flow.as_of, {key: item for key, item in flow.items.items() if item.get("station") in SHIPPED})
