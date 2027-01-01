"""The Flow tab: what `sm flow` recorded, checked row by row before the view draws it.

The contract is sm's (format 1). A row that does not fit is left out and counted as a gap, so one odd line never takes
the picture away; an unknown stays unknown and is never guessed. Nothing here asks GitHub or the tracker.
"""

import re
from datetime import datetime
from typing import Annotated, Any, Literal, cast

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    ValidatorFunctionWrapHandler,
    field_validator,
)

from heinzel_sm._flow_past import FlowHistory
from heinzel_sm._flow_wire import VERSION
from heinzel_sm._models import Overview, Problem, ReleaseGlance, Today, Truth, plugin_version
from heinzel_sm._sm import Answer

ARGS = ("flow",)
WEEK = ("flow", "--hours", "168")
"""The same over the last 7 days, for whoever chose that time."""
COMMAND = "sm flow"
FORMAT = 1
MOST = 200
"""How many changes sm may send, and how many this page draws."""
type StationId = Literal["asked", "building", "review", "checks", "queue", "main", "candidate", "released"]
STATIONS: dict[StationId, str] = {
    "asked": "Not begun",
    "building": "Being built",
    "review": "In review",
    "checks": "Being tested",
    "queue": "In line",
    "main": "Next version",
    "candidate": "Test version",
    "released": "Released",
}
"""The stations in the order of the line, by the one name every tab uses; sm's own titles are for those who run it."""

_UNLISTED = re.compile(r"(\d+) more changes? (?:is|are) counted at their station but not listed\.")
"""How an sm without a history tells the number that is `unlisted` now; nobody can do anything about it: no gap here."""
_UNSEEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]+")


def one_line(value: str) -> str:
    """Visible words on one line: a title from the tracker may hold anything."""
    return " ".join(_UNSEEN.sub(" ", value).split())


def _version(value: str) -> str:
    if not VERSION.fullmatch(value):
        msg = "not a version"
        raise ValueError(msg)
    return value


type Line = Annotated[str, AfterValidator(one_line), Field(max_length=400)]
type Key = Annotated[str, Field(min_length=1, max_length=120)]
type Version = Annotated[str, AfterValidator(_version)]


class _Row(BaseModel):
    """A row of sm's document: fields this version does not know are ignored, so a newer sm still fits."""

    model_config = ConfigDict(frozen=True, extra="ignore")


def _or_unknown(value: object, check: ValidatorFunctionWrapHandler) -> object:
    """An optional field that does not fit is unknown; the row it stands in still counts."""
    try:
        return check(value)
    except ValidationError:
        return None


class FlowStation(_Row):
    """One station of the line and the time work spends there."""

    id: StationId
    title: Line = ""
    count: int | None = Field(default=None, ge=0, description="Changes there now; None is unknown, not zero.")
    oldest_minutes: float | None = Field(default=None, ge=0)
    median_minutes: float | None = Field(default=None, ge=0, description="Time spent there by what left in the window.")
    median_before: float | None = Field(default=None, ge=0, description="The same over the 7 days before.")
    left: int | None = Field(default=None, ge=0, description="How many left in the window.")

    _optional = field_validator("count", "oldest_minutes", "median_minutes", "median_before", "left", mode="wrap")(
        _or_unknown
    )


class FlowStep(_Row):
    """When a change reached a station."""

    station: StationId
    at: AwareDatetime


class FlowItem(_Row):
    """One change on its way from "asked" to "released"."""

    key: Key
    title: Line
    says: Line | None = Field(default=None, description="What it does, in the words of a person, as sm found them.")
    kind: Literal["bug", "feature", "chore", "release"] | None = None
    priority: int | None = Field(default=None, ge=0, le=4)
    repo: Literal["core", "plugins", "sm", "apple", "management"] | None = None
    station: StationId
    since: AwareDatetime
    stuck: Line | None = Field(default=None, description="Why it does not go on until somebody does something.")
    waits: Line | None = Field(default=None, description="Why it waits, though nobody has to do anything.")
    is_update: bool = Field(default=False, description="A robot opened it days ago at most; such go in as one bundle.")
    is_left: bool = Field(
        default=False, description="Begun, and no agent on this Mac works on it; elsewhere may be one."
    )
    bead: Key | None = None
    branch: Key | None = None
    pr: int | None = Field(default=None, gt=0)
    author_is_bot: StrictBool | None = Field(default=None, description="Whether GitHub reports a bot author.")
    sha: Annotated[str, Field(pattern=r"^[0-9a-f]{7,64}$")] | None = None
    version: Version | None = None
    worker: Key | None = None
    asked_by: Literal["owner", "agent"] | None = None
    ready: AwareDatetime | None = Field(
        default=None, description="From when it could be used on the owner's Macs; None: not yet."
    )
    trail: list[FlowStep] = Field(default_factory=list[FlowStep])

    _optional = field_validator(
        "says",
        "kind",
        "priority",
        "repo",
        "stuck",
        "waits",
        "bead",
        "branch",
        "pr",
        "author_is_bot",
        "sha",
        "version",
        "worker",
        "asked_by",
        mode="wrap",
    )(_or_unknown)


