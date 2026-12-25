"""The flow's words and places: the sentence, the stories, the filters, the past, and where every mark stands."""

import json
import runpy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from view_harness import VIEW, run_view_script

pytestmark = pytest.mark.unit
MADE_UP = runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "flow_fixture.py"))
NOW = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
USUAL = {"asked": 60, "building": 40, "review": 15, "checks": 90, "queue": 10, "main": 30, "candidate": 45}


def at(clock, day=15):
    return f"2026-01-{day:02d}T{clock}:00Z"


def change(key, *trail, **more):
    steps = [{"station": station, "at": moment} for station, moment in trail]
    row = dict.fromkeys(("stuck", "bead", "branch", "pr", "sha", "version", "worker", "priority", "asked_by"))
    return row | {
        "key": key, "title": f"Change {key}", "kind": "feature", "repo": "core",
        "station": steps[-1]["station"], "since": steps[-1]["at"], "trail": steps,
    } | more  # fmt: skip


def flow(*items, **more):
    names = ("asked", "building", "review", "checks", "queue", "main", "candidate", "released")
    stations = [
        {
            "id": name, "title": name.capitalize(), "count": sum(item["station"] == name for item in items),
            "oldest_minutes": None, "median_minutes": USUAL.get(name), "median_before": USUAL.get(name), "left": 9,
        }
        for name in names
    ]  # fmt: skip
    return {
        "as_of": at("10:00"), "since": at("10:00", 14), "stations": stations, "items": list(items), "workers": [],
        "candidates": [], "hours": [], "measures": {}, "slowest": {"station": "checks", "share": 0.31}, "gaps": [],
    } | more  # fmt: skip


BUG = change(
    "bug", ("asked", at("07:00")), ("building", at("07:30")), ("checks", at("08:00")), ("building", at("08:20")),
    ("checks", at("08:30")), kind="bug", title="The tray loses its icon", pr=41, stuck="a test failed twice",
    asked_by="owner", bead="demo-1", branch="fix/tray",
)  # fmt: skip
MOVED = change(
    "moved", ("asked", at("06:00")), ("building", at("06:30")), ("checks", at("07:00")), ("queue", at("07:40")),
    ("main", at("07:50")), ("candidate", at("08:00")), ("main", at("08:30")), ("candidate", at("09:00")),
    ("released", at("09:40")), version="1.5.0rc8", asked_by="agent",
)  # fmt: skip
IDEA = change("idea", ("asked", at("09:00")), asked_by="agent", kind="chore")
TRAINS = [
    {"version": "1.5.0rc7", "state": "rejected", "began": at("08:00"), "at": at("08:30"), "holds": ["moved"]},
    {"version": "1.5.0rc8", "state": "accepted", "began": at("09:00"), "at": at("09:40"), "holds": ["moved"]},
]


def run(tmp_path, steps, data=None):
    """Run steps in Node with the flow's modules; `out` is what the steps set. The reader's clock stands at UTC."""
    folder = VIEW.parent / "flow"
    source = f"""
process.env.TZ = "UTC";
const model = await import({json.dumps((folder / "model.js").as_uri())});
const layout = await import({json.dumps((folder / "layout.js").as_uri())});
const picture = await import({json.dumps((folder / "picture.js").as_uri())});
const flow = model.at({json.dumps(data or flow(BUG, MOVED, IDEA, candidates=TRAINS))}, null);
const item = (key) => flow.items.find((entry) => entry.key === key);
let out;
{steps}
console.log(JSON.stringify(out));
"""
    return json.loads(run_view_script(tmp_path, source))


# Words


def test_the_sentence_says_how_it_goes(tmp_path):
    assert (
        run(tmp_path, "out = model.sentence(flow);")
        == "1 change is being worked on, 1 needs somebody, RC8 passed its tests 20 min ago."
    )
    assert run(tmp_path, "out = model.sentence(flow);", flow()) == "Nothing is being worked on."
    waiting = flow(IDEA, change("b", ("queue", at("09:30"))), change("c", ("queue", at("09:40"))))
    assert run(tmp_path, "out = model.sentence(flow);", waiting) == "2 changes are being worked on, 2 wait to get in."
    assert run(tmp_path, "out = model.sentence(flow);", flow(IDEA)) == (
        "Nothing is being worked on, 1 waits to be begun."
    )


