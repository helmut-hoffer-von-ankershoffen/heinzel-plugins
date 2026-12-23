import inspect
import tomllib
from datetime import UTC, datetime

import pytest
from heinzel import GraphicRow, GraphicWidget, LiveClock, Module, Navigate
from heinzel.kernel import user_config_dir
from pydantic import ValidationError

from heinzel_clock import ClockSettings, Zone, ZoneTime, _badge_options, at_work, primary_zone, search, working

pytestmark = pytest.mark.integration

AT = "2026-10-23T12:00:00Z"


def test_shows_each_zone_with_its_working_hours(hz):
    assert hz("clock", "--at", AT).json == [
        {"zone": "Europe/Berlin", "time": "Fri 14:00", "hours": [9, 18], "working": True, "primary": True},
        {"zone": "America/New_York", "time": "Fri 08:00", "hours": [9, 18], "working": False, "primary": False},
        {"zone": "America/Los_Angeles", "time": "Fri 05:00", "hours": [9, 18], "working": False, "primary": False},
    ]


def test_the_first_zone_is_primary_and_the_table_says_so(hz, monkeypatch):
    monkeypatch.setenv("HZ_CLOCK__ZONES", '["Asia/Tokyo", "Europe/Berlin"]')
    assert [zone["primary"] for zone in hz("clock", "--at", AT).json] == [True, False]
    assert "Asia/Tokyo (Primary)" in hz("clock", "--at", AT, json=False).output


def test_nobody_is_working_at_the_weekend(hz):
    assert not any(zone["working"] for zone in hz("clock", "--at", "2026-10-24T14:00:00Z").json)


def test_each_zone_has_its_own_hours(hz, monkeypatch):
    monkeypatch.setenv("HZ_CLOCK__ZONES", '[{"name": "America/New_York", "hours": [7, 15]}, "Asia/Tokyo"]')
    assert hz("clock", "--at", AT).json == [
        {"zone": "America/New_York", "time": "Fri 08:00", "hours": [7, 15], "working": True, "primary": True},
        {"zone": "Asia/Tokyo", "time": "Fri 21:00", "hours": [9, 18], "working": False, "primary": False},
    ]


def test_hours_must_be_a_working_day():
    with pytest.raises(ValidationError, match=r"hours of Asia/Tokyo must be \[start, end\]"):
        Zone(name="Asia/Tokyo", hours=(19, 10))


def test_the_old_shape_is_read_with_a_deprecation_warning(hz, monkeypatch):
    monkeypatch.setenv("HZ_CLOCK__ZONES", '["Asia/Tokyo"]')
    monkeypatch.setenv("HZ_CLOCK__WORKING_HOURS", "[8, 22]")
    with pytest.warns(DeprecationWarning, match="clock.working_hours is deprecated"):
        assert hz("clock", "--at", AT).json == [
            {"zone": "Asia/Tokyo", "time": "Fri 21:00", "hours": [8, 22], "working": True, "primary": True}
        ]
    doctor = hz("system", "doctor").json  # the settings were read, and warned about, once
    assert doctor["checks"]["clock"][1]["name"] == "working_hours"
    assert doctor["checks"]["clock"][1]["status"] == "degraded"


def test_old_working_hours_apply_to_the_default_zones():
    with pytest.warns(DeprecationWarning, match="working_hours is deprecated"):
        settings = ClockSettings(working_hours=(8, 16))
    assert {zone.hours for zone in settings.zones} == {(8, 16)}


def test_unknown_zones_are_reported(hz, monkeypatch):
    monkeypatch.setenv("HZ_CLOCK__ZONES", '["Mars/Olympus"]')
    assert hz("clock").exit_code == 1
    doctor = hz("system", "doctor")
    assert doctor.exit_code == 1
    assert doctor.json["checks"]["clock"][0]["detail"] == "unknown: Mars/Olympus"


def test_search_ignores_case_and_matches_spaces_as_underscores():
    assert search("new york") == ["America/New_York"]
    assert "Asia/Tokyo" in search("TOKYO")
    assert search("Atlantis") == []


def config() -> dict:
    return tomllib.loads((user_config_dir() / "config.toml").read_text(encoding="utf-8"))


