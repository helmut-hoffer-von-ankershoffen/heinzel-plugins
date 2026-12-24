"""A made-up tracker and flow for documentation captures, in the shapes sm writes; no Beads database is touched.

Every title, name, version and time is invented. The clock and the running version are fixed, so a capture says the
same words on any day and with any newer Heinzel.
"""

import getpass
import json
import os
import runpy
import struct
import sys
import tempfile
import time
import zlib
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from heinzel_issues import _service

os.environ["TZ"] = "UTC"  # a note carries the clock of its computer; every capture reads it the same
time.tzset()

NOW = datetime(2026, 11, 8, 10, 0, tzinfo=UTC)
HOUR, DAY = 60, 1440
BUG, WISH, CHORE = "bug", "feature", "chore"
beads: list[dict[str, Any]] = []
items: list[dict[str, Any]] = []


def ago(minutes: int) -> str:
    """The time that many minutes before the pictures are taken."""
    return (NOW - timedelta(minutes=minutes)).isoformat()


def bead(
    key: str, title: str, kind: str, asked: int, status: str = "open", *, mine: bool = False, **more: object
) -> None:
    """One report, asked for `asked` minutes ago; `mine` makes it one of the person who looks."""
    row = {
        "id": f"demo-{key}",
        "title": title,
        "description": title,
        "status": status,
        "priority": 2,
        "issue_type": kind,
        "created_at": ago(asked),
        "created_by": getpass.getuser() if mine else "agent/builder",
        "updated_at": ago(asked),
        "labels": ["heinzel-issues"] if mine else [],
        "metadata": {"by": "human", "via": "owner"} if mine else {"by": "agent"},
        **more,
    }
    beads.append(row)


def step(key: str, *trail: tuple[str, int], **more: object) -> None:
    """How far the change for a report is: its stations, each with the minutes since it got there."""
    walked = [{"station": station, "at": ago(minutes)} for station, minutes in trail]
    items.append(
        {"bead": key, "station": trail[-1][0], "since": walked[-1]["at"], "repo": "core", "trail": walked, **more}
    )


def picture(path: Path) -> None:
    """A drawn footer line with a ring around its clock."""
    wide, high, rows = 640, 200, []
    for y in range(high):
        row = bytearray([0])
        for x in range(wide):
            color = (250, 248, 243) if y < 126 else (214, 208, 196) if y == 126 else (240, 235, 224)
            if 40 < y < 52 and 40 < x < 420 or 70 < y < 82 and 40 < x < 330:
                color = (196, 202, 196)
            if 148 < y < 174 and 40 < x < 170 and (x // 9 + y // 9) % 3 == 0:
                color = (38, 59, 50)
            if 0.86 < ((x - 105) / 92) ** 2 + ((y - 161) / 29) ** 2 < 1.12:
                color = (190, 52, 40)
            row += bytes(color)
        rows.append(bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0)
    body = chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + body)


CLOCK = "The footer clock jumps by a pixel every minute"
SHOT = ".beads/attachments/demo-clock/footer-clock.png"
bead(
    "clock",
    CLOCK,
    BUG,
    26 * HOUR,
    "in_progress",
    mine=True,
    description=f"{CLOCK}\nIt moves the words beside it, so I look at it every time. I would like it to stand still.",
    notes=f"Attachment: {SHOT}\n09:20 2026-11-08 The digits have different widths; figures of one width fix it.",
)
step("clock", ("asked", 26 * HOUR), ("building", 5 * HOUR), ("review", 3 * HOUR), ("checks", 43), worker="a", pr=412)
bead("join", "Say who is in the meeting before I join", WISH, 3 * DAY, "in_progress", mine=True)
step("join", ("asked", 3 * DAY), ("building", 70), worker="b")
bead("search", "Search finds a word in the notes of a meeting", WISH, 2 * DAY, "in_progress")
step("search", ("asked", 2 * DAY), ("building", 4 * HOUR), ("review", 22), worker="c", pr=414)
bead("microphone", "The microphone stays on after a call", BUG, 9 * HOUR, "in_progress")
step("microphone", ("asked", 9 * HOUR), ("building", 7 * HOUR), ("checks", 163), stuck="a test failed twice", pr=405)

bead("bell", "Quiet hours for the calendar bell", WISH, 5 * HOUR, mine=True, priority=1)
bead("line", "A darker line between the days in the week view", WISH, 2 * DAY, mine=True)
needs = [{"issue_id": "demo-rooms", "depends_on_id": "demo-search", "type": "blocks"}]
bead("rooms", "The list of rooms forgets its order", BUG, 7 * DAY, mine=True, dependencies=needs)
bead("town", "The weather keeps the last town after a trip", BUG, 8 * HOUR, priority=1)
bead("sounds", "One place for all the sounds", WISH, 2 * DAY, priority=1)
bead("agenda", "Printing an agenda leaves an empty page", BUG, 3 * DAY, priority=1)
bead("words", "Shorter words in the update notice", CHORE, 5 * DAY)


def done(key: str, title: str, kind: str, minutes: int, station: str, version: str = "", **more: object) -> None:
    """One that was closed `minutes` ago, and where one can have it."""
    bead(key, title, kind, minutes + 3 * DAY, "closed", **{"close_reason": "Done", "closed_at": ago(minutes), **more})
    if station:
        step(key, ("asked", minutes + 3 * DAY), (station, minutes), version=version or None)


done("rain", "Weather shows yesterday's rain after waking up", BUG, 50, "candidate", "0.9.28rc2", mine=True)
done("drag", "Let me drag a meeting to another day", WISH, 28 * HOUR, "released", "0.9.27", mine=True)
done("purple", "A purple theme", WISH, 3 * DAY, "", mine=True, close_reason="Not needed any more")
done("updater", "The updater waits for a running call", WISH, 2 * HOUR, "main")
done("memory", "Half the memory for the background service", CHORE, 2 * DAY, "released", "0.9.27")

root = Path(tempfile.mkdtemp(prefix="issues-demo-")).resolve()
board, state = root / "board", root / "state"
state.mkdir()
picture(board / SHOT)
begin = [row for row in beads if row["status"] == "open" and "dependencies" not in row]
ready = [row["id"] for row in sorted(begin, key=lambda row: (row["priority"], row["created_at"]))]
export = {"format": 1, "taken_at": NOW.isoformat(), "tracker": str(board), "beads": beads, "ready": ready}
(state / "tracker.json").write_text(json.dumps(export))
workers = [
    {"key": "a", "title": "Builder", "place": "Demo Mac"},
    {"key": "b", "title": "Builder", "place": "Demo Mac"},
    {"key": "c", "title": "Reviewer", "place": "Demo Mac"},
]
flow = {"format": 1, "as_of": NOW.isoformat(), "items": items, "workers": workers}
(state / "flow.json").write_text(json.dumps(flow))


class Fixed(datetime):
    """The one moment at which the pictures are taken."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:  # noqa: D102 - as datetime has it
        return NOW.astimezone(tz)


_service.datetime = Fixed
_service.version = lambda _name: "0.9.27"
os.environ.update(
    HZ_ISSUES__TRACKER="beads",
    HZ_ISSUES__BEADS=json.dumps({"path": str(board), "export": str(state / "tracker.json")}),
)
sys.argv = ["hz", *sys.argv[1:]]
runpy.run_module("heinzel", run_name="__main__")
