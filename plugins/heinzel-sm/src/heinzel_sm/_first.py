"""The first sentence of every tab: one judgement of the time the reader chose, made here once and shown word for word.

Red: hz does not pass its own tests, nothing gets in, or no test version came through. What is stuck says since when,
whether somebody mends it and what waits for it; if nobody is on it, that is red, too. Amber: something waits for the
owner, somebody holds everything back, a change stands for more than a day, or the newest test version failed. Grey:
nobody knows whether hz passes its tests. Green: none of these. What a single tab knows besides, such as issues to be
done at once, stands on that tab without a colour of its own. A good day that got worse in something says so in the same
sentence, after a "but": the two worst things at most.
"""

import math
import re
from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta
from itertools import chain
from statistics import median
from typing import NamedTuple

from heinzel_sm._facts import MINUTE
from heinzel_sm._flow_page import FlowCandidate, FlowDocument, FlowMeasure
from heinzel_sm._models import First, Mood, Need, Next, Problem, Repair, Span, Waiting
from heinzel_sm._pulls import Main

SPANS: dict[Span, timedelta] = {"day": timedelta(hours=24), "week": timedelta(days=7)}
GOOD: dict[Span, str] = {"day": "Today goes well.", "week": "This week went well."}
WITHIN: dict[Span, str] = {"day": "within 24 hours", "week": "within 7 days"}
UNKNOWN = "Nobody can say yet how it goes."
DAY = timedelta(hours=24)
STANDS = {"review", "checks", "queue"}
"""Where a change should not stay for a day: before, somebody works on it; after, it only waits for a version."""
FEWEST = 3
"""Under this many finished test versions there is no usual time."""
DONE = {"accepted", "rejected"}
BY_HAND = {"missing", "gh-missing", "signed-out", "unconfigured"}
"""Problems of sm only a person at this Mac can solve."""


class _Watched(NamedTuple):
    """A number that can get worse, and the words when it did, as the first thing and as the second."""

    key: str
    first: str
    second: str
    up: bool = False
    """Whether more of it is better."""
    other: str = ""
    """The number of the same thing taken from elsewhere: when it got better, the plain word would be wrong below it."""
    narrow: tuple[str, str] = ("", "")
    """Both words then: they say of what part it is true."""


BEFORE: dict[Span, str] = {"day": "in the days before", "week": "in the week before"}
WATCHED = (
    _Watched(
        "lead_time",
        "slower than {before}",
        "it is slower",
        other="ask_to_candidate",
        narrow=("a begun change takes longer than {before}", "a begun change takes longer"),
    ),
    _Watched("candidates_per_hour", "with fewer test versions than {before}", "fewer test versions were made", up=True),
    _Watched(
        "first_try_green",
        "fewer tests passed at the first try than {before}",
        "fewer tests passed at the first try",
        up=True,
    ),
    _Watched("bugs_open", "more bugs are open than a week ago", "more bugs are open"),
    _Watched("bugs_found_by_owner", "more bugs were found than {before}", "more bugs were found"),
)
"""In the order they are said; `lead_time` stands for both ways to the Macs, unless they went different ways."""
WORSE = 1.1
"""From a tenth on something got worse; less is the difference between two days."""


ALIKE = 1.03
"""Up to here the page itself says "as before" (`isSame` in views/flow/model.js)."""
SMALL = 0.1
"""Below this a number is printed with two digits."""


class Known(NamedTuple):
    """What the judgement is made of. `flow` is that of 24 hours, `spans` has one for each time that can be chosen."""

    flow: FlowDocument
    spans: dict[Span, FlowDocument]
    merged: dict[Span, int | None]
    done: dict[Span, int | None]
    """What came to the owner's Macs: the one sum the page names. `merged` only tells whether anything moves."""
    waiting: Waiting | None = None
    main: Main | None = None
    needs: Sequence[Need] = ()
    stay: str = ""
    """The version the Macs stay on because a newer one failed; empty: none did, or nobody knows what they run."""


def needs(problems: Sequence[Problem | None]) -> list[Need]:
    """What goes on only when the owner does something: a sign-in that ended, a program that is missing."""
    found = {one.message: Need(says=one.message, how=one.fix or "") for one in problems if one and one.kind in BY_HAND}
    return list(found.values())


def _began(one: FlowCandidate) -> datetime:
    return one.began or one.at


def usual_minutes(trains: Sequence[FlowCandidate]) -> float | None:
    """From the beginning of a test version to the end of its tests, as a rule."""
    took = [(one.at - one.began).total_seconds() / MINUTE for one in trains if one.state in DONE and one.began]
    return median(took) if len(took) >= FEWEST else None


