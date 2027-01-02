"""The calendar against a Google that remembers: series, whole days, summer time, and what comes back."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from heinzel import Event, EventChange, EventDraft, HeinzelError, Window

from heinzel_google import GoogleSettings
from heinzel_google._calendar import GoogleCalendar
from heinzel_google._gws import GoogleSession
from tests.support.google_runner import MONDAY, World

pytestmark = pytest.mark.integration

LISBON = ZoneInfo("Europe/Lisbon")


@pytest.fixture
def world(tmp_path) -> World:
    return World(tmp_path / "google")


@pytest.fixture
def google(world, gws_path) -> GoogleCalendar:
    return GoogleCalendar(GoogleSession(GoogleSettings(gws_path=gws_path), world))


def at(day: date, clock: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=LISBON)


def titled(google: GoogleCalendar, title: str, since: date = MONDAY, days: int = 7) -> list:
    window = Window(since=at(since, "00:00"), until=at(since + timedelta(days=days), "00:00"))
    found = google.events_for("ada@example.com", window)  # the cancelled ones too, as Core wants them
    return [each for each in found if each.title == title and each.status != "cancelled"]


@pytest.mark.skipif("series" not in Event.model_fields, reason="this hz does not know a series yet (Core ADR 0248)")
def test_a_series_keeps_its_clock_time_when_summer_time_begins(google, world):
    draft = EventDraft(title="Choir", start=at(date(2027, 3, 22), "19:00"), end=at(date(2027, 3, 22), "20:30"))
    first = google.create_event(draft, repeat="FREQ=WEEKLY;COUNT=3")
    assert first.start == at(date(2027, 3, 22), "19:00")
    assert first.series
    assert first.id != first.series
    found = titled(google, "Choir", date(2027, 3, 22), 30)
    assert [each.start.isoformat() for each in found] == [
        "2027-03-22T19:00:00+00:00",
        "2027-03-29T19:00:00+01:00",
        "2027-04-05T19:00:00+01:00",
    ]
    assert not world.state["mails"]


def test_one_occurrence_moves_alone_and_the_whole_series_together(google):
    gym = titled(google, "Gym", days=21)
    google.update_event(gym[1].id, EventChange(start=gym[1].start + timedelta(hours=1), notify=False))
    assert [f"{each.start:%H}" for each in titled(google, "Gym", days=21)] == ["07", "08", "07"]
    moved = google.update_event(
        gym[0].id, EventChange(start=gym[0].start + timedelta(days=1), notify=False), series=True
    )
    assert moved.start == at(MONDAY + timedelta(days=2), "07:00")
    assert {f"{each.start:%a}" for each in titled(google, "Gym", days=21)} >= {"Wed"}


def test_a_series_that_names_its_days_is_not_moved_to_another_one(google):
    standup = titled(google, "Stand-up")[0]
    with pytest.raises(HeinzelError, match="names its days"):
        google.update_event(standup.id, EventChange(start=standup.start + timedelta(days=1)), series=True)
    google.update_event(standup.id, EventChange(start=standup.start - timedelta(minutes=30), notify=False), series=True)
    assert {f"{each.start:%H:%M}" for each in titled(google, "Stand-up")} == {"08:30"}


def test_what_was_cancelled_comes_back_as_it_was_and_nobody_is_told(google, world):
    lunch = titled(google, "Lunch with Nele")[0]
    google.cancel_event(lunch.id, notify=False)
    assert not titled(google, "Lunch with Nele")
    assert google.restore_event(lunch.id) == lunch
    with pytest.raises(HeinzelError, match="not cancelled"):
        google.restore_event(lunch.id)
    gym = titled(google, "Gym", days=14)
    gone = google.cancel_event(gym[0].id, notify=False, series=True)
    assert not titled(google, "Gym", days=14)
    assert google.restore_event(gone.id).id == gym[0].id
    assert titled(google, "Gym", days=14) == gym
    assert not world.state["mails"]


def test_an_entry_becomes_one_of_whole_days_and_back(google):
    larch = titled(google, "Larch project")[0]
    days = EventChange(start=at(MONDAY, "00:00"), end=at(MONDAY + timedelta(days=2), "00:00"), notify=False)
    whole = google.update_event(larch.id, days, all_day=True)
    assert whole.all_day
    assert (whole.start.date(), whole.end.date()) == (days.start.date(), days.end.date())
    back = google.update_event(larch.id, EventChange(start=larch.start, end=larch.end, notify=False), all_day=False)
    assert (back.all_day, back.start, back.end) == (False, larch.start, larch.end)


def test_a_series_without_a_named_zone_is_refused_before_google_hears_of_it(google, world):
    start = datetime.fromisoformat("2027-01-04T19:00:00+00:00")
    draft = EventDraft(title="Choir", start=start, end=start + timedelta(hours=1))
    with pytest.raises(HeinzelError, match="time zone with a name"):
        google.create_event(draft, repeat="FREQ=WEEKLY")
    with pytest.raises(HeinzelError, match="no rule for a series"):
        google.create_event(draft, repeat="now and then")
    assert not [each for each in world.state["asked"] if each[2] == "insert"]


@pytest.mark.parametrize(("fault", "said"), [("signed-out", "Sign in again"), ("no-right", "calendar")])
def test_a_write_that_google_refuses_changes_nothing(google, world, fault, said):
    world.fault(fault)
    with pytest.raises(HeinzelError, match=said):
        google.create_event(EventDraft(title="Tea", start=at(MONDAY, "17:00"), end=at(MONDAY, "18:00")))
    world.fault(None)
    assert not titled(google, "Tea")


def notes(world, name: str) -> str:
    return world.state["events"][name].get("description", "")


@pytest.mark.parametrize(
    ("raw", "more", "then"),
    [
        ("Bring the plan.", {}, "Bring the plan.\nPlan & list: https://drive.example.com/1"),
        ("", {}, "Plan & list: https://drive.example.com/1"),
        (
            '<b>Agenda</b> <a href="https://example.com/room">room</a><br>' + "x" * 2500,
            {},
            '<b>Agenda</b> <a href="https://example.com/room">room</a><br>'
            + "x" * 2500
            + "<br>Plan &amp; list: https://drive.example.com/1",
        ),
        ("Secret", {"visibility": "private"}, "Secret\nPlan & list: https://drive.example.com/1"),
    ],
    ids=["plain", "none", "long and formatted", "private"],
)
def test_what_is_added_to_the_notes_keeps_all_of_them_and_goes_again(google, world, raw, more, then):
    world.edit("events", "planning", description=raw, **more)
    link = "Plan & list: https://drive.example.com/1"
    google.update_event("planning", EventChange(description=link, notify=False), notes_end="")
    assert notes(world, "planning") == then
    google.update_event("planning", EventChange(description="", notify=False), notes_end=link)
    assert notes(world, "planning") == raw


def test_new_notes_take_the_place_of_those_hz_saw_whole_and_of_no_others(google, world):
    world.edit("events", "planning", description="Bring the plan.")
    google.update_event("planning", EventChange(description="Bring cake.", notify=False), notes_end="Bring the plan.")
    assert notes(world, "planning") == "Bring cake."
    world.edit("events", "planning", description="<b>Bring</b> the plan.")
    with pytest.raises(HeinzelError, match="more than Heinzel can show"):
        google.update_event("planning", EventChange(description="Cake.", notify=False), notes_end="Bring the plan.")
    assert notes(world, "planning") == "<b>Bring</b> the plan."


@pytest.mark.parametrize("days", [0, 1])
def test_a_series_moves_to_the_hour_asked_for_also_from_a_day_that_was_moved_alone(google, days):
    gym = titled(google, "Gym", days=21)
    google.update_event(gym[0].id, EventChange(start=gym[0].start + timedelta(days=days, hours=1), notify=False))
    ten = at(MONDAY + timedelta(days=1), "10:00")
    change = EventChange(start=ten, end=ten + timedelta(hours=1), notify=False)
    assert google.update_event(gym[0].id, change, series=True).start == ten
    assert {f"{each.start:%a %H:%M}" for each in titled(google, "Gym", days=21)} == {"Tue 10:00"}


def test_a_series_is_not_changed_by_what_one_day_has_of_its_own(google, world):
    gym = titled(google, "Gym", days=21)
    google.update_event(gym[0].id, EventChange(title="Gym with Bo", notify=False))
    with pytest.raises(HeinzelError, match="Name another"):
        google.update_event(gym[0].id, EventChange(title="Sport", notify=False), series=True)
    done = google.update_event(gym[1].id, EventChange(title="Sport", notify=False), series=True)
    assert done.title == "Sport"
    assert world.state["events"]["gym"]["summary"] == "Sport"


def test_whole_days_of_a_series_move_by_days(google):
    start = at(MONDAY, "00:00")
    draft = EventDraft(title="Holiday", start=start, end=start + timedelta(days=1), all_day=True)
    first = google.create_event(draft, repeat="FREQ=WEEKLY;COUNT=2")
    change = EventChange(start=start + timedelta(days=1), end=start + timedelta(days=2), notify=False)
    assert google.update_event(first.id, change, series=True).start.date() == MONDAY + timedelta(days=1)


def test_an_event_of_another_calendar_is_not_known_to_the_main_one(google):
    window = Window(since=at(MONDAY, "00:00"), until=at(MONDAY + timedelta(days=7), "00:00"))
    (football,) = [each for each in google.events_for("family", window) if each.title == "Football"]
    with pytest.raises(HeinzelError, match="has no event football"):
        google.update_event(football.id, EventChange(title="Chess", notify=False))


def test_named_calendar_binds_create_occurrence_change_cancel_and_restore(google, world):
    start = at(MONDAY, "12:00")
    draft = EventDraft(title="Weekly swim", start=start, end=start + timedelta(hours=1), notify=False)
    first = google.create_event_for(draft, repeat="FREQ=WEEKLY", calendar="family")
    assert google.event_for(first.id, calendar="family") == first
    with pytest.raises(HeinzelError):
        google.event(first.id)
    moved = google.update_event_for(first.id, EventChange(title="Evening swim", notify=False), calendar="family")
    assert moved.id == first.id
    assert google.cancel_event_for(first.id, notify=False, series=True, calendar="family").id != first.id
    assert google.restore_event_for(world.state["events"][first.id]["recurringEventId"], calendar="family")
    assert not world.state["mails"]
    assert {ask[0] for ask in world.state["asked"]} == {"calendar"}


def test_unknown_series_readback_preserves_the_one_committed_insert(google, world, monkeypatch):
    draft = EventDraft(title="Choir", start=at(MONDAY, "18:00"), end=at(MONDAY, "19:00"))
    read = google._session.get

    def missing(api, command, *args, **kwargs):
        if command[-1] == "instances":
            msg = "The reply was late."
            raise HeinzelError(msg)
        return read(api, command, *args, **kwargs)

    monkeypatch.setattr(google._session, "get", missing)
    with pytest.raises(HeinzelError, match="may have happened"):
        google.create_event(draft, repeat="FREQ=WEEKLY")
    assert len([item for item in world.state["events"].values() if item["summary"] == "Choir"]) == 1
    assert not world.state["mails"]


def test_a_whole_series_never_acts_on_unseen_guests(google, world):
    first = titled(google, "Gym")[0]
    google.update_event(first.id, EventChange(title="Gym", notify=False))
    world.edit("events", "gym", attendees=[{"email": "new@example.com"}])
    with pytest.raises(HeinzelError, match="guests or organizer"):
        google.cancel_event(first.id, notify=True, series=True)
    with pytest.raises(HeinzelError, match="guests or organizer"):
        google.update_event(first.id, EventChange(location="Pool"), series=True)
    assert world.state["events"]["gym"]["status"] == "confirmed"
    assert not world.state["mails"]


def test_private_calendar_requires_every_acl_page_to_name_only_the_owner(google, world, monkeypatch):
    address = "ada@example.com"
    assert google.private_calendar(address)
    assert not google.private_calendar("family")
    owner = {"role": "owner", "scope": {"type": "user", "value": address}}
    guest = {"role": "reader", "scope": {"type": "domain", "value": "example.com"}}
    monkeypatch.setattr(
        google._session, "pages", lambda *_: iter([([owner], {"items": [owner]}), ([guest], {"items": [guest]})])
    )
    assert not google.private_calendar(address)
    assert not world.state["mails"]


@pytest.mark.parametrize("lost", ["insert", "instances"])
def test_private_series_lost_reply_stays_uncertain(google, world, monkeypatch, lost):
    from heinzel_google._gws import Process

    draft = EventDraft(title="Choir", start=at(MONDAY, "18:00"), end=at(MONDAY, "19:00"), notify=False)
    run = world.run
    dropped = False

    def late(executable, arguments, timeout):
        nonlocal dropped
        result = run(executable, arguments, timeout)
        if not dropped and arguments[:3] == ["calendar", "events", lost]:
            dropped = True
            return Process(None, b"")
        return result

    monkeypatch.setattr(world, "run", late)
    with pytest.raises(HeinzelError, match="may have happened"):
        google.create_event_for(draft, calendar="family", repeat="FREQ=WEEKLY;COUNT=3")
    assert dropped
    assert [ask[2] for ask in world.state["asked"]] == (["insert"] if lost == "insert" else ["insert", "instances"])
    assert len([ask for ask in world.state["asked"] if ask[2] == "insert"]) == 1
    assert not world.state["mails"]


@pytest.mark.parametrize(
    "change",
    [
        {"recurringEventId": "other"},
        {"id": "unrelated123"},
        {"organizer": {"self": True, "email": "other@example.test"}},
        {"organizer": {}},
        {"attendees": [{"email": "guest@example.test"}]},
        {"status": "cancelled"},
        {"originalStartTime": {}},
        {"visibility": "default"},
    ],
)
def test_private_series_rejects_an_unrelated_or_changed_occurrence(google, world, monkeypatch, change):
    draft = EventDraft(title="Choir", start=at(MONDAY, "18:00"), end=at(MONDAY, "19:00"), notify=False)
    read = google._session.get

    def unexpected(api, command, *args, **kwargs):
        answer, size = read(api, command, *args, **kwargs)
        if command[-1] == "instances":
            answer["items"][0].update(change)
        return answer, size

    monkeypatch.setattr(google._session, "get", unexpected)
    with pytest.raises(HeinzelError, match="may have happened"):
        google.create_event_for(draft, calendar="family", repeat="FREQ=WEEKLY;COUNT=1")
    assert [ask[2] for ask in world.state["asked"]] == ["insert", "instances"]


def test_private_series_cannot_claim_a_previous_insert(google, world, monkeypatch):
    from heinzel_google._gws import Process

    draft = EventDraft(title="Choir", start=at(MONDAY, "18:00"), end=at(MONDAY, "19:00"), notify=False)
    google.create_event_for(draft, calendar="family", repeat="FREQ=WEEKLY;COUNT=3")
    run = world.run

    def timeout(executable, arguments, limit):
        if arguments[:3] == ["calendar", "events", "insert"]:
            return Process(None, b"")
        return run(executable, arguments, limit)

    monkeypatch.setattr(world, "run", timeout)
    with pytest.raises(HeinzelError, match="may have happened"):
        google.create_event_for(draft, calendar="family", repeat="FREQ=WEEKLY;COUNT=3")
    assert [ask[2] for ask in world.state["asked"]] == ["insert", "instances"]


@pytest.mark.parametrize("change", [{"status": "cancelled"}, {"attendees": [{"email": "guest@example.test"}]}])
def test_private_series_never_replaces_contradictory_evidence(google, world, monkeypatch, change):
    draft = EventDraft(title="Choir", start=at(MONDAY, "18:00"), end=at(MONDAY, "19:00"), notify=False)
    write = google._session.write

    def partial(*args):
        return {"id": write(*args)["id"]} | change

    monkeypatch.setattr(google._session, "write", partial)
    with pytest.raises(HeinzelError, match="may have happened"):
        google.create_event_for(draft, calendar="family", repeat="FREQ=WEEKLY;COUNT=3")
    assert [ask[2] for ask in world.state["asked"]] == ["insert"]


def test_private_series_rejects_another_organizer_before_reading_occurrences(google, world):
    draft = EventDraft(title="Choir", start=at(MONDAY, "18:00"), end=at(MONDAY, "19:00"), notify=False)
    with pytest.raises(HeinzelError, match="may have happened"):
        google.create_event_for(draft, calendar="other@example.test", repeat="FREQ=WEEKLY;COUNT=3")
    assert [ask[2] for ask in world.state["asked"]] == ["insert"]


def test_private_series_returns_first_scheduled_weekday(google, world):
    draft = EventDraft(title="Choir", start=at(MONDAY, "18:00"), end=at(MONDAY, "19:00"), notify=False)
    first = google.create_event_for(draft, calendar="ada@example.com", repeat="FREQ=WEEKLY;COUNT=3;BYDAY=TU")
    assert first.start == draft.start + timedelta(days=1)
    assert [ask[2] for ask in world.state["asked"]] == ["insert", "instances"]


@pytest.mark.parametrize(("shift", "filter_rule"), [(-1, ""), (7, ""), (-6, ";BYDAY=TU")])
def test_private_series_rejects_an_earlier_or_later_first_week(google, monkeypatch, shift, filter_rule):
    start = at(date(2027, 3, 22), "10:00")
    draft = EventDraft(title="Choir", start=start, end=start + timedelta(hours=1), notify=False)
    read = google._session.get

    def shifted(api, command, *args, **kwargs):
        answer, size = read(api, command, *args, **kwargs)
        [item] = answer["items"]
        changed = start + timedelta(days=shift)
        for key in ("start", "end", "originalStartTime"):
            item[key]["dateTime"] = (changed + timedelta(hours=int(key == "end"))).isoformat()
        stamp = changed.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        item["id"] = f"{item['recurringEventId']}_{stamp}"
        return answer, size

    monkeypatch.setattr(google._session, "get", shifted)
    with pytest.raises(HeinzelError, match="may have happened"):
        google.create_event_for(draft, calendar="ada@example.com", repeat=f"FREQ=WEEKLY;COUNT=3{filter_rule}")


@pytest.mark.parametrize("key", ["start", "originalStartTime"])
def test_private_series_accepts_equivalent_utc_spellings(google, monkeypatch, key):
    start = at(date(2027, 3, 22), "10:00")
    draft = EventDraft(title="Choir", start=start, end=start + timedelta(hours=1), notify=False)
    read = google._session.get

    def utc(api, command, *args, **kwargs):
        answer, size = read(api, command, *args, **kwargs)
        [item] = answer["items"]
        item[key]["dateTime"] = "2027-03-22T10:00:00Z"
        return answer, size

    monkeypatch.setattr(google._session, "get", utc)
    first = google.create_event_for(draft, calendar="ada@example.com", repeat="FREQ=WEEKLY;COUNT=3")
    assert first.start == start
