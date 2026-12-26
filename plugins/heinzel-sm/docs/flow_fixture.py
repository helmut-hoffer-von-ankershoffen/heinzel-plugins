"""Made-up answers of `sm flow` for tests, pictures and trying the view: no sm, no network, nobody's real work.

`flow(scene, now)` returns the document of the contract (format 1). A small simulation lets changes travel from "asked"
to "released", so times, medians, release candidates and the hours agree with each other. The same scene and time
give the same document; `history(scene, now, days)` tells how its numbers went, `week(scene, now)` is the flow of 7 days. From
a shell: `python docs/flow_fixture.py busy > flow.json`, `python docs/flow_fixture.py busy 90 > history.json`.
"""

import json
import random
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

SCENES = ("busy", "quiet", "broken", "empty", "crowd")
STATIONS = (
    ("asked", "Asked"),
    ("building", "Building"),
    ("review", "Review"),
    ("checks", "Checks"),
    ("queue", "Merge queue"),
    ("main", "On main"),
    ("candidate", "Release candidate"),
    ("released", "Released"),
)
ORDER = [name for name, _ in STATIONS]
WINDOW = timedelta(hours=24)
WEEK = timedelta(days=7)
BERLIN = ZoneInfo("Europe/Berlin")
MOST = 200
_THINGS = (
    ("bug", "The meeting card shows yesterday's room"),
    ("feature", "Play what changed since the last visit"),
    ("bug", "Search forgets the last word on a phone"),
    ("feature", "A quiet hour for all notices"),
    ("chore", "Fewer reads of the calendar"),
    ("bug", "The clock jumps when the lid opens"),
    ("feature", "Drag a document into the chat"),
    ("bug", "The footer covers the last line"),
    ("feature", "Read a page aloud"),
    ("chore", "Tests of the updater run side by side"),
    ("bug", "A long title pushes the buttons away"),
    ("feature", "Colours that follow the time of day"),
    ("bug", "Two notices for one meeting"),
    ("feature", "Reorder the cards on Today"),
    ("chore", "One place for all icons"),
    ("bug", "The microphone stays on after a call"),
    ("feature", "Show who works on what"),
    ("bug", "Contacts without a picture look broken"),
    ("feature", "A shared list for the weekend"),
    ("chore", "Drop the old export"),
    ("bug", "The map opens behind the window"),
    ("feature", "Answer a mail in one line"),
    ("bug", "Night mode flashes white at the start"),
    ("feature", "Undo for a moved meeting"),
    (None, "Tidy the settings page"),
    ("bug", "The first press after waking does nothing"),
    ("feature", "Say good night to all lights"),
    ("bug", "A deleted note comes back"),
    ("feature", "Read the news while you cook"),
    ("chore", "Shorter waits between two tests"),
    ("bug", "The cursor hides behind the menu"),
    ("feature", "A timer that speaks"),
    ("bug", "Umlauts break the file name"),
    ("feature", "Pin a chat to the top"),
    ("chore", "The log keeps two weeks"),
    ("bug", "Volume jumps to full at the start"),
    ("feature", "Find a photo by what is on it"),
    ("bug", "The card stays grey after a sign-in"),
    ("feature", "Show the way to the next meeting"),
    ("chore", "One list of all settings"),
    ("bug", "The list scrolls back to the top"),
    ("feature", "Sort the mail by who waits longest"),
    ("bug", "A swipe opens two pages"),
    ("feature", "Remember where you stopped reading"),
    ("chore", "Fewer files at the first start"),
    ("bug", "The badge counts read messages"),
    ("feature", "Ask twice before a file is deleted"),
    ("bug", "The search box eats the first letter"),
    ("feature", "Plan the week by voice"),
    ("chore", "The same words in every notice"),
    ("bug", "The picture turns on its side"),
    ("feature", "Share a card with one tap"),
    ("bug", "A quiet Mac still makes a sound"),
    ("feature", "A birthday is never late again"),
    ("chore", "Old downloads leave by themselves"),
    ("bug", "The weather shows the wrong town"),
    ("feature", "Keep a list open beside the chat"),
    ("bug", "A dark page has white edges"),
    ("feature", "Say what changed in a document"),
    ("chore", "The updater asks less often"),
    ("bug", "The keyboard covers the button"),
    ("feature", "Move a card with the keyboard"),
    ("bug", "The second screen stays black"),
    ("feature", "Answer from the lock screen"),
    ("chore", "Smaller pictures, same sharpness"),
    ("bug", "An old alarm rings again"),
    ("feature", "Hear a mail in your own language"),
    ("bug", "The undo button does nothing"),
    ("feature", "See a week at one glance"),
    ("chore", "Clean names for all tests"),
    ("bug", "The page jumps while it loads"),
    ("feature", "A note for later from any page"),
    ("bug", "Two clicks count as three"),
    ("feature", "Compare two versions side by side"),
    ("chore", "The help pages load first"),
)
_WISHES = (
    ("feature", "Tell me when the washing is done"),
    ("feature", "Turn a photo of a recipe into a shopping list"),
    ("bug", "The night light stays on by day"),
    ("feature", "Read my last three mails to me in the car"),
    ("feature", "Draw a chart from a table in the chat"),
    ("bug", "The first word of a dictation is missing"),
    ("feature", "Find a free evening for four people"),
)
"""What is asked for and not begun."""
_SAYS = {
    "Drag a document into the chat": "Drop a document into the chat and ask about it",
    "Read a page aloud": "hz reads any page aloud, also while you do something else",
    "Pin a chat to the top": "A chat you pin stays at the top of the list",
    "Find a photo by what is on it": "Search your photos by what is on them, such as a red bicycle",
    "Sort the mail by who waits longest": "Your mail shows first who has waited longest for you",
    "Share a card with one tap": "One tap sends a card to somebody else",
    "See a week at one glance": "The whole week fits on one page",
    "Plan the week by voice": "Say what you plan, and it stands in your week",
    "The card stays grey after a sign-in": "A card has its colours again right after a sign-in",
    "The keyboard covers the button": "The keyboard no longer covers the button you need",
    "Fewer reads of the calendar": "The calendar opens without waiting",
    "Tests of the updater run side by side": "Updates arrive sooner, tested on empty Macs",
    "One place for all icons": "The same icon means the same on every page",
    "Drop the old export": "Settings no longer offer an export that does nothing",
}
"""What a builder's title means to a person; where the title says it already, there is no second one."""


