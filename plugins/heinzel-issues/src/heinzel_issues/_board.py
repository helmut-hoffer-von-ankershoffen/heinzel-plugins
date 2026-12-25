"""The board: what is being worked on, what comes next, what got done, and where one can have it.

It is made from the tracker's items and, when sm writes it, the flow. What neither of them says stays empty: a name, a
station or a version is never guessed. Texts and previews are cut so that the answer stays light; every title travels.
"""

import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import median
from typing import Any, Literal, cast

from pydantic import AwareDatetime, BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

from heinzel_issues._export import Flow, moment
from heinzel_issues._outbox import MISSING, Laid, What
from heinzel_issues._rows import OUTCOME, details, labels_of, objects, openings_of, text_of
from heinzel_issues._words import FROM_HZ, NEXT, NEXT_AT, cut, notes_of, outcome_of, unstamped

DONE_DAYS = 14
"""How long something that got done stays on the board."""
USUAL_DAYS, USUAL_LEAST = 30, 5
"""How far back the usual time until work begins looks, and how many it needs at least."""
MOST = 560_000
"""Bytes the items may have together; the page around them needs some more."""
PICTURES = 200_000
"""Bytes of these that previews may take."""
WHOLE, SHORT = 8_000, 700
"""Characters of a text that travel: of one's own reports, and of all others."""

logger = logging.getLogger("heinzel_issues")

type Group = Literal["now", "next", "done"]
type Kind = Literal["bug", "wish", "chore"]
type Where = Literal["released", "candidate", "main", "not_planned"]
type Act = Literal["note", "first", "drop", "reopen"]

KINDS: Mapping[str, Kind] = {"bug": "bug", "feature": "wish", "chore": "chore", "task": "chore"}
WORKING = frozenset({"in_progress", "hooked", "blocked"})
UNDER_WAY = frozenset({"building", "review", "checks", "queue"})
FITTING: Mapping[Group, tuple[Act, ...]] = {
    "now": ("note", "drop"),
    "next": ("note", "first", "drop"),
    "done": ("note", "reopen"),
}
"""What can be done with a report of each group, by whoever may."""
STATIONS = ("asked", "building", "review", "checks", "queue", "main", "candidate", "released")
_VERSION = re.compile(r"^v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})(?:rc(\d{1,6}))?$")
_ALONG = re.compile(
    r"(?:^|\n)\n(?P<along>- Page: .+(?:\n- [A-Z][a-z]+: .+)*"
    r"|(?:- (?:Element|Part): .+\n)?- Version: .+(?:\n- (?:Window|Look): .+)*)\s*$"
)
"""The lines that core's "Suggest a change" puts below the text; from a terminal there may be no page."""
_DROPPED = re.compile(
    r"^\s*(not needed|not planned|closed by requester|won'?t (do|fix)|wontfix|duplicate|obsolete|superseded)",
    re.IGNORECASE,
)


