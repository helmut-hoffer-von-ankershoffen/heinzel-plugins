"""The first answers of the first page: how the day goes and why, what only a person can do, what each Mac runs.

Nothing is measured here. The numbers come from `_truth`, so they are those of every other tab, and a word like "more
than on a usual day" stands only where the days before are known.
"""

from collections.abc import Sequence
from datetime import timedelta
from statistics import median
from typing import NamedTuple

from heinzel_sm._facts import words
from heinzel_sm._flow_page import FlowCandidate, FlowDocument
from heinzel_sm._flow_past import FlowHistory
from heinzel_sm._models import ChannelNow, MacNow, Mood, Need, Problem, Today, Truth
from heinzel_sm._performance import PerformanceHost
from heinzel_sm._pulls import Main

MOODS: dict[Mood, str] = {
    "good": "Today goes well.",
    "mixed": "Today is mixed.",
    "bad": "Today goes badly.",
    "unknown": "Nobody can say yet how today goes.",
}
DAY = timedelta(hours=24)
MOST_REASONS = 3
WEEK = 7
SAME = 0.15
"""A count this close to a usual day is as many."""
FEW = 0.6
"""Under this share of a usual day a count is a reason to call the day mixed."""
NOTABLE, MUCH = 1.25, 1.5
"""From which factor on a longer way is said, and from which it is a reason to call the day mixed."""
BY_HAND = {"missing", "gh-missing", "signed-out", "unconfigured"}
"""Problems of sm only a person at this Mac can solve."""


class Known(NamedTuple):
    """What the answers are made of, besides the flow and the numbers every tab shows."""

    main: Main | None = None
    history: FlowHistory | None = None
    problems: Sequence[Problem | None] = ()
    macs: Sequence[PerformanceHost] = ()
    channels: Sequence[ChannelNow] = ()


class _Reasons(NamedTuple):
    worst: list[str]
    but: list[str]
    good: list[str]
    said: list[str]
    """Worth a word, but the day is neither better nor worse for it."""


def usual_day(history: FlowHistory | None) -> float | None:
    """How many changes got in on a usual one of the seven days before this one; None while fewer are recorded."""
    stays = history.days.stations.get("queue") if history and history.days else None
    before = [count for count in (stays.left[-WEEK - 1 : -1] if stays else ()) if count is not None]
    return median(before) if len(before) == WEEK else None


def _versions(done: Sequence[FlowCandidate], found: _Reasons) -> None:
    """What became of the test versions of 24 hours."""
    if not done:
        return
    passed = sum(one.state == "accepted" for one in done)
    many = len(done)
    if not passed:
        found.worst.append(
            "the new test version failed its tests"
            if many == 1
            else f"none of the {many} new test versions passed its tests"
        )
        return
    if max(done, key=lambda one: one.at).state == "rejected":
        found.but.append("the newest test version failed its tests")
    share = f"all {many}" if passed == many else f"{passed} of {many}"
    found.good.append(
        "the new test version passed its tests" if many == 1 else f"{share} new test versions passed their tests"
    )


def _got_in(flow: FlowDocument, truth: Truth, usual: float | None, found: _Reasons) -> None:
    """How much got in, against a usual day where one is known."""
    count = truth.merged_day
    if count is None:
        return
    waits = truth.waiting.all if truth.waiting else 0
    if not count:
        if waits:
            found.worst.append(
                f"nothing got into the program within 24 hours, though {waits} {'waits' if waits == 1 else 'wait'}"
            )
        return
    says = f"{count} {'change' if count == 1 else 'changes'} got into the program within 24 hours"
    left = next((one.left for one in flow.stations if one.id == "queue"), None)
    if not usual or left is None:
        found.good.append(says)
    elif left < usual * FEW:
        found.but.append(f"only {says}, fewer than on a usual day")
    elif left < usual * (1 - SAME):
        found.said.append(f"{says}, fewer than on a usual day")
    else:
        found.good.append(f"{says}, {'more than' if left > usual * (1 + SAME) else 'as many as'} on a usual day")


def _way(flow: FlowDocument, found: _Reasons) -> None:
    """Whether a change needs longer than in the days before."""
    took = flow.measures.get("lead_time")
    if took is None or not took.now or not took.before:
        return
    slower = f"a change takes longer until it can be installed: {words(took.now)} instead of {words(took.before)}"
    if took.now >= took.before * NOTABLE:
        (found.but if took.now >= took.before * MUCH else found.said).append(slower)
    elif took.now * NOTABLE <= took.before:
        found.good.append(f"a change can be installed sooner: after {words(took.now)} instead of {words(took.before)}")


def _sentence(text: str) -> str:
    return f"{text[:1].upper()}{text[1:]}."


def verdict(flow: FlowDocument, truth: Truth, main: Main | None, usual: float | None) -> Today:
    """The day in a sentence and the reasons, the worst first; a day without a record is not called good."""
    found = _Reasons([], [], [], [])
    if main and (main.state == "red" or (main.state == "running" and main.before == "red")):
        found.worst.append("the program does not pass its tests, and nothing gets in until it does")
    elif main and main.held:
        found.but.append("nothing gets in now, somebody holds it")
    done = [one for one in flow.candidates if one.state in {"accepted", "rejected"} and one.at > flow.as_of - DAY]
    _versions(done, found)
    _got_in(flow, truth, usual, found)
    _way(flow, found)
    mood: Mood = "bad" if found.worst else "mixed" if found.but else "good" if found.good else "unknown"
    ordered = [*found.worst, *found.but, *found.good, *(() if mood == "good" else found.said)][:MOST_REASONS]
    room = MOST_REASONS - len(ordered) if mood == "good" else 0
    but = " ".join(f"But {text}." for text in found.said[:room])
    return Today(mood=mood, says=MOODS[mood], why=" ".join(map(_sentence, ordered)), but=but)


def needs(problems: Sequence[Problem | None]) -> list[Need]:
    """What goes on only when the owner does something: a sign-in that ended, a program that is missing."""
    found = {one.message: Need(says=one.message, how=one.fix or "") for one in problems if one and one.kind in BY_HAND}
    return list(found.values())


def build(flow: FlowDocument, truth: Truth, known: Known) -> Today:
    """The first answers of the page."""
    macs = [
        MacNow(name=one.host[:1].upper() + one.host[1:], version=one.version, channel=one.channel, at=one.sampled_at)
        for one in known.macs
        if one.version
    ]
    return verdict(flow, truth, known.main, usual_day(known.history)).model_copy(
        update={
            "needs": needs(known.problems),
            "macs": macs,
            "stable": next((one for one in known.channels if one.name == "Stable" and one.version), None),
        }
    )
