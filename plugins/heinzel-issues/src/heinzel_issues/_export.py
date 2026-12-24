"""What sm keeps on this computer about the tracker and the work: `tracker.json` and `flow.json`, only ever read.

Both are whole files that sm replaces in one step, so a reader needs no lock and never waits for the tracker. The
file has the words of every item of the tracker: it stays on this computer, and only what an operation of Issues
answers leaves this module.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

FORMAT = 1
"""The only format of either file that Issues reads."""
OLD = timedelta(minutes=15)
"""From this age on the export is no longer trusted alone."""
AHEAD = timedelta(minutes=1)
"""How far ahead of the clock a time may be; what claims to be from later says nothing about now."""
MAX_BYTES = 64 * 1024 * 1024
TRACKER_FILE = "tracker.json"
FLOW_FILE = "flow.json"


@dataclass(frozen=True, slots=True)
class Export:
    """Every item of the tracker as sm last read it."""

    path: Path | None
    """Its file; None when the tracker itself was asked."""
    taken_at: datetime
    rows: list[dict[str, Any]]
    ready: list[str] | None

    def age(self, now: datetime) -> timedelta:
        """How long ago the tracker was read."""
        return max(timedelta(), now - self.taken_at)


@dataclass(frozen=True, slots=True)
class Flow:
    """Where each change stands, who works on it, and which version holds it, as sm recorded it."""

    as_of: datetime
    items: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    workers: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])

    def is_fresh(self, now: datetime) -> bool:
        """Whether it still says what goes on."""
        return now - self.as_of <= OLD and not is_ahead(self.as_of, now)


def is_ahead(at: datetime, now: datetime) -> bool:
    """Whether a time lies in the future, because a clock was set back."""
    return at - now > AHEAD


def state_folders() -> list[Path]:
    """The folders in which sm keeps its state on this computer, one per project."""
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "steuermaschine"
    try:
        return sorted(folder for folder in base.iterdir() if folder.is_dir())
    except OSError:
        return []


def moment(value: object) -> datetime | None:
    """An ISO 8601 time with its zone, or None for anything else."""
    if not isinstance(value, str):
        return None
    try:
        found = datetime.fromisoformat(value)
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=UTC)


def _document(path: Path) -> dict[str, Any] | None:
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        data = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    table = cast("dict[str, Any]", data)
    return table if table.get("format") == FORMAT else None


def _same(one: object, other: Path) -> bool:
    if not isinstance(one, str):
        return False
    try:
        return Path(one).expanduser().resolve() == other.expanduser().resolve()
    except OSError:
        return False


def read_export(folder: Path, named: Path | None = None) -> Export | None:
    """The export of the tracker in `folder`: the file `named`, else the one beside sm's state that is about it."""
    paths = [named.expanduser()] if named else [state / TRACKER_FILE for state in state_folders()]
    for path in paths:
        table = _document(path)
        if table is None or not (_same(table.get("tracker"), folder) or _same(table.get("tracker"), folder / ".beads")):
            continue
        taken_at, rows, ready = (
            moment(table.get("taken_at")),
            table.get("beads"),
            table.get("ready"),
        )
        if taken_at is None or not isinstance(rows, list):
            continue
        beads = [cast("dict[str, Any]", row) for row in cast("list[object]", rows) if isinstance(row, dict)]
        names = (
            [name for name in cast("list[object]", ready) if isinstance(name, str)] if isinstance(ready, list) else None
        )
        return Export(path=path, taken_at=taken_at, rows=beads, ready=names)
    return None


def read_flow(export: Export | None) -> Flow | None:
    """The flow beside the export; None when sm writes none or it cannot be read."""
    if export is None or export.path is None:
        return None
    table = _document(export.path.with_name(FLOW_FILE))
    as_of = moment(table.get("as_of")) if table else None
    if table is None or as_of is None:
        return None

    def rows(name: str) -> list[dict[str, Any]]:
        found = table.get(name)
        listed = cast("list[object]", found) if isinstance(found, list) else []
        return [cast("dict[str, Any]", row) for row in listed if isinstance(row, dict)]

    items = {row["bead"]: row for row in rows("items") if isinstance(row.get("bead"), str)}
    workers = {row["key"]: row for row in rows("workers") if isinstance(row.get("key"), str)}
    return Flow(as_of=as_of, items=items, workers=workers)
