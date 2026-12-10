"""Each event carries its own zone (Google's start.timeZone, else the calendar's) and whether it shows as free."""

from datetime import UTC, datetime

import pytest
from heinzel import Event, Window

from heinzel_google import GoogleCalendar, _calendar

pytestmark = pytest.mark.unit

EVENTS = ("calendar", "events", "list")
TASKLISTS = ("tasks", "tasklists", "list")
WEEK = Window(since=datetime(2026, 12, 7, tzinfo=UTC), until=datetime(2026, 12, 14, tzinfo=UTC))


class ZonedCoreEvent(Event):
    """Core 0.9.79's Event: with `timezone` and `free` (the real one turns 00:00 to 00:00 into all-day itself)."""

    timezone: str | None = None
    free: bool = False


@pytest.fixture
def zoned_core(monkeypatch: pytest.MonkeyPatch) -> None:
    if "timezone" not in Event.model_fields:
        monkeypatch.setattr(_calendar, "Event", ZonedCoreEvent)


def read(session, fake_gws, items: list[dict[str, object]]) -> dict[str, Event]:
    fake_gws.json(EVENTS, {"timeZone": "Europe/Berlin", "items": items})
    fake_gws.json(TASKLISTS, {"items": []})
    return {e.id: e for e in GoogleCalendar(session).events(WEEK)}


def timed(event_id: str, start: str, end: str, zone: str | None = None, **more: object) -> dict[str, object]:
    def point(stamp: str) -> dict[str, object]:
        return {"dateTime": stamp} | ({"timeZone": zone} if zone else {})

    return {"id": event_id, "summary": event_id, "start": point(start), "end": point(end), **more}


def test_an_event_carries_its_own_zone_else_the_calendars(session, fake_gws, zoned_core):
    found = read(
        session,
        fake_gws,
        [
            timed("off", "2026-12-09T06:00:00+01:00", "2026-12-10T06:00:00+01:00", "America/New_York"),
            timed("plain", "2026-12-09T09:00:00+01:00", "2026-12-09T10:00:00+01:00"),
            timed("odd", "2026-12-09T09:00:00+01:00", "2026-12-09T10:00:00+01:00", "Not/AZone"),
        ],
    )
    assert getattr(found["off"], "timezone", None) == "America/New_York"
    assert getattr(found["plain"], "timezone", None) == "Europe/Berlin", "no zone of its own: the calendar's"
    assert getattr(found["odd"], "timezone", None) == "Europe/Berlin", "a zone Google names that can't be read"
    if isinstance(found["off"], ZonedCoreEvent):
        return  # the stand-in has no validator; with Core 0.9.79 installed the day off is all-day on its own date
    assert found["off"].all_day
    assert found["off"].start.hour == 0


def test_a_transparent_event_shows_as_free(session, fake_gws, zoned_core):
    found = read(
        session,
        fake_gws,
        [
            timed("free", "2026-12-09T09:00:00+01:00", "2026-12-09T10:00:00+01:00", transparency="transparent"),
            timed("busy", "2026-12-09T11:00:00+01:00", "2026-12-09T12:00:00+01:00", transparency="opaque"),
            timed("unsaid", "2026-12-09T13:00:00+01:00", "2026-12-09T14:00:00+01:00"),
        ],
    )
    assert [getattr(found[name], "free", None) for name in ("free", "busy", "unsaid")] == [True, False, False]


def test_an_older_core_gets_neither(session, fake_gws, monkeypatch):
    monkeypatch.setattr(_calendar, "_knows", lambda _field: False)
    found = read(session, fake_gws, [timed("x", "2026-12-09T09:00:00+01:00", "2026-12-09T10:00:00+01:00", "UTC")])
    assert "timezone" not in found["x"].model_fields_set
    assert "free" not in found["x"].model_fields_set
