"""The Releases tab: which version is on which channel, what is on its way there, and the release candidates of a day.

Two sources say something about a release candidate. `sm flow` knows when each one was cut, published and decided, and
the changes aboard; `sm why` and the release receipts know the step it is in and when that ends as a rule. This module
joins them by version and guesses nothing: a time nobody recorded stays None, and so does the number of changes.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from heinzel_sm._flow_page import FlowCandidate, FlowDocument, one_line
from heinzel_sm._models import Candidate, ChannelNow, Page, PageRow, Problem, Releases, Truth, plugin_version

type TrainState = Literal["building", "testing", "accepted", "rejected"]
STATES: dict[str, TrainState] = {"accepted": "accepted", "rejected": "rejected", "tail running": "testing"}
"""sm's words for the stage of a candidate; every other stage comes before its publication."""
CHANNELS = ("Dev", "Beta", "Stable")
MOST = 200
MOST_WORDS = 200


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Train(_Frozen):
    """A version on its way or through: a release candidate, or a release in flight."""

    version: str
    is_release: bool = Field(default=False, description="A release in flight, not a candidate.")
    state: TrainState
    began: AwareDatetime | None = Field(default=None, description="When it was cut.")
    published: AwareDatetime | None = Field(default=None, description="When it was published and its tests began.")
    at: AwareDatetime | None = Field(default=None, description="When it passed or did not pass.")
    changes: int | None = Field(default=None, ge=0, description="None: nobody recorded what it holds.")
    stage: str = Field(default="", description="The step it is in, in sm's words.")
    next_stage: str = ""
    expected: AwareDatetime | None = Field(default=None, description="When sm expects the next step or the release.")
    testflight: str = ""
    blockers: list[str] = Field(default_factory=list[str])


class ReleasesPage(_Frozen):
    """The Releases tab as data: channels, trains, and the page behind the folds."""

    title: str = "Releases"
    read_at: AwareDatetime | None = Field(default=None, description="When sm looked at the releases.")
    age_minutes: float = 0
    is_stale: bool = False
    problem: Problem | None = None
    channels: list[ChannelNow] = Field(default_factory=list[ChannelNow])
    trains: list[Train] = Field(default_factory=list[Train], description="Newest first.")
    waiting: int | None = Field(default=None, description="Changes on main that wait for a candidate; None: unknown.")
    truth: Truth = Field(default_factory=Truth, description="The numbers that stand on other tabs too.")
    flow: FlowDocument | None = Field(default=None, description="For the stories of the changes aboard.")
    more: Page = Field(description="Targets, levers, tokens, stages and products: what stands behind the folds.")
    plugin_version: str = Field(default_factory=plugin_version)


def _from_flow(one: FlowCandidate) -> Train:
    states: dict[str, TrainState] = {"published": "testing", "building": "building"}
    state = states.get(one.state) or STATES[one.state]
    is_done = state in {"accepted", "rejected"}
    return Train(
        version=one.version,
        state=state,
        began=one.began or (one.at if state == "building" else None),
        published=one.published or (one.at if state == "testing" else None),
        at=one.at if is_done else None,
        changes=len(one.holds) or None,
    )


def _from_sm(one: Candidate, read_at: datetime | None) -> Train:
    """What `sm why` and the receipts say; times only where they say from when they count."""
    since = read_at - timedelta(minutes=one.elapsed_minutes) if read_at and one.elapsed_minutes is not None else None
    is_done = one.stage in {"accepted", "rejected"}
    return Train(
        version=one.version,
        state=STATES.get(one.stage, "building"),
        began=since if one.elapsed_from != "release creation" else None,
        published=since if one.elapsed_from == "release creation" else None,
        stage="" if is_done else one_line(one.stage)[:MOST_WORDS],
        next_stage="" if is_done else one_line(one.next_stage)[:MOST_WORDS],
        expected=read_at + timedelta(minutes=one.eta_minutes)
        if read_at and one.eta_minutes is not None and one.eta_minutes > 0 and not is_done
        else None,
        testflight=one_line(one.testflight)[:MOST_WORDS],
    )


def _joined(known: Train, said: Train) -> Train:
    """The flow's times and changes with the steps sm names; while they disagree on the outcome, the flow counts."""
    found = {"testflight": said.testflight, "blockers": said.blockers, "is_release": said.is_release}
    if known.state in {"building", "testing"}:
        found |= {"stage": said.stage, "next_stage": said.next_stage, "expected": said.expected}
    return known.model_copy(update=found)


def order(version: str) -> tuple[int, ...]:
    """1.5.0rc48 before 1.5.0, and both in the order of their numbers."""
    base, _, candidate = version.partition("rc")
    parts = [int(part) if part.isdigit() else 0 for part in base.split(".")]
    return (*[*parts, 0, 0, 0][:3], int(candidate) if candidate.isdigit() else 1_000_000)


def trains(value: Releases, flow: FlowDocument | None, expected: datetime | None) -> list[Train]:
    """Every version on its way or decided in the flow's window, newest first."""
    found = {one.version: _from_flow(one) for one in flow.candidates} if flow else {}
    for one in value.candidates:
        said = _from_sm(one, value.read_at)
        found[one.version] = _joined(found[one.version], said) if one.version in found else said
    if value.active and value.version:
        blocked = [one_line(reason)[:MOST_WORDS] for reason in value.blockers]
        if known := found.get(value.version):
            found[value.version] = known.model_copy(
                update={"blockers": blocked, "expected": known.expected or expected}
            )
        else:
            stages = value.stages if value.newest == value.version else []
            found[value.version] = Train(
                version=value.version,
                is_release="rc" not in value.version,
                state=STATES.get(value.phase, "building"),
                began=_moment(stages[0].start) if stages else None,
                stage=one_line(value.phase)[:MOST_WORDS],
                expected=expected,
                blockers=blocked,
            )
    return sorted(found.values(), key=lambda one: order(one.version), reverse=True)[:MOST]


def _moment(text: str) -> datetime | None:
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        return None
    return found if found.tzinfo else None


def channels(value: Releases) -> list[ChannelNow]:
    """The channels as sm measured them; an older sm knows the accepted candidate and the release only."""
    if value.measures and value.measures.channels:
        return value.measures.channels
    dev, stable = value.accepted_rc, value.live or value.accepted
    return [
        ChannelNow(name=name, version=version)
        for name, version in zip(CHANNELS, (dev, None, stable), strict=True)
        if version
    ]


def build(
    value: Releases, page: Page, upcoming: Sequence[PageRow], flow: FlowDocument | None, now: datetime
) -> ReleasesPage:
    """The whole tab; `page` is the older Releases page, of which the figures and stages are kept behind folds."""
    age = max(0.0, (now - value.read_at).total_seconds() / 60) if value.read_at else 0.0
    release = next((row.eta for row in upcoming if row.label == "Core release"), None)
    on_main = next((one.count for one in flow.stations if one.id == "main"), None) if flow else None
    return ReleasesPage(
        read_at=value.read_at,
        age_minutes=round(age, 1),
        is_stale=age > value.stale_minutes,
        problem=value.problem,
        channels=[] if value.problem else channels(value),
        trains=[] if value.problem else trains(value, flow, release),
        waiting=on_main,
        flow=flow,
        more=page,
    )
