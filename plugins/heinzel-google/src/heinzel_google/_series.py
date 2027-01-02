"""A whole series in Google Calendar: put, moved, cancelled and brought back as one.

Google keeps a series as one entry with a rule, and gives each occurrence an id of its own. hz always names an
occurrence, so a write to the whole series goes through the series that occurrence belongs to: it moves by as much as
the occurrence was to move, in the calendar's own clock, so that ten o'clock stays ten o'clock over summer time.
"""

import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta, tzinfo
from typing import TYPE_CHECKING, Final, cast
from zoneinfo import ZoneInfo

from heinzel import HeinzelError

from heinzel_google._markup import Json, held, listed

if TYPE_CHECKING:
    from heinzel_google._gws import GoogleSession

API: Final = "Google Calendar"
INSTANCES: Final = ("calendar", "events", "instances")
_BY_DAY: Final = re.compile(r"\bBY(?:DAY|MONTHDAY|SETPOS|WEEKNO|YEARDAY|MONTH)=")
_NO_ZONE: Final = {""}


def rule(repeat: str) -> list[str]:
    """Google's `recurrence` for one RFC 5545 rule.

    Raises:
        HeinzelError: If it is not one line that begins with its frequency.
    """
    plain = repeat.strip().removeprefix("RRULE:")
    if not re.fullmatch(r"FREQ=[A-Z]+(?:;[A-Z]+=[-+A-Z0-9,]+)*", plain):
        msg = f"{repeat[:60]!r} is no rule for a series; write one such as FREQ=WEEKLY;COUNT=6."
        raise HeinzelError(msg)
    return [f"RRULE:{plain}"]


def zone_name(zone: tzinfo | None) -> str | None:
    """The IANA name of a zone, which Google needs to keep a series at its clock time; None when it has none."""
    name = str(getattr(zone, "key", None) or "")
    return None if name in _NO_ZONE else name


def with_zone(times: Mapping[str, object], start: datetime) -> dict[str, object]:
    """Start and end of a series, with the zone its clock time counts in.

    Raises:
        HeinzelError: If the start says no zone by name: an offset alone is wrong after the clocks change.
    """
    named: dict[str, object] = {}
    for end, value in times.items():
        if not isinstance(value, dict) or "date" in value:
            named[end] = value
            continue
        if (name := zone_name(start.tzinfo)) is None:
            msg = "A series needs a time zone with a name, such as Europe/Lisbon, so that it survives summer time."
            raise HeinzelError(msg)
        named[end] = {**value, "timeZone": name}
    return named


def moved(series: Json, by: timedelta, longer: timedelta) -> dict[str, object]:
    """The new start and end of the series itself: as far from the old ones as its occurrence is to move.

    Raises:
        HeinzelError: If its rule names weekdays or dates and it is to move to another day.
    """
    start, end = (_clock(series, each) for each in ("start", "end"))
    new = start + by
    if new.date() != start.date() and _BY_DAY.search(str(series.get("recurrence"))):
        msg = (
            "This series names its days, so it can't be moved to another day as a whole. Cancel it and put it in anew."
        )
        raise HeinzelError(msg)
    return {"start": _like(series["start"], new), "end": _like(series["end"], end + by + longer)}


def shift(series: Json, put: datetime, since: datetime) -> timedelta:
    """How far the series moves when the occurrence it had put at `put` is to begin at `since`, by its own clock."""
    begins = held(series.get("start"))
    if "date" in begins:
        return since.replace(tzinfo=None) - put.replace(tzinfo=None)
    try:
        here: tzinfo | None = ZoneInfo(str(begins.get("timeZone") or ""))
    except (OSError, ValueError):
        here = put.tzinfo
    return since.astimezone(here).replace(tzinfo=None) - put.astimezone(here).replace(tzinfo=None)


_SAME: Final = ("summary", "location", "description", "attendees")


def stands_like(item: Json, series: Json, body: Mapping[str, object]) -> None:
    """Refuse to change of a whole series what this one occurrence has of its own.

    Whoever decided on the change saw that occurrence and not the others, and could not take it back for them.

    Raises:
        HeinzelError: If it differs in one of the things `body` changes.
    """
    differs = [each for each in _SAME if each in body and _said(item.get(each)) != _said(series.get(each))]
    if ("start" in body or "end" in body) and _length(item) != _length(series):
        differs.append("length")
    if differs:
        msg = (
            "Nothing was done: this one day was changed by itself, so it does not say how the series is. Name another."
        )
        raise HeinzelError(msg)


def check_guests(item: Json, series: Json) -> None:
    """Check that the audience of the whole series was visible on this occurrence.

    Raises:
        HeinzelError: If Google omitted guests, the guests differ, or the organizer is different.
    """
    if (
        item.get("attendeesOmitted")
        or series.get("attendeesOmitted")
        or _said(item.get("attendees")) != _said(series.get("attendees"))
        or held(series.get("organizer")).get("self") is not True
    ):
        msg = "The guests or organizer differ across the series. Check it in the calendar before changing it."
        raise HeinzelError(msg)


def _said(value: object) -> object:
    """A field to compare; of guests only who they are, for each occurrence has its own answers."""
    if isinstance(value, list):
        return sorted(str(each.get("email") or "").lower() for each in listed(cast("object", value)))
    return value or ""


