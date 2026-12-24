"""The tracker as this computer knows it: sm's export, or the tracker itself, and what is still on its way there."""

import secrets
import string
import threading
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from heinzel_issues._beads import BeadsTracker, attachment_refs
from heinzel_issues._board import Files, Picture
from heinzel_issues._contract import TrackerError
from heinzel_issues._export import FLOW_FILE, OLD, Export, Flow, read_export, read_flow
from heinzel_issues._outbox import Carrier, Laid, Outbox, Write, lay_over
from heinzel_issues._previews import is_picture, shown

ASK_LIMIT = 20
"""Seconds the tracker itself may take to list everything, when sm's export is missing or old."""
ASKED_AGAIN = timedelta(seconds=60)
"""How long its answer, or its silence, stands before it is asked again."""
PATIENCE = 2.5
"""Seconds a person waits for a write at most; then it goes on without them and the board says so."""
BEYOND_WORK = frozenset({"main", "candidate", "released"})
"""Stations that stay true however old the flow is."""
_LETTERS = string.ascii_lowercase + string.digits


class Copy:
    """One tracker folder: read from what is already on this computer, written through the outbox."""

    def __init__(self, tracker: BeadsTracker, export: Path | None, state: Path, now: Callable[[], datetime]) -> None:
        """Read and start nothing yet."""
        self.tracker, self._named, self._now = tracker, export, now
        self.outbox = Outbox(state, tracker.folder)
        self.carrier = Carrier(self.outbox, tracker.carry, now)
        self._guard = threading.Lock()
        self._read: tuple[tuple[object, ...], Export, Flow | None] | None = None
        self._asked_at: datetime | None = None
        self._answer: Export | None = None
        self._silence = ""
        self._prefix = ""

    def export(self) -> tuple[Export | None, Flow | None]:
        """What sm wrote, read again only when one of its files changed."""
        with self._guard:
            if self._read and self._read[0] == _state_of(self._read[1]):
                return self._read[1], self._read[2]
            found = read_export(self.tracker.folder, self._named)
            if found is None:
                self._read = None
                return None, None
            state, flow = _state_of(found), read_flow(found)
            self._read = state, found, flow
            return found, flow

    def read(self) -> tuple[Export, Flow | None]:
        """Every item: from the export while it is fresh, else from the tracker, else from the old export.

        Raises:
            TrackerError: If there is no export and the tracker does not answer.
        """
        now = self._now()
        export, flow = self.export()
        if export and export.age(now) <= OLD:
            return export, flow
        try:
            asked = self._ask(now)
        except TrackerError:
            if export is None:
                raise
            return export, flow
        if export and export.taken_at > asked.taken_at:
            return export, flow
        return asked, _settled(flow, now) if flow else None

    def _ask(self, now: datetime) -> Export:
        """The tracker's own answer, at most a minute old; while it is silent, the last one it gave."""
        with self._guard:
            if self._asked_at is None or now - self._asked_at > ASKED_AGAIN:
                self._asked_at = now
                try:
                    rows, ready = self.tracker.everything(ASK_LIMIT)
                    self._answer, self._silence = Export(path=None, taken_at=now, rows=rows, ready=ready), ""
                except TrackerError as error:
                    self._silence = str(error)
            if self._answer is None:
                raise TrackerError(self._silence)
            return self._answer

    def laid_over(self, export: Export) -> tuple[list[dict[str, Any]], dict[str, list[Laid]]]:
        """The items with everything on them that the tracker is still to get, which goes on its way now."""
        self.outbox.tidy(export.taken_at, self._now())
        if self.outbox.waits:
            self.carrier.wake()
        return lay_over(export.rows, self.outbox.all(), export.taken_at)

    def item(self, key: str) -> Mapping[str, Any]:
        """One item as the board shows it.

        Raises:
            TrackerError: If there is none.
        """
        rows, _ = self.laid_over(self.read()[0])
        for row in rows:
            if row.get("id") == key:
                return row
        msg = f"There is no item {key}."
        raise TrackerError(msg)

    def new_key(self) -> str:
        """An id for a new report, of the kind the tracker makes itself.

        Raises:
            TrackerError: If the tracker does not say how its ids begin.
        """
        self._prefix = self._prefix or self.tracker.prefix()
        return f"{self._prefix}-{''.join(secrets.choice(_LETTERS) for _ in range(5))}"

    def write(self, write: Write, patience: float = PATIENCE) -> Write:
        """Keep `write` and give the tracker a moment to take it; how it stands then.

        Raises:
            TrackerError: If the tracker refused it within that moment; then nothing of it is kept.
        """
        name, result = self.carrier.ask(write, patience)
        if result.state == "failed":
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
        paths = [(folder / ref).resolve() for ref in attachment_refs(notes if isinstance(notes, str) else "")]
        return [path for path in paths if path.is_relative_to(home)]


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
    if now - flow.as_of <= OLD:
        return flow
    return Flow(flow.as_of, {key: item for key, item in flow.items.items() if item.get("station") in BEYOND_WORK})