def test_setup_picks_zones_by_search_and_hours_per_zone(hz, hz_prompter):
    hz_prompter.answers += [
        "1",  # keep Europe/Berlin
        "atlantis",  # nothing matches
        "america",  # too many matches
        "york",  # one match: America/New_York
        "kolkata",
        "",  # done
        "",  # Berlin 9
        "17",  # Berlin until 17
        "8",  # New York from 8
        "",  # New York until 18
        "x",  # not a number
        "10",  # Kolkata from 10
        "10",  # can't end when it starts
        "19",
        "",  # save
    ]
    result = hz("setup", "clock", json=False)
    assert result.exit_code == 0, result.output
    assert config() == {
        "clock": {
            "zones": [
                {"name": "Europe/Berlin", "hours": [9, 17]},
                {"name": "America/New_York", "hours": [8, 18]},
                {"name": "Asia/Kolkata", "hours": [10, 19]},
            ]
        }
    }
    transcript = "\n".join(hz_prompter.transcript)
    assert "No time zone matches 'atlantis'" in transcript
    assert "time zones match 'america'; type more of the name." in transcript
    assert "Please enter a whole number from 11 to 24." in transcript
    assert "  Asia/Kolkata 10-19" in transcript


def test_setup_chooses_among_a_few_matches_and_skips_duplicates(hz, hz_prompter):
    hz_prompter.answers += ["", "berlin", "indiana/v", "2", "", *[""] * 8, ""]  # 4 zones: start and end hour each
    result = hz("setup", "clock", json=False)
    assert result.exit_code == 0, result.output
    assert "Europe/Berlin is already in the list." in hz_prompter.transcript
    assert "  1) America/Indiana/Vevay" in hz_prompter.transcript
    assert [zone["name"] for zone in config()["clock"]["zones"]][-1] == "America/Indiana/Vincennes"


def test_setup_needs_one_zone_and_saves_nothing_when_declined(hz, hz_prompter):
    hz_prompter.answers += ["none", "", "tokyo", "", "", "", "n"]  # keep none, then add one
    result = hz("setup", "clock", json=False)
    assert result.exit_code == 0, result.output
    assert "The team needs at least one time zone." in hz_prompter.transcript
    assert "Nothing was saved." in hz_prompter.transcript
    assert not (user_config_dir() / "config.toml").exists()


def test_setup_replaces_the_old_shape(hz, hz_prompter, monkeypatch):
    (user_config_dir() / "config.toml").write_text(
        '[clock]\nzones = ["Asia/Tokyo"]\nworking_hours = [8, 22]\n', encoding="utf-8"
    )
    monkeypatch.setenv("HZ_CLOCK__ZONES", '["Asia/Tokyo"]')
    monkeypatch.setenv("HZ_CLOCK__WORKING_HOURS", "[8, 22]")
    hz_prompter.answers += ["y", "", "", "", "", ""]  # change it, keep Tokyo, add none, keep 8-22, save
    with pytest.warns(DeprecationWarning, match="working_hours is deprecated"):
        result = hz("setup", "clock", json=False)
    assert result.exit_code == 0, result.output
    assert config() == {"clock": {"zones": [{"name": "Asia/Tokyo", "hours": [8, 22]}]}}


def test_text_output_shows_the_working_hours(hz):
    output = hz("clock", "--at", AT, json=False).output
    assert "Europe/Berlin" in output
    assert "09-18" in output


def test_setup_succeeds_when_old_working_hours_come_only_from_the_environment(hz, hz_prompter, monkeypatch):
    monkeypatch.setenv("HZ_CLOCK__ZONES", '["Asia/Tokyo"]')
    monkeypatch.setenv("HZ_CLOCK__WORKING_HOURS", "[8, 22]")
    hz_prompter.answers += ["y", "", "", "", "", ""]
    with pytest.warns(DeprecationWarning, match="working_hours is deprecated"):
        result = hz("setup", "clock", json=False)
    assert result.exit_code == 0, result.output
    assert config() == {"clock": {"zones": [{"name": "Asia/Tokyo", "hours": [8, 22]}]}}


def test_setup_without_zones_asks_only_to_add_some(hz, hz_prompter, monkeypatch):
    monkeypatch.setenv("HZ_CLOCK__ZONES", "[]")
    hz_prompter.answers += ["y", "", "tokyo", "", "", "", ""]
    result = hz("setup", "clock", json=False)
    assert result.exit_code == 0, result.output
    assert not [line for line in hz_prompter.transcript if line.startswith("Time zones to keep")]
    assert "The team needs at least one time zone." in hz_prompter.transcript