def test_what_the_sentence_names_can_be_opened(tmp_path):
    opens = run(tmp_path, "out = model.headline(flow).map((part) => part.opens);")
    assert opens == [
        {"type": "list", "key": "under-way"}, {"type": "item", "key": "bug"}, {"type": "train", "key": "1.5.0rc8"},
    ]  # fmt: skip


def test_a_story_follows_the_trail(tmp_path):
    stories = run(tmp_path, "out = ['bug', 'moved', 'idea'].map((key) => model.story(item(key), flow));")
    assert stories == [
        "You asked today at 07:00, built in 40 min in 2 rounds. Now being tested for 1 h 50 min.",
        (
            "Asked for by an agent today at 06:00, built in 30 min, tested in 40 min, waited 10 min to get in, "
            "waited 40 min for a version in 2 rounds, was in a test version for 70 min in 2 rounds, "
            "released with RC8 today at 09:40."
        ),
        "Asked for by an agent today at 09:00. For 60 min nobody has begun it yet.",
    ]


def test_an_earlier_day_is_named_by_its_weekday(tmp_path):
    asked = change("old", ("asked", at("21:15", 13)), asked_by="owner")
    told = run(tmp_path, "out = model.story(item('old'), flow);", flow(asked))
    assert told.startswith("You asked on Tuesday at 21:15.")


def test_a_change_without_a_trail_invents_nothing(tmp_path):
    bare = change("bare", ("review", at("09:30")), trail=[])
    told = run(tmp_path, "out = [model.story(item('bare'), flow), model.steps(item('bare'), flow)];", flow(bare))
    assert told == ["Its way so far is unknown. Now in review for 30 min.", []]


def test_each_step_stands_against_the_usual_time(tmp_path):
    rows = run(tmp_path, "out = model.steps(item('bug'), flow);")
    assert [(row["station"], row["minutes"], row["usual"], row["visits"], row["here"]) for row in rows] == [
        ("asked", 30, 60, 1, False), ("building", 40, 40, 2, False), ("checks", 110, 90, 2, True),
    ]  # fmt: skip


def test_a_forecast_needs_every_usual_time_and_a_change_that_moves(tmp_path):
    steps = "out = ['bug', 'moved', 'idea', 'queued'].map((key) => model.outlook(item(key), flow));"
    queued = change("queued", ("queue", at("09:55")))
    assert run(tmp_path, steps, flow(BUG, MOVED, IDEA, queued)) == [
        "Nobody can say when it is ready while it needs somebody.",
        "",
        "Once somebody begins, it is usually in a test version after about 3 h 5 min.",  # without the hour in "asked"
        "If the rest goes as usual, it is in a test version in about 35 min.",
    ]
    blind = flow(BUG, MOVED, IDEA, queued)
    blind["stations"][5]["median_minutes"] = None
    assert run(tmp_path, steps, blind)[3] == "Nobody can say when it is ready: the usual time of a step is unknown."


def test_the_forecast_for_an_unbegun_change_leaves_out_the_time_nobody_began_it(tmp_path):
    data = flow(IDEA)
    for station in data["stations"]:
        station["median_minutes"] = {"asked": 600, "released": None}.get(station["id"], 10)
    steps = "out = model.outlook(item('idea'), flow);"
    assert run(tmp_path, steps, data) == "Once somebody begins, it is usually in a test version after about 50 min."
    data["stations"][0]["median_minutes"] = None  # nor does it need to be known
    assert run(tmp_path, steps, data) == "Once somebody begins, it is usually in a test version after about 50 min."


def test_a_release_candidate_tells_what_became_of_it(tmp_path):
    told = run(tmp_path, "out = flow.candidates.map((train) => model.trainStory(train, flow).join(' '));")
    assert told == [
        ("It was begun today at 08:00 and failed its tests 30 min later. It held 1 change; it goes into the next one."),
        "It was begun today at 09:00 and passed its tests 40 min later. It holds 1 change.",
    ]


