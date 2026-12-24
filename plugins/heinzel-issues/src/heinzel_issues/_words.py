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
REOPENED = "reopened"
"""The metadata of an item that was opened again: when it was done, with which words, and who opened it when."""
_BARE = frozenset({"closed", "done", "fixed", "completed", "resolved", "finished"})
"""Words that say no more than that it is closed; `bd` writes the first where nobody gave a reason."""
ATTACHMENT_NOTE = "Attachment: "
"""How a note names a file saved next to the database."""
_STAMP = re.compile(r"(\d{2}:\d{2}) (?:(\d{4}-\d{2}-\d{2}) )?(.*)")
"""How sm begins a note: the time of day, sometimes the day."""


def plain(text: str) -> str:
    """Text a person or an agent gave, as every program can take it: no control characters, no half characters."""
    return clean_text(text.encode("utf-16", "surrogatepass").decode("utf-16", "ignore"))


def outcome_of(reason: str) -> str:
    """What was done, or why not, on one line, as whoever closed it wrote; empty when that says nothing."""
    said = " ".join(reason.split())
    return "" if said.casefold().rstrip(".! ") in _BARE else said


def cut(text: str, most: int) -> str:
    """`text` with at most `most` characters, and a sign where some are missing."""
    return text if len(text) <= most else f"{text[:most].rstrip()}…"


def stamped(text: str, at: datetime) -> str:
    """A note as sm writes and reads them, with the day, so it can be told when it was."""
    return f"{at.astimezone():%H:%M %Y-%m-%d} {text}"


def unstamped(text: str) -> str:
    """The words of a note that `stamped` wrote, whole: also a line that `notes_of` leaves out or reads as a time."""
    return re.sub(r"^\d{2}:\d{2} \d{4}-\d{2}-\d{2} ", "", text)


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