def test_the_zones_schema_tells_a_form_each_name_is_a_time_zone_and_each_hour_an_hour_of_the_day(hz):
    schema = hz("system", "config", "get", "clock.zones").json["json_schema"]
    zone = schema["items"]
    assert zone["properties"]["name"]["format"] == "iana-timezone"
    assert zone["properties"]["hours"]["prefixItems"] == [{"type": "integer", "minimum": 0, "maximum": 24}] * 2
    assert zone["properties"]["hours"]["default"] == [9, 18]
    assert "$ref" not in str(schema)


def test_the_old_working_hours_are_marked_deprecated_for_forms(hz):
    assert hz("system", "config", "get", "clock.working_hours").json["json_schema"]["deprecated"] is True


def test_an_hour_past_midnight_is_refused():
    with pytest.raises(ValidationError, match="less than or equal to 24"):
        Zone(name="Asia/Tokyo", hours=(9, 25))


TIMES = [
    ZoneTime(zone="Europe/Lisbon", time="Fri 13:00", hours=(9, 18), working=True),
    ZoneTime(zone="America/New_York", time="Fri 08:00", hours=(9, 18), working=False),
    ZoneTime(zone="Asia/Tokyo", time="Fri 21:00", hours=(8, 22), working=True),
]


def test_the_status_item_ticks_in_the_primary_zone_and_lists_the_others():
    item = primary_zone(TIMES)
    assert item is not None
    assert (item.text, item.icon, item.live) == ("Lisbon", "clock", LiveClock(zone="Europe/Lisbon"))
    from heinzel import DetailLine

    first = "Lisbon" if "badge" in DetailLine.model_fields else "Lisbon (Primary)"
    assert [line.text for line in item.detail] == [first, "New York", "Tokyo"]
    assert [line.live.zone for line in item.detail] == [zone.zone for zone in TIMES]
    assert item.presentation == "value"
    assert item.footer_priority == 1000
    assert item.effect == Navigate(path="/?panel=clock:world-clock")
    assert primary_zone([]) is None


def test_the_badge_counts_the_zones_at_work_and_the_widget_shows_them_now(monkeypatch):
    from datetime import UTC, datetime

    import heinzel_clock

    assert working(TIMES) == 2
    moment = datetime(2026, 10, 26, 15, 30, tzinfo=UTC)
    monkeypatch.setattr(heinzel_clock, "_now", lambda: moment)
    assert at_work(TIMES) == heinzel_clock.timezones(TIMES, moment)
    assert at_work(TIMES).label == "Timezones"


def test_the_web_app_gets_the_clock_in_the_footer_not_the_sidebar_until_asked(hz, monkeypatch):
    monkeypatch.setenv("HZ_CLOCK__ZONES", '["Asia/Tokyo", "Europe/Berlin"]')
    (entry,) = hz("system", "ui", "status", "--item", "clock:primary-zone").json
    assert (entry["plugin"], entry["slots"], entry["problem"]) == (
        "heinzel-clock",
        {"footer": True},
        None,
    )
    assert entry["item"]["live"] == {"kind": "clock", "zone": "Asia/Tokyo"}
    assert hz("system", "ui", "show", "clock:primary-zone", "--slot", "sidebar").exit_code == 1
    assert hz("system", "ui", "show", "clock:zones-ticker", "--slot", "sidebar").exit_code == 0
    (entry,) = hz("system", "ui", "status", "--item", "clock:primary-zone").json
    assert entry["slots"] == {"footer": True}
    assert config()["system"]["ui"]["contributions"] == {"clock:zones-ticker": {"sidebar": True}}


@pytest.mark.parametrize("supports_label", [False, True])
def test_the_clock_only_passes_a_badge_label_when_the_sdk_accepts_it(monkeypatch, supports_label):
    def old_action():
        return None

    def new_action(*, badge_label=None):
        return badge_label

    monkeypatch.setattr(Module, "action", new_action if supports_label else old_action)
    assert _badge_options() == ({"badge_label": "Time zones in working hours"} if supports_label else {})


