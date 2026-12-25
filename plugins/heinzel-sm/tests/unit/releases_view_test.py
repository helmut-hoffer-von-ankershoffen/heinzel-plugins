"""The words and places of the Releases tab: the sentence, the tiles, the stories, the trains of a day."""

import json

import pytest
from view_harness import VIEW, run_view_script

pytestmark = pytest.mark.unit


def at(clock, day=15):
    return f"2026-01-{day:02d}T{clock}:00Z"


def train(version, state="accepted", began=None, published=None, end=None, **more):
    empty = {"is_release": False, "changes": None, "stage": "", "next_stage": "", "expected": None, "testflight": ""}
    times = {"began": began, "published": published, "at": end}
    return empty | times | {"version": version, "state": state, "blockers": []} | more


def channel(name, version="", age="", note=""):
    return {"name": name, "version": version, "age": age, "note": note, "href": None}


DAY = [
    train("1.5.0rc5", "building", at("09:50"), changes=8),
    train("1.5.0rc4", "accepted", at("08:00"), at("08:20"), at("09:00"), changes=1),
    train("1.5.0rc3", "rejected", at("06:00"), at("06:18"), at("06:40"), changes=2),
    train("1.5.0rc2", "accepted", at("04:00"), at("04:22"), at("05:00")),
]
COMES = "Test version of 09:50"
CHANNELS = [
    channel("Dev", "1.5.0rc4", "1 h"),
    channel("Beta", note="The first Beta has not been published yet."),
    channel("Stable", "1.4.2", "1 d"),
]


def run(tmp_path, steps, **data):
    source = f"""
process.env.TZ = "UTC";
const m = await import({json.dumps((VIEW.parent / "releases" / "model.js").as_uri())});
const now = Date.parse("{at("10:00")}");
const {{trains, channels, one}} = {{channels: [], trains: [], ...{json.dumps(data)}}};
let out;
{steps}
console.log(JSON.stringify(out));"""
    return json.loads(run_view_script(tmp_path, source))


def sentence(tmp_path, *trains, channels=CHANNELS, waiting=None, truth=None):
    steps = "out = m.sentence({trains, channels, waiting: one?.waiting, truth: one?.truth}, now);"
    return run(tmp_path, steps, trains=trains, channels=channels, one={"waiting": waiting, "truth": truth})


def test_a_version_that_failed_is_named_with_the_one_your_macs_stay_on(tmp_path):
    failed = train("1.5.0rc6", "rejected", at("09:00"), at("09:20"), at("09:40"))
    channels = [channel("Dev", "1.5.0rc6", "40 min"), CHANNELS[2]]
    assert sentence(tmp_path, failed, *DAY[1:], channels=channels, truth={"stay": "1.5.0rc4"}) == (
        "No new version is on its way, the test version of 09:20 failed its tests 20 min ago, "
        "your Macs stay on the test version of 08:20, Stable has 1.4.2."
    )


def test_the_sentence_says_what_comes_and_what_dev_and_stable_have(tmp_path):
    assert (
        sentence(tmp_path, *DAY)
        == "The test version of 09:50 is being built with 8 changes, the test version of 08:20 passed its tests "
        "60 min ago, Stable has 1.4.2."
    )
    release = train("1.4.3", "building", is_release=True, stage="candidate CI")
    assert sentence(tmp_path, release, DAY[2]) == (
        "1.4.3 is in its first tests, the test version of 06:18 failed its tests 3 h 20 min ago, "
        "Dev has the test version RC4, Stable has 1.4.2."
    )
    nothing = "No new version is on its way"
    assert sentence(tmp_path, *DAY[1:]) == (
        f"{nothing}, the test version of 08:20 passed its tests 60 min ago, Stable has 1.4.2."
    )
    assert sentence(tmp_path, channels=[]) == f"{nothing}, nobody can say which version is on which channel."


def test_while_changes_wait_for_a_version_it_never_says_that_nothing_moves(tmp_path):
    assert sentence(tmp_path, *DAY[1:], waiting=5) == (
        "5 changes wait for the next test version, the test version of 08:20 passed its tests 60 min ago, "
        "Stable has 1.4.2."
    )
    assert sentence(tmp_path, channels=CHANNELS[2:], waiting=1) == (
        "1 change waits for the next test version, Stable has 1.4.2."
    )


def test_the_sentence_names_what_is_blocked_and_counts_the_rest(tmp_path):
    stuck = train("1.4.3", "building", is_release=True, blockers=["Lint failed"])
    more = [train(f"1.5.0rc{n}", "testing") for n in (6, 7)]
    assert sentence(tmp_path, *more, stuck, channels=CHANNELS[2:]) == (
        "1.4.3 is blocked, 2 more versions are on their way, Stable has 1.4.2."
    )