def test_a_station_says_its_usual_time_and_over_which_window(tmp_path):
    data = flow(BUG)
    data["stations"][3] |= {"median_before": 60, "oldest_minutes": 110}
    steps = "out = [model.stationStory(flow.stations[3], flow).join(' '), model.usualWords(flow.stations[3], flow)];"
    assert run(tmp_path, steps, data) == [
        (
            "1 change is here now, the longest for 1 h 50 min. Work usually stays 90 min, slower than 60 min in the "
            "7 days before. 9 left in the last 24 hours. This is the longest step: 31 % of the usual time from asked "
            "to released."
        ),
        (
            "Half of the 9 changes that left here in the last 24 hours stayed less than 90 min; in the 7 days before "
            "it was 60 min."
        ),
    ]


def test_links_are_built_from_the_repository_and_the_number_only(tmp_path):
    steps = """
const of = (more) => model.links({repo: "core", pr: null, version: null, ...more}).map((link) => link.href);
out = [of({pr: 41}), of({version: "1.5.0rc8"}), of({pr: "41/../x"}), of({repo: "elsewhere", pr: 41}),
  of({version: "1.5.0/../../x"})];"""
    core = "https://github.com/helmut-hoffer-von-ankershoffen/heinzel"
    assert run(tmp_path, steps) == [
        [f"{core}/pull/41", f"{core}/pull/41/checks"], [f"{core}/releases/tag/v1.5.0rc8"], [], [], [],
    ]  # fmt: skip


def test_a_station_compares_its_time_with_the_seven_days_before(tmp_path):
    steps = """
const say = (now, before) => {
  const {usual, change, word, better} = model.pace({median_minutes: now, median_before: before});
  return [usual, change, word, better];
};
out = [say(17, 20), say(20, 17), say(19, 19), say(19, null), say(null, 19)];"""
    assert run(tmp_path, steps) == [
        ["usually 17 min", "faster than in the 7 days before", "faster", True],
        ["usually 20 min", "slower than in the 7 days before", "slower", False],
        ["usually 19 min", "the same as in the 7 days before", "", None],
        ["usually 19 min", "", "", None],
        ["time unknown", "", "", None],
    ]


def test_a_measure_says_what_it_counts_and_over_which_time(tmp_path):
    figures = {
        "lead_time": {"now": 300, "before": 420, "target": None, "unit": "min", "cases": 47},
        "ask_to_candidate": {"now": 400, "before": 401, "target": 240, "unit": "min"},
        "candidates_per_hour": {"now": 0.5, "before": 0.8, "target": 2, "unit": "per hour", "cases": 8},
        "first_try_green": {"now": 0.93, "before": 0.7, "target": 0.9, "unit": "share", "cases": 58},
        "bugs_open": {"now": 1, "before": None, "target": None, "unit": "bugs"},
        "bugs_found_by_owner": {"now": 4, "before": 3.3, "target": None, "unit": "bugs"},
        "agents_busy": {"now": None, "before": None, "target": None, "unit": "agents"},
        "reruns_per_merge": {"now": None, "before": None, "target": None, "unit": "per merge"},
    }
    steps = "out = model.measures(flow).map((row) => [row.text, row.says, row.against, row.targetText, row.better]);"
    assert run(tmp_path, steps, flow(measures=figures)) == [
        [
            "5 h",
            "Half of the 47 changes that went into a test version or a release in the last 24 hours were faster.",
            "Faster than in the 7 days before: 7 h.", "", True,
        ],
        [
            "6 h 40 min",
            "Half of the requested changes of the last 24 hours were faster; the wait before the work counts too.",
            "About the same as in the 7 days before.", "Target: at most 4 h", None,
        ],
        [
            "0.5 an hour", "Test versions published per hour between 7:00 and 23:00, in the last 24 hours.",
            "Fewer than in the 7 days before: 0.8 an hour.", "Target: at least 2 an hour", False,
        ],
        [
            "93 %", "Of the 58 changes tested yesterday and today, this share needed no second try.",
            "More than in the 7 days before: 70 %.", "Target: at least 90 %", True,
        ],
        ["1 bug", "Known and not yet repaired, right now.", "", "", None],
        [
            "4 bugs", "Reported by you in the last 24 hours.",
            "More than in the 7 days before: about 3 bugs a day.", "", False,
        ],
        ["unknown", "Nothing is recorded for it yet.", "", "", None],
    ]  # fmt: skip