def test_the_header_action_opens_the_existing_world_clock_panel(hz):
    (action,) = hz("system", "ui", "actions", "--item", "clock:team-clock").json
    assert action["effect"] == {"kind": "navigate", "path": "/?panel=clock:world-clock"}
    assert isinstance(action["badge"], int)
    if "badge_label" in inspect.signature(Module.action).parameters:
        assert action["badge_label"] == "Time zones in working hours"
    (widget,) = hz("system", "ui", "widgets", "--item", "clock:at-work").json
    assert (widget["widget"]["kind"], widget["widget"]["label"]) == ("graphic", "Timezones")


def test_an_unknown_zone_is_a_problem_of_the_item_not_of_the_bar(hz, monkeypatch):
    monkeypatch.setenv("HZ_CLOCK__ZONES", '["Mars/Olympus"]')
    entries = {entry["id"]: entry for entry in hz("system", "ui", "status").json}
    assert entries["clock:primary-zone"]["item"] is None
    assert "Unknown time zones: Mars/Olympus" in entries["clock:primary-zone"]["problem"]
    assert entries["system.daemon:daemon"]["problem"] is None


def test_the_plugin_declares_its_settings_and_existing_panel_navigation():
    from heinzel import NavLet

    from heinzel_clock import module

    (navigation,) = [let for let in module.lets if isinstance(let, NavLet)]
    assert navigation.settings.sections == ("clock",)
    assert navigation.settings.group == "preferences"
    assert navigation.icon == "clock"
    assert navigation.sidebar == Navigate(path="/?panel=clock:world-clock")


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        ("2026-10-26T08:30:00+00:00", "Starts in 30m"),
        ("2026-10-26T09:30:00+00:00", "Ends in 8h 30m"),
        ("2026-10-26T18:30:00+00:00", "Starts in 14h 30m"),
        ("2026-10-30T18:30:00+00:00", "Starts in 62h 30m"),
        ("2026-10-31T12:00:00+00:00", "Weekend"),
    ],
)
def test_workday_countdown_is_owned_by_the_plugin(moment, expected):
    from datetime import datetime

    from heinzel_clock import _work_status

    value = ZoneTime(zone="UTC", time="", hours=(9, 18), working=False)
    assert _work_status(value, datetime.fromisoformat(moment)) == expected


@pytest.mark.parametrize(
    ("moment", "icon", "label"),
    [
        ("2026-10-26T02:00:00+00:00", "moon", "Sleeping"),
        ("2026-10-26T10:00:00+00:00", "briefcase-business", "Working"),
        ("2026-10-26T20:00:00+00:00", "party-popper", "Off duty"),
        ("2026-10-31T10:00:00+00:00", "party-popper", "Off duty"),
    ],
)
def test_detail_matches_panel_designation_and_activity(moment, icon, label, monkeypatch):
    from datetime import datetime

    import heinzel_clock

    monkeypatch.setattr(heinzel_clock, "_now", lambda: datetime.fromisoformat(moment))
    zone = ZoneTime(zone="UTC", time="", hours=(9, 18), working=False)
    item = primary_zone([zone, zone.model_copy(update={"zone": "Europe/London"})])
    assert item is not None
    first, second = item.detail
    if "badge" in heinzel_clock.DetailLine.model_fields:
        assert first.model_dump()["badge"] == "Primary"
        assert second.model_dump()["badge"] is None
        assert first.icon == icon
        assert first.tooltip == label
    else:
        assert first.text == "UTC (Primary)"
        assert second.text == "London"
    assert first.secondary == heinzel_clock._work_status(zone, datetime.fromisoformat(moment))


def test_older_hosts_keep_the_primary_designation_without_new_fields(monkeypatch):
    import heinzel_clock

    fields = {key: value for key, value in heinzel_clock.DetailLine.model_fields.items() if key != "badge"}
    monkeypatch.setattr(heinzel_clock.DetailLine, "model_fields", fields)
    zone = ZoneTime(zone="UTC", time="", hours=(9, 18), working=False)
    item = primary_zone([zone])
    assert item is not None
    assert item.detail[0].text == "UTC (Primary)"
    assert item.detail[0].icon is None
    assert item.detail[0].secondary