@dataclass(frozen=True)
class Scene:
    """What makes one day differ from another."""

    seed: int
    every: float
    """Minutes between two requests."""
    minutes: dict[str, float]
    """How long work usually stays at a station."""
    before: dict[str, float]
    cut: float
    """Minutes between two release candidates."""
    hours: float = 40
    """How far back the simulation begins."""
    rejected: tuple[int, ...] = ()
    """Which candidates, counted from the newest, did not pass."""
    held: str | None = None
    """A station nothing leaves any more, with `held_for` hours."""
    held_for: float = 0
    why: str = ""
    agents: int = 6
    vms: int = 4
    gaps: tuple[str, ...] = ()
    waiting: int = 0
    """Requests nobody has begun."""


_USUAL = {"asked": 60, "building": 52, "review": 16, "checks": 96, "queue": 9, "main": 0, "candidate": 0}
_BEFORE = {"asked": 120, "building": 58, "review": 15, "checks": 81, "queue": 14, "main": 41, "candidate": 52}
_DAYS = {
    "busy": Scene(7, 34, _USUAL, _BEFORE, 82, rejected=(3,), waiting=5),
    "quiet": Scene(
        3, 260, {**_USUAL, "asked": 40, "building": 35, "checks": 38}, _BEFORE, 400, agents=1, vms=0, waiting=2
    ),
    "broken": Scene(
        11,
        34,
        _USUAL,
        _BEFORE,
        95,
        rejected=(0,),
        held="queue",
        held_for=5,
        why="main's CI is not green yet",
        agents=3,
        vms=1,
        gaps=("No agent has reported since 11:40.", "The hosted runners did not answer for 2 hours."),
        waiting=6,
    ),
    "crowd": Scene(5, 7, {**_USUAL, "checks": 150}, _BEFORE, 60, hours=36, agents=14, vms=6, waiting=45),
}


@dataclass
class _Change:
    number: int
    kind: str | None
    title: str
    trail: list[tuple[str, datetime]] = field(default_factory=list)
    version: str | None = None
    stuck: str | None = None
    asked_by: str | None = None

    @property
    def repo(self) -> str:
        """Three of five belong to the program; a plugin and sm have versions of their own."""
        return ("core", "core", "core", "plugins", "sm")[self.number % 5] if self.kind else "core"

    @property
    def station(self) -> str:
        return self.trail[-1][0]

    @property
    def key(self) -> str:
        return f"p:core#{self.number}" if self.kind is None else f"b:{_code(self.number)}"