def coming(known: Known) -> Next | None:
    """The test version that comes next, and about when; None when nothing waits for one."""
    whole = usual_minutes(max(known.spans.values(), key=lambda one: len(one.candidates)).candidates)
    made = max((one for one in known.flow.candidates if one.state not in DONE), key=_began, default=None)
    if made is not None:
        due = made.began + timedelta(minutes=whole) if made.began and whole is not None else None
        held = len(made.holds) or None
        return Next(version=made.version, began=_began(made), due=due, changes=held, usual_minutes=whole)
    waiting = next((one.count for one in known.flow.stations if one.id == "main"), None)
    return Next(changes=waiting, usual_minutes=whole) if waiting else None


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _standing(flow: FlowDocument, idle: int) -> int:
    """The changes that stand for more than a day; those left for days are no news and no alarm."""
    old = sum(item.station in STANDS and not item.is_update and flow.as_of - item.since > DAY for item in flow.items)
    return max(0, old - idle)


def _alone(flow: FlowDocument) -> int:
    """The changes that are stuck and nobody is on them: the same the picture calls so."""
    helped = {one.doing for one in flow.workers if one.kind == "agent" and one.state == "busy"}
    return sum(bool(item.stuck) and item.station != "asked" and item.key not in helped for item in flow.items)


class _Found(NamedTuple):
    """What was found: its few words, one sentence more, and since when it is so."""

    mood: Mood
    lead: str
    more: str = ""
    since: datetime | None = None
    what: str = ""
    """What is stuck; then `more` says what waits for it, and `mends` whether somebody is on it."""
    mends: str = ""
    is_alone: bool = False
    helped: datetime | None = None
    due: datetime | None = None
    when: str = ""


MENDS: dict[Repair, str] = {
    "in": "A repair got in, its tests run.",
    "tested": "There is a repair, it is being tested.",
    "failing": "There is a repair, but it does not pass its tests yet.",
    "agent": "An agent is on it.",
    "nobody": "Nobody is on it.",
    "unknown": "Nobody can say whether somebody is on it.",
    "": "",
}
"""What sm knows of the repair of a red main: its queue marks one, and an issue somebody took can be about it."""


UNSURE: set[Repair] = {"agent", "tested", "failing"}
"""Somebody is on it, and no answer of sm tells when that ends."""


def _waits(known: Known) -> str:
    """What stands until main is mended: which changes, by the step the picture shows them at, and the test version.

    Those that are built go on; only what is tested has to get in next.
    """
    is_begun = any(one.state not in DONE for one in known.flow.candidates)
    many = known.waiting.all if known.waiting else 0
    changes = "" if not many else f"the {f'{many} changes' if many > 1 else 'one change'} being tested cannot get in"
    found = [part for part in (changes, "" if is_begun else "no new test version begins") if part]
    return f"Until it is mended, {' and '.join(found)}." if found else ""


def _decided(span: Span, known: Known) -> list[FlowCandidate]:
    """The test versions whose tests ended in the time, the newest last."""
    flow = known.spans.get(span) or known.flow
    return sorted((one for one in flow.candidates if one.state in DONE and one.at > flow.as_of - SPANS[span]), key=_at)


def _stopped(span: Span, known: Known) -> Iterator[_Found]:
    """Why nothing gets in, or nothing comes out.

    Yields:
        Each reason, the gravest first.
    """
    main, done = known.main, _decided(span, known)
    if main and (main.state == "red" or (main.state == "running" and main.before == "red")):
        is_red = main.state == "red"
        yield _Found(
            "bad",
            "Stuck.",
            _waits(known),
            main.since,
            "hz does not pass its own tests." if is_red else "hz did not pass its own tests, they run again.",
            MENDS[main.repair],
            main.repair == "nobody",
            main.helped,
            main.due,
            "When it is mended is not known yet." if main.repair in UNSURE and not main.due else "",
        )
    if known.merged.get(span) == 0 and known.waiting and known.waiting.all:
        waits = _plural(known.waiting.all, "change waits.", "changes wait.")
        yield _Found("bad", f"Nothing got in {WITHIN[span]}.", waits)
    if done and not any(one.state == "accepted" for one in done):
        made = _plural(len(done), "was made.", "were made.")
        yield _Found("bad", f"No test version passed its tests {WITHIN[span]}.", made)


def _held(span: Span, known: Known) -> Iterator[_Found]:
    """What waits for somebody, or stands still.

    Yields:
        Each reason, the owner's own first.
    """
    if known.needs:
        first, more = known.needs[0].says, len(known.needs) - 1
        lead = f"{more + 1} things wait for you." if more else "One thing waits for you."
        yield _Found("mixed", lead, first if first.endswith((".", "!", "?")) else f"{first}.")
    if known.main and known.main.held:
        yield _Found("mixed", "Somebody holds everything back.", "Nothing gets in until that ends.")
    if alone := _alone(known.flow):
        yield _Found(
            "mixed", _plural(alone, "change is stuck and nobody is on it.", "changes are stuck and nobody is on them.")
        )
    if stands := _standing(known.flow, known.waiting.left if known.waiting else 0):
        yield _Found("mixed", f"{_plural(stands, 'change stands', 'changes stand')} still for more than a day.")
    done = _decided(span, known)
    if done and done[-1].state == "rejected":
        macs = "Your Macs stay on the one before." if known.stay else "What it held goes into the next one."
        yield _Found("mixed", "The newest test version failed its tests.", macs)


