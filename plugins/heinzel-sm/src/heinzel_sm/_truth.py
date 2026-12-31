"""One truth for every tab: a number that stands on two pages is made here, once, from the same answers of sm.

sm tells the day in several reports, each with its own idea of what counts. Its queue list still names what has just
got in, and a combined pull request beside the changes in it. Its flow calls everything "stuck" that waits, and may
count a test machine the report on the Macs no longer knows. `agree` settles this before a page is built.
"""

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from heinzel_sm import _first, _forecast, _machines, _pulls
from heinzel_sm._facts import words
from heinzel_sm._flow_page import REPOS, FlowDocument, FlowItem, FlowWorker, change_of
from heinzel_sm._machines import Mac
from heinzel_sm._models import (
    Activity,
    DayDone,
    MacNow,
    Queue,
    QueueItem,
    QueueStats,
    Runners,
    Slowest,
    Span,
    TimePart,
    Truth,
    Waiting,
)
from heinzel_sm._pulls import Pull

COMBINED = re.compile(r"\bcombine of \d+ queued changes: #\d")
"""The title sm gives a pull request it made of several others."""
IN_GROUP = re.compile(r"\b(?:batch|combined pull request) #(\d+)")
IS_IN = {"main", "candidate", "released"}
"""The stations of what got in."""
DAY = timedelta(hours=24)
UNSEEN = re.compile(r"^no agent on this mac\b", re.IGNORECASE)
"""How sm says that it sees nobody at a begun change."""
ROBOTS = ("dependabot/", "renovate/")
"""How the branches of a robot that updates packages begin."""
BUMP = re.compile(r"^bump (?:the \S+ group\b.* with \d+ updates?\b|\S+ from \S+ to \S)", re.IGNORECASE)
"""How such a robot words a title when an older sm does not know its author or branch."""
BUNDLED = timedelta(days=7)
"""So long the updates of a robot may wait to be taken in together; after that they are stuck like any other."""
HOUR = timedelta(hours=1)
BERLIN = ZoneInfo("Europe/Berlin")


class Facts(NamedTuple):
    """The answers of sm once they agree, and the numbers more than one tab shows."""

    flow: FlowDocument | None
    queue: Queue
    pulls: list[Pull]
    truth: Truth


def waiting(rows: Sequence[Pull], flow: FlowDocument | None, queue: Queue) -> Waiting | None:
    """How many changes are finished and wait to get in, and how many of them need somebody."""
    if flow is None and queue.problem is not None:
        return None
    left = sum(pull.is_idle for pull in rows)
    return Waiting(all=len(rows), needs=sum(pull.place == "work" for pull in rows) - left, left=left)


def slowest(flow: FlowDocument | None) -> Slowest | None:
    """The step on which a change spends the most time."""
    if flow is None or flow.slowest is None:
        return None
    station = next(one for one in flow.stations if one.id == flow.slowest.station)
    if station.median_minutes is None:
        return None
    return Slowest(station=station.id, title=station.title, minutes=station.median_minutes, share=flow.slowest.share)


def parts(flow: FlowDocument | None) -> list[TimePart]:
    """Where the time goes, step by step, with the longest marked: what the stations of the flow say."""
    longest = slowest(flow)
    return [
        TimePart(
            name=one.title,
            minutes=one.median_minutes,
            text=words(one.median_minutes),
            longest=longest is not None and one.id == longest.station,
        )
        for one in (flow.stations if flow else ())
        if one.median_minutes is not None and one.id != "candidate"  # it is there until the next stable version comes
    ]


def to_main(flow: FlowDocument | None, stats: QueueStats | None) -> float | None:
    """How long a change whose tests are green usually waits until it is in."""
    if flow is not None:
        return next((one.median_minutes for one in flow.stations if one.id == "queue"), None)
    return stats.queued_to_merged_median_minutes if stats else None