class Slim(BaseModel):
    """A part of the board that leaves out what is empty, so a page with hundreds of reports stays light."""

    @model_serializer(mode="wrap")
    def _slim(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        full = cast("dict[str, Any]", handler(self))
        return {
            key: value
            for key, value in full.items()
            if value is not None and value is not False and value not in ("", [], {})
        }


class Worker(Slim):
    """Who is on it, as sm saw it."""

    title: str = Field(description="What it is, e.g. Builder.")
    place: str | None = Field(default=None, description="The computer it works on, if known.")


class Step(Slim):
    """One station of a report's way."""

    station: str
    at: AwareDatetime


class Note(Slim):
    """Something somebody added to a report."""

    text: str
    by: str = ""
    at: AwareDatetime | None = None


class Picture(Slim):
    """A picture sent with a report."""

    name: str
    data: str = Field(default="", description="Its preview as a data address; empty when there is none.")


class Reopened(Slim):
    """That somebody opened a report again: the tracker itself forgets then that it had been done."""

    done_at: AwareDatetime | None = None
    outcome: str = Field(default="", description="What had been done, as whoever closed it wrote.")
    at: AwareDatetime
    is_by_you: bool = False
    is_dropped: bool = Field(default=False, description="Whether it had been closed because nobody would do it.")


class Refused(Slim):
    """A change the tracker did not take."""

    name: str = Field(description="What to name to try it again or to put it away.")
    what: What
    problem: str
    text: str = Field(default="", description="The words of a note: they are nowhere else.")


class Left(Slim):
    """A change that is only on this computer, while the tracker it is for is not where it was."""

    name: str = Field(description="What to name to put it away.")
    what: What
    item: str | None = Field(default=None, description="The report it changes; none for a new one.")
    title: str = Field(default="", description="The title of a new report.")
    text: str = Field(default="", description="The words of a new report beyond its title, or of a note.")


class Item(Slim):
    """One report on the board; what is empty is left out."""

    id: str = Field(description="The tracker's id.")
    title: str
    kind: Kind | None = Field(default=None, description="A bug, a wish or a chore; none for anything else.")
    group: Group = Field(description="now, next or done.")
    is_yours: bool = Field(default=False, description="Whether you asked for it.")
    asked_at: AwareDatetime
    began_at: AwareDatetime | None = Field(default=None, description="When work on it began.")
    since: AwareDatetime | None = Field(default=None, description="Since when it is where it is now.")
    place: int | None = Field(default=None, description="Its place in the order in which work is taken, from 1.")
    worker: Worker | None = None
    station: str | None = Field(default=None, description="Where sm saw it last, e.g. checks; none without a flow.")
    stuck: str | None = Field(default=None, description="Why it does not move.")
    waits_for: list[str] = Field(default_factory=list[str], description="Titles of open reports it needs first.")
    where: Where | None = Field(default=None, description="Where something that got done can be had.")
    version: str | None = Field(default=None, description="The release or candidate that holds it.")
    is_here: Literal["yes", "no"] | None = Field(default=None, description="Whether the running Heinzel has it.")
    body: str = Field(default="", description="What was asked, beyond the title.")
    along: dict[str, str] = Field(
        default_factory=dict[str, str],
        description="What Heinzel wrote down beside a suggestion: Page, Element or Part, Version, Window and Look.",
    )
    is_cut: bool = Field(default=False, description="Whether some of the text was left out here.")
    pictures: list[Picture] = Field(default_factory=list[Picture])
    files: list[str] = Field(default_factory=list[str], description="Other files sent with it, by name.")
    outcome: str = Field(default="", description="What was done, or why not, as whoever closed it wrote.")
    reopened: list[Reopened] = Field(default_factory=list[Reopened], description="Each time it was opened again.")
    trail: list[Step] = Field(default_factory=list[Step], description="Its way so far, oldest first.")
    notes: list[Note] = Field(default_factory=list[Note])
    status: str = Field(description="The tracker's own word.")
    priority: int | None = None
    labels: list[str] = Field(default_factory=list[str])
    pull_request: int | None = None
    acts: list[Act] = Field(default_factory=list[Act], description="What you may do with it.")
    saving: What | None = Field(default=None, description="The change that is on its way to the tracker.")
    refused: Refused | None = Field(default=None, description="The last change the tracker did not take.")


@dataclass(frozen=True, slots=True)
class Files:
    """What was sent with a report."""

    pictures: Sequence[Picture] = ()
    others: Sequence[str] = ()


@dataclass(frozen=True, slots=True)
class Facts:
    """What the board is made from."""

    rows: Sequence[Mapping[str, Any]]
    now: datetime
    ready: Sequence[str] | None = None
    flow: Flow | None = None
    running: str = ""
    laid: Mapping[str, Sequence[Laid]] = field(default_factory=dict[str, Sequence[Laid]])
    is_yours: Callable[[Mapping[str, Any]], bool] = lambda _row: False
    is_you: Callable[[str], bool] = lambda _actor: False
    """Whether that is the one who looks."""
    acts: Callable[[Mapping[str, Any]], frozenset[Act]] = lambda _row: frozenset()
    files: Callable[[Mapping[str, Any], bool], Files] = lambda _row, _yours: Files()
    release: Callable[[Mapping[str, Any]], str] = lambda _row: ""
    """The release a clone on this computer names for something that got done, asked when nobody else says it."""


def begins_in(rows: Iterable[Mapping[str, Any]], now: datetime) -> int | None:
    """How long a suggestion usually waits until work begins: the median in minutes, from asked to begun.

    It counts what was suggested in Heinzel and begun in the last `USUAL_DAYS` days; None with fewer than `USUAL_LEAST`
    of them, too few to call anything usual.
    """
    since, took = now - timedelta(days=USUAL_DAYS), list[float]()
    for row in rows:
        asked, begun = moment(row.get("created_at")), moment(row.get("started_at"))
        if FROM_HZ in labels_of(row) and asked and begun and since <= begun <= now and begun >= asked:
            took.append((begun - asked).total_seconds() / 60)
    return round(median(took)) if len(took) >= USUAL_LEAST else None


def version_key(version: str) -> tuple[int, int, int, int] | None:
    """A version as numbers that compare; a candidate comes before its release."""
    found = _VERSION.fullmatch(version.strip())
    if found is None:
        return None
    major, minor, patch, candidate = found.groups()
    return int(major), int(minor), int(patch), int(candidate) if candidate else 1_000_000


def has(running: str, version: str) -> Literal["yes", "no"] | None:
    """Whether the running version holds what `version` brought; None when either cannot be read."""
    mine, theirs = version_key(running), version_key(version)
    if mine is None or theirs is None:
        return None
    return "yes" if mine >= theirs else "no"


def is_dropped(row: Mapping[str, Any]) -> bool:
    """Whether a closed item was closed because nobody will do it."""
    return bool(_DROPPED.match(text_of(row, "close_reason")))


def _moved(row: Mapping[str, Any]) -> float:
    """When the owner moved it to the front, 0 for never."""
    at = moment(details(row).get(NEXT_AT)) if NEXT in labels_of(row) else None
    return at.timestamp() if at else 0.0


def short(key: str) -> str:
    """An id without what every id of its tracker begins with, as the flow names it."""
    return key.rsplit("-", 1)[-1]


def _blockers(row: Mapping[str, Any], open_titles: Mapping[str, str]) -> list[str]:
    needs = [
        str(link.get("depends_on_id")) for link in objects(row.get("dependencies")) if link.get("type") == "blocks"
    ]
    return [open_titles[key] for key in needs if key in open_titles]


def beyond(title: str, body: str) -> str:
    """The text without its first line where that is the title, which is shown already."""
    text = body.strip()
    first, _, rest = text.partition("\n")
    return rest.strip() if first.strip() == title.strip() else text


def apart(body: str) -> tuple[str, dict[str, str]]:
    """What the person wrote, and what core wrote below it: where they pointed, and how Heinzel looked there."""
    found = _ALONG.search(body)
    if found is None:
        return body, {}
    lines = (line.removeprefix("- ").partition(": ") for line in found["along"].splitlines())
    return body[: found.start()], {name: said for name, _, said in lines}


def _group(row: Mapping[str, Any], step: Mapping[str, Any]) -> Group:
    if row.get("status") == "closed":
        return "done"
    return "now" if row.get("status") in WORKING or step.get("station") in UNDER_WAY else "next"


def _trail(step: Mapping[str, Any]) -> list[Step]:
    walked = [(entry.get("station"), moment(entry.get("at"))) for entry in objects(step.get("trail"))]
    return [
        Step(station=station, at=at)
        for station, at in walked
        if isinstance(station, str) and station in STATIONS and at
    ]


def _said(row: Mapping[str, Any]) -> list[Note]:
    found = [Note(text=said, at=at) for at, said in notes_of(text_of(row, "notes"))]
    for comment in objects(row.get("comments")):
        if said := text_of(comment, "text"):
            found.append(Note(text=said, by=text_of(comment, "author"), at=moment(comment.get("created_at"))))
    return found


def _openings(row: Mapping[str, Any], is_you: Callable[[str], bool]) -> list[Reopened]:
    return [
        Reopened(
            done_at=moment(entry.get("done_at")),
            outcome=cut(text_of(entry, "outcome"), OUTCOME),
            at=at,
            is_by_you=is_you(text_of(entry, "by")),
            is_dropped=is_dropped({"close_reason": entry.get("outcome")}),
        )
        for entry in openings_of(row)
        if (at := moment(entry.get("at")))
    ]


def _item(row: Mapping[str, Any], facts: Facts, step: Mapping[str, Any], titles: Mapping[str, str]) -> Item | None:
    asked, key = moment(row.get("created_at")), text_of(row, "id")
    if asked is None or not key:
        return None
    group, yours, laid = _group(row, step), facts.is_yours(row), facts.laid.get(key, ())
    station, files, trail = step.get("station"), facts.files(row, yours), _trail(step)
    waits_for = _blockers(row, titles) if group == "next" else []
    coming: list[What] = [write.what for write in laid if write.state in {"waiting", "trying"}]
    refused = [write for write in laid if write.state == "failed"]
    allowed = (
        facts.acts(row)
        if "create" not in coming
        and not any(write.what == "create" for write in refused)
        and row.get("status") != MISSING
        else frozenset[Act]()
    )
    body, along = text_of(row, "description"), dict[str, str]()
    if FROM_HZ in labels_of(row):
        body, along = apart(body)
    item = Item(
        id=key,
        title=text_of(row, "title"),
        kind=KINDS.get(text_of(row, "issue_type")),
        group=group,
        is_yours=yours,
        asked_at=asked,
        began_at=moment(row.get("started_at")),
        station=station if station in STATIONS else None,
        waits_for=waits_for,
        body=beyond(text_of(row, "title"), body),
        along=along,
        pictures=list(files.pictures),
        files=list(files.others),
        outcome=outcome_of(text_of(row, "close_reason")) if group == "done" else "",
        reopened=_openings(row, facts.is_you),
        trail=trail if len(trail) > 1 else [],
        notes=_said(row),
        status=text_of(row, "status"),
        priority=row.get("priority") if isinstance(row.get("priority"), int) else None,
        labels=labels_of(row),
        pull_request=step.get("pr") if isinstance(step.get("pr"), int) else None,
        acts=[act for act in FITTING[group] if act in allowed and not (act == "first" and waits_for)],
        saving=coming[-1] if coming else None,
        refused=_refused(refused[-1]) if refused else None,
    )
    if group == "now":
        item.since = moment(step.get("since")) if station in UNDER_WAY else item.began_at
        item.stuck = text_of(step, "stuck") or ("it is marked as blocked" if item.status == "blocked" else None)
        person = facts.flow.workers.get(text_of(step, "worker")) if facts.flow else None
        if person:
            item.worker = Worker(title=text_of(person, "title") or "An agent", place=text_of(person, "place") or None)
    if group == "done":
        item.since = moment(row.get("closed_at")) or moment(row.get("updated_at"))
        _place(item, row, step, facts)
    return item


def _refused(write: Laid) -> Refused:
    return Refused(name=write.name, what=write.what, problem=write.problem or "", text=unstamped(write.text))


def _read(row: Mapping[str, Any], facts: Facts, step: Mapping[str, Any], titles: Mapping[str, str]) -> Item | None:
    """One item of the board; None for one that cannot be read, which costs only itself."""
    try:
        return _item(row, facts, step, titles)
    except Exception:  # anybody may write into the tracker
        logger.exception("issues.board.item", extra={"event": "issues.board.item", "id": text_of(row, "id")})
        return None


def _place(item: Item, row: Mapping[str, Any], step: Mapping[str, Any], facts: Facts) -> None:
    """Where something that got done can be had: only what the flow, the tracker or a clone says."""
    if is_dropped(row):
        item.where = "not_planned"
        return
    noted = str(details(row).get("fixed_in") or "")
    version = text_of(step, "version") or (noted if version_key(noted) else "")
    if version:
        item.version = version.removeprefix("v")
        is_candidate = item.station == "candidate" or (item.station != "released" and "rc" in item.version)
        item.where = "candidate" if is_candidate else "released"
        # Only a change of Heinzel itself has Heinzel's version numbers; without a flow nobody says whose it is.
        item.is_here = has(facts.running, item.version) if step.get("repo") == "core" else None
    elif item.station == "main":
        item.where = "main"
    elif released := facts.release(row):
        item.version, item.where = released, "released"


def _order(items: Iterable[Item], rows: Mapping[str, Mapping[str, Any]], facts: Facts) -> list[Item]:
    """Next in the order in which it will be taken: moved to the front, then what can begin, then what waits."""
    rank, found = {key: index for index, key in enumerate(facts.ready or ())}, list(items)
    in_line = [item for item in found if item.id in rank and not _moved(rows[item.id])]

    def urgency(item: Item) -> tuple[int, float]:
        """How the tracker itself orders what can begin."""
        return 4 if item.priority is None else item.priority, item.asked_at.timestamp()

    def turn(item: Item) -> float:
        """Its place in the tracker's list; for one that is not in it yet, new or opened again, where it will be."""
        if item.id in rank:
            return rank[item.id]
        return min((rank[other.id] for other in in_line if urgency(other) > urgency(item)), default=len(rank)) - 0.5

    def place(item: Item) -> tuple[bool, float, float, tuple[int, float]]:
        is_fresh = item.id in facts.laid  # the export does not know yet that it can begin
        waits = bool(item.waits_for) or (facts.ready is not None and item.id not in rank and not is_fresh)
        return waits, -_moved(rows[item.id]), 0 if waits or facts.ready is None else turn(item), urgency(item)

    ordered = sorted(found, key=place)
    for index, item in enumerate(ordered, start=1):
        item.place = index
    return ordered


def items_of(facts: Facts, days: int) -> list[Item]:
    """Every report that is open or got done in the last `days` days, in no order."""
    since = facts.now - timedelta(days=days)
    rows = {
        text_of(row, "id"): row
        for row in facts.rows
        if row.get("status") != "closed"
        or (moment(row.get("closed_at")) or facts.now) >= since
        or any(write.state == "failed" for write in facts.laid.get(text_of(row, "id"), ()))  # somebody has to hear it
    }
    titles = {key: text_of(row, "title") for key, row in rows.items() if row.get("status") != "closed"}
    steps = {short(key): step for key, step in facts.flow.items.items()} if facts.flow else {}
    return [item for key, row in rows.items() if (item := _read(row, facts, steps.get(short(key), {}), titles))]


def board(facts: Facts) -> list[Item]:
    """Every report that is open or got done in the last two weeks: now, next, done, each in its order."""
    items, rows = items_of(facts, DONE_DAYS), {text_of(row, "id"): row for row in facts.rows}

    def newest(item: Item) -> float:
        return -(item.since or item.asked_at).timestamp()

    now = sorted((item for item in items if item.group == "now"), key=newest)
    waiting = _order((item for item in items if item.group == "next"), rows, facts)
    done = sorted((item for item in items if item.group == "done"), key=newest)
    return fitted([*now, *waiting, *done])


def _size(value: BaseModel) -> int:
    return len(value.model_dump_json().encode()) + 1


def _shorter(item: Item, most: int) -> Item:
    """`item` with at most `most` characters of text and of notes each, the newest notes first.

    A report the tracker refused stays whole: its words are nowhere else, and only who has read them can put it away.
    """
    if item.refused and item.refused.what == "create":
        return item
    notes, left = list[Note](), most
    for note in reversed(item.notes):
        if left > 0:
            is_whole = len(note.text) <= left
            notes.insert(0, note if is_whole else note.model_copy(update={"text": note.text[:left].rstrip() + "…"}))
        left -= len(note.text)
    is_long = len(item.body) > most or len(item.outcome) > most
    said = {"body": cut(item.body, most), "outcome": cut(item.outcome, most)} if most else {"body": "", "outcome": ""}
    return item.model_copy(update={**said, "notes": notes, "is_cut": item.is_cut or is_long or left < 0})


def _named(item: Item) -> Item:
    """`item` with its pictures only named."""
    return item.model_copy(update={"pictures": [Picture(name=picture.name) for picture in item.pictures]})


def fitted(items: Sequence[Item], most: int = MOST, pictures: int = PICTURES) -> list[Item]:
    """The items within `most` bytes: every title, one's own previews, one's own texts, all other texts, in that order.

    Among one's own the newest come first, so what was just sent is whole. What does not fit is cut and says so;
    nothing disappears from the board.
    """
    short_ = [_shorter(item, WHOLE if item.is_yours else SHORT) for item in items]
    found = [_named(_shorter(item, 0)) for item in short_]
    left = most - sum(map(_size, found))

    def put(index: int, fuller: Item, room: int) -> int:
        """Take the fuller item where it fits into `room`; the bytes it needed."""
        needs = _size(fuller) - _size(found[index])
        if needs > room:
            return 0
        found[index] = fuller
        return needs

    mine = sorted(
        (index for index, item in enumerate(items) if item.is_yours),
        key=lambda index: items[index].asked_at,
        reverse=True,
    )
    # The previews first: the texts of hundreds of reports would leave no room for any picture.
    room = min(left, pictures)
    for index in mine:
        used = put(index, found[index].model_copy(update={"pictures": items[index].pictures}), room)
        room, left = room - used, left - used
    for index in mine:
        left -= put(index, short_[index].model_copy(update={"pictures": found[index].pictures}), left)
    for index, item in enumerate(items):
        if not item.is_yours:
            left -= put(index, _named(short_[index]), left)
    return found