def _untold(known: Known) -> Iterator[_Found]:
    """What nobody knows of the program: no alarm, and no good day either.

    Yields:
        The one thing not known.
    """
    if known.main and known.main.before == "unknown" and known.main.state == "running":
        yield _Found("unknown", "The program is being tested.", "Nobody knows yet whether it passes.")
    elif known.main and known.main.state == "unknown":
        yield _Found("unknown", "Nobody can say whether the program passes its tests.")


def _at(one: FlowCandidate) -> datetime:
    return one.at


def _reads(value: float, unit: str | None) -> float:
    """The number as the page prints it: what looks the same there did not get worse here."""
    return round(value) if unit == "bugs" else round(value, 2 if unit == "share" or value < SMALL else 1)


def _grew(value: FlowMeasure | None, *, up: bool = False) -> float:
    """How many times worse a number is than before, 1 for the same or better; `up`: more of it is better."""
    if value is None or value.now is None or value.before is None:
        return 1
    if _reads(value.now, value.unit) == _reads(value.before, value.unit):
        return 1
    few = 1 if value.unit == "bugs" else 0  # one bug instead of none is no doubling
    now, before = value.now + few, value.before + few
    low, high = (now, before) if up else (before, now)
    return 1 if high <= low else high / low if low else math.inf


def _worsened(span: Span, known: Known) -> str:
    """The two things that got worse the most, as the end of a sentence that begins well."""
    measures, found = (known.spans.get(span) or known.flow).measures, list[tuple[float, _Watched]]()
    for one in WATCHED:
        if (worse := _grew(measures.get(one.key), up=one.up)) >= WORSE:
            is_split = one.other and _grew(measures.get(one.other), up=not one.up) > ALIKE
            words = one._replace(first=one.narrow[0], second=one.narrow[1]) if is_split else one
            found.append((worse, words))
    worst = [one for _, one in sorted(found, key=lambda pair: -pair[0])[:2]]
    said = [one for _, one in found if one in worst]
    return ", and ".join([said[0].first.format(before=BEFORE[span]), *(one.second for one in said[1:])]) if said else ""


def spoken(first: First) -> str:
    """The judgement as one sentence, for a terminal."""
    lead = first.lead.removesuffix(".")
    return f"{lead}: {first.what}" if first.what else f"{lead}, but {first.but}." if first.but else first.lead


def after(first: First) -> str:
    """What follows the judgement: who mends what is stuck and that nobody knows when, then the rest."""
    return " ".join(filter(None, (first.mends, first.when, first.rest)))


def inside(first: First) -> str:
    """The judgement alone, to stand after a colon."""
    words = spoken(first) if first.what else first.lead
    return f"{words[:1].lower()}{words[1:].removesuffix('.')}"


def lines(first: First) -> list[str]:
    """All that follows the judgement, a line for each thing said."""
    worse = f"But {first.but}.".replace(", and ", ".\nAnd ").split("\n") if first.but else []
    return [*worse, *filter(None, re.split(r"(?<=[.!?]) ", after(first)))]


def sentence(span: Span, known: Known) -> First:
    """How it goes, in one judgement: what is wrong first, then what came to the Macs and whose turn it is.

    What is stuck stands alone: who mends it and what waits for it are more than any number then.
    """
    merged = known.merged.get(span)
    good = _Found("good", GOOD[span]) if merged is not None or _decided(span, known) else _Found("unknown", UNKNOWN)
    found = next(chain(_stopped(span, known), _held(span, known), _untold(known)), good)
    done = None if found.what else known.done.get(span)
    came = f"{_plural(done, 'change', 'changes')} came to your Macs." if done else ""
    yours = "" if known.needs else "You need do nothing."
    rest = " ".join(filter(None, (found.more, came, yours)))
    but = _worsened(span, known) if found.mood == "good" else ""
    return First(
        mood=found.mood,
        lead=found.lead,
        what=found.what,
        mends=found.mends,
        is_alone=found.is_alone,
        helped=found.helped,
        due=found.due,
        when=found.when,
        but=but,
        since=found.since,
        rest=rest,
    )


def both(known: Known) -> dict[Span, First]:
    """The sentence for each time that can be chosen."""
    return {span: sentence(span, known) for span in SPANS}