def test_a_train_on_its_way_says_when_it_is_through(tmp_path):
    steps = "out = [m.says(trains[0], trains, now), m.progress(trains[0], trains, now), m.usual(trains)];"
    assert run(tmp_path, steps, trains=DAY) == [
        {"title": COMES, "note": "being built for 10 min, 8 changes, through about 10:50"},
        pytest.approx(10 / 60),
        {"whole": 60, "build": 20},
    ]
    # Two candidates are no rule: without sm's own estimate nobody knows when.
    assert run(tmp_path, steps, trains=DAY[:3]) == [
        {"title": COMES, "note": "being built for 10 min, 8 changes"},
        None,
        {"whole": None, "build": None},
    ]
    late = [DAY[0] | {"expected": at("09:58"), "stage": "tagged"}]
    assert run(tmp_path, steps, trains=late)[0]["note"] == "being published for 10 min, 8 changes, longer than usual"


def test_a_channel_without_a_version_says_why(tmp_path):
    steps = "out = channels.map((one) => [m.holds(one, trains, now), m.channelStory(one, trains, now).slice(0, -1)]);"
    dev, beta, stable = run(tmp_path, steps, trains=DAY, channels=CHANNELS)
    assert dev == [
        {"title": "Test version of 08:20", "note": "passed its tests 60 min ago, 1 change"},
        [
            "Dev has 1.5.0rc4, published 1 h ago.",
            "It passed its tests today at 09:00.",
            f"{COMES} comes next and is being built.",
        ],
    ]
    assert beta == [
        {"title": "None yet", "note": "The first Beta has not been published yet."},
        ["The first Beta has not been published yet."],
    ]
    assert stable[0] == {"title": "1.4.2", "note": "published 1 d ago"}


def test_a_channel_sm_could_not_read_is_not_known_and_never_empty(tmp_path):
    unread = [channel(name, "unknown", note="could not be read") for name in ("Dev", "Stable")]
    assert sentence(tmp_path, channels=[*unread, CHANNELS[1]]) == (
        "No new version is on its way, nobody can say which version is on which channel."
    )
    assert sentence(tmp_path, channels=[unread[0], CHANNELS[2]]) == "No new version is on its way, Stable has 1.4.2."
    steps = "out = [m.holds(one, [], now), m.channelStory(one, [], now)[0]];"
    assert run(tmp_path, steps, one=unread[0]) == [
        {"title": "Not known", "note": "could not be read"},
        "Nobody knows what Dev has: could not be read.",
    ]


def test_the_story_of_a_train_leaves_out_what_nobody_recorded(tmp_path):
    steps = "out = [...m.story(one, now), ...m.more(one, trains, now)].join(' ');"
    assert run(tmp_path, steps, one=DAY[2], trains=DAY) == (
        "It was begun today at 06:00. It failed its tests today at 06:40. It holds 2 changes."
    )
    bare = train("1.5.0rc9", "testing", stage="tail running", next_stage="accepted")
    assert run(tmp_path, steps, one=bare) == (
        "It is being tested. Nobody recorded what it holds. It is in its tests; next: through."
    )


def test_trains_that_overlap_stand_in_lanes_and_old_ones_are_left_out(tmp_path):
    steps = """
const {bars, lanes} = m.timetable(trains, now, 8);
out = {lanes, bars: bars.map((bar) => [bar.train.version, bar.lane, bar.from, bar.built, bar.to])};"""
    both = train("1.5.0rc4", "accepted", at("08:00"), at("08:30"), at("09:00"))
    beside = train("1.5.0rc5", "testing", at("08:30"), at("09:00"))
    cut_off = train("1.5.0rc1", "accepted", at("01:00"), at("01:30"), at("03:00"))
    gone = train("1.5.0rc0", "accepted", at("00:00"), at("00:30"), at("01:00"))
    untimed = train("1.5.0rc6", "accepted", None, None, at("09:00"))
    assert run(tmp_path, steps, trains=[untimed, beside, both, cut_off, gone]) == {
        "lanes": 2,
        "bars": [
            ["1.5.0rc1", 0, 0, 0, 0.125],
            ["1.5.0rc4", 0, 0.75, 0.8125, 0.875],
            ["1.5.0rc5", 1, 0.8125, 0.875, 1],
        ],
    }


def test_the_day_in_words(tmp_path):
    steps = "out = [m.dayWords(m.timetable(trains, now, 24).bars), m.brief(trains[2], now), m.averages(trains)];"
    assert run(tmp_path, steps, trains=DAY) == [
        "4 test versions, 1 failed its tests",
        "Test version of 06:18 failed its tests today at 06:40 after 40 min, 2 changes",
        [
            "2 of 3 passed their tests.",
            (
                "From its beginning to the result of its tests a version usually takes 60 min: "
                "20 min until it is published, then its tests."
            ),
        ],
    ]


def test_a_bar_keeps_its_time_while_there_is_room_beside_it(tmp_path):
    steps = """
const bar = (minute, from, to, state = "accepted", lane = 0) =>
  ({train: {version: "1.5.0rc1", state, published: `2026-01-15T08:${minute}:00Z`}, from, to, lane});
out = m.labelsOf([bar(34, 0.1, 0.11), bar(35, 0.2, 0.21, "rejected"), bar(36, 0.23, 0.24, "rejected"),
  bar(37, 0.241, 0.25), bar(38, 0.24, 0.25, "accepted", 1)], 1000);"""
    assert run(tmp_path, steps) == ["08:34", "✕", "", "", "08:38"]  # 36 and 37 all but touch
