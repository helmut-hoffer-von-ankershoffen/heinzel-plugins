"""Google's iCalUID and originalStartTime reach Core, which shows a meeting two calendars hold once."""

from datetime import UTC, datetime

import pytest
from heinzel import Event, Window
from pydantic import AwareDatetime, Field

from heinzel_google import GoogleCalendar, _calendar

pytestmark = pytest.mark.unit

EVENTS = ("calendar", "events", "list")
WEEK = Window(since=datetime(2026, 12, 7, tzinfo=UTC), until=datetime(2026, 12, 14, tzinfo=UTC))


class IdentityEvent(Event):
    """Core 0.9.79's Event: the same, with the identity it never passes on."""

    ical_uid: str | None = Field(default=None, exclude=True)
    original_start: AwareDatetime | None = Field(default=None, exclude=True)


@pytest.fixture
def new_core(monkeypatch: pytest.MonkeyPatch) -> None:
    if "ical_uid" not in Event.model_fields:
        monkeypatch.setattr(_calendar, "Event", IdentityEvent)


RECORDED = [
    {
        "id": "daily_20261209T090000Z",
        "iCalUID": "daily@example.com",
        "recurringEventId": "daily",
        "originalStartTime": {"dateTime": "2026-12-09T10:00:00+01:00"},
        "summary": "Daily sync",
        "start": {"dateTime": "2026-12-09T10:15:00+01:00"},
        "end": {"dateTime": "2026-12-09T10:30:00+01:00"},
    },
    {
        "id": "planning",
        "iCalUID": "planning@example.com",
        "summary": "Planning review",
        "start": {"dateTime": "2026-12-09T09:00:00+01:00"},
        "end": {"dateTime": "2026-12-09T09:30:00+01:00"},
    },
    {
        "id": "nouid",
        "iCalUID": 7,
        "summary": "No UID",
        "start": {"dateTime": "2026-12-09T11:00:00+01:00"},
        "end": {"dateTime": "2026-12-09T11:30:00+01:00"},
    },
]


def test_each_event_carries_its_uid_and_an_occurrence_its_original_start(session, fake_gws, new_core):
    fake_gws.json(EVENTS, {"timeZone": "Europe/Berlin", "items": RECORDED})
    found = {e.id: e for e in GoogleCalendar(session).events_for("team@example.com", WEEK)}
    daily, planning, other = found["daily_20261209T090000Z"], found["planning"], found["nouid"]
    assert daily.ical_uid == "daily@example.com"  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    assert daily.original_start.isoformat() == "2026-12-09T10:00:00+01:00"  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    assert planning.ical_uid == "planning@example.com"  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    assert planning.original_start is None  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    assert other.ical_uid is None  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]


def test_an_older_core_gets_neither(session, fake_gws, monkeypatch):
    monkeypatch.setattr(_calendar, "_knows", lambda field: False)
    fake_gws.json(EVENTS, {"timeZone": "Europe/Berlin", "items": RECORDED})
    found = GoogleCalendar(session).events_for("team@example.com", WEEK)
    assert len(found) == 3
    assert all(not getattr(e, "ical_uid", None) for e in found)
