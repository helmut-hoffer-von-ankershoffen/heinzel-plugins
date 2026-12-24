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


def sentence(tmp_path, *trains, channels=CHANNELS):
    return run(tmp_path, "out = m.sentence({trains, channels});", trains=trains, channels=channels)


def test_the_sentence_says_what_comes_and_what_dev_and_stable_have(tmp_path):
    assert sentence(tmp_path, *DAY) == "RC5 is being built with 8 changes aboard, Dev has RC4, Stable has 1.4.2."
    release = train("1.4.3", "building", is_release=True, stage="candidate CI")
    assert sentence(tmp_path, release, DAY[2]) == (
        "1.4.3 is in its checks, RC3 did not pass, Dev has RC4, Stable has 1.4.2."
    )
    assert sentence(tmp_path, *DAY[1:]) == "Nothing is on its way, Dev has RC4, Stable has 1.4.2."
    assert sentence(tmp_path, channels=[]) == "Nothing is on its way, nobody can say which version is on which channel."


def test_the_sentence_names_what_is_blocked_and_counts_the_rest(tmp_path):
    stuck = train("1.4.3", "building", is_release=True, blockers=["Lint failed"])
    more = [train(f"1.5.0rc{n}", "testing") for n in (6, 7)]
    assert sentence(tmp_path, *more, stuck, channels=CHANNELS[2:]) == (
        "1.4.3 is blocked, 2 more versions are on their way, Stable has 1.4.2."
    )


def test_a_train_on_its_way_says_when_it_is_through(tmp_path):
    steps = "out = [m.says(trains[0], trains, now), m.progress(trains[0], trains, now), m.usual(trains)];"
    assert run(tmp_path, steps, trains=DAY) == [
        {"title": "RC5", "note": "being built for 10 min, 8 changes aboard, through about 10:50"},
        pytest.approx(10 / 60),
        {"whole": 60, "build": 20},
    ]
    # Two candidates are no rule: without sm's own estimate nobody knows when.
    assert run(tmp_path, steps, trains=DAY[:3]) == [
        {"title": "RC5", "note": "being built for 10 min, 8 changes aboard"},
        None,
        {"whole": None, "build": None},
    ]
    late = [DAY[0] | {"expected": at("09:58"), "stage": "tagged"}]
    assert (
        run(tmp_path, steps, trains=late)[0]["note"]
        == "being published for 10 min, 8 changes aboard, longer than usual"
    )


def test_a_channel_without_a_version_says_why(tmp_path):
    steps = "out = channels.map((one) => [m.holds(one, trains), m.channelStory(one, trains, now).slice(0, -1)]);"
    dev, beta, stable = run(tmp_path, steps, trains=DAY, channels=CHANNELS)
    assert dev == [
        {"title": "1.5.0rc4", "note": "1 h old, 1 change"},
        ["Dev has 1.5.0rc4, published 1 h ago.", "It passed today at 09:00.", "RC5 comes next and is being built."],
    ]
    assert beta == [
        {"title": "None yet", "note": "The first Beta has not been published yet."},
        ["The first Beta has not been published yet."],
    ]
    assert stable[0] == {"title": "1.4.2", "note": "1 d old"}


def test_a_channel_sm_could_not_read_is_not_known_and_never_empty(tmp_path):
    unread = [channel(name, "unknown", note="could not be read") for name in ("Dev", "Stable")]
    assert sentence(tmp_path, channels=[*unread, CHANNELS[1]]) == (
        "Nothing is on its way, nobody can say which version is on which channel."
    )
    assert sentence(tmp_path, channels=[unread[0], CHANNELS[2]]) == "Nothing is on its way, Stable has 1.4.2."
    steps = "out = [m.holds(one, []), m.channelStory(one, [], now)[0]];"
    assert run(tmp_path, steps, one=unread[0]) == [
        {"title": "Not known", "note": "could not be read"},
        "Nobody knows what Dev has: could not be read.",
    ]


def test_the_story_of_a_train_leaves_out_what_nobody_recorded(tmp_path):
    steps = "out = [...m.story(one, now), ...m.more(one, trains, now)].join(' ');"
    assert run(tmp_path, steps, one=DAY[2], trains=DAY) == (
        "It was cut today at 06:00. It did not pass its tests today at 06:40. It holds 2 changes."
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
        "4 release candidates, 1 did not pass",
        "RC3 did not pass today at 06:40 after 40 min, 2 changes aboard",
        [
            "2 of 3 passed.",
            "From the cut to the verdict it takes 60 min as a rule: 20 min until it is published, then its tests.",
        ],
    ]


def test_each_fold_says_what_is_in_it(tmp_path):
    steps = """
const lever = (name, status) => ({name, status}), known = {known: true, name: "Tokens per issue", text: "1.4 M"};
const levers = [lever("PR checks green", "missed"), lever("Flaky tests", "missed"), lever("Wait", "met"),
  lever("x", "not measured")], unknown = {builds_last_hour: null, builds_text: "unknown"};
out = [m.timeWords([{name: "cut", minutes: 3}, {name: "PR checks", minutes: 11, longest: true}]), m.timeWords([]),
  m.leversWords(levers), m.leversWords([lever("Wait", "met")]), m.leversWords([]),
  m.tokensWords({gap: "no records", headline: []}), m.tokensWords({gap: "", headline: [known]}),
  m.targetsWords({verdict: {sentence: "1 of 5 targets met."}, builds_last_hour: 3, builds_text: "3 of 4"}),
  m.targetsWords({verdict: {sentence: "sm gave no answer."}, ...unknown}),
  m.productsWords([{product: "Core", live: {state: "known", text: "1.4.2"}}, {product: "sm", live: null}]),
  m.stepsWords([], "v1.4.3: candidate CI"), m.stepsWords([], "Stable v1.4.2 · no active cut")];"""
    assert run(tmp_path, steps) == [
        "PR checks take longest, 11 min.",
        "Not measured yet.",
        "2 of 3 targets missed: PR checks green, flaky tests.",
        "The one target is met.",
        "Not measured yet.",
        "Not known: no records.",
        "Tokens per issue: 1.4 M, approximate.",
        "1 of 5 targets met. 3 of 4 builds in the last hour.",
        "sm gave no answer.",
        "Core 1.4.2, sm.",
        "v1.4.3: candidate CI.",
        "Nothing is being cut.",
    ]


def test_a_bar_keeps_its_number_while_there_is_room_beside_it(tmp_path):
    steps = """
const bar = (number, from, to, state = "accepted", lane = 0) =>
  ({train: {version: `1.5.0rc${number}`, state}, from, to, lane});
out = m.labelsOf([bar(34, 0.1, 0.11), bar(35, 0.2, 0.21, "rejected"), bar(36, 0.23, 0.24, "rejected"),
  bar(37, 0.241, 0.25), bar(38, 0.24, 0.25, "accepted", 1)], 1000);"""
    assert run(tmp_path, steps) == ["34", "✕", "", "", "38"]  # 36 and 37 all but touch