def test_better_names_the_target_it_has_not_reached(tmp_path):
    figures = {
        "ask_to_candidate": {"now": 300, "before": 400, "target": 240, "unit": "min"},
        "candidates_per_hour": {"now": 2.5, "before": 0.8, "target": 2, "unit": "per hour"},
        "first_try_green": {"now": 0.77, "before": 0.6, "target": 0.9, "unit": "share"},
        "bugs_open": {"now": 4, "before": 8, "target": None, "unit": "bugs"},
    }
    steps = "out = model.measures(flow).map((row) => [row.better, row.short]);"
    assert run(tmp_path, steps, flow(measures=figures)) == [
        [True, ", still above 4 h"],
        [True, ""],
        [True, ", still short of 90 %"],
        [True, ""],
    ]


def test_open_bugs_stand_against_a_week_ago_and_whole_things_stay_whole(tmp_path):
    figures = {
        "bugs_open": {"now": 4, "before": 8, "target": None, "unit": "bugs"},
        "bugs_found_by_owner": {"now": 3, "before": 3.3, "target": None, "unit": "bugs"},
    }
    steps = "out = model.measures(flow).map((row) => [row.against, row.better]);"
    assert run(tmp_path, steps, flow(measures=figures)) == [
        ["Fewer than 7 days ago: 8 bugs.", True],
        ["As many as in the 7 days before: about 3 bugs a day.", None],
    ]
    figures["bugs_open"] |= {"before": 4}
    figures["bugs_found_by_owner"] |= {"now": 1, "before": 0.3}
    assert run(tmp_path, steps, flow(measures=figures)) == [
        ["As many as 7 days ago.", None],
        ["More than in the 7 days before: less than 1 bug a day.", False],
    ]


def test_what_is_counted_but_not_named_is_in_the_sentence_and_in_the_list(tmp_path):
    data = flow(BUG, cut=3)
    data["stations"][4] |= {"count": 3}
    steps = "out = [model.sentence(flow), model.underWay(flow, 1), model.absent(3, flow), model.absent(1, flow)];"
    assert run(tmp_path, steps, data) == [
        "4 changes are being worked on, 1 needs somebody.",
        4,
        (
            "3 more changes are not listed: this page knows by name only what is under way or was released in the last "
            "24 hours, 200 at most."
        ),
        (
            "1 more change is not listed: this page knows by name only what is under way or was released in the last "
            "24 hours, 200 at most."
        ),
    ]


@pytest.mark.parametrize(
    ("value", "unit", "words"),
    [
        (1 / 24, "per hour", "0.042 an hour"),
        (0.04, "per merge", "0.04 per merge"),
        (0.00001, "per hour", "under 0.001 an hour"),
        (0.004, "share", "under 1 %"),
        (0.996, "share", "over 99 %"),
        (0, "share", "0 %"),
        (0, "per merge", "0 per merge"),
        (1.25, "per hour", "1.3 an hour"),
        (12.4, "agents", "about 12 agents"),
        (0.3, "VMs", "less than 1 machine"),
        (1, "bugs", "1 bug"),
    ],
)
def test_a_small_figure_never_prints_as_nothing(tmp_path, value, unit, words):
    assert run(tmp_path, f"out = model.amount({value}, {json.dumps(unit)});") == words


