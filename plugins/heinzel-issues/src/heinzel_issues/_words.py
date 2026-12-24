"""The few words Issues writes into the tracker, so that whoever reads it there finds them again."""

import re
from datetime import datetime

from heinzel import clean_text

NEXT = "next"
"""The label of an item that was moved to the front; the metadata `next_at` says when."""
NEXT_AT = "next_at"
FROM_HZ = "from-hz"
"""The label of what was suggested in Heinzel itself."""
NOT_PLANNED = "Not needed any more"
"""How a report is closed that nobody will do; what begins like this never reads as done."""
ATTACHMENT_NOTE = "Attachment: "
"""How a note names a file saved next to the database."""
_STAMP = re.compile(r"(\d{2}:\d{2}) (?:(\d{4}-\d{2}-\d{2}) )?(.*)")
"""How sm begins a note: the time of day, sometimes the day."""


def plain(text: str) -> str:
    """Text a person or an agent gave, as every program can take it: no control characters, no half characters."""
    return clean_text(text.encode("utf-16", "surrogatepass").decode("utf-16", "ignore"))


def stamped(text: str, at: datetime) -> str:
    """A note as sm writes and reads them, with the day, so it can be told when it was."""
    return f"{at.astimezone():%H:%M %Y-%m-%d} {text}"


def notes_of(text: str) -> list[tuple[datetime | None, str]]:
    """The single notes of an item's notes, with their time where the day is known; the names of files left out."""
    found: list[tuple[datetime | None, str]] = []
    for line in text.splitlines():
        if line.strip().startswith(ATTACHMENT_NOTE):
            continue
        if stamp := _STAMP.fullmatch(line.strip()):
            hour, day, said = stamp.groups()
            found.append((_local(day, hour) if day else None, said))
        elif found:
            found[-1] = (found[-1][0], f"{found[-1][1]}\n{line}")
        elif line.strip():
            found.append((None, line))
    return [(at, said.strip()) for at, said in found if said.strip()]


def _local(day: str, hour: str) -> datetime | None:
    try:
        return datetime.fromisoformat(f"{day}T{hour}").astimezone()
    except (ValueError, OverflowError, OSError):
        return None
