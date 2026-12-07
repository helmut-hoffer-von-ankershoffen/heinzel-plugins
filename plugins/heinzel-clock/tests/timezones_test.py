from datetime import UTC, datetime
from zoneinfo import ZoneInfo, available_timezones

import pytest
from heinzel import GraphicWidget

from heinzel_clock import ZoneTime, common_hours, day_timeline, timezones, work_left, working_windows

pytestmark = pytest.mark.unit

TEAM = [
    ZoneTime(zone="Europe/Berlin", time="", hours=(9, 18), working=False, primary=True),
    ZoneTime(zone="America/New_York", time="", hours=(9, 18), working=False),
    ZoneTime(zone="America/Los_Angeles", time="", hours=(9, 18), working=False),
]


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def zone(name: str, hours: tuple[int, int] = (9, 18)) -> ZoneTime:
    return ZoneTime(zone=name, time="", hours=hours, working=False)


def rows(widget: GraphicWidget) -> list[tuple[str, str, str | None, str | None, str | None]]:
    return [(row.label, row.value, row.detail, row.icon_label, row.hint) for row in widget.rows]


def sentence(widget: GraphicWidget) -> str:
    assert widget.caption is not None
    return widget.caption.split(" · you · ", 1)[1]


def segments(name: str, moment: str, you: str = "Europe/Berlin", hours=(9, 18)) -> list[tuple[int, int, str]]:
    timeline = day_timeline(zone(name, hours), at(moment), ZoneInfo(you))
    return [(part.start_minute, part.end_minute, part.kind) for part in timeline.segments]


def test_the_widget_shows_your_time_large_with_the_overlap_and_a_row_per_zone():
    widget = timezones(TEAM, at("2026-10-26T15:30:00Z"))
    assert (widget.kind, widget.label, widget.value) == ("graphic", "Timezones", "16:30")
    assert widget.caption == "Berlin · you · Overlap 17:00\u201318:00 today"
    assert widget.detail is None
    assert rows(widget) == [
        ("Berlin", "16:30", "1:30 h work left", "Day", "Working · ends in 1 h 30 m"),
        ("Los Angeles", "08:30", "Work in 30 min", "Day", "\u22128 h · Off · starts in 30 m"),
        ("New York", "11:30", "6:30 h work left", "Day", "\u22125 h · Working · ends in 6 h 30 m"),
    ]
    assert [row.icon for row in widget.rows] == ["sun", "sun", "sun"]
    assert [row.tone for row in widget.rows] == ["ok", "neutral", "ok"]
    assert widget.tone == "neutral"


@pytest.mark.parametrize(
    ("hours", "moment", "short", "long"),
    [
        ((9, 18), "2026-10-26T13:40:00Z", "3:20 h work left", "3 h 20 min of work left"),
        ((9, 18), "2026-10-26T14:00:00Z", "3 h work left", "3 h of work left"),
        ((9, 18), "2026-10-26T16:15:00Z", "45 min work left", "45 min of work left"),
        ((9, 18), "2026-10-26T06:50:00Z", "Work in 1:10 h", "Work starts in 1 h 10 min"),
        ((9, 18), "2026-10-26T17:00:00Z", "After work", "After work"),
        ((9, 18), "2026-10-31T10:00:00Z", "Weekend", "Weekend"),
        ((0, 24), "2026-10-25T23:01:00Z", "23:59 h left", "23 h 59 min of work left"),
    ],
)
def test_each_zone_says_how_much_of_its_working_day_is_left(hours, moment, short, long):
    # Berlin is on UTC+1 on 26 October 2026; the last case is one minute into a 24-hour day.
    assert work_left(zone("Europe/Berlin", hours), at(moment)) == short
    assert work_left(zone("Europe/Berlin", hours), at(moment), short=False) == long


def test_the_primary_zone_comes_first_and_shows_its_work_left_not_you():
    widget = timezones([zone("America/Los_Angeles"), TEAM[0], TEAM[1]], at("2026-10-26T15:30:00Z"))
    assert [row.label for row in widget.rows] == ["Los Angeles", "New York", "Berlin"]
    assert "you" not in [row.detail for row in widget.rows]
    assert widget.rows[0].hint == "Off · starts in 30 m"