def test_the_sentence_counts_what_its_list_shows(tmp_path):
    unbegun = change("held", ("asked", at("09:00")), stuck="waits for an answer")
    steps = "out = [model.sentence(flow), model.listed(flow, 'stuck').map((entry) => entry.key)];"
    said, keys = run(tmp_path, steps, flow(BUG, unbegun))
    assert said == "1 change is being worked on, 1 needs somebody."
    assert keys == ["bug"]


# Filters and the past


@pytest.mark.parametrize(
    ("kind", "words", "hits"),
    [
        ("all", "", ["bug", "moved", "idea"]),
        ("mine", "", ["bug"]),
        ("bugs", "", ["bug"]),
        ("stuck", "", ["bug"]),
        ("all", "TRAY icon", ["bug"]),
        ("all", "#41", ["bug"]),
        ("all", "demo-1", ["bug"]),
        ("all", "rc8", ["moved"]),
        ("mine", "rc8", []),
    ],
)
def test_filters_and_search(tmp_path, kind, words, hits):
    steps = f"""out = flow.items.filter((entry) => model.matches(entry, {json.dumps(kind)}, {json.dumps(words)}))
  .map((entry) => entry.key);"""
    assert run(tmp_path, steps) == hits


def test_the_past_shows_each_change_where_its_trail_says_it_was(tmp_path):
    steps = """
out = ["05:00", "08:10", "08:45", "09:10"].map((clock) => {
  const then = model.at(flow, Date.parse(`2026-01-15T${clock}:00Z`));
  return [then.items.map((entry) => [entry.key, entry.station, entry.version]),
    then.candidates.map((train) => [train.version, train.state]),
    then.stations.map((station) => station.count).join("")];
});"""
    assert run(tmp_path, steps) == [
        [[], [], "00000000"],
        [
            [["bug", "checks", None], ["moved", "candidate", "1.5.0rc7"]],
            [["1.5.0rc7", "open"]],
            "00010010",
        ],
        [[["bug", "checks", None], ["moved", "main", None]], [["1.5.0rc7", "rejected"]], "00010100"],
        [
            [["bug", "checks", None], ["moved", "candidate", "1.5.0rc8"], ["idea", "asked", None]],
            [["1.5.0rc7", "rejected"], ["1.5.0rc8", "open"]],
            "10010010",
        ],
    ]


THEN = """
const then = model.at(flow, Date.parse("2026-01-15T09:00:00Z"));
const [train] = then.candidates;"""


@pytest.mark.parametrize(
    ("published", "state", "told"),
    [
        (None, "is under way for 2 h", "It was begun today at 07:00 and has been under way for 2 h."),
        (
            at("08:30"),
            "is being tested for 30 min",
            "It was begun today at 07:00. It is published on Dev and has been tested for 30 min.",
        ),
        (at("09:15"), "is being built for 2 h", "It was begun today at 07:00 and is being built, for 2 h so far."),
    ],
)
def test_a_candidate_in_the_past_says_only_what_was_recorded(tmp_path, published, state, told):
    train = {"version": "1.5.0rc8", "state": "accepted", "began": at("07:00"), "at": at("09:30"), "holds": []}
    steps = f"{THEN} out = [model.sentence(then), model.trainState(train), model.trainStory(train, then).join(' ')];"
    assert run(tmp_path, steps, flow(candidates=[train | {"published": published}])) == [
        f"Nothing is being worked on, RC8 {state}.",
        state.partition(" for ")[0],
        f"{told} Nobody recorded what it holds.",
    ]


def test_a_station_in_the_past_has_the_ages_of_that_moment(tmp_path):
    old = change("old", ("asked", at("06:00")), ("checks", at("08:00")))
    data = flow(old)
    data["stations"][3]["oldest_minutes"] = 2880
    steps = THEN + "out = [then.stations[3], then.stations[2]].map((one) => [one.count, one.oldest_minutes]);"
    assert run(tmp_path, steps, data) == [[1, 60], [0, None]]
    steps = THEN + "out = model.stationStory(then.stations[7], then)[0];"
    assert run(tmp_path, steps, data) == "0 changes were released since yesterday at 10:00."


