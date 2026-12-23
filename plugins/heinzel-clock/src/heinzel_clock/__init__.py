"""What time it is for everyone on the team.

The whole plugin: one module, its settings, one operation, a health check, a setup step, and three views of the
operation for the web app: a status item, a header action and a Today widget (ADR 0056). Heinzelmännchen provides the
CLI command, MCP tool, REST endpoint, configuration, validation, health reporting, the setup wizard and the web app.
"""

import inspect
import warnings
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal, Self, cast
from zoneinfo import ZoneInfo, available_timezones

from heinzel import (
    Check,
    ConfigEditor,
    DetailLine,
    GraphicRow,
    GraphicWidget,
    HeinzelError,
    ListEntry,
    ListWidget,
    LiveClock,
    Module,
    ModuleSettings,
    Navigate,
    NavSettings,
    Prompter,
    Status,
    StatusItem,
    Timeline,
    TimelineSegment,
)
from pydantic import BaseModel, ConfigDict, Field, model_validator
from rich.table import Table

module = Module("clock", "World clock: what time it is for everyone on the team.")

module.nav(
    title="World clock",
    icon="clock",
    settings=NavSettings(sections=("clock",), group="preferences"),
    sidebar=Navigate(path="/?panel=clock:world-clock"),
)

DEFAULT_HOURS = (9, 18)
SLEEP_HOURS = (22, 6)
DEFAULT_ZONES = ("Europe/Berlin", "America/New_York", "America/Los_Angeles")
SATURDAY = 5
"""`datetime.weekday()` of Saturday: working days are Monday to Friday."""
MAX_MATCHES = 15
"""More matches than this, and setup asks for more of the name instead of listing them."""
EXAMPLE = "hz system config set clock.zones '[{ name = \"Europe/Berlin\", hours = [9, 18] }]'"
Hour = Annotated[int, Field(ge=0, le=24)]
"""An hour of the day; 24 ends a working day at midnight."""


def _now() -> datetime:
    """Return the current UTC moment."""
    return datetime.now(UTC)