@dataclass
class _Train:
    version: str
    cut: datetime
    published: datetime
    done: datetime
    passed: bool
    holds: list[_Change] = field(default_factory=list)

    def state(self, now: datetime) -> tuple[str, datetime]:
        if self.done <= now:
            return ("accepted" if self.passed else "rejected"), self.done
        return ("published", self.published) if self.published <= now else ("building", self.cut)


def _code(number: int) -> str:
    letters = "abcdefghkmnpqrstuvwxyz"
    return "ex" + "".join(letters[(number // len(letters) ** power + 7 * power) % len(letters)] for power in range(3))


def _stamp(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _travel(day: Scene, now: datetime, dice: random.Random) -> list[_Change]:
    """Requests in the order they were made, each as far as "main" or as far as it came."""
    changes: list[_Change] = []
    at = now - timedelta(hours=day.hours)
    number = 1400
    stop = now - timedelta(hours=day.held_for)
    while at < now:
        number += dice.randint(1, 3)
        turn, thing = divmod(len(changes), len(_THINGS))
        kind, title = _THINGS[thing]
        title += f", round {turn + 1}" if turn else ""  # on a crowded day; else the same thing would be made twice
        change = _Change(number, kind, title, asked_by=dice.choice(("owner", "owner", "agent")) if kind else None)
        moment = at
        for station in ORDER[:6]:
            if moment > now:
                break
            if day.held and ORDER.index(station) > ORDER.index(day.held) and moment > stop:
                change.stuck = day.why
                break
            if not (kind is None and station == "asked"):  # nobody noted when an unnamed change was asked for
                change.trail.append((station, moment))
            moment += timedelta(minutes=day.minutes[station] * dice.lognormvariate(0, 0.45))
        if change.trail:
            changes.append(change)
        at += timedelta(minutes=day.every * dice.uniform(0.4, 1.6))
    for wait in range(day.waiting):
        turn, thing = divmod(wait, len(_WISHES))
        kind, title = _WISHES[thing]
        title += f", round {turn + 1}" if turn else ""
        asked = now - timedelta(minutes=dice.uniform(20, 2800))
        changes.append(_Change(number + 5 + wait, kind, title, [("asked", asked)], asked_by="owner"))
    return changes


def _trains(day: Scene, now: datetime, changes: list[_Change], dice: random.Random) -> list[_Train]:
    """Every candidate takes what is on main at its cut; one that fails gives it back to the next.

    A plugin and sm are out soon after they got in, each with a version of its own. The program is not: what its
    candidates hold stays there until a stable version comes, and none came on these days.
    """
    for change in changes:
        if change.station == "main" and change.repo != "core":
            out = change.trail[-1][1] + timedelta(minutes=dice.uniform(12, 30))
            if out <= now:
                change.trail.append(("released", out))
                change.version = f"0.{8 if change.repo == 'plugins' else 70}.{change.number % 100}"
    cuts = [now - timedelta(minutes=11 + day.cut * index) for index in range(int(day.hours * 60 / day.cut))]
    trains: list[_Train] = []
    for number, cut in enumerate(reversed(cuts)):
        index = len(cuts) - 1 - number
        published = cut + timedelta(minutes=dice.uniform(15, 22))
        train = _Train(
            f"1.5.0rc{20 + number}",
            cut,
            published,
            published + timedelta(minutes=dice.uniform(22, 38)),
            index not in day.rejected,
        )
        if day.held and index == 0:  # the day broke with the newest candidate: it was tested and refused
            back = timedelta(hours=day.held_for)
            train.cut, train.published, train.done = cut - back, published - back, train.done - back
        elif day.held and cut > now - timedelta(hours=day.held_for + 1):
            continue
        for change in changes:
            if change.station == "main" and change.repo == "core" and change.trail[-1][1] <= train.cut:
                change.trail.append(("candidate", train.cut))
                change.version = train.version
                train.holds.append(change)
        if not train.holds:
            continue
        trains.append(train)
        if train.done <= now and not train.passed:
            for change in train.holds:
                change.trail.append(("main", train.done))
                change.version = None
    return trains


def _item(change: _Change, now: datetime, day: Scene, dice: random.Random) -> dict[str, Any]:
    reached = ORDER.index(change.station)
    since = change.trail[-1][1]
    stuck = change.stuck
    if stuck is None and change.station == "checks" and now - since > timedelta(minutes=day.minutes["checks"] * 1.6):
        stuck = "a test failed twice: the updater on macOS"
    return {
        "key": change.key,
        "title": change.title,
        "says": _SAYS.get(change.title),
        "kind": change.kind,
        "priority": dice.choice((1, 2, 2, 3)) if change.kind else None,
        "repo": change.repo,
        "station": change.station,
        "since": _stamp(since),
        "stuck": stuck,
        "bead": change.key[2:] if change.kind else None,
        "branch": f"fix/{_code(change.number)}" if reached else None,
        "pr": change.number if reached >= ORDER.index("review") else None,
        "sha": f"{change.number:07x}" * 5 if reached >= ORDER.index("main") else None,
        "version": change.version,
        "worker": None,
        "asked_by": change.asked_by,
        "trail": [{"station": station, "at": _stamp(at)} for station, at in change.trail],
    }


def _workers(day: Scene, now: datetime, items: list[dict[str, Any]], dice: random.Random) -> list[dict[str, Any]]:
    """Agents build and review, virtual machines check; what they do is named on the change as well."""
    found: list[dict[str, Any]] = []

    def add(key: str, kind: str, title: str, place: str, item: dict[str, Any] | None, **more: object) -> None:
        since = item["since"] if item else _stamp(now - timedelta(minutes=dice.randint(4, 90)))
        state = "busy" if item else "idle"
        row = {"key": key, "kind": kind, "title": title, "place": place, "state": state, "since": since, "note": None}
        found.append(row | {"doing": item["key"] if item else None} | more)
        if item:
            item["worker"] = item["worker"] or key

    def at(station: str) -> list[dict[str, Any]]:
        return [item for item in items if item["station"] == station and not item["stuck"]]

    jobs = [("Builder", item) for item in at("building")] + [("Reviewer", item) for item in at("review")]
    for index in range(day.agents):
        title, item = jobs[index] if index < len(jobs) else ("Builder", None)
        add(f"a:{_code(900 + index)}", "agent", title, "Pro", item)
    tests = ("macOS tests", "Browser tests", "Unit tests", "Installer tests")
    checks = at("checks")
    for index in range(max(day.vms, 2)):
        item = checks[index] if index < min(day.vms, len(checks)) else None
        place = ("Pro", "Mini", "Air")[index % 3]
        add(
            f"vm:{place.lower()}-{index}", "vm", f"VM {index + 1}", place, item, note=tests[index % 4] if item else None
        )
    for item in checks[day.vms : day.vms + 3]:
        add(f"h:{item['pr']}", "hosted", "Hosted runner", "GitHub", item, note="Linux tests")
    for place, places in (("Pro", 3), ("Mini", 2), ("Air", 2)):
        off = place == "Air" and day.vms < 3  # noqa: PLR2004 - the third machine sleeps on a slow day
        busy = any(row["kind"] == "vm" and row["place"] == place and row["doing"] for row in found)
        state = "off" if off else "busy" if busy else "idle"
        add(f"m:{place.lower()}", "machine", place, place, None, state=state, places=None if off else places)
    add("l:queue", "loop", "Merge queue", "Pro", None, state="busy", note="looks every minute")
    return found


def _spent(changes: list[_Change], since: datetime) -> dict[str, list[float]]:
    """Minutes spent per station by what left it in the window."""
    spent: dict[str, list[float]] = {name: [] for name in ORDER}
    for change in changes:
        for (station, start), (_, end) in zip(change.trail, change.trail[1:], strict=False):
            if end >= since:
                spent[station].append((end - start).total_seconds() / 60)
    return spent


def _measure(
    now: float | None, before: float | None, target: float | None, unit: str, cases: int | None = None
) -> dict[str, Any]:
    return {"now": now, "before": before, "target": target, "unit": unit, "cases": cases}


def _measures(
    day: Scene, items: list[dict[str, Any]], workers: list[dict[str, Any]], lead: float, ready: int
) -> dict[str, Any]:
    trouble = 0.52 if day.held else 0.81
    busy = {kind: sum(row["kind"] == kind and row["state"] == "busy" for row in workers) for kind in ("agent", "vm")}
    bugs = sum(item["kind"] == "bug" and item["station"] != "released" for item in items)
    return {
        "lead_time": _measure(round(lead), 402, None, "min", ready),
        "ask_to_candidate": _measure(round(lead * 1.3), 535, None, "min", round(ready * 0.7)),
        "candidates_per_hour": _measure(round(60 / day.cut, 2), 0.55, 2, "per hour", round(16 * 60 / day.cut)),
        "first_try_green": _measure(trouble, 0.72, 0.9, "share", 58),
        "reruns_per_merge": _measure(None, None, None, "per merge"),
        "bugs_open": _measure(bugs, bugs + 4, None, "bugs"),
        "bugs_found_by_owner": _measure(3, 1.7, None, "bugs"),
        "agents_busy": _measure(busy["agent"], None, None, "agents"),
        "vms_busy": _measure(busy["vm"], None, None, "VMs"),
    }


def _hours(changes: list[_Change], trains: list[_Train], now: datetime, dice: random.Random) -> list[dict[str, Any]]:
    first = (now - WINDOW).replace(minute=0, second=0, microsecond=0)
    rows = []
    for index in range(25):
        start = first + timedelta(hours=index)
        end = start + timedelta(hours=1)
        merged = sum(any(name == "main" and start <= at < end for name, at in change.trail) for change in changes)
        cut = sum(start <= train.published < end and train.published <= now for train in trains)
        closed = sum(
            change.kind == "bug" and any(name == "released" and start <= at < end for name, at in change.trail)
            for change in changes
        )
        opened = dice.choice((0, 0, 1, 1, 2)) if merged else 0
        rows.append(
            {"at": _stamp(start), "merged": merged, "candidates": cut, "bugs_opened": opened, "bugs_closed": closed}
        )
    return rows


def _nothing(now: datetime) -> dict[str, Any]:
    empty = {"count": 0, "oldest_minutes": None, "median_minutes": None, "median_before": None, "left": 0}
    names = "lead_time ask_to_candidate candidates_per_hour first_try_green reruns_per_merge bugs_open"
    names += " bugs_found_by_owner agents_busy vms_busy"
    units = ("min", "min", "per hour", "share", "per merge", "bugs", "bugs", "agents", "VMs")
    return {
        "format": 1,
        "as_of": _stamp(now),
        "since": _stamp(now - WINDOW),
        "stations": [{"id": name, "title": title, **empty} for name, title in STATIONS],
        "items": [],
        "workers": [],
        "candidates": [],
        "hours": [],
        "measures": {name: _measure(None, None, None, unit) for name, unit in zip(names.split(), units, strict=True)},
        "slowest": None,
        "unlisted": 0,
        "gaps": [],
    }


def _go_on(items: list[dict[str, Any]]) -> None:
    """One thing whose first part can be used while somebody makes the second."""
    first = next(item for item in items if item["version"] and item["kind"] == "feature" and item["says"])
    second = next(item for item in items if item["station"] == "building" and not item["stuck"])
    second |= {name: first[name] for name in ("title", "says", "kind", "bead", "asked_by")}


def flow(scene: str, now: datetime) -> dict[str, Any]:
    """The document `sm --format json flow` would print on such a day."""
    document = _nothing(now)
    if scene == "empty":
        return document
    day = _DAYS[scene]
    dice = random.Random(day.seed)  # noqa: S311 - a made-up day, not a secret
    since = now - WINDOW
    changes = _travel(day, now, dice)
    trains = _trains(day, now, changes, dice)
    spent = _spent(changes, since)
    shown = [change for change in changes if change.station != "released" or change.trail[-1][1] >= since]
    shown.sort(key=lambda change: (change.station == "released", -change.trail[-1][1].timestamp()))
    items = [_item(change, now, day, dice) for change in shown[:MOST]]
    usual = {name: median(values) if values else None for name, values in spent.items()}
    for row in document["stations"]:
        here = [change for change in shown if change.station == row["id"]]
        middle = usual[row["id"]]
        row |= {
            "count": len(here),
            "oldest_minutes": max((round((now - c.trail[-1][1]).total_seconds() / 60) for c in here), default=None),
            "median_minutes": None if middle is None else round(middle),
            "median_before": day.before.get(row["id"]),
            "left": len(spent[row["id"]]),
        }
    lead = sum(value for value in usual.values() if value)
    slowest = max((name for name in ORDER if usual[name]), key=lambda name: usual[name] or 0, default=None)
    workers = _workers(day, now, items, dice)
    recent = [train for train in trains if train.state(now)[1] >= since]
    came = {change.key for train in recent if train.state(now)[0] == "accepted" for change in train.holds}
    came |= {change.key for change in shown if change.station == "released"}
    if scene == "busy":
        _go_on(items)
    return document | {
        "items": items,
        "workers": workers,
        "candidates": [
            {
                "version": train.version,
                "state": train.state(now)[0],
                "at": _stamp(train.state(now)[1]),
                "began": _stamp(train.cut),
                "published": _stamp(train.published) if train.published <= now else None,
                "holds": [change.key for change in train.holds],
            }
            for train in reversed(recent)
        ],
        "hours": _hours(changes, trains, now, dice),
        "measures": _measures(day, items, workers, lead, len(came)),
        "slowest": {"station": slowest, "share": round((usual[slowest] or 0) / lead, 2)} if slowest else None,
        "unlisted": max(0, len(shown) - MOST),
        "gaps": list(day.gaps),
    }


_KNOWN = {"bugs_open": 48, "bugs_found_by_owner": 48, "first_try_green": 13, "agents_busy": 2, "vms_busy": 2}
"""How many days ago the records of a measure begin; the others are as old as the record of the changes."""
_RECORD = 16
_LOST = 6
"""This many days ago nobody recorded anything."""


def _slots(now: datetime, days: int) -> list[tuple[datetime, datetime]]:
    if days == 1:
        marks = [now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=hours) for hours in range(23, -1, -1)]
        return [*((mark - timedelta(hours=1), mark) for mark in marks), (marks[-1], now)]
    midnight = now.astimezone(BERLIN).replace(hour=0, minute=0, second=0, microsecond=0)
    begins = [midnight - timedelta(days=back) for back in range(days, -1, -1)]
    return [*pairwise(begins), (now - WINDOW, now)]


def _went(now: float | None, size: int, known: int, dice: random.Random, *, lost: int | None, step: float) -> list[Any]:
    """The values that led to `now`: a walk backwards, empty before the records begin and in the gap."""
    values: list[float | None] = [now]
    value = float(now or 0)
    for back in range(1, size):
        value = max(0.0, value * dice.uniform(1 - step, 1 + step * 1.25))
        values.append(None if now is None or back > known or back == lost else value)
    return values[::-1]


def history(scene: str, now: datetime, days: int) -> dict[str, Any]:
    """The document `sm --format json flow --history --days DAYS` would print on such a day."""
    document, slots = flow(scene, now), _slots(now, days)
    dice, size, hourly = random.Random(days + 5), len(slots), days == 1  # noqa: S311 - made-up days, not a secret
    whole = {"lead_time", "ask_to_candidate", "bugs_open", "bugs_found_by_owner"}

    def row(now_: float | None, known: int, step: float, digits: int | None) -> list[Any]:
        found = _went(now_, size, 9 if hourly and known <= 2 else 99 if hourly else known, dice,  # noqa: PLR2004
                      lost=None if hourly or known > _RECORD else _LOST, step=step)  # fmt: skip
        return [
            value if value is None or index == size - 1 else round(value, digits) for index, value in enumerate(found)
        ]

    measures: dict[str, Any] = {}
    for name, card in document["measures"].items():
        if name == "reruns_per_merge":
            continue
        known = 0 if hourly and name == "first_try_green" else _KNOWN.get(name, _RECORD)
        values = row(
            card["now"], known, 0.05 if hourly else 0.16, None if name in whole else 1 if name.endswith("busy") else 2
        )
        if name == "first_try_green":
            values = [value if value is None else min(1, value) for value in values]
        if known == 0:
            values = [*[None] * (size - 1), card["now"]]
        cases = [
            None if value is None or card["cases"] is None else max(1, round(card["cases"] * dice.uniform(0.6, 1.3)))
            for value in values
        ]
        first = next((index for index, value in enumerate(values) if value is not None), None)
        measures[name] = {
            "unit": card["unit"],
            "target": card["target"],
            "since": None if first is None else _stamp(slots[first][0]),
            "values": values,
            "cases": [*cases[:-1], card["cases"]],
        }
    stations = []
    for station in document["stations"]:
        counts = row(station["count"], _RECORD, 0.12, 0 if station["id"] == "released" else 1)
        minutes = row(station["median_minutes"], _RECORD, 0.14, None)
        left = [None if value is None else max(1, round(station["left"] * dice.uniform(0.6, 1.3))) for value in counts]
        stations.append(
            {
                "id": station["id"],
                "title": station["title"],
                "counts": counts,
                "minutes": minutes,
                "left": [*left[:-1], station["left"]],
            }
        )
    return {
        "format": 1,
        "as_of": _stamp(now),
        "days": days,
        "bucket": "hour" if hourly else "day",
        "since": _stamp(now - timedelta(days=_RECORD)),
        "slots": [{"since": _stamp(since), "until": _stamp(until)} for since, until in slots],
        "measures": measures,
        "stations": stations,
    }


def week(scene: str, now: datetime) -> dict[str, Any]:
    """The document `sm --format json flow --hours 168` would print: the day, and six more that led to it."""
    document = flow(scene, now) | {"since": _stamp(now - WEEK)}
    if scene == "empty":
        return document
    dice = random.Random(len(scene))  # noqa: S311 - a made-up week, not a secret
    past = history(scene, now, 90)

    def usual(values: list[float | None], digits: int | None) -> float | None:
        known = [value for value in values[-8:] if value is not None]
        return round(median(known), digits) if known else None

    first = (now - WEEK).replace(minute=0, second=0, microsecond=0)
    earlier = [first + timedelta(hours=index) for index in range(24 * 6)]
    a_day = sum(row["merged"] for row in document["hours"][1:])
    waking = range(7, 23)
    share = [
        dice.uniform(0.4, 1.4) * a_day / len(waking) if at.astimezone(BERLIN).hour in waking else 0 for at in earlier
    ]
    hours = [{"at": _stamp(at), "merged": round(value)} for at, value in zip(earlier, share, strict=True)]
    before = sum(row["merged"] for row in hours)
    held = round(before * 0.75 / 17)  # what the 17 good ones of those days brought; the rest was out on its own
    done = document["candidates"][-1]["at"] if document["candidates"] else _stamp(now)
    oldest = min(datetime.fromisoformat(done), now - WINDOW)
    trains = []
    for number in range(19, 0, -1):
        cut = oldest - timedelta(hours=7 * (20 - number) + dice.uniform(0, 2))
        built, tested = cut + timedelta(minutes=dice.uniform(15, 22)), cut + timedelta(minutes=dice.uniform(42, 60))
        state = "rejected" if number in {6, 11} else "accepted"
        trains.append({"version": f"1.5.0rc{number}", "state": state, "began": _stamp(cut)})
        trains[-1] |= {"published": _stamp(built), "at": _stamp(tested)}
        trains[-1]["holds"] = [f"b:old-{number}-{index}" for index in range(held)] if state == "accepted" else []
    digits = {"min": None, "share": 2, "per hour": 2}
    measures = {name: dict(card) for name, card in document["measures"].items()}
    for name, card in measures.items():
        if name == "bugs_found_by_owner" and card["now"] is not None:
            card.update(now=11, before=16)
        elif name in past["measures"] and name not in {"bugs_open", "agents_busy", "vms_busy"}:
            card["now"] = usual(past["measures"][name]["values"], digits.get(card["unit"]))
            card["cases"] = card["cases"] and card["cases"] + before
    for station, told in zip(document["stations"], past["stations"], strict=True):
        station["median_minutes"] = usual(told["minutes"], None)
        if station["id"] == "released":
            station["count"] += before - held * 17
    recent = [one for one in trains if datetime.fromisoformat(one["at"]) >= now - WEEK]
    longer = {"hours": [*hours, *document["hours"]], "candidates": [*document["candidates"], *recent]}
    return document | longer | {"measures": measures}


if __name__ == "__main__":
    chosen = sys.argv[1] if len(sys.argv) > 1 else "busy"
    if chosen not in SCENES:
        sys.exit(f"Choose one of: {', '.join(SCENES)}")
    at = datetime.now(UTC).replace(microsecond=0)
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 0  # noqa: PLR2004 - the second word: so many days of history, 7 for the flow of a week
    found = flow(chosen, at) if not days else week(chosen, at) if days == WEEK.days else history(chosen, at, days)
    json.dump(found, sys.stdout, indent=1)