def test_a_change_nobody_followed_is_unknown_in_the_past_and_not_absent(tmp_path):
    lost = [change(key, ("checks", at("09:30")), trail=[]) for key in ("a", "b")]
    steps = (
        THEN
        + """
out = [then.stations.map((one) => one.count), model.sentence(then), model.stationStory(then.stations[3], then)[0],
  model.at(flow, Date.parse("2026-01-15T09:45:00Z")).stations[3].count];"""
    )
    assert run(tmp_path, steps, flow(*lost)) == [
        [None, None, None, None, 0, 0, 0, 0],  # at the checks or before them, never behind them
        "Nobody recorded what was being worked on.",
        "Nobody recorded what was here then.",
        2,  # since 09:30 it is known
    ]
    counted, said, told, _ = run(tmp_path, steps, flow(BUG, *lost))
    assert counted == [None, None, None, 1, 0, 0, 0, 0]
    assert said == "At least 1 change is being worked on."
    assert told == "At least 1 change is here; where some others were is not recorded."


def test_a_candidate_in_the_past_holds_only_what_was_aboard(tmp_path):
    late = change("late", ("main", at("08:00")), ("candidate", at("09:20")), version="1.5.0rc8")
    early = change("early", ("main", at("08:00")), ("candidate", at("08:40")), version="1.5.0rc8")
    train = {"version": "1.5.0rc8", "state": "accepted", "began": at("08:40"), "at": at("09:30")}
    steps = THEN + "out = [train.holds, flow.candidates[0].holds];"
    holds = ["late", "early", "gone"]  # what is no longer in the window may have been aboard
    assert run(tmp_path, steps, flow(late, early, candidates=[train | {"holds": holds}])) == [["early", "gone"], holds]


def test_a_cut_list_counts_as_a_least(tmp_path):
    steps = "out = [model.sentence(flow), model.at(flow, Date.parse('2026-01-15T09:00:00Z')).stations[3].isLeast];"
    assert run(tmp_path, steps, flow(BUG, cut=60)) == ["At least 1 change is being worked on, 1 needs somebody.", True]
    assert run(tmp_path, steps, flow(BUG, change("r", ("released", at("09:00"))), cut=60))[0].startswith("1 change is")


def test_someone_who_comes_back_hears_what_happened_since(tmp_path):
    steps = """out = ["08:50", "09:50"].map((clock) => model.since(flow, Date.parse(`2026-01-15T${clock}:00Z`)));"""
    assert run(tmp_path, steps) == ["1 change released, 1 asked for", None]


# Places


@pytest.mark.parametrize("name", MADE_UP["SCENES"])
@pytest.mark.parametrize(
    ("make", "size"),
    [
        ("wide", (1040, 576)),
        ("wide", (696, 755)),
        ("wide", (776, 576)),
        ("wide", (610, 430)),
        ("wide", (1900, 900)),
        ("tall", (366, 0)),
    ],
)
def test_every_mark_has_a_place_inside_the_picture_and_no_two_share_one(tmp_path, name, make, size):
    steps = f"""
const plan = layout.{make}(flow, {{width: {size[0]}, height: {size[1]}}});
out = {{width: plan.width, height: plan.height, dots: plan.dots.map((dot) => [dot.item.key, dot.x, dot.y, dot.scale]),
  stacks: plan.stacks.map((stack) => [stack.id, stack.count, stack.x, stack.y]),
  wagons: plan.wagons.map((one) => [one.x - one.w / 2, one.y - one.h / 2, one.x + one.w / 2, one.y + one.h / 2]),
  aboard: plan.wagons.reduce((sum, one) => sum + one.more, 0), crew: plan.crewed.map((one) => [one.x, one.y])}};"""
    data = MADE_UP["flow"](name, NOW)
    plan = run(tmp_path, steps, data)
    spots = [(round(x), round(y)) for _, x, y, _ in plan["dots"]] + [(round(x), round(y)) for x, y in plan["crew"]]
    assert len(set(spots)) == len(spots)
    edge = 11
    assert all(edge <= x <= plan["width"] - edge and edge <= y <= plan["height"] - edge for x, y in spots)
    assert all(
        x0 >= 0 and y0 >= 0 and x1 <= plan["width"] and y1 <= plan["height"] for x0, y0, x1, y1 in plan["wagons"]
    )
    assert all(0 <= x <= plan["width"] and 0 <= y <= plan["height"] for _, _, x, y in plan["stacks"])
    under = [item for item in data["items"] if item["station"] not in {"released", "candidate"}]
    shown = {key for key, *_ in plan["dots"]}
    stacked = sum(count for station, count, *_ in plan["stacks"] if station not in {"released", "candidate"})
    assert len([item for item in under if item["key"] in shown]) + stacked == len(under)  # none is lost