class Zone(BaseModel):
    """A time zone the team works in and the working hours there; a plain name gets the default hours."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(
        title="Time zone",
        description="The time zone, such as Europe/Berlin.",
        json_schema_extra={"format": "iana-timezone"},
    )
    hours: tuple[Hour, Hour] = Field(
        default=DEFAULT_HOURS,
        title="Working hours",
        description="When a working day starts and ends there.",
        json_schema_extra={"x-unit": "hour-of-day"},
    )

    @model_validator(mode="before")
    @classmethod
    def _from_name(cls, data: Any) -> Any:  # noqa: ANN401 - whatever the configuration holds
        return {"name": data} if isinstance(data, str) else data

    @model_validator(mode="after")
    def _check_hours(self) -> Self:
        start, end = self.hours
        if not 0 <= start < end <= 24:  # noqa: PLR2004 - hours of a day
            msg = f"hours of {self.name} must be [start, end] with 0 <= start < end <= 24, not [{start}, {end}]"
            raise ValueError(msg)
        return self


@module.settings
class ClockSettings(ModuleSettings):
    """Where the team is, and when it works there."""

    zones: list[Zone] = Field(
        max_length=64,
        default=[Zone(name=name) for name in DEFAULT_ZONES],
        title="Time zones",
        description="The time zones your team works in, with the working hours in each. The first one is primary.",
        examples=[[{"name": "Asia/Tokyo", "hours": [10, 19]}]],
    )
    working_hours: tuple[int, int] | None = Field(
        default=None,
        description="Deprecated: the hours of every zone given by name only. Give each zone its hours instead.",
        json_schema_extra={"deprecated": True},  # the web app's Settings leave it out; doctor reports it when set
    )

    allowed_in_project: ClassVar[frozenset[str]] = frozenset({"zones", "working_hours"})
    """A project may say where its team is: both only decide which times are shown."""

    @model_validator(mode="before")
    @classmethod
    def _migrate(cls, data: Any) -> Any:  # noqa: ANN401 - whatever the configuration holds
        """Read the old shape: one `working_hours` for every zone, and zones as names only."""
        if not isinstance(data, dict):
            return data
        data = cast("dict[str, Any]", data)
        if data.get("working_hours") is None:
            return data
        warnings.warn(
            f"clock.working_hours is deprecated: give each zone its hours, with `hz setup clock` or `{EXAMPLE}`",
            DeprecationWarning,
            stacklevel=2,
        )
        hours = data["working_hours"]
        zones = data.get("zones", DEFAULT_ZONES)
        return {**data, "zones": [{"name": z, "hours": hours} if isinstance(z, str) else z for z in zones]}


class ZoneTime(BaseModel):
    """The time in one zone."""

    zone: str = Field(description="IANA time zone name, e.g. Europe/Berlin.")
    time: str = Field(description="Local weekday and time there, e.g. Mon 14:05.")
    hours: tuple[int, int] = Field(description="Start and end hour of a working day there.")
    working: bool = Field(description="Whether it is within the working hours there, Monday to Friday.")
    primary: bool = Field(default=False, description="Whether this is the primary zone: the first one configured.")


def _render(times: list[ZoneTime]) -> Table:
    table = Table()
    for column in ("Zone", "Time", "Working hours", "Working"):
        table.add_column(column)
    for item in times:
        zone = f"{item.zone} (Primary)" if item.primary else item.zone
        table.add_row(zone, item.time, f"{item.hours[0]:02d}-{item.hours[1]:02d}", "yes" if item.working else "no")
    return table


@module.operation(render=_render, audience="everyday")
def clock(
    settings: ClockSettings,
    at: Annotated[datetime | None, Field(description="Moment to show instead of now (ISO 8601).")] = None,
) -> list[ZoneTime]:
    """Show the time in each of the team's time zones.

    Raises:
        HeinzelError: If a configured zone is unknown.
    """
    if unknown := _unknown(settings):
        msg = f"Unknown time zones: {', '.join(unknown)}. Run `hz system doctor` for the fix."
        raise HeinzelError(msg)
    moment = at.astimezone(UTC) if at else _now()
    return [
        ZoneTime(
            zone=zone.name,
            time=local.strftime("%a %H:%M"),
            hours=zone.hours,
            working=local.weekday() < SATURDAY and zone.hours[0] <= local.hour < zone.hours[1],
            primary=index == 0,
        )
        for index, zone in enumerate(settings.zones)
        for local in [moment.astimezone(ZoneInfo(zone.name))]
    ]


def city(zone: str) -> str:
    """`America/Los_Angeles` as people say it: `Los Angeles`."""
    return zone.rsplit("/", 1)[-1].replace("_", " ")


def _work_status(zone: ZoneTime, moment: datetime) -> str:
    """Keep the workday countdown in this plugin, including the next weekday after Friday."""
    local = moment.astimezone(ZoneInfo(zone.zone))
    if local.weekday() >= SATURDAY:
        return "Weekend"
    current = local.hour * 60 + local.minute
    start, end = (hour * 60 for hour in zone.hours)
    if current < start:
        label, minutes = "Starts", start - current
    elif current < end:
        label, minutes = "Ends", end - current
    else:
        days = 1
        while (local.weekday() + days) % 7 >= SATURDAY:
            days += 1
        label, minutes = "Starts", days * 24 * 60 + start - current
    hours, minutes = divmod(minutes, 60)
    duration = f"{hours}h {minutes}m" if hours else f"{minutes}m"
    return f"{label} in {duration}"


def _detail(zone: ZoneTime, *, primary: bool = False) -> DetailLine:
    moment = _now()
    local = moment.astimezone(ZoneInfo(zone.zone))
    working_now = local.weekday() < SATURDAY and zone.hours[0] <= local.hour < zone.hours[1]
    icon = (
        "briefcase-business"
        if working_now
        else "moon"
        if local.hour < SLEEP_HOURS[1] or local.hour >= SLEEP_HOURS[0]
        else "party-popper"
    )
    if "badge" not in DetailLine.model_fields:
        return DetailLine(
            text=f"{city(zone.zone)} (Primary)" if primary else city(zone.zone),
            live=LiveClock(zone=zone.zone),
            secondary=_work_status(zone, moment),
            tone="ok" if working_now else "neutral",
        )
    return DetailLine.model_validate(
        {
            "text": city(zone.zone),
            "live": LiveClock(zone=zone.zone),
            "secondary": _work_status(zone, moment),
            "badge": "Primary" if primary else None,
            "icon": icon,
            "tooltip": "Working" if working_now else "Sleeping" if icon == "moon" else "Off duty",
            "tone": "ok" if working_now else "neutral",
        }
    )


@module.status(source="clock", name="primary-zone", order=900, slots={"footer": True})
def primary_zone(times: list[ZoneTime]) -> StatusItem | None:
    """The primary zone with every configured zone in its live detail."""
    if not times:
        return None
    first = times[0]
    return StatusItem(
        text=city(first.zone),
        icon="clock",
        live=LiveClock(zone=first.zone),
        presentation="value",
        footer_priority=1000,
        detail=[_detail(zone, primary=index == 0) for index, zone in enumerate(times)],
        effect=Navigate(path="/?panel=clock:world-clock"),
    )


@module.status(source="clock", name="zones-ticker", order=900, slots={"sidebar": True})
def zones_ticker(times: list[ZoneTime]) -> StatusItem | None:
    """All zones on a continuous live line with an accessible static alternative."""
    if not times:
        return None
    return StatusItem(
        text="World clock",
        icon="clock",
        presentation="ticker",
        segments=[_detail(zone) for zone in times],
        effect=Navigate(path="/?panel=clock:world-clock"),
    )


def working(times: list[ZoneTime]) -> int:
    """How many of the team's zones are within working hours now."""
    return sum(zone.working for zone in times)


