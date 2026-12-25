"""Working locations and event colors from Google Calendar, and setting a day's place, on old and new Cores."""

import inspect
import json
import logging
import os
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

import pytest
from heinzel import Event, HeinzelError, Window
from pydantic import BaseModel

from heinzel_google import GoogleCalendar, Process, _calendar

pytestmark = pytest.mark.unit

EVENTS = ("calendar", "events", "list")
INSERT = ("calendar", "events", "insert")
PATCH = ("calendar", "events", "patch")
COLORS = ("calendar", "colors", "get")
CALENDAR = ("calendar", "calendars", "get")
TASKLISTS = ("tasks", "tasklists", "list")
WEEK = Window(since=datetime(2026, 11, 16, tzinfo=UTC), until=datetime(2026, 11, 23, tzinfo=UTC))
FIXTURE = json.loads((Path(__file__).parents[1] / "fixtures" / "calendar-working-location.json").read_text())
Kind = Literal["default", "focus_time", "out_of_office", "working_location", "task", "birthday", "from_gmail"]


class Place(BaseModel):
    """Core 0.9.77's `WorkingLocation`."""

    type: Literal["home", "office", "custom"]
    label: str | None = None


class NewCoreEvent(Event):
    """Core 0.9.77's Event: with `kind`, `working_location`, `color` and `color_label`."""

    kind: Kind = "default"
    working_location: Place | None = None
    color: str | None = None
    color_label: str | None = None


@pytest.fixture
def new_core(monkeypatch: pytest.MonkeyPatch) -> None:
    if "color" not in Event.model_fields:
        monkeypatch.setattr(_calendar, "Event", NewCoreEvent)