def test_from_twelve_on_a_station_shows_a_stack_with_the_rest(tmp_path):
    many = [change(f"n{index:02d}", ("checks", at(f"09:{index:02d}"))) for index in range(30)]
    many[29] |= {"stuck": "a test failed twice"}
    many[28] |= {"asked_by": "owner"}
    steps = """
const settled = layout.settle(flow.items, {along: 200, across: 200, pitch: 30}, () => false);
out = [settled.dots.map((dot) => dot.item.key), settled.stack.items.length];"""
    front, rest = run(tmp_path, steps, flow(*many))
    assert len(front) == 11
    assert rest == 19
    assert {"n29", "n28", "n00"} <= set(front)  # what is stuck, his own and what waits longest stay in front


def test_what_is_drawn_adds_up_to_the_number_over_the_station(tmp_path):
    many = [change(f"n{index:02d}", ("asked", at(f"09:{index:02d}"))) for index in range(30)]
    data = flow(*many, BUG, cut=200)
    data["stations"][0]["count"], data["stations"][3]["count"] = 229, 4
    steps = """
const total = (plan, id) => plan.dots.filter((dot) => dot.item.station === id).length
  + plan.stacks.filter((stack) => stack.id === id).reduce((sum, stack) => sum + stack.count, 0);
out = [layout.wide(flow, {width: 1040, height: 576}), layout.tall(flow, {width: 366})]
  .map((plan) => [total(plan, "asked"), total(plan, "checks")]);"""
    assert run(tmp_path, steps, data) == [[229, 4], [229, 4]]


def test_a_search_hit_comes_out_of_the_stack(tmp_path):
    many = [change(f"n{index:02d}", ("checks", at(f"09:{index:02d}"))) for index in range(30)]
    many[25] |= {"title": "Needle"}
    steps = """out = layout.wide(flow, {width: 1040, height: 576}, {filter: "all", search: "needle"}).dots
  .map((dot) => dot.item.title);"""
    assert "Needle" in run(tmp_path, steps, flow(*many))


def test_the_river_is_widest_where_most_changes_are_and_calm_where_nothing_is(tmp_path):
    tested = [change(f"c{index}", ("checks", at("09:50"))) for index in range(20)]
    asked = [change(f"a{index}", ("asked", at("09:50"))) for index in range(9)]
    data = flow(*tested, *asked, change("r", ("review", at("09:50"))))
    steps = """out = Object.fromEntries(layout.wide(flow, {width: 1040, height: 576}).columns
  .map((column) => [column.id, Math.round(column.wide)]));"""
    wide = run(tmp_path, steps, data)
    assert wide["checks"] == max(wide.values())
    assert wide["checks"] > wide["asked"] > wide["review"] > wide["main"] == wide["queue"]


def test_a_mark_travels_along_the_river_and_never_across_the_land(tmp_path):
    steps = """
const necks = [0, 100, 200, 300].map((x) => ({x, y: 50}));
const frames = (from, to) => picture.way({x: from * 100 + 50, y: 10, scale: 2, column: from},
  {x: to * 100 + 50, y: 90, scale: 1, column: to}, necks).map((frame) => [frame.x, frame.y]);
out = [frames(0, 2), frames(2, 1), frames(1, 1)];"""
    assert run(tmp_path, steps) == [
        [[50, 10], [100, 50], [200, 50], [250, 90]],
        [[250, 10], [200, 50], [150, 90]],
        [[150, 10], [150, 90]],
    ]