def _badge_options() -> dict[str, Any]:
    """Describe the badge on SDKs that support a label."""
    if "badge_label" in inspect.signature(Module.action).parameters:
        return {"badge_label": "Time zones in working hours"}
    return {}


module.action(
    "team-clock",
    label="World clock",
    icon="clock",
    effect=Navigate(path="/?panel=clock:world-clock"),
    source="clock",
    badge=working,
    **_badge_options(),
)


Window = tuple[datetime, datetime]
"""A working window in UTC: its start and its end."""
NIGHT = (22, 6)
"""Local hours outside work that count as night: from 22:00 to 06:00."""
WEEK = 8
"""How many days ahead the next common working window is looked for."""
MAX_ROWS = 5
"""Zone rows a graphic widget holds; more zones show five and a count of the rest."""
VALUE_BUDGET = 16
"""Characters of a graphic widget's value and of a row's label."""
CAPTION_BUDGET = 80
"""Characters of the caption under the value."""
DAY_MINUTES = 1440
"""Minutes of the day a timeline strip covers."""
STEP_MINUTES = 15
"""How finely a strip is read: time zone offsets and clock changes fall on quarter hours."""
Stretch = Literal["work", "off", "night"]
"""What a stretch of a timeline strip is."""


def _wall(zone: ZoneInfo, day: date, hour: int, *, fold: int) -> datetime:
    """`hour` o'clock on `day` there, in UTC; 24 is the next midnight, a skipped hour starts after the gap."""
    if hour == 24:  # noqa: PLR2004 - the end of a day
        day, hour = day + timedelta(days=1), 0
    return datetime(day.year, day.month, day.day, hour, tzinfo=zone, fold=fold).astimezone(UTC)


def working_windows(zone: ZoneTime, moment: datetime) -> list[Window]:
    """The zone's working windows, Monday to Friday local time, from the day before `moment` for a week."""
    info = ZoneInfo(zone.zone)
    today = moment.astimezone(info).date()
    start, end = zone.hours
    days = (today + timedelta(days=offset) for offset in range(-1, WEEK + 1))
    return [
        (_wall(info, day, start, fold=0), _wall(info, day, end, fold=1)) for day in days if day.weekday() < SATURDAY
    ]