def test_each_zones_strip_is_drawn_over_your_own_day():
    # 26 October 2026: Berlin is on UTC+1 again, the United States still on daylight saving time.
    assert segments("Europe/Berlin", "2026-10-26T15:30:00Z") == [
        (0, 360, "night"),
        (360, 540, "off"),
        (540, 1080, "work"),
        (1080, 1320, "off"),
        (1320, 1440, "night"),
    ]
    assert segments("America/New_York", "2026-10-26T15:30:00Z") == [
        (0, 180, "off"),
        (180, 660, "night"),
        (660, 840, "off"),
        (840, 1380, "work"),
        (1380, 1440, "off"),
    ]
    assert segments("America/Los_Angeles", "2026-10-26T15:30:00Z") == [
        (0, 360, "off"),
        (360, 840, "night"),
        (840, 1020, "off"),
        (1020, 1440, "work"),
    ]


def test_the_strip_says_in_words_when_the_zone_works():
    you = ZoneInfo("Europe/Berlin")
    moment = at("2026-10-26T15:30:00Z")
    assert day_timeline(zone("America/New_York"), moment, you).summary == "Works 14:00\u201323:00 of your day"
    sunday = day_timeline(zone("America/New_York"), at("2026-10-25T10:00:00Z"), you)
    assert sunday.summary == "No working hours in your day"
    assert {part.kind for part in sunday.segments} == {"off", "night"}


def test_on_your_spring_forward_day_the_strip_stays_on_your_wall_clock():
    # Sunday 29 March 2026: Berlin skips 02:00 to 03:00, Tokyo does not change.
    assert segments("Europe/Berlin", "2026-03-29T12:00:00Z") == [
        (0, 360, "night"),
        (360, 1320, "off"),
        (1320, 1440, "night"),
    ]
    # Tokyo's night (22:00 to 06:00 there) is 14:00 to 22:00 in Berlin the day before the change, an hour later after.
    assert segments("Asia/Tokyo", "2026-03-28T12:00:00Z") == [
        (0, 840, "off"),
        (840, 1320, "night"),
        (1320, 1440, "off"),
    ]
    assert segments("Asia/Tokyo", "2026-03-29T12:00:00Z") == [
        (0, 900, "off"),
        (900, 1380, "night"),
        (1380, 1440, "off"),
    ]


def test_across_a_zones_own_daylight_saving_change_its_working_hours_move_on_your_strip():
    # The United States spring forward on Sunday 8 March 2026, Europe three weeks later.
    def work(moment: str) -> list[tuple[int, int, str]]:
        return [part for part in segments("America/New_York", moment) if part[2] == "work"]

    assert work("2026-03-06T12:00:00Z") == [(900, 1440, "work")]
    assert work("2026-03-09T12:00:00Z") == [(840, 1380, "work")]


def test_now_is_marked_at_your_local_minute_on_every_strip():
    widget = timezones(TEAM, at("2026-10-26T15:30:00Z"))
    assert [row.timeline.now_minute for row in widget.rows if row.timeline] == [990, 990, 990]
    assert timezones(TEAM, at("2026-10-25T23:00:00Z")).rows[0].timeline.now_minute == 0


def test_day_and_night_icons_follow_each_zones_clock():
    widget = timezones([TEAM[0], zone("Asia/Kolkata", (10, 19))], at("2026-10-26T19:00:00Z"))
    assert [(row.label, row.value, row.detail, row.icon, row.icon_label) for row in widget.rows] == [
        ("Berlin", "20:00", "After work", "sun", "Day"),
        ("Kolkata", "Tue 00:30", "Work in 9:30 h", "moon", "Night"),
    ]
    assert widget.rows[1].hint == "+4:30 h · Night · starts in 9 h 30 m"


def test_while_everyone_works_the_caption_says_until_when():
    widget = timezones(TEAM, at("2026-10-26T16:15:00Z"))
    assert sentence(widget) == "Overlap now until 18:00"
    assert widget.tone == "ok"


def test_the_overlap_follows_each_zones_daylight_saving_time():
    pair = TEAM[:2]
    summer = common_hours(pair, at("2026-10-27T06:00:00Z"))
    winter = common_hours(pair, at("2026-11-03T06:00:00Z"))
    assert summer == (at("2026-10-27T13:00:00Z"), at("2026-10-27T17:00:00Z"))
    assert winter == (at("2026-11-03T14:00:00Z"), at("2026-11-03T17:00:00Z"))
    assert sentence(timezones(pair, at("2026-11-03T06:00:00Z"))) == "Overlap 15:00\u201318:00 today"


def test_a_working_day_that_starts_in_a_skipped_hour_starts_after_the_gap():
    windows = working_windows(zone("Africa/Cairo", (0, 6)), at("2026-04-23T12:00:00Z"))
    assert (at("2026-04-23T22:00:00Z"), at("2026-04-24T03:00:00Z")) in windows