def test_only_a_check_that_ended_well_sends_a_pulse(tmp_path):
    steps = """
const dots = (stations) => Object.entries(stations).map(([key, station]) => ({item: {key, station}}));
const before = {dots: dots({a: "checks", b: "checks", c: "review"}), threads: [{item: "a"}, {item: "b"}, {item: "c"}]};
out = picture.finished(before, {dots: dots({a: "queue", b: "building", c: "checks"})}).map((line) => line.item);"""
    assert run(tmp_path, steps) == ["a"]


def test_vm_slots_nobody_told_are_unknown(tmp_path):
    host = {"kind": "machine", "title": "Alpha", "state": "busy", "doing": None, "since": None, "note": None}
    vm = {"key": "vm", "kind": "vm", "title": "VM 1", "place": "Alpha", "state": "busy", "doing": "bug"}
    people = [host | {"key": "a", "place": "Alpha", "places": 3}, host | {"key": "b", "place": "Beta"}, vm]
    steps = "out = layout.hosts(flow).map((host) => [host.places, host.busy.length]);"
    assert run(tmp_path, steps, flow(BUG, workers=people)) == [[3, 1], [None, 0]]


def test_a_vm_without_a_place_stands_on_no_host(tmp_path):
    host = {"kind": "machine", "title": "Alpha", "state": "busy", "places": 3}
    vm = {"key": "vm", "kind": "vm", "title": "VM 1", "place": None, "state": "busy", "doing": "bug"}
    people = [host | {"key": "a", "place": None}, host | {"key": "b", "place": "Beta"}, vm]
    steps = "out = layout.hosts(flow).map((one) => [one.places, one.busy.length]);"
    assert run(tmp_path, steps, flow(BUG, workers=people)) == [[None, 0], [3, 0]]


@pytest.mark.parametrize("make", ["wide", "tall"])
def test_a_change_in_a_version_that_is_not_drawn_is_counted_below_the_others(tmp_path, make):
    versions = [f"1.5.0rc{number}" for number in range(1, 9)]
    riders = [change(name, ("candidate", at("08:00")), version=name) for name in versions]
    states = ["accepted"] * 5 + ["building"] * 3
    trains = [
        {"version": name, "state": state, "began": at(f"08:0{index}"), "at": at(f"08:1{index}"), "holds": [name]}
        for index, (name, state) in enumerate(zip(versions, states, strict=True))
    ]
    steps = f"""
const plan = layout.{make}(flow, {{width: {1040 if make == "wide" else 366}, height: 430}});
out = {{keys: plan.dots.map((dot) => dot.item.key), drawn: plan.wagons.map((one) => [one.train.version, one.column]),
  rest: plan.stacks.map((stack) => [stack.id, stack.count, stack.items.map((item) => item.key)])}};"""
    found = run(tmp_path, steps, flow(*riders, candidates=trains))
    assert len(found["drawn"]) < len(trains)
    assert {column for _, column in found["drawn"]} == {6}  # what is not released does not stand at the end of the line
    [[station, count, rest]] = found["rest"]
    assert (station, count) == ("candidate", len(rest))
    assert sorted(found["keys"] + rest) == versions


def test_what_nobody_told_is_never_a_zero(tmp_path):
    data = flow(BUG)
    for station in data["stations"]:
        station |= {"count": None, "median_minutes": None, "median_before": None, "left": None}
    steps = """
const checks = flow.stations[3], released = flow.stations[7];
out = [model.stationStory(checks, flow).join(" "), model.stationStory(released, flow)[0], model.pace(checks).usual,
  model.usualWords(checks, flow), model.outlook({...item("bug"), stuck: null}, flow)];"""
    assert run(tmp_path, steps, data | {"slowest": None}) == [
        "Nobody told how many are here now. Its usual time is unknown.",
        "Nobody told how many were released.",
        "time unknown",
        "",
        "Nobody can say when it is ready: the usual time of a step is unknown.",
    ]