def _zone_times(count: int) -> list[ZoneTime]:
    names = ["Europe/Berlin", "America/New_York", "Asia/Singapore", "Asia/Tokyo", "Europe/Lisbon", "UTC"]
    names += ["America/Chicago", "Asia/Kolkata", "Australia/Sydney"]
    return [
        ZoneTime(zone=name, time="", hours=(9, 18), working=False, primary=index == 0)
        for index, name in enumerate(names[:count])
    ]


def test_the_world_clock_list_has_a_line_per_zone_with_a_ticking_time(monkeypatch):
    from datetime import UTC, datetime

    from heinzel import ListEntry

    import heinzel_clock

    monkeypatch.setattr(heinzel_clock, "_now", lambda: datetime(2026, 10, 26, 8, 30, tzinfo=UTC))
    assert heinzel_clock.zones_list([]) is None
    widget = heinzel_clock.zones_list(_zone_times(3))
    assert widget.title == "World clock"
    assert [entry.detail for entry in widget.items] == [
        "8 h 30 min of work left",
        "Work starts in 4 h 30 min",
        "1 h 30 min of work left",
    ]
    assert [entry.tone for entry in widget.items] == ["ok", "neutral", "ok"]
    assert all(entry.effect == Navigate(path="/?panel=clock:world-clock") for entry in widget.items)
    if "live" in ListEntry.model_fields:
        assert [entry.text for entry in widget.items] == ["Berlin", "New York", "Singapore"]
        assert [entry.live for entry in widget.items] == [LiveClock(zone=z.zone) for z in _zone_times(3)]
    else:  # a core before 0.9.73 cannot tick: the time is in the text
        assert [entry.text for entry in widget.items] == ["Berlin 09:30", "New York 04:30", "Singapore 16:30"]


def test_nine_zones_show_eight_lines_primary_first():
    import heinzel_clock

    widget = heinzel_clock.zones_list(_zone_times(9))
    assert len(widget.items) == 8
    assert widget.items[0].text.startswith("Berlin")


def test_the_zone_list_is_a_menu_bar_section_and_not_on_today_where_the_core_knows_how():
    from heinzel import WidgetLet

    from heinzel_clock import module

    lets = {let.name: let for let in module.lets if isinstance(let, WidgetLet)}
    assert set(lets) == {"at-work", "zones"}
    assert lets["at-work"].slots.get("today", True) is True
    if hasattr(lets["zones"], "menu_bar"):
        assert lets["zones"].menu_bar == "medium"
        assert lets["zones"].slots["today"] is False
    else:
        assert "menu_bar" not in inspect.signature(module.widget).parameters


def test_the_world_clock_list_says_after_work_and_weekend(monkeypatch):
    from datetime import UTC, datetime

    import heinzel_clock

    monkeypatch.setattr(heinzel_clock, "_now", lambda: datetime(2026, 10, 30, 20, 0, tzinfo=UTC))
    details = [entry.detail for entry in heinzel_clock.zones_list(_zone_times(3)).items]
    # Friday 30 October 2026, 20:00 UTC: 21:00 in Berlin, 16:00 in New York, Saturday 04:00 in Singapore.
    assert details == ["After work", "2 h of work left", "Weekend"]


@pytest.mark.skipif("clock_zone" not in GraphicWidget.model_fields, reason="this core shows the last reading's time")
def test_the_timezones_card_lets_the_app_tell_each_zones_time():
    import heinzel_clock

    card = heinzel_clock.timezones(TIMES, datetime(2026, 12, 22, 10, 56, tzinfo=UTC))
    zones = {heinzel_clock.city(zone.zone): zone.zone for zone in TIMES}
    assert card.clock_zone == TIMES[0].zone
    assert [row.clock_zone for row in card.rows] == [zones[row.label] for row in card.rows]


def test_an_older_core_gets_no_zone_it_would_refuse(monkeypatch):
    import heinzel_clock

    for shape in (GraphicWidget, GraphicRow):
        fields = {name: field for name, field in shape.model_fields.items() if name != "clock_zone"}
        monkeypatch.setattr(shape, "model_fields", fields)
    card = heinzel_clock.timezones(TIMES, datetime(2026, 12, 22, 10, 56, tzinfo=UTC))
    assert "clock_zone" not in card.model_fields_set
    assert not any("clock_zone" in row.model_fields_set for row in card.rows)