class FlowWorker(_Row):
    """An agent, a machine, a VM, a hosted runner or a loop."""

    key: Key
    kind: Literal["agent", "machine", "vm", "hosted", "loop"]
    title: Line
    place: Line | None = None
    state: Literal["busy", "idle", "off"]
    doing: Key | None = None
    since: AwareDatetime | None = None
    note: Line | None = None
    places: int | None = Field(default=None, ge=0, le=64, description="VM slots a machine offers now.")

    _optional = field_validator("place", "doing", "since", "note", "places", mode="wrap")(_or_unknown)


class FlowCandidate(_Row):
    """A release candidate and the changes it holds."""

    version: Version
    state: Literal["building", "published", "accepted", "rejected"]
    at: AwareDatetime = Field(description="When it reached this state.")
    began: AwareDatetime | None = Field(default=None, description="When it was cut.")
    published: AwareDatetime | None = Field(default=None, description="When it was published and its tests began.")
    holds: list[Key] = Field(default_factory=list[Key])

    _optional = field_validator("began", "published", mode="wrap")(_or_unknown)


class FlowHour(_Row):
    """What happened in one hour of the window."""

    at: AwareDatetime
    merged: int | None = Field(default=None, ge=0)


class FlowMeasure(_Row):
    """One figure now, over the 7 days before, and its target; None is unknown."""

    now: float | None = None
    before: float | None = None
    target: float | None = None
    unit: Annotated[str, Field(max_length=20)]
    cases: int | None = Field(default=None, ge=0, description="How many changes or checks `now` is made of.")

    _optional = field_validator("cases", mode="wrap")(_or_unknown)


class FlowSlowest(_Row):
    """Where the largest part of the lead time goes."""

    station: StationId
    share: float = Field(ge=0, le=1)


class FlowDocument(_Row):
    """The flow of one window as sm recorded it."""

    as_of: AwareDatetime
    since: AwareDatetime
    stations: list[FlowStation]
    items: list[FlowItem]
    workers: list[FlowWorker]
    candidates: list[FlowCandidate]
    hours: list[FlowHour]
    measures: dict[str, FlowMeasure]
    slowest: FlowSlowest | None = None
    cut: int = Field(default=0, ge=0, description="Changes that are counted but not in `items`, the open ones last.")
    gaps: list[Line]


type RepoKey = Literal["core", "plugins", "sm", "management"]
REPOS: dict[str, RepoKey] = {
    "heinzel": "core",
    "heinzel-plugins": "plugins",
    "steuermaschine": "sm",
    "heinzel-management": "management",
}
"""The repositories by their name on GitHub, as the flow calls them."""


def change_of(flow: FlowDocument | None, repo: RepoKey | None, pr: int | None) -> str | None:
    """The key of the only change with this pull request; None when there is none, or more than one."""
    if flow is None or pr is None:
        return None
    found = [item.key for item in flow.items if item.pr == pr and repo in {None, item.repo}]
    return found[0] if len(found) == 1 else None