def _arrivals(flow: FlowDocument, span: timedelta) -> list[tuple[datetime, int]]:
    """How many got in in each hour of a time; of the hour that was half over then, only those with a known time."""
    since = flow.as_of - span
    steps = [[step.at for step in item.trail if step.station == "main"] for item in flow.items]
    arrived = [found[-1] for found in steps if found]
    counts: list[tuple[datetime, int]] = []
    for hour in flow.hours:
        if hour.at <= since - HOUR:
            continue
        named = sum(max(hour.at, since) <= at < hour.at + HOUR for at in arrived)
        if hour.merged is not None or named:
            counts.append((max(hour.at, since), max(hour.merged or 0, named) if hour.at >= since else named))
    return counts


def got_in(flow: FlowDocument, span: timedelta) -> int | None:
    """The changes that got in within a time."""
    counts = _arrivals(flow, span)
    return sum(count for _, count in counts) if counts else None


def done(flow: FlowDocument, span: timedelta) -> int:
    """The changes that came to the owner's Macs within a time: the one sum of a day and of a week.

    A long time has more of them than sm lists by name. Then what a test version held counts by its keys, and what was
    out on its own by the number of the last station.
    """
    since = flow.as_of - span
    named = {item.key for item in flow.items if item.ready and item.ready > since}
    held = {key for one in flow.candidates if one.state == "accepted" and one.at > since for key in one.holds}
    last = next((one.count for one in flow.stations if one.id == "released"), None)
    listed = [item for item in flow.items if item.station == "released"]
    is_split = all(item.repo != "core" for item in listed)  # a stable version repeats what its test versions held
    return len(named | held) + (max(0, last - len(listed)) if last and flow.cut and is_split else 0)


def days(week: FlowDocument) -> list[DayDone]:
    """The last 7 days one by one; the first begins at this hour, the last ends now."""
    since, counts = week.as_of - _first.SPANS["week"], _arrivals(week, _first.SPANS["week"])
    done = [(one.at.astimezone(BERLIN).date(), one.state) for one in week.candidates if since < one.at <= week.as_of]
    first, last = since.astimezone(BERLIN).date(), week.as_of.astimezone(BERLIN).date()
    found: list[DayDone] = []
    for day in (first + timedelta(days=index) for index in range((last - first).days + 1)):
        merged = [count for at, count in counts if at.astimezone(BERLIN).date() == day]
        states = [state for at, state in done if at == day]
        passed, failed = states.count("accepted"), states.count("rejected")
        found.append(DayDone(day=day, merged=sum(merged) if merged else None, passed=passed, failed=failed))
    return found


def merged_day(flow: FlowDocument | None, stats: QueueStats | None) -> int | None:
    """The changes that got in within 24 hours."""
    if flow is None:
        return stats.merged_24h if stats else None
    return got_in(flow, DAY)


def merged_week(activity: Activity, stats: QueueStats | None) -> int | None:
    """The pull requests merged in 7 days as GitHub counts them, so also those that never were in the queue."""
    if activity.problem is None and activity.prs_complete:
        return activity.merged_week
    return stats.merged_7d if stats else None


def _combined(flow: FlowDocument | None, queue: Queue) -> set[tuple[str, int]]:
    """The pull requests sm made of others: each change in one is counted by itself, the group never."""
    found = {(_repo(row), row.number) for row in queue.items if row.number and COMBINED.search(row.title)}
    for row in queue.items:
        groups = [str(row.batch_pr or ""), *IN_GROUP.findall(row.reason)]
        found |= {(_repo(row), int(number)) for number in groups if number}
    if flow is not None:
        found |= {(item.repo or "", item.pr) for item in flow.items if item.pr and COMBINED.search(item.title)}
    return {(repo, number) for repo, number in found if number}


def _repo(row: QueueItem) -> str:
    return REPOS.get(row.repo.rsplit("/", 1)[-1], row.repo)


def _without(flow: FlowDocument, groups: set[tuple[str, int]]) -> FlowDocument:
    """The flow without the combined pull requests, neither listed nor counted."""
    out = [item for item in flow.items if (item.repo or "", item.pr or 0) in groups and item.station not in IS_IN]
    if not out:
        return flow
    stations = [
        one.model_copy(update={"count": max(0, one.count - sum(item.station == one.id for item in out))})
        if one.count is not None
        else one
        for one in flow.stations
    ]
    keys = {item.key for item in out}
    items = [item for item in flow.items if item.key not in keys]
    return flow.model_copy(update={"items": items, "stations": stations})


