"""The numbers of the Flow tab over time: what `sm flow --history` says, checked before the view draws it.

Every point comes from sm, by the same functions as the number of now. A series that does not fit is left out, a time
nobody recorded stays unknown. An sm without `--history` is no fault: the page then only shows now.
"""

from datetime import timedelta
from typing import TYPE_CHECKING, Annotated, cast

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from heinzel_sm._sm import Answer

if TYPE_CHECKING:
    from heinzel_sm._flow_page import FlowDocument

HOURS = ("flow", "--history", "--days", "1")
DAYS = ("flow", "--history", "--days", "90")
"""The two reads: the hours of the last day, and every day the page offers; it shows the last 7 or 30 of them itself."""
FORMAT = 1
MOST = 100
"""How many points a series may have."""
OLD = timedelta(hours=3)
"""A history this much older than the flow no longer ends where the flow is."""


class _Row(BaseModel):
    """A part of sm's document: fields this version does not know are ignored, so a newer sm still fits."""

    model_config = ConfigDict(frozen=True, extra="ignore", allow_inf_nan=False)


class FlowSlot(_Row):
    """The time one point speaks of: a day in Berlin or an hour; the last one ends now."""

    since: AwareDatetime
    until: AwareDatetime


class FlowSeries(_Row):
    """One measure over time, a value per slot; None is a time without a record, never zero."""

    unit: Annotated[str, Field(max_length=20)]
    target: float | None = None
    since: AwareDatetime | None = Field(default=None, description="From when on there are records of this one.")
    values: list[float | None]
    cases: list[int | None] = Field(description="How many changes or checks each value is made of.")


class FlowStays(_Row):
    """One station over time, a value per slot."""

    counts: list[float | None] = Field(description="Changes there on average; of `released` how many were released.")
    minutes: list[float | None] = Field(description="How long work usually stayed.")
    left: list[int | None] = Field(description="How many changes that usual time is made of.")


class FlowPast(_Row):
    """The days, or the hours of the last one, oldest first."""

    since: AwareDatetime | None = Field(default=None, description="When the record of the changes begins.")
    slots: list[FlowSlot] = Field(min_length=2, max_length=MOST)
    measures: dict[str, FlowSeries] = Field(default_factory=dict[str, FlowSeries])
    stations: dict[str, FlowStays] = Field(default_factory=dict[str, FlowStays])


class FlowHistory(_Row):
    """What the switch "Over time" can show; a part sm did not tell is None."""

    hours: FlowPast | None = None
    days: FlowPast | None = None


def _one[R: _Row](model: type[R], value: object) -> R | None:
    try:
        return model.model_validate(value)
    except ValidationError:
        return None


def _past(answer: Answer, flow: "FlowDocument") -> FlowPast | None:
    """One answer of sm, its last point set to what the flow says now: the two were not read in the same second."""
    data = answer.data
    if data is None or data.get("format") != FORMAT:
        return None
    frame = _one(FlowPast, {"since": data.get("since"), "slots": data.get("slots")})
    if frame is None or flow.as_of - frame.slots[-1].until > OLD:
        return None
    size = len(frame.slots)
    measures: dict[str, FlowSeries] = {}
    raw = data.get("measures")
    for name, value in cast("dict[str, object]", raw if isinstance(raw, dict) else {}).items():
        series, measure = _one(FlowSeries, value), flow.measures.get(name)
        if series is not None and measure is not None and len(series.values) == len(series.cases) == size:
            now = {"values": [*series.values[:-1], measure.now], "cases": [*series.cases[:-1], measure.cases]}
            measures[name] = series.model_copy(update=now)
    stations: dict[str, FlowStays] = {}
    cards = {str(station.id): station for station in flow.stations}
    rows = data.get("stations")
    for row in cast("list[object]", rows if isinstance(rows, list) else []):
        stays = _one(FlowStays, row)
        card = cards.get(str(cast("dict[str, object]", row).get("id"))) if stays is not None else None
        if (
            stays is not None
            and card is not None
            and len(stays.counts) == len(stays.minutes) == len(stays.left) == size
        ):
            stations[card.id] = FlowStays(
                counts=[*stays.counts[:-1], card.count],
                minutes=[*stays.minutes[:-1], card.median_minutes],
                left=[*stays.left[:-1], card.left],
            )
    last = FlowSlot(since=frame.slots[-1].since, until=flow.as_of)
    return frame.model_copy(update={"slots": [*frame.slots[:-1], last], "measures": measures, "stations": stations})


def build(hours: Answer, days: Answer, flow: "FlowDocument") -> FlowHistory | None:
    """The history beside this flow; None when sm cannot tell one yet."""
    found = FlowHistory(hours=_past(hours, flow), days=_past(days, flow))
    return found if found.hours or found.days else None
