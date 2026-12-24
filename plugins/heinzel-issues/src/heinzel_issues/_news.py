"""What became of the things a person asked for, told once each: work began, done, in a version, on this Mac.

A look compares how every request stands with how it stood at the look before. It tells the furthest step only, so
something that got done and into a version meanwhile makes one piece of news. The very first look only remembers.
"""

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, NamedTuple

from pydantic import AwareDatetime, BaseModel, Field

type Stage = Literal["began", "done", "version", "here"]

LOOKED_BACK = 60
"""Days after it got done in which a request can still get into a version or onto this Mac, and be told of."""
FORGOTTEN = timedelta(days=90)
"""So long after it was last there a request is remembered."""
NAMED = 4
"""So many requests a notice names; the others it counts."""
_LONG = 70
_SENTENCE = 200


@dataclass(frozen=True, slots=True)
class Stand:
    """How one request stands now, as far as anybody says."""

    id: str
    title: str
    asked_at: datetime
    began: bool = False
    is_done: bool = False
    version: str = ""
    is_released: bool = False
    is_here: Literal["yes", "no"] | None = None
    """Whether the Heinzel that runs here has it."""
    is_told: bool = False
    """Whether Heinzel itself tells that this one is done and in which version: it does for what was suggested in it."""
    outcome: str = ""
    """What was done, as whoever closed it wrote."""
    state: str = ""
    """Where it stands in one word: open, being worked on, done or not planned."""
    turn: datetime | None = None
    """When it was closed, else opened again: the same step after that is another piece of news."""


class Known(BaseModel):
    """How it stood at the last look."""

    at: AwareDatetime
    began: bool = False
    is_done: bool = False
    version: str = ""
    is_here: bool = False
    state: str = ""
    changed_here: AwareDatetime | None = Field(
        default=None, description="When this computer first saw it in this state, unless it was so at the first look."
    )


class Memory(BaseModel):
    """What the looks so far have seen, by id."""

    looked_at: AwareDatetime | None = Field(default=None, description="Everything asked for until then was seen.")
    known: dict[str, Known] = Field(default_factory=dict[str, Known])


class News(NamedTuple):
    """One step of one request."""

    stage: Stage
    stand: Stand

    @property
    def lead(self) -> str:
        """The step in two or three words."""
        match self.stage:
            case "began":
                return "Work began"
            case "done":
                return "Done"
            case "version":
                return f"{'Released in' if self.stand.is_released else 'In'} {self.stand.version}"
            case _:
                return "On your Mac"

    @property
    def key(self) -> str:
        """What makes the same news the same."""
        said = f":{self.stand.version}" if self.stage in {"version", "here"} else ""
        turn = f":{self.stand.turn.isoformat()}" if self.stand.turn else ""
        return f"issues:{self.stand.id}:{self.stage}{said}{turn}"


class Notice(NamedTuple):
    """What a person reads."""

    title: str
    body: str
    key: str
    report: str | None
    """The one request it is about; none when there are several."""


def look(stands: Iterable[Stand], memory: Memory, now: datetime, as_of: datetime) -> tuple[list[News], Memory]:
    """What is new since the last look, and what to remember for the next one; `stands` is whole up to `as_of`."""
    since = memory.looked_at
    kept = {key: known for key, known in memory.known.items() if now - known.at <= FORGOTTEN}
    found: list[News] = []
    for stand in stands:
        before = kept.get(stand.id)
        after = kept[stand.id] = _after(stand, before, now)
        if since is not None and (before is None or before.state != stand.state):
            after.changed_here = now
        if before is None:
            if since is None or stand.asked_at <= since:
                continue  # it was there before anybody looked: old news
            before = Known(at=now)
        stage = _step(before, after)
        is_told = stand.is_told and stage != "here" and after.is_done and not before.is_done
        if stage and not is_told:
            found.append(News(stage, stand))
    return found, Memory(looked_at=as_of, known=kept)


def _after(stand: Stand, before: Known | None, now: datetime) -> Known:
    """What is known of it now. What was true once stays so while it is done, even if nobody says it this time."""
    stood = before if before and (stand.is_done or not before.is_done) else Known(at=now)
    is_done = stand.is_done
    return Known(
        at=now,
        began=stand.began or stood.began,
        is_done=is_done,
        version=(stand.version or stood.version) if is_done else "",
        is_here=is_done and (stand.is_here == "yes" or stood.is_here),
        state=stand.state,
        changed_here=before.changed_here if before else None,
    )


def _step(before: Known, after: Known) -> Stage | None:
    """The furthest step taken in between."""
    if after.is_here and not before.is_here:
        return "here"
    if after.version and not before.version:
        return "version"
    if after.is_done:
        return None if before.is_done else "done"
    return "began" if after.began and (before.is_done or not before.began) else None


def notice(news: Sequence[News]) -> Notice:
    """One notice for everything that is new."""
    if len(news) == 1:
        (only,) = news
        return Notice(f"{only.lead}: {_short(only.stand.title, 100)}", _about(only), only.key, only.stand.id)
    order: dict[Stage, int] = {"here": 0, "version": 1, "done": 2, "began": 3}
    ranked = sorted(news, key=lambda piece: order[piece.stage])
    titles: dict[str, list[str]] = {}
    for piece in ranked[:NAMED]:
        titles.setdefault(piece.lead, []).append(f"“{_short(piece.stand.title, _LONG)}”")
    said = [f"{lead}: {', '.join(names)}." for lead, names in titles.items()]
    if len(ranked) > NAMED:
        said.append(f"And {len(ranked) - NAMED} more.")
    together = hashlib.sha256("\n".join(sorted(piece.key for piece in news)).encode()).hexdigest()[:16]
    return Notice(f"{len(news)} of your requests moved on", " ".join(said), f"issues:{together}", None)


def _about(news: News) -> str:
    outcome = _short(news.stand.outcome, _SENTENCE)
    outcome += "" if outcome.endswith((".", "!", "?", "…")) else "."
    done = outcome if news.stand.outcome else "Open it to see what was done."
    match news.stage:
        case "began":
            more = "Open it to see how far it is."
        case "done":
            more = done
        case "version":
            more = done
            if news.stand.is_here == "no":
                more = f"{outcome if news.stand.outcome else ''} Update Heinzel to have it.".strip()
        case _:
            more = "The Heinzel you use has it."
    return f"You asked for this. {more}"


def _short(title: str, most: int) -> str:
    return title if len(title) <= most else f"{title[: most - 1].rstrip()}…"