def _change(row: QueueItem, flow: FlowDocument | None) -> FlowItem | None:
    """The change a pull request of the queue belongs to, as the flow knows it."""
    repo = REPOS.get(row.repo.rsplit("/", 1)[-1])
    key = change_of(flow, repo, row.number) if repo else None
    return next((one for one in flow.items if one.key == key), None) if flow and key else None


def _known_as(row: QueueItem, change: FlowItem | None) -> QueueItem:
    """The pull request under the title its change has: one change has one name on every tab."""
    return row if change is None else row.model_copy(update={"title": change.title})


def _is_robots(item: FlowItem) -> bool:
    """Use the author type from sm, with branch and title hints for older or incomplete records."""
    if item.author_is_bot is not None:
        return item.pr is not None and item.author_is_bot
    if item.branch:
        return item.branch.startswith(ROBOTS)
    return item.pr is not None and not (item.bead or item.asked_by) and BUMP.search(item.title) is not None


def _bundled(item: FlowItem, now: datetime) -> FlowItem:
    """An automatic update of the last days waits for the others; nobody has to do anything about it."""
    if item.station not in _first.STANDS or now - item.since > BUNDLED or not _is_robots(item):
        return item
    says = "goes in together with the other automatic updates" if item.stuck else item.waits
    return item.model_copy(update={"stuck": None, "waits": says, "is_update": True})


def _told(item: FlowItem, pull: Pull | None) -> FlowItem:
    """The change with one reason: `stuck` when somebody has to do something, `waits` when it goes on by itself.

    That no agent on this Mac works on it is neither: sm does not see the agents of the other Macs.
    """
    if pull is not None:
        is_stuck, says = pull.place == "work" and not pull.is_idle, pull.says
        if pull.is_idle:
            says = f"has been left for {pull.queued_days} days"
    elif item.stuck is not None and UNSEEN.search(item.stuck):
        return item.model_copy(update={"stuck": None, "is_left": True})
    elif item.stuck is not None:
        who, says = _pulls.mover(item.stuck) or ("builder", item.stuck)
        is_stuck = who in {"builder", "review", "main"}
    else:
        return item
    return item.model_copy(
        update={
            "stuck": (says or "needs work") if is_stuck else None,
            "waits": None if is_stuck else says or None,
            "is_update": item.is_update and not is_stuck,  # one that is in the queue on its own is like any other
        }
    )


def _crew(macs: Sequence[Mac], now: datetime) -> list[FlowWorker]:
    """The Macs and the test machines at work in them, from the report the Machines tab is made of."""
    found: list[FlowWorker] = []
    for mac in macs:
        name, slots = mac.name[:1].upper() + mac.name[1:], mac.slots or []
        found.append(
            FlowWorker(
                key=f"m:{mac.name}",
                kind="machine",
                title=name,
                place=name,
                state="off" if mac.state in {"off", "silent"} else "busy" if _machines.busy_slots(slots) else "idle",
                places=None if mac.slots is None else len(slots),
                note=mac.says,
            )
        )
        found += [
            FlowWorker(
                key=f"vm:{slot.key}",
                kind="vm",
                title="A test machine",
                place=name,
                state="busy",
                doing=slot.item,
                since=None if slot.minutes is None else now - timedelta(minutes=slot.minutes),
                note=slot.job or None,
            )
            for slot in slots
            if slot.state == "busy"
        ]
    return found


def _settled(flow: FlowDocument, rows: Sequence[Pull], macs: Sequence[Mac], read_at: datetime | None) -> FlowDocument:
    """The flow with the reasons, the Macs and the machines at work every other tab shows."""
    pulls = {pull.item: pull for pull in rows if pull.item}
    update: dict[str, object] = {"items": [_told(item, pulls.get(item.key)) for item in flow.items]}
    if macs:
        others = [one for one in flow.workers if one.kind not in {"machine", "vm"}]
        update["workers"] = [*others, *_crew(macs, read_at or flow.as_of)]
        if measure := flow.measures.get("vms_busy"):
            busy = sum(_machines.busy_slots(mac.slots or ()) for mac in macs)
            update["measures"] = flow.measures | {"vms_busy": measure.model_copy(update={"now": float(busy)})}
    return flow.model_copy(update=update)


