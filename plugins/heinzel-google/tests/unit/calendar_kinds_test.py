"""Event kinds from Google's `eventType` and Google Tasks as events, against the fake Google, on old and new Cores."""

import json
import logging
from datetime import UTC, datetime
from typing import Literal

import pytest
from heinzel import Event, Window

from heinzel_google import GoogleCalendar, Process, _calendar

pytestmark = pytest.mark.unit

EVENTS = ("calendar", "events", "list")
TASKLISTS = ("tasks", "tasklists", "list")
TASKS = ("tasks", "tasks", "list")
WEEK = Window(since=datetime(2026, 10, 19, tzinfo=UTC), until=datetime(2026, 10, 26, tzinfo=UTC))
Kind = Literal["default", "focus_time", "out_of_office", "working_location", "task", "birthday", "from_gmail"]


class KindEvent(Event):
    """Core 0.9.75's Event: the same, with `kind`."""

    kind: Kind = "default"


@pytest.fixture
def new_core(monkeypatch: pytest.MonkeyPatch) -> None:
    if "kind" not in Event.model_fields:
        monkeypatch.setattr(_calendar, "Event", KindEvent)


@pytest.fixture
def old_core(monkeypatch: pytest.MonkeyPatch) -> None:
    if "kind" in Event.model_fields:  # a newer Core installed: take the path a Core without `kind` takes
        monkeypatch.setattr(_calendar, "_kinds", lambda: False)


def item(event_id: str, event_type: str | None, **fields: object) -> dict[str, object]:
    found: dict[str, object] = {
        "id": event_id,
        "summary": event_id,
        "start": {"dateTime": "2026-10-20T10:00:00+02:00"},
        "end": {"dateTime": "2026-10-20T11:00:00+02:00"},
        **fields,
    }
    if event_type is not None:
        found["eventType"] = event_type
    return found


RECORDED = [
    item("meeting", "default"),
    item("untyped", None),
    item("focus", "focusTime", focusTimeProperties={"chatStatus": "doNotDisturb"}),
    item("away", "outOfOffice", outOfOfficeProperties={"autoDeclineMode": "declineAllConflictingInvitations"}),
    item("home", "workingLocation", workingLocationProperties={"type": "homeOffice", "homeOffice": {}}),
    item(
        "office",
        "workingLocation",
        workingLocationProperties={"type": "officeLocation", "officeLocation": {"label": "Harbor Office"}},
    ),
    item(
        "cafe",
        "workingLocation",
        workingLocationProperties={"type": "customLocation", "customLocation": {"label": "Cafe Example"}},
    ),
    item("cake", "birthday", birthdayProperties={"type": "birthday"}),
    item("flight", "fromGmail"),
    item("future", "someNewType"),
]
WANTED = {
    "meeting": "default",
    "untyped": "default",
    "focus": "focus_time",
    "away": "out_of_office",
    "home": "working_location",
    "office": "working_location",
    "cafe": "working_location",
    "cake": "birthday",
    "flight": "from_gmail",
    "future": "default",
}


def test_each_event_type_becomes_its_kind_and_tasks_are_added(session, fake_gws, new_core):
    fake_gws.json(EVENTS, {"timeZone": "Europe/Berlin", "items": RECORDED})
    fake_gws.json(TASKLISTS, {"items": [{"id": "list1", "title": "My Tasks"}]})
    fake_gws.json(
        TASKS,
        {
            "items": [
                {
                    "id": "t1",
                    "title": "Send the report",
                    "due": "2026-10-21T00:00:00.000Z",
                    "status": "needsAction",
                    "webViewLink": "https://tasks.google.com/task/t1?sa=6",
                },
                {"id": "t2", "title": "No date", "status": "needsAction"},
                {"id": "t3", "title": "Done", "due": "2026-10-21T00:00:00.000Z", "status": "completed"},
                {"id": "t4", "title": "Elsewhere", "due": "2026-10-21T00:00:00.000Z", "webViewLink": "https://x.test/"},
                {"id": "t5", "title": "Later", "due": "2026-11-21T00:00:00.000Z"},
            ]
        },
    )
    found = GoogleCalendar(session).events(WEEK)
    kinds = {e.id: e.kind for e in found}  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    assert kinds == {**WANTED, "task:t1": "task", "task:t4": "task"}
    by_id = {e.id: e for e in found}
    assert by_id["home"].location == "Home"
    assert by_id["office"].location == "Harbor Office"
    assert by_id["cafe"].location == "Cafe Example"
    assert by_id["meeting"].location is None
    task = by_id["task:t1"]
    assert (task.title, task.all_day, task.url) == ("Send the report", True, "https://tasks.google.com/task/t1?sa=6")
    assert task.start.isoformat() == "2026-10-21T00:00:00+02:00"
    assert (task.end - task.start).days == 1
    assert by_id["task:t4"].url is None
    assert fake_gws.api_runs[0].params.get("eventTypes") is None  # every type, Google's default
    tasks_run = next(r for r in fake_gws.api_runs if r.command[:3] == TASKS)
    assert tasks_run.params == {
        "tasklist": "list1",
        "dueMin": "2026-10-18T00:00:00Z",
        "dueMax": "2026-10-27T00:00:00Z",
        "showCompleted": False,
        "showDeleted": False,
        "showHidden": False,
        "maxResults": 100,
    }


def test_an_explicit_location_wins_over_the_working_location(session, fake_gws, new_core):
    office = item("o", "workingLocation", location="Room 4", workingLocationProperties={"homeOffice": {}})
    fake_gws.json(EVENTS, {"items": [office]})
    fake_gws.json(TASKLISTS, {"items": []})
    [found] = GoogleCalendar(session).events(WEEK)
    assert found.location == "Room 4"


def test_without_the_tasks_scope_tasks_are_skipped_and_logged_once(session, fake_gws, new_core, caplog):
    refused = {"error": {"code": 403, "message": "Request had insufficient authentication scopes.",
                         "errors": [{"reason": "insufficientPermissions"}]}}  # fmt: skip
    fake_gws.json(EVENTS, {"items": [item("focus", "focusTime")]})
    answer = Process(1, json.dumps(refused).encode(), b"")
    fake_gws.on(TASKLISTS, answer, answer)
    calendar = GoogleCalendar(session)
    with caplog.at_level(logging.INFO, logger=_calendar.__name__):
        [first] = calendar.events(WEEK)
        [second] = calendar.events(WEEK)
    assert first.kind == second.kind == "focus_time"  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    assert [r.message.startswith("Google Tasks are not shown") for r in caplog.records] == [True]


def test_an_old_core_gets_no_kind_and_no_tasks(session, fake_gws, old_core):
    fake_gws.json(EVENTS, {"items": RECORDED})
    found = GoogleCalendar(session).events(WEEK)
    assert {e.id for e in found} == set(WANTED)
    assert all(e.model_dump().get("kind", "default") == "default" for e in found)
    assert {e.id: e.location for e in found}["office"] == "Harbor Office"
    assert all(r.command[0] != "tasks" for r in fake_gws.api_runs)


def test_a_shared_calendar_gets_no_tasks(session, fake_gws, new_core):
    fake_gws.json(EVENTS, {"items": [item("focus", "focusTime")]})
    [found] = GoogleCalendar(session).events_for("family@group.calendar.google.com", WEEK)
    assert found.kind == "focus_time"  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    assert all(r.command[0] != "tasks" for r in fake_gws.api_runs)