@pytest.fixture
def old_core(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Core before 0.9.77: its `Event` has neither `working_location` nor `color`."""
    if "color" in Event.model_fields:  # a newer Core installed: take the path an older one takes
        monkeypatch.setattr(_calendar, "_knows", lambda _field: False)


def read(session, fake_gws) -> dict[str, Event]:
    fake_gws.json(EVENTS, FIXTURE["events"])
    fake_gws.json(COLORS, FIXTURE["colors"])
    fake_gws.json(CALENDAR, FIXTURE["calendar"])
    fake_gws.json(TASKLISTS, {"items": []})
    return {e.id: e for e in GoogleCalendar(session).events(WEEK)}


def test_each_working_location_type_becomes_home_office_or_a_named_place(session, fake_gws, new_core):
    found = read(session, fake_gws)
    places = {key: found[key].model_dump()["working_location"] for key in ("wlhome", "wloffice", "wlcustom")}
    assert places == {
        "wlhome": {"type": "home", "label": None},
        "wloffice": {"type": "office", "label": "Harbor Office"},
        "wlcustom": {"type": "custom", "label": "City library"},
    }
    assert found["wloffice"].location == "Harbor Office"  # older windows still read the place here
    assert found["sage"].model_dump()["working_location"] is None


def test_colors_resolve_to_hex_the_label_first_and_uncolored_stays_unset(session, fake_gws, new_core):
    found = read(session, fake_gws)
    colors = {key: (e.model_dump()["color"], e.model_dump()["color_label"]) for key, e in found.items()}
    assert colors["sage"] == ("#7ae7bf", "Sage")
    assert colors["customers"] == ("#7a1fa2", "Customers")  # the custom label supersedes colorId
    assert colors["plain"] == (None, None)
    assert colors["wlhome"] == (None, None)
    calendar_runs = [r for r in fake_gws.api_runs if r.command == CALENDAR]
    assert [r.params for r in calendar_runs] == [{"calendarId": "primary"}]


def test_color_definitions_are_read_once_per_sign_in(session, fake_gws, new_core, gws_config):
    read(session, fake_gws)
    calendar = GoogleCalendar(session)
    calendar.events(WEEK)
    calendar.events(WEEK)
    assert sum(r.command == COLORS for r in fake_gws.api_runs) == 2  # one for `read`'s adapter, one for this one
    (gws_config / "credentials.enc").write_bytes(b"another sign-in")
    os.utime(gws_config / "credentials.enc", ns=(1, 1))
    calendar.events(WEEK)
    assert sum(r.command == COLORS for r in fake_gws.api_runs) == 3


def test_no_color_is_asked_for_when_no_event_has_one(session, fake_gws, new_core):
    fake_gws.json(EVENTS, {"items": [FIXTURE["events"]["items"][5]]})
    fake_gws.json(TASKLISTS, {"items": []})
    [found] = GoogleCalendar(session).events(WEEK)
    assert found.model_dump()["color"] is None
    assert all(r.command not in {COLORS, CALENDAR} for r in fake_gws.api_runs)


def test_a_failed_color_read_leaves_events_uncolored_and_is_logged_once(session, fake_gws, new_core, caplog):
    refused = Process(1, json.dumps({"error": {"code": 403, "message": "Forbidden"}}).encode(), b"")
    fake_gws.json(EVENTS, FIXTURE["events"])
    fake_gws.on(COLORS, refused)
    fake_gws.on(CALENDAR, refused)
    fake_gws.json(TASKLISTS, {"items": []})
    with caplog.at_level(logging.INFO, logger=_calendar.__name__):
        found = {e.id: e for e in GoogleCalendar(session).events(WEEK)}
    assert found["sage"].model_dump()["color"] is None
    assert len(found) == len(FIXTURE["events"]["items"])
    assert [r.message.startswith("Google Calendar colors are not shown") for r in caplog.records] == [True]


def test_an_older_core_gets_neither_places_nor_colors_and_asks_for_no_colors(session, fake_gws, old_core):
    found = read(session, fake_gws)
    assert found["wloffice"].model_dump().get("working_location") is None
    assert found["sage"].model_dump().get("color") is None
    assert found["wloffice"].location == "Harbor Office"
    assert all(r.command not in {COLORS, CALENDAR} for r in fake_gws.api_runs)


def written(fake_gws, command: tuple[str, ...]):
    return next(r for r in fake_gws.api_runs if r.command == command)


def answer(place: dict[str, object], event_id: str = "wlnew") -> dict[str, object]:
    return {
        "id": event_id,
        "summary": "x",
        "eventType": "workingLocation",
        "start": {"date": "2026-11-19"},
        "end": {"date": "2026-11-20"},
        "workingLocationProperties": place,
    }


def test_a_day_without_a_working_location_gets_one_inserted(session, fake_gws, new_core):
    fake_gws.json(EVENTS, {"items": []})
    fake_gws.json(INSERT, answer({"type": "customLocation", "customLocation": {"label": "City library"}}))
    found = GoogleCalendar(session).set_working_location(
        date(2026, 11, 19), SimpleNamespace(type="custom", label="City library")
    )
    assert found.model_dump()["working_location"] == {"type": "custom", "label": "City library"}
    asked = written(fake_gws, EVENTS).params
    assert (asked["eventTypes"], asked["calendarId"], asked["singleEvents"]) == ("workingLocation", "primary", True)
    run = written(fake_gws, INSERT)
    assert run.params == {"calendarId": "primary"}
    body = run.body or {}
    assert len(body.pop("id")) == 32
    assert body == {
        "eventType": "workingLocation",
        "summary": "City library",
        "visibility": "public",
        "transparency": "transparent",
        "start": {"date": "2026-11-19"},
        "end": {"date": "2026-11-20"},
        "workingLocationProperties": {"type": "customLocation", "customLocation": {"label": "City library"}},
    }


def test_the_days_entry_is_patched_and_its_old_place_cleared(session, fake_gws, new_core):
    day = {**answer({"type": "officeLocation", "officeLocation": {"label": "Harbor Office"}}, "wl_20261119")}
    other_day = {**answer({"homeOffice": {}}, "wlother"), "start": {"date": "2026-11-18"}}
    part_day = {**answer({"homeOffice": {}}, "wlpart"), "start": {"dateTime": "2026-11-19T13:00:00Z"}}
    fake_gws.json(EVENTS, {"items": [other_day, part_day, day]})
    fake_gws.json(PATCH, answer({"type": "homeOffice", "homeOffice": {}}, "wl_20261119"))
    found = GoogleCalendar(session).set_working_location(date(2026, 11, 19), SimpleNamespace(type="home", label="x"))
    assert found.model_dump()["working_location"] == {"type": "home", "label": None}
    run = written(fake_gws, PATCH)
    assert run.params == {"calendarId": "primary", "eventId": "wl_20261119"}
    assert run.body == {
        "summary": "Home",
        "workingLocationProperties": {
            "type": "homeOffice",
            "homeOffice": {},
            "officeLocation": None,
            "customLocation": None,
        },
    }


@pytest.mark.parametrize(
    "place", [SimpleNamespace(type="custom", label=" "), SimpleNamespace(type="garden", label="x"), object()]
)
def test_a_malformed_place_is_refused_before_google_is_asked(session, fake_gws, new_core, place):
    with pytest.raises(HeinzelError, match="Say where you work"):
        GoogleCalendar(session).set_working_location(date(2026, 11, 19), place)
    assert fake_gws.api_runs == []


def test_the_contract_signature_is_the_cores() -> None:
    assert list(inspect.signature(GoogleCalendar.set_working_location).parameters) == ["self", "day", "location"]


def calendar_list(fake_gws, address: str) -> None:
    fake_gws.json(
        ("calendar", "calendarList", "list"),
        {
            "items": [
                {"id": "team@gmail.com", "summary": "Team", "accessRole": "reader"},
                {"id": address, "summary": "Mine", "accessRole": "owner", "primary": True},
            ]
        },
    )


@pytest.mark.parametrize(
    ("address", "offered"),
    [("me@example.com", True), ("me@gmail.com", False), ("Me@GoogleMail.com", False)],
)
def test_a_private_account_is_known_to_have_no_working_locations(session, fake_gws, address, offered):
    calendar_list(fake_gws, address)
    calendar = GoogleCalendar(session)
    assert calendar.has_working_locations() is True  # nothing known yet
    calendar.calendars()
    assert calendar.has_working_locations() is offered


def test_a_refused_account_hears_it_in_words_once_and_a_new_sign_in_asks_again(session, fake_gws, gws_config):
    said = "Organizer is not an enterprise account, or does not have the working location feature enabled."
    fake_gws.json(EVENTS, {"items": []})
    fake_gws.on(INSERT, Process(1, json.dumps({"error": {"code": 400, "message": said}}).encode(), b""))
    calendar = GoogleCalendar(session)
    with pytest.raises(HeinzelError, match="Google has no working locations for this account") as refused:
        calendar.set_working_location(date(2026, 11, 19), SimpleNamespace(type="home", label=None))
    assert "gws" not in str(refused.value)
    assert calendar.has_working_locations() is False
    (gws_config / "credentials.enc").write_bytes(b"another sign-in")
    os.utime(gws_config / "credentials.enc", ns=(1, 1))
    assert calendar.has_working_locations() is True


def test_another_refusal_stays_as_google_said_it(session, fake_gws):
    fake_gws.json(EVENTS, {"items": []})
    fake_gws.on(INSERT, Process(1, json.dumps({"error": {"code": 400, "message": "Bad day"}}).encode(), b""))
    calendar = GoogleCalendar(session)
    with pytest.raises(HeinzelError, match="Bad day"):
        calendar.set_working_location(date(2026, 11, 19), SimpleNamespace(type="home", label=None))
    assert calendar.has_working_locations() is True