class Told(NamedTuple):
    """The answers of sm that more than one tab is made of, as they were read."""

    flow: FlowDocument | None
    week: FlowDocument | None
    queue: Queue
    runners: Runners
    activity: Activity
    macs: Sequence[MacNow] = ()


def stay(flow: FlowDocument, macs: Sequence[MacNow]) -> str:
    """The newest good test version, when a newer one failed and no Mac runs that; else empty."""
    done = sorted((one for one in flow.candidates if one.state in _first.DONE), key=lambda one: one.at)
    good = next((one.version for one in reversed(done) if one.state == "accepted"), "")
    runs = {mac.version for mac in macs if mac.channel != "stable"}
    return good if runs and done and done[-1].state == "rejected" and done[-1].version not in runs else ""


def _judged(told: Told, known: FlowDocument, truth: Truth, value: Queue) -> Truth:
    """The numbers with the one sentence about them, for 24 hours and for 7 days."""
    spans: dict[Span, FlowDocument] = {"day": known}
    if told.week:
        spans["week"] = told.week
    facts = _first.Known(
        flow=known,
        spans=spans,
        merged={"day": truth.merged_day, "week": truth.changes_week},
        done=truth.done,
        waiting=truth.waiting,
        main=_pulls.main(value),
        needs=_first.needs([told.queue.problem, told.runners.problem, told.activity.problem]),
        stay=stay(known, told.macs),
    )
    said = {"first": _first.both(facts), "next": _first.coming(facts), "stay": facts.stay}
    return truth.model_copy(update=said)


def agree(told: Told, now: datetime) -> Facts:
    """The answers of sm without what they contradict each other in, and every number more than one tab shows."""
    flow, week, queue, runners, activity, _ = told
    groups = _combined(flow, queue)
    known = _without(flow, groups) if flow else None
    if known is not None:  # a title from a pull request loses the kind its mark shows
        named = [item.model_copy(update={"title": _pulls.title_of(item.title)}) for item in known.items]
        known = known.model_copy(update={"items": [_bundled(item, known.as_of) for item in named]})
    found = [(row, _change(row, known)) for row in queue.items if (_repo(row), row.number) not in groups]
    kept = [_known_as(row, change) for row, change in found if change is None or change.station not in IS_IN]
    value = queue.model_copy(update={"items": kept})  # what the forecast of the queue is about stays as sm said it
    rows = _pulls.pulls(value, runners, known, now)
    is_old = runners.read_at is None or now - runners.read_at > timedelta(minutes=runners.stale_minutes)
    macs = _machines.macs(runners, known)
    truth = Truth(
        waiting=waiting(rows, known, queue),
        slowest=slowest(known),
        to_main_minutes=to_main(known, queue.stats),
        done={
            "day": done(known, _first.SPANS["day"]) if known else None,
            "week": done(week, _first.SPANS["week"]) if week else None,
        },
        merged_day=merged_day(known, queue.stats),
        changes_week=got_in(week, _first.SPANS["week"]) if week else None,
        days=days(week) if week else [],
        merged_week=merged_week(activity, queue.stats),
    )
    value = value.model_copy(update={"waiting": truth.waiting, "next_minutes": _forecast.soonest(queue)})
    if queue.stats is not None:
        said = {
            "merged_24h": truth.merged_day or 0,
            "merged_7d": truth.changes_week or truth.merged_week or 0,
            "queued_to_merged_median_minutes": truth.to_main_minutes,
        }
        value = value.model_copy(update={"stats": queue.stats.model_copy(update=said)})
    settled = _settled(known, rows, () if is_old else macs, runners.read_at) if known else None
    return Facts(settled, value, rows, _judged(told, settled, truth, value) if settled else truth)