def _length(item: Json) -> timedelta:
    def moment(which: str) -> datetime:
        value = held(item.get(which))
        found = datetime.fromisoformat(str(value.get("dateTime") or value.get("date")))
        return found if found.tzinfo is None else found.astimezone(UTC)

    try:
        return moment("end") - moment("start")
    except (TypeError, ValueError):
        msg = "Google Calendar did not say when this series begins and ends; change it in the calendar."
        raise HeinzelError(msg) from None


def _clock(series: Json, which: str) -> datetime:
    """A time of the series as its own clock shows it, without a zone: only that one may be added to.

    Raises:
        HeinzelError: If Google did not say it.
    """
    value = held(series.get(which))
    said = value.get("dateTime") or value.get("date")
    try:
        return datetime.fromisoformat(str(said)).replace(tzinfo=None)
    except ValueError:
        msg = "Google Calendar did not say when this series begins and ends; change it in the calendar."
        raise HeinzelError(msg) from None


def _like(was: Json, new: datetime) -> Json:
    if was.get("date"):
        return {"date": new.date().isoformat()}
    zone = was.get("timeZone")
    if not isinstance(zone, str) or not zone:
        msg = "Google Calendar did not say in which zone this series counts; change it in the calendar."
        raise HeinzelError(msg)
    return {"dateTime": new.isoformat(), "timeZone": zone}


def first_from(
    session: "GoogleSession",
    series: str,
    since: datetime | None = None,
    *,
    calendar: str = "primary",
    created: bool = False,
) -> Json:
    """The first occurrence of `series`, or the first one from `since` on, that stands where the series put it.

    Raises:
        HeinzelError: If Google fails, or the series has none.
    """
    params: dict[str, object] = {"calendarId": calendar, "eventId": series, "maxResults": 1 if created else 25}
    if since is not None:
        params["timeMin"] = since.isoformat()
    try:
        there = listed(session.get(API, INSTANCES, params, "the series")[0].get("items"))
    except HeinzelError as exc:
        msg = "The write may have happened. Google did not return the series' occurrences. Check it before retrying."
        raise HeinzelError(msg) from exc
    if not there:
        msg = "The write may have happened. The series has no visible occurrence. Check it before retrying."
        raise HeinzelError(msg)
    as_put = (each for each in there if _begins(each, "originalStartTime") in {"", _begins(each, "start")})
    return next(as_put, there[0])


def _begins(item: Json, which: str) -> str:
    value = held(item.get(which))
    return str(value.get("dateTime") or value.get("date") or "")


def _same_time(actual: object, expected: object) -> bool:
    """Compare instants independently of their UTC spelling, retaining the series zone."""
    if actual == expected:
        return True
    when, wanted = held(actual), held(expected)
    if when.get("timeZone") != wanted.get("timeZone") or "dateTime" not in wanted:
        return False
    try:
        shown = datetime.fromisoformat(str(when.get("dateTime")))
        sent = datetime.fromisoformat(str(wanted["dateTime"]))
    except ValueError:
        return False
    return shown.tzinfo is not None and shown == sent


def _first_start(original: Json, body: Json) -> bool:
    """An unfiltered series starts at DTSTART. For filtered rules Google expands the first matching date."""
    start = held(body.get("start"))
    if _same_time(original, start):
        return True
    if ";BY" not in body["recurrence"][0] or original.get("timeZone") != start.get("timeZone"):
        return False
    key = "date" if "date" in start else "dateTime"
    first = datetime.fromisoformat(str(original.get(key)))
    since = datetime.fromisoformat(str(start[key]))
    return (first.tzinfo is None) == (since.tzinfo is None) and first > since


def _occurrence(item: Json, body: Json) -> bool:
    """Bind the occurrence ID to the first actual scheduled start, which BYDAY can shift."""
    original = held(item.get("originalStartTime"))
    if item.get("recurringEventId") != body["id"] or not _same_time(item.get("start"), original):
        return False
    try:
        if not _first_start(original, body):
            return False
        if "date" in original:
            stamp = datetime.fromisoformat(str(original["date"])).strftime("%Y%m%d")
        else:
            at = datetime.fromisoformat(str(original.get("dateTime")))
            if at.tzinfo is None:
                return False
            stamp = at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        return item.get("id") == f"{body['id']}_{stamp}" and _length(item) == _length(body)
    except (ValueError, HeinzelError, OverflowError):
        return False


def matches_creation(item: Json, body: Json, *, occurrence: bool = False) -> bool:
    """Check a confirmed series and the first occurrence Google scheduled for it."""
    if occurrence:
        if not _occurrence(item, body):
            return False
    elif item.get("recurrence") != body["recurrence"] or not all(
        _same_time(item.get(key), body[key]) for key in ("start", "end")
    ):
        return False
    return (
        all(item.get(key) == body.get(key) for key in ("summary", "description", "location"))
        and item.get("visibility") == "private"
        and item.get("status") == "confirmed"
        and held(item.get("organizer")).get("self") is True
        and not item.get("attendees")
        and not item.get("attendeesOmitted")
    )