def test_on_the_weekend_the_caption_names_the_next_overlap():
    widget = timezones(TEAM[:2], at("2026-10-31T12:00:00Z"))
    assert sentence(widget) == "No overlap today · next Mon 15:00\u201318:00"
    assert [row.hint for row in widget.rows] == ["Off · starts Mon 09:00", "\u22125 h · Off · starts Mon 15:00"]
    assert [row.detail for row in widget.rows] == ["Weekend", "Weekend"]


def test_after_todays_overlap_the_caption_does_not_say_there_was_none():
    assert sentence(timezones(TEAM[:2], at("2026-10-26T20:00:00Z"))) == "Next Tue 14:00\u201318:00"


def test_without_any_overlap_this_week_the_caption_names_the_next_start():
    assert common_hours(TEAM, at("2026-11-02T06:00:00Z")) is None
    assert sentence(timezones(TEAM, at("2026-11-02T06:00:00Z"))) == "No overlap this week · Berlin starts in 2 h"


def test_across_the_date_line_the_weekday_differs_and_the_weekend_comes_first():
    pair = [zone("Pacific/Honolulu"), zone("Pacific/Kiritimati")]
    widget = timezones(pair, at("2026-10-30T10:00:00-10:00"))
    assert sentence(widget) == "No overlap today · next Mon 09:00\u201318:00"
    assert [(row.label, row.value, row.detail) for row in widget.rows] == [
        ("Honolulu", "10:00", "8 h work left"),
        ("Kiritimati", "Sat 10:00", "Weekend"),
    ]


def test_one_zone_speaks_of_its_own_hours():
    assert sentence(timezones(TEAM[:1], at("2026-10-26T07:00:00Z"))) == "Works 09:00\u201318:00 today"
    assert sentence(timezones(TEAM[:1], at("2026-10-26T09:00:00Z"))) == "Working now until 18:00"
    assert sentence(timezones(TEAM[:1], at("2026-10-31T09:00:00Z"))) == "No work today · next Mon 09:00\u201318:00"


@pytest.mark.parametrize("size", [6, 8])
def test_more_zones_than_rows_keep_yours_and_count_the_rest(size):
    names = ["Asia/Tokyo", "Asia/Dubai", "Europe/Paris", "Europe/Lisbon", "America/Chicago", "Asia/Seoul", "UTC"]
    team = [TEAM[0], *(zone(name) for name in names)][:size]
    widget = timezones(team, at("2026-10-26T10:00:00Z"))
    assert [row.label for row in widget.rows] == ["Berlin", "Lisbon", "Paris", "Dubai", "Tokyo"]
    assert widget.detail == f"+{size - 5} more in the World clock"


def test_cities_that_read_the_same_are_numbered():
    widget = timezones([zone("Europe/Istanbul"), zone("Asia/Istanbul")], at("2026-10-26T10:00:00Z"))
    assert [row.label for row in widget.rows] == ["Istanbul", "Istanbul 2"]


def test_a_zone_configured_twice_shows_once():
    assert len(timezones([TEAM[0], TEAM[0]], at("2026-10-26T10:00:00Z")).rows) == 1


def test_without_zones_the_widget_says_how_to_add_them():
    widget = timezones([], at("2026-10-26T10:00:00Z"))
    assert (widget.label, widget.value, widget.caption, widget.rows) == (
        "Timezones",
        "No zones",
        "Add your time zones in the World clock",
        [],
    )


def test_a_partial_hour_overlap_shows_its_minutes():
    pair = [TEAM[0], zone("Asia/Kolkata", (10, 19))]
    assert sentence(timezones(pair, at("2026-10-26T03:00:00Z"))) == "Overlap 09:00\u201314:30 today"


@pytest.mark.parametrize(
    "moment",
    ["2026-10-26T15:30:00Z", "2026-10-31T03:00:00Z", "2026-03-29T01:30:00Z", "2026-10-25T00:30:00Z"],
)
def test_every_zone_yields_a_card_the_sdk_accepts_with_whole_sentences(moment):
    # Building the widget validates every length, the segment order and the distinct row labels.
    for name in sorted(available_timezones()):
        for team in ([TEAM[0], zone(name)], [zone(name), TEAM[1]]):
            widget = timezones(team, at(moment))
            assert not widget.caption.endswith("\u2026"), widget.caption


@pytest.mark.parametrize("size", [0, 1, 5, 6, 64, None])
def test_a_team_of_any_size_yields_a_card_the_sdk_accepts(size):
    team = [zone(name) for name in sorted(available_timezones())][:size]
    widget = timezones(team, at("2026-10-26T15:30:00Z"))
    assert len(widget.rows) == min(len(team), 5)