class FlowPage(BaseModel):
    """The Flow tab as data: the flow, or why there is none and what to do."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = "Flow"
    read_at: datetime
    age_minutes: float = Field(description="How old the flow is, from the moment sm wrote it.")
    is_stale: bool = False
    problem: Problem | None = None
    flow: FlowDocument | None = None
    week: FlowDocument | None = Field(default=None, description="The flow of 7 days: its numbers, without the changes.")
    truth: Truth = Field(default_factory=Truth, description="The numbers that stand on other tabs too.")
    release_glance: ReleaseGlance | None = None
    today: Today | None = Field(default=None, description="How the day goes, and what is there for a person.")
    history: FlowHistory | None = Field(default=None, description="The same numbers over time, once sm can tell them.")
    overview: Overview | None = Field(default=None, description="Shown instead while sm cannot tell the flow.")
    commands: list[str] = Field(default_factory=lambda: [COMMAND])
    plugin_version: str = Field(default_factory=plugin_version)


def _rows[R: _Row](model: type[R], value: object) -> tuple[list[R], int]:
    """The rows that fit and how many did not."""
    rows: list[R] = []
    odd = 0
    for raw in cast("list[object]", value if isinstance(value, list) else []):
        try:
            rows.append(model.model_validate(raw))
        except ValidationError:
            odd += 1
    return rows, odd


def _one[R: _Row](model: type[R], value: object) -> R | None:
    try:
        return model.model_validate(value)
    except ValidationError:
        return None


def _stations(value: object) -> list[FlowStation]:
    found = {row.id: row.model_copy(update={"title": STATIONS[row.id]}) for row in _rows(FlowStation, value)[0]}
    return [found.get(name) or FlowStation(id=name, title=title) for name, title in STATIONS.items()]


OUT = {"candidate", "released"}
"""The stations of what is in a version."""


def _ready(item: FlowItem, trains: dict[str, FlowCandidate]) -> datetime | None:
    """From when a change can be used: it is in a version, and that version passed its tests.

    One that is out on its own, such as a version of a plugin, has no test version beside it: it counts from there on.
    """
    if item.station not in OUT:
        return None
    aboard = min((step.at for step in item.trail if step.station in OUT), default=item.since)
    train = trains.get(item.version or "")
    if train is None:
        return aboard
    return max(aboard, train.at) if train.state == "accepted" else None


def document(data: dict[str, Any]) -> FlowDocument | None:
    """Sm's answer as the view draws it; None when it is of another format or has no window."""
    if data.get("format") != FORMAT:
        return None
    found_items, odd = _rows(FlowItem, data.get("items"))
    found_workers, odd_workers = _rows(FlowWorker, data.get("workers"))
    found_candidates, odd_candidates = _rows(FlowCandidate, data.get("candidates"))
    # A key only once. What is cut from a long list: what was released first, a worker at rest, an old candidate.
    items = sorted({item.key: item for item in found_items}.values(), key=lambda item: item.station == "released")
    workers = sorted({one.key: one for one in found_workers}.values(), key=lambda one: one.state != "busy")
    candidates = sorted({one.version: one for one in found_candidates}.values(), key=lambda one: one.at, reverse=True)
    trains = {one.version: one for one in candidates}
    said = [one_line(gap) for gap in cast("list[object]", data.get("gaps") or []) if isinstance(gap, str)]
    gaps = [gap for gap in said if not _UNLISTED.fullmatch(gap)]
    unlisted = data.get("unlisted")
    if not isinstance(unlisted, int) or unlisted < 0:
        unlisted = sum(int(match[1]) for gap in said if (match := _UNLISTED.fullmatch(gap)))
    for count, one, many in (
        (odd, "change", "changes"),
        (odd_workers, "worker", "workers"),
        (odd_candidates, "release candidate", "release candidates"),
    ):
        if count:
            gaps.append(f"{count} {one if count == 1 else many} could not be read.")
    for count, one, many in (
        (len(workers) - MOST, "worker is", "workers are"),
        (len(candidates) - MOST, "release candidate is", "release candidates are"),
    ):
        if count > 0:
            gaps.append(f"{count} more {one if count == 1 else many} not shown.")
    raw = cast("dict[object, object]", data.get("measures") if isinstance(data.get("measures"), dict) else {})
    measures = {name: found for name, value in raw.items() if (found := _one(FlowMeasure, value)) is not None}
    return _one(
        FlowDocument,
        {
            "as_of": data.get("as_of"),
            "since": data.get("since"),
            "stations": _stations(data.get("stations")),
            "items": [item.model_copy(update={"ready": _ready(item, trains)}) for item in items[:MOST]],
            "workers": workers[:MOST],
            "candidates": candidates[:MOST],
            "hours": _rows(FlowHour, data.get("hours"))[0][-MOST:],
            "measures": measures,
            "slowest": _one(FlowSlowest, data.get("slowest")),
            "cut": max(0, len(items) - MOST) + unlisted,
            "gaps": [gap[:400] for gap in gaps if gap],
        },
    )


def build(answer: Answer, now: datetime, stale_minutes: int) -> FlowPage:
    """The page for one answer of sm; its age counts from the time in the document, not from when it was copied."""
    if answer.data is None:
        return FlowPage(read_at=answer.read_at, age_minutes=0, problem=answer.problem)
    flow = document(answer.data)
    if flow is None:
        newer = answer.data.get("format") not in {None, FORMAT}
        problem = Problem(
            kind="outdated" if newer else "failed",
            message="This sm speaks a newer format of the flow." if newer else "sm sent no readable flow.",
            fix="Update the Steuermaschine plugin." if newer else "Try `sm flow` in a terminal.",
        )
        return FlowPage(read_at=answer.read_at, age_minutes=0, problem=problem)
    age = max(0.0, (now - flow.as_of).total_seconds() / 60)
    return FlowPage(read_at=flow.as_of, age_minutes=round(age, 1), is_stale=age > stale_minutes, flow=flow)