def _intersect(left: list[Window], right: list[Window]) -> list[Window]:
    return [(max(a, c), min(b, d)) for a, b in left for c, d in right if max(a, c) < min(b, d)]


def _common_windows(zones: list[ZoneTime], moment: datetime) -> list[Window]:
    windows = working_windows(zones[0], moment)
    for zone in zones[1:]:
        windows = _intersect(windows, working_windows(zone, moment))
    return sorted(windows)


def common_hours(zones: list[ZoneTime], moment: datetime) -> Window | None:
    """The current or next window in which every zone works, within a week; None if there is none."""
    if not zones:
        return None
    return next((window for window in _common_windows(zones, moment) if window[1] > moment), None)


def _span(start: datetime, end: datetime) -> str:
    """`2 h 30 m` from `start` to `end`, rounded up to the minute."""
    hours, minutes = divmod(-((start - end) // timedelta(minutes=1)), 60)
    return " ".join(
        part for part in (f"{hours} h" if hours else "", f"{minutes} m" if minutes or not hours else "") if part
    )


def _offset(zone: ZoneInfo, you: ZoneInfo, moment: datetime) -> str:
    """How far the zone's clock is ahead of yours, with a minus sign when behind: `+6 h`, `+4:30 h`."""
    difference = (moment.astimezone(zone).utcoffset() or timedelta()) - (
        moment.astimezone(you).utcoffset() or timedelta()
    )
    minutes = int(difference.total_seconds()) // 60
    sign = "+" if minutes > 0 else "\u2212" if minutes < 0 else "±"
    hours, rest = divmod(abs(minutes), 60)
    return f"{sign}{hours}:{rest:02d} h" if rest else f"{sign}{hours} h"


def _duration(minutes: int, *, short: bool) -> str:
    """`3:20 h`, `3 h` or `45 min`; in words `3 h 20 min`."""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    if not rest:
        return f"{hours} h"
    return f"{hours}:{rest:02d} h" if short else f"{hours} h {rest} min"


def work_left(zone: ZoneTime, moment: datetime, *, short: bool = True) -> str:
    """How much of the zone's working day is left: `3:20 h work left`, `Work in 1:10 h`, `After work` or `Weekend`.

    `short` fits a graphic row's 16 characters; otherwise the words read `3 h 20 min of work left`.
    """
    local = moment.astimezone(ZoneInfo(zone.zone))
    windows = working_windows(zone, moment)
    active = next((window for window in windows if window[0] <= moment < window[1]), None)
    if active:
        duration = _duration(-((moment - active[1]) // timedelta(minutes=1)), short=short)
        if not short:
            return f"{duration} of work left"
        text = f"{duration} work left"
        return text if len(text) <= VALUE_BUDGET else f"{duration} left"
    upcoming = next((start for start, _ in windows if start > moment), None)
    if upcoming is not None and upcoming.astimezone(local.tzinfo).date() == local.date():
        duration = _duration(-((moment - upcoming) // timedelta(minutes=1)), short=short)
        return f"Work in {duration}" if short else f"Work starts in {duration}"
    return "Weekend" if local.weekday() >= SATURDAY else "After work"


def _when(moment: datetime, at: datetime, you: ZoneInfo) -> str:
    """`in 2 h` within a day, otherwise the weekday and your local time: `Mon 09:00`."""
    if at - moment < timedelta(days=1):
        return f"in {_span(moment, at)}"
    return at.astimezone(you).strftime("%a %H:%M")


def _fit(name: str, rest: str, budget: int) -> str:
    """`name` and `rest` within `budget` characters, shortening only the name."""
    room = budget - len(rest)
    return (name if len(name) <= room else f"{name[: room - 1]}\u2026") + rest


def _overlap(zones: list[ZoneTime], moment: datetime, you: ZoneInfo) -> str:
    """The common working hours in your time, now or next; without any within a week, who starts next."""
    window = common_hours(zones, moment)
    if window is None:
        starts = [(start, zone) for zone in zones for start, _ in working_windows(zone, moment) if start > moment]
        start, first = min(starts, key=lambda pair: pair[0])
        upcoming = _fit(city(first.zone), f" starts {_when(moment, start, you)}", 32)
        return f"No overlap this week · {upcoming}"
    alone = len(zones) == 1
    start, end = (edge.astimezone(you) for edge in window)
    if start <= moment:
        return f"{'Working' if alone else 'Overlap'} now until {end:%H:%M}"
    hours = f"{start:%H:%M}\u2013{end:%H:%M}"
    today = moment.astimezone(you).date()
    if start.date() == today:
        return f"{'Works' if alone else 'Overlap'} {hours} today"
    over = any(a.astimezone(you).date() == today for a, _ in _common_windows(zones, moment))
    lead = "Next" if over else f"No {'work' if alone else 'overlap'} today · next"
    return f"{lead} {start:%a} {hours}"


def _is_night(local: datetime) -> bool:
    return local.hour >= NIGHT[0] or local.hour < NIGHT[1]


def _kind(zone: ZoneTime, instant: datetime) -> Stretch:
    """What the zone is doing at `instant`: working (Monday to Friday), asleep or off."""
    local = instant.astimezone(ZoneInfo(zone.zone))
    if local.weekday() < SATURDAY and zone.hours[0] <= local.hour < zone.hours[1]:
        return "work"
    return "night" if _is_night(local) else "off"


def _clock_minute(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def day_timeline(zone: ZoneTime, moment: datetime, you: ZoneInfo) -> Timeline:
    """The zone's work, off and night stretches over your own local day, with where now is.

    The strip's axis is your wall clock, so every zone's strip compares directly. A wall minute your daylight saving
    time skips counts as the instant before it, so time never runs backwards along the strip.
    """
    here = moment.astimezone(you)
    midnight = datetime(here.year, here.month, here.day, tzinfo=you)
    latest = midnight.astimezone(UTC)
    first, kind = 0, _kind(zone, latest)
    segments: list[TimelineSegment] = []
    for minute in range(STEP_MINUTES, DAY_MINUTES, STEP_MINUTES):
        latest = max(latest, (midnight + timedelta(minutes=minute)).astimezone(UTC))
        if (following := _kind(zone, latest)) != kind:
            segments.append(TimelineSegment(start_minute=first, end_minute=minute, kind=kind))
            first, kind = minute, following
    segments.append(TimelineSegment(start_minute=first, end_minute=DAY_MINUTES, kind=kind))
    works = ", ".join(
        f"{_clock_minute(part.start_minute)}\u2013{_clock_minute(part.end_minute)}"
        for part in segments
        if part.kind == "work"
    )
    return Timeline(
        summary=f"Works {works} of your day" if works else "No working hours in your day",
        segments=segments,
        now_minute=here.hour * 60 + here.minute,
    )


def _row(zone: ZoneTime, moment: datetime, you: ZoneInfo, *, label: str, primary: bool) -> GraphicRow:
    info = ZoneInfo(zone.zone)
    local = moment.astimezone(info)
    windows = working_windows(zone, moment)
    active = next((window for window in windows if window[0] <= moment < window[1]), None)
    night = _is_night(local)
    if active:
        hint = f"Working · ends {_when(moment, active[1], you)}"
    else:
        upcoming = next(start for start, _ in windows if start > moment)
        hint = f"{'Night' if night else 'Off'} · starts {_when(moment, upcoming, you)}"
    same_day = local.date() == moment.astimezone(you).date()
    return GraphicRow(
        label=label,
        value=local.strftime("%H:%M" if same_day else "%a %H:%M"),
        icon="moon" if night else "sun",
        icon_label="Night" if night else "Day",
        detail=work_left(zone, moment),
        hint=hint if primary else f"{_offset(info, you, moment)} · {hint}",
        tone="ok" if active else "neutral",
        timeline=day_timeline(zone, moment, you),
        **_ticking(GraphicRow, zone),
    )


def _ticking(shape: type[GraphicRow | GraphicWidget], zone: ZoneTime) -> dict[str, Any]:
    """Lets the app tell the time in the zone itself, on a core that can; an older one shows the last reading's."""
    return {"clock_zone": zone.zone} if "clock_zone" in shape.model_fields else {}


def _labels(zones: list[ZoneTime]) -> list[str]:
    """Each zone's city within the label budget, numbered where two would read the same."""
    labels: list[str] = []
    for zone in zones:
        name = city(zone.zone)
        label, number = _fit(name, "", VALUE_BUDGET), 1
        while label in labels:
            number += 1
            label = _fit(name, f" {number}", VALUE_BUDGET)
        labels.append(label)
    return labels


def timezones(times: list[ZoneTime], moment: datetime) -> GraphicWidget:
    """Your time large, when everyone overlaps, and one row per zone: yours first, the rest by UTC offset.

    The first zone is yours. A graphic holds five rows: yours and the next four configured, with a count of the rest.
    """
    zones = list({zone.zone: zone for zone in reversed(times)}.values())[::-1]
    if not zones:
        return GraphicWidget(
            label="Timezones", value="No zones", caption="Add your time zones in the World clock", icon="globe"
        )
    you = ZoneInfo(zones[0].zone)
    others = sorted(
        zones[1:MAX_ROWS], key=lambda zone: moment.astimezone(ZoneInfo(zone.zone)).utcoffset() or timedelta()
    )
    shown = [zones[0], *others]
    rest = len(zones) - len(shown)
    everyone = all(_kind(zone, moment) == "work" for zone in zones)
    return GraphicWidget(
        label="Timezones",
        value=moment.astimezone(you).strftime("%H:%M"),
        caption=_fit(city(zones[0].zone), f" · you · {_overlap(zones, moment, you)}", CAPTION_BUDGET),
        detail=f"+{rest} more in the World clock" if rest else None,
        rows=[
            _row(zone, moment, you, label=label, primary=zone == zones[0])
            for zone, label in zip(shown, _labels(shown), strict=True)
        ],
        tone="ok" if everyone else "neutral",
        **_ticking(GraphicWidget, zones[0]),
    )


WORLD_CLOCK = "/?panel=clock:world-clock"
"""The clock in the sidebar: every zone's time; the Today widget "Timezones" opens it (its detail page)."""


def _detail_options() -> dict[str, Any]:
    """The widget's detail page (`detail`), on a core that knows it (0.9.78); older cores show no Open button."""
    return {"detail": WORLD_CLOCK} if "detail" in inspect.signature(Module.widget).parameters else {}


@module.widget(source="clock", **_detail_options())
def at_work(times: list[ZoneTime]) -> GraphicWidget:
    """The Today widget "Timezones": your time, the common hours and every zone's day."""
    return timezones(times, _now())


def _menu_bar_options() -> dict[str, Any]:
    """The menu bar options of `Module.widget`, or none on a core that does not know them yet (before 0.9.73)."""
    known = inspect.signature(Module.widget).parameters
    options = {"menu_bar": "medium", "today": False, "detail": WORLD_CLOCK}
    return {key: value for key, value in options.items() if key in known}


MAX_ZONE_ROWS = 8
"""Rows of the world clock list; a list widget holds eight."""


def _zone_entry(zone: ZoneTime, moment: datetime) -> ListEntry:
    local = moment.astimezone(ZoneInfo(zone.zone))
    working_now = local.weekday() < SATURDAY and zone.hours[0] <= local.hour < zone.hours[1]
    values: dict[str, Any] = {
        "text": city(zone.zone),
        "detail": work_left(zone, moment, short=False),
        "tone": "ok" if working_now else "neutral",
        "effect": Navigate(path="/?panel=clock:world-clock"),
    }
    if "live" in ListEntry.model_fields:  # a core before 0.9.73 has no ticking time on a list line
        values["live"] = LiveClock(zone=zone.zone)
    else:
        values["text"] = f"{values['text']} {local:%H:%M}"
    return ListEntry.model_validate(values)


@module.widget(source="clock", name="zones", refresh="5m", order=300, **_menu_bar_options())
def zones_list(times: list[ZoneTime]) -> ListWidget | None:
    """The menu bar window's "World clock": one line per zone, primary first, each with its ticking time."""
    if not times:
        return None
    moment = _now()
    return ListWidget(title="World clock", items=[_zone_entry(zone, moment) for zone in times[:MAX_ZONE_ROWS]])


@module.health
def zones(settings: ClockSettings) -> list[Check]:
    """Every configured zone must be a known IANA time zone; the old settings shape is deprecated."""
    checks: list[Check] = []
    if unknown := _unknown(settings):
        checks.append(Check(name="zones", status=Status.DOWN, detail=f"unknown: {', '.join(unknown)}", fix=EXAMPLE))
    else:
        checks.append(Check(name="zones", status=Status.UP, detail=", ".join(map(_describe, settings.zones))))
    if settings.working_hours is not None:
        checks.append(
            Check(
                name="working_hours",
                status=Status.DEGRADED,
                detail="clock.working_hours is deprecated; each zone has its own hours now",
                fix="Run `hz setup clock`, or give clock.zones hours and `hz system config unset clock.working_hours`",
            )
        )
    return checks


@module.setup
def setup(settings: ClockSettings, prompter: Prompter, editor: ConfigEditor) -> None:
    """Pick the team's time zones and the working hours in each."""
    zones = list(settings.zones)
    if zones:
        names = [zone.name for zone in zones]
        keep = prompter.choices("Time zones to keep", names, default=names)
        zones = [zone for zone in zones if zone.name in keep]
    zones += _add_zones(prompter, [zone.name for zone in zones])
    chosen = [_hours(prompter, zone) for zone in zones]
    prompter.say("The team's time zones:")
    for zone in chosen:
        prompter.say(f"  {_describe(zone)}")
    if not prompter.confirm("Save these time zones?"):
        prompter.say("Nothing was saved.")
        return
    path = editor.write("clock.zones", [zone.model_dump(mode="json") for zone in chosen])
    prompter.say(f"Saved to {path}.")
    if settings.working_hours is not None:
        # The zones now carry their hours. It may be set where setup doesn't write (a project file, HZ_* variables).
        with suppress(HeinzelError):
            editor.unset("clock.working_hours")


def search(query: str) -> list[str]:
    """IANA time zone names containing `query`, ignoring case; spaces match underscores (`new york`)."""
    needle = query.strip().lower().replace(" ", "_")
    return sorted(name for name in available_timezones() if needle in name.lower())


def _add_zones(prompter: Prompter, taken: list[str]) -> list[Zone]:
    added: list[Zone] = []
    while True:
        query = prompter.text("Add a time zone: part of a city or region, empty when done", default="")
        if not query:
            if taken or added:
                return added
            prompter.say("The team needs at least one time zone.")
            continue
        matches = search(query)
        if not matches:
            prompter.say(f"No time zone matches {query!r}; try a city such as Tokyo or a region such as America.")
            continue
        if len(matches) > MAX_MATCHES:
            prompter.say(f"{len(matches)} time zones match {query!r}; type more of the name.")
            continue
        name = matches[0] if len(matches) == 1 else prompter.choice("Which one?", matches)
        if name in taken or name in {zone.name for zone in added}:
            prompter.say(f"{name} is already in the list.")
            continue
        added.append(Zone(name=name))
        prompter.say(f"Added {name}.")


def _hours(prompter: Prompter, zone: Zone) -> Zone:
    start = prompter.number(f"{zone.name}: working day starts at", default=zone.hours[0], minimum=0, maximum=23)
    end = prompter.number(
        f"{zone.name}: working day ends at", default=max(zone.hours[1], start + 1), minimum=start + 1, maximum=24
    )
    return Zone(name=zone.name, hours=(start, end))


def _describe(zone: Zone) -> str:
    return f"{zone.name} {zone.hours[0]:02d}-{zone.hours[1]:02d}"


def _unknown(settings: ClockSettings) -> list[str]:
    return [zone.name for zone in settings.zones if zone.name not in available_timezones()]


module.view(
    Path(__file__).parent / "views",
    abi=1,
    name="world-clock",
    source="clock",
    title="World clock",
    fallback="World clock is unavailable; run hz clock for the text view.",
    refresh=60,
)
