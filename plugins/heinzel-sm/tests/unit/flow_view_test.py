"""The flow in words: the stories, the measures, the past, the seven steps and the way of one change."""

import json

import pytest
from view_harness import VIEW, run_view_script

pytestmark = pytest.mark.unit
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


SAID = (None, "Pages open faster.", "Every page is there at once")


def run(tmp_path, steps, data=None):
    """Run steps in Node with the flow's modules; `out` is what the steps set. The reader's clock stands at UTC."""
    folder = VIEW.parent / "flow"
    source = f"""
process.env.TZ = "UTC";
const model = await import({json.dumps((folder / "model.js").as_uri())});
const seven = await import({json.dumps((folder / "steps.js").as_uri())});
const flow = model.at({json.dumps(data or flow(BUG, MOVED, IDEA, candidates=TRAINS))}, null);
const item = (key) => flow.items.find((entry) => entry.key === key);
let out;
{steps}
console.log(JSON.stringify(out));
"""
    return json.loads(run_view_script(tmp_path, source))


# Words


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


@pytest.mark.parametrize(
    ("moment", "said", "name"),
    [
        (at("08:43"), "08:43", "Test version of 08:43"),
        (at("22:05", 14), "yesterday at 22:05", "Test version of yesterday, 22:05"),
        (at("09:05", 13), "on Tuesday at 09:05", "Test version of Tuesday, 09:05"),
        (at("09:05", 3), "on 3 January", "Test version of 3 January"),
    ],
)
def test_a_test_version_is_named_by_its_time(tmp_path, moment, said, name):
    train = {"version": "1.5.0rc8", "state": "accepted", "began": at("08:00", 2), "published": moment}
    steps = f"""const train = {json.dumps(train)};
out = [model.timeOf(Date.parse(train.published), flow.now), model.trainName(train, flow.now)];"""
    assert run(tmp_path, steps) == [said, name]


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


def test_links_are_built_from_the_repository_and_the_number_only(tmp_path):
    steps = """
const of = (more) => model.links({repo: "core", pr: null, version: null, ...more}).map((link) => link.href);
out = [of({pr: 41}), of({version: "1.5.0rc8"}), of({pr: "41/../x"}), of({repo: "elsewhere", pr: 41}),
  of({version: "1.5.0/../../x"})];"""
    core = "https://github.com/helmut-hoffer-von-ankershoffen/heinzel"
    assert run(tmp_path, steps) == [
        [f"{core}/pull/41", f"{core}/pull/41/checks"], [f"{core}/releases/tag/v1.5.0rc8"], [], [], [],
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("key", "figure", "text", "line"),
    [
        ("lead_time", (300, 420, None, "min"), "5 h", "Faster than in the 7 days before: 7 h."),
        ("lead_time", (145, 108, None, "min"), "2 h 25 min", "Slower than in the 7 days before: 1 h 48 min."),
        ("ask_to_candidate", (400, 401, 240, "min"), "6 h 40 min", "As in the 7 days before, still above 4 h."),
        (
            "candidates_per_hour",
            (0.5, 0.8, 2, "per hour"),
            "0.5 an hour",
            "Fewer than in the 7 days before: 0.8 an hour, still short of 2 an hour.",
        ),
        ("candidates_per_hour", (2.5, None, 2, "per hour"), "2.5 an hour", "The goal of 2 an hour is reached."),
        (
            "first_try_green",
            (0.93, 0.7, 0.9, "share"),
            "93 %",
            "Better than in the 7 days before: 70 %, the goal of 90 % is reached.",
        ),
        ("bugs_open", (4, 8, None, "bugs"), "4 bugs", "Fewer than 7 days ago: 8 bugs."),
        ("bugs_open", (4, 4, None, "bugs"), "4 bugs", "As 7 days ago."),
        ("bugs_open", (1, None, None, "bugs"), "1 bug", ""),
        ("bugs_found_by_owner", (4, 3.3, None, "bugs"), "4 bugs", "More than in the 7 days before: about 3 bugs."),
        ("bugs_found_by_owner", (3, 3.3, None, "bugs"), "3 bugs", "As in the 7 days before."),
        ("bugs_found_by_owner", (None, None, None, "bugs"), "unknown", "Nothing is recorded for it yet."),
    ],
)
def test_a_measure_says_how_it_stands_and_what_it_is_short_of(tmp_path, key, figure, text, line):
    row = dict(zip(("now", "before", "target", "unit"), figure, strict=True))
    steps = "out = model.measures(flow).map((row) => [row.text, row.line]);"
    assert run(tmp_path, steps, flow(measures={key: row})) == [[text, line]]


def test_every_measure_says_behind_its_mark_what_it_counts(tmp_path):
    units = {
        "lead_time": "min", "ask_to_candidate": "min", "candidates_per_hour": "per hour", "first_try_green": "share",
        "bugs_open": "bugs", "bugs_found_by_owner": "bugs", "agents_busy": "agents",
    }  # fmt: skip
    figures = {key: {"now": 1, "before": 1, "target": None, "unit": unit, "cases": 47} for key, unit in units.items()}
    rows = run(tmp_path, "out = model.measures(flow).map((row) => row.about);", flow(measures=figures))
    assert len(rows) == 6  # how many agents are at work is no speed and no quality
    for about in rows:
        assert set(about) == {"source", "counted", "worked", "missing"}
        assert about["source"].endswith("read today at 10:00.")
        assert all(len(line) < 260 for line in about.values())
    assert rows[0]["counted"].startswith("In the last 24 hours: 47 changes that went into")


def test_a_list_that_is_cut_counts_as_a_least(tmp_path):
    data = flow(BUG, cut=3)
    data["stations"][4] |= {"count": 3}
    steps = """out = [model.underWay(flow, 1), model.absent(3, flow).slice(0, 35), model.absent(1, flow).slice(0, 33),
  model.at(flow, Date.parse("2026-01-15T09:00:00Z")).stations[3].isLeast];"""
    assert run(tmp_path, steps, data) == [
        4,
        "3 more changes are not listed: this",
        "1 more change is not listed: this",
        True,
    ]


def test_a_list_shows_what_needs_somebody_only_while_it_is_worked_on(tmp_path):
    unbegun = change("held", ("asked", at("09:00")), stuck="waits for an answer")
    steps = "out = ['under-way', 'stuck'].map((key) => model.listed(flow, key).map((entry) => entry.key));"
    assert run(tmp_path, steps, flow(BUG, MOVED, unbegun)) == [["bug"], ["bug"]]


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


# The past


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
    steps = f"{THEN} out = [model.trainWords(train, then.now), model.trainStory(train, then).join(' ')];"
    assert run(tmp_path, steps, flow(candidates=[train | {"published": published}])) == [
        state,
        f"{told} Nobody recorded what it holds.",
    ]


def test_a_change_nobody_followed_is_unknown_in_the_past_and_not_absent(tmp_path):
    lost = [change(key, ("checks", at("09:30")), trail=[]) for key in ("a", "b")]
    steps = (
        THEN
        + """
out = [then.stations.map((one) => one.count), seven.countsAt(flow, then.now),
  model.at(flow, Date.parse("2026-01-15T09:45:00Z")).stations[3].count];"""
    )
    stations, counts, later = run(tmp_path, steps, flow(*lost))
    assert stations == [None, None, None, None, 0, 0, 0, 0]  # at the checks or before them, never behind them
    assert counts == {
        "asked": None, "building": None, "review": None, "checks": None, "main": 0, "candidate": 0, "released": 0,
    }  # fmt: skip
    assert later == 2  # since 09:30 it is known


def test_a_candidate_in_the_past_holds_only_what_was_aboard(tmp_path):
    late = change("late", ("main", at("08:00")), ("candidate", at("09:20")), version="1.5.0rc8")
    early = change("early", ("main", at("08:00")), ("candidate", at("08:40")), version="1.5.0rc8")
    train = {"version": "1.5.0rc8", "state": "accepted", "began": at("08:40"), "at": at("09:30")}
    steps = THEN + "out = [train.holds, flow.candidates[0].holds];"
    holds = ["late", "early", "gone"]  # what is no longer in the window may have been aboard
    assert run(tmp_path, steps, flow(late, early, candidates=[train | {"holds": holds}])) == [["early", "gone"], holds]


# The seven numbers


def page(data, **more):
    """What the page brings besides the flow; `truth.next`: the test version that comes."""
    return {"flow": data, "week": None, "truth": {"next": None}, "today": {"macs": [], "stable": None}} | more


def numbers(tmp_path, data, chosen="day", **more):
    steps = f"""const page = {json.dumps(page(data, **more))}; page.flow = flow;
out = seven.numbers(page, {json.dumps(chosen)}, flow.now);"""
    return {row["key"]: (row["count"], row["words"], row["line"]) for row in run(tmp_path, steps, data)}


def test_each_of_the_seven_numbers_has_one_line_that_says_why(tmp_path):
    agents = {"agents_busy": {"now": 3, "before": None, "target": None, "unit": "agents"}}
    due = {"version": "1.5.0rc9", "began": at("09:40"), "due": at("10:21"), "usual_minutes": 41, "changes": 1}
    waiting = change("w", ("main", at("09:00")), title="Pages open faster")
    data = flow(BUG, IDEA, waiting, measures=agents)
    data["stations"][3] |= {"median_before": 60}
    rows = numbers(tmp_path, data, truth={"next": due})
    assert list(rows) == ["asked", "building", "review", "checks", "main", "candidate", "released"]
    assert rows == {
        "asked": (1, "asked for", "Nobody has begun it yet."),
        "building": (0, "being built", "3 agents are at work."),
        "review": (0, "being reviewed", "Nothing waits there."),
        "checks": (
            1,
            "being tested",
            "It needs somebody. The longest step, about 90 min.",
        ),
        "main": (
            1,
            "waits for the next test version",
            'It is ready about 10:21. In it: "Pages open faster".',
        ),
        "candidate": (0, "in a test version, not yet for everybody", ""),
        "released": (0, "out for everybody", "In the last 24 hours."),
    }


def test_what_a_version_holds_that_is_still_tested_waits_with_the_rest(tmp_path):
    aboard = change("a", ("candidate", at("09:30")), version="1.5.0rc9")
    ready = change("b", ("candidate", at("09:00")), version="1.5.0rc8")
    trains = [
        {"version": "1.5.0rc9", "state": "published", "began": at("09:20"), "at": at("09:40"), "holds": ["a"]},
        {"version": "1.5.0rc8", "state": "accepted", "began": at("08:20"), "at": at("09:10"), "holds": ["b"]},
    ]
    rows = numbers(tmp_path, flow(aboard, ready, candidates=trains))
    assert (rows["main"][0], rows["candidate"][0]) == (1, 1)
    assert '"Change a"' in rows["main"][2]


@pytest.mark.parametrize(
    ("macs", "words", "line"),
    [
        (
            {"mini": "1.5.0rc8", "pro": "1.5.0rc8"},
            "on your Macs, not yet for everybody",
            "Nobody has set a day for the next stable version.",
        ),
        (
            {"mini": "1.5.0rc7", "pro": "1.5.0rc8"},
            "in a test version, not yet for everybody",
            "Mini gets the newest one with its next update. Nobody has set a day for the next stable version.",
        ),
    ],
)
def test_a_test_version_is_on_your_macs_only_when_every_mac_has_it(tmp_path, macs, words, line):
    ready = change("b", ("candidate", at("09:00")), version="1.5.0rc8")
    today = {
        "macs": [{"name": name.capitalize(), "version": version, "channel": "dev"} for name, version in macs.items()]
        + [{"name": "Old", "version": "1.4.2", "channel": "stable"}],
        "stable": {"name": "Stable", "version": "1.4.2"},
    }
    assert numbers(tmp_path, flow(ready, candidates=TRAINS), today=today)["candidate"] == (1, words, line)


def test_the_chosen_time_changes_what_happened_and_never_what_is_now(tmp_path):
    data, week = flow(BUG, MOVED), flow(BUG, MOVED)
    week["stations"][7]["count"], week["stations"][3]["count"] = 12, 99
    day, long, gone = (
        numbers(tmp_path, data, chosen, week=told) for chosen, told in (("day", week), ("week", week), ("week", None))
    )
    assert (day["released"][0], long["released"][0]) == (1, 12)
    assert long["released"][2] == "In the last 7 days."
    assert day["checks"][0] == long["checks"][0] == 1
    assert gone["released"] == (None, "out for everybody", "The 7 days are not there yet.")


def test_what_nobody_told_is_never_a_zero(tmp_path):
    data = flow(BUG)
    for station in data["stations"]:
        station |= {"count": None, "median_minutes": None, "median_before": None, "left": None}
    assert {row[0] for row in numbers(tmp_path, data | {"slowest": None}).values()} == {None}


@pytest.mark.parametrize(
    ("stay", "macs", "line"),
    [
        ("1.5.0rc8", ["1.5.0rc8"], "The test version of 09:45 failed its tests, your Macs stay on the one of 09:00."),
        (
            "1.5.0rc8",
            ["1.5.0rc8", "1.5.0rc6"],
            (
                "The test version of 09:45 failed its tests, your Macs stay on the one of 09:00. "
                "Mac 1 gets that one with its next update."
            ),
        ),
        ("", [], "The test version of 09:45 failed its tests, the one of 09:00 passed."),
    ],
)
def test_a_version_that_failed_is_named_beside_the_one_the_macs_have(tmp_path, stay, macs, line):
    failed = {"version": "1.5.0rc9", "state": "rejected", "began": at("09:45"), "at": at("09:55"), "holds": []}
    aboard = change("a", ("candidate", at("09:00")), version="1.5.0rc8")
    runs = [{"name": f"Mac {n}", "version": version, "channel": "dev", "at": None} for n, version in enumerate(macs)]
    today = {"needs": [], "macs": runs, "stable": None}
    data = flow(aboard, candidates=[*TRAINS, failed])
    said = numbers(tmp_path, data, today=today, truth={"stay": stay, "next": None})["candidate"]
    assert said[2] == f"{line} Nobody has set a day for the next stable version."


def test_the_builders_title_stands_below_only_when_it_says_something_else(tmp_path):
    items = [change("a", ("building", at("09:00")), title="Pages open faster", says=says) for says in SAID]
    steps = "out = flow.items.map((one) => [seven.nameOf(one), seven.builderOf(one)]);"
    assert run(tmp_path, steps, flow(*items)) == [
        ["Pages open faster", ""],
        ["Pages open faster.", ""],
        ["Every page is there at once", "Pages open faster"],
    ]


# Follow this change


def test_a_change_is_told_in_seven_steps_with_its_real_times(tmp_path):
    steps = "out = seven.way(item('moved'), flow).map((leg) => [leg.key, leg.line, leg.isDone, leg.isHere]);"
    assert run(tmp_path, steps) == [
        ["asked", "An agent asked for it.", True, False],
        ["building", "Built in 30 min.", True, False],
        ["review", "", True, False],
        ["checks", "Tested in 50 min.", True, False],
        ["main", "Waited 40 min in 2 rounds for a test version.", True, False],
        ["candidate", "Test version of 09:00.", True, False],
        ["released", "Version 1.5.0rc8.", False, True],
    ]


def test_only_a_step_that_failed_is_a_fault(tmp_path):
    waiting = change("w", ("building", at("08:00")), ("checks", at("09:00")), stuck="merge conflicts")
    steps = "out = flow.items.map((one) => seven.way(one, flow).filter((leg) => leg.isFailed).map((leg) => leg.key));"
    assert run(tmp_path, steps, flow(BUG, waiting)) == [["checks"], []]


def test_the_film_says_at_each_step_what_happened_then(tmp_path):
    steps = "out = [0, 1, 3].map((index) => seven.momentWords(item('bug'), flow, index));"
    assert run(tmp_path, steps) == [
        "07:00. You ask for it.",
        "07:30. An agent begins to build it.",
        "08:00. A test failed twice.",
    ]


def test_the_film_says_when_the_macs_could_have_it_not_when_it_went_aboard(tmp_path):
    aboard = change("a", ("main", at("08:10")), ("candidate", at("08:20")), version="1.5.0rc7")
    known = {"version": "1.5.0rc7", "began": at("08:20"), "holds": [], "at": None, "published": None}
    trains = [
        known | {"state": "building"},
        known | {"state": "testing", "published": at("08:50")},
        known | {"state": "rejected", "published": at("08:50"), "at": at("09:15")},
        known | {"state": "accepted", "published": at("08:50"), "at": at("09:15")},
    ]
    steps = "out = seven.momentWords(item('a'), flow, 5);"
    assert [run(tmp_path, steps, flow(aboard) | {"candidates": [one]}) for one in trains] == [
        "08:20. It goes into a test version that is still being made.",
        "08:20. It goes into the test version of 08:50, which is still being tested.",
        "08:20. It goes into the test version of 08:50, which failed its tests.",
        "08:20. It goes into the test version of 08:50. It was ready for your Macs today at 09:15.",
    ]


def test_the_whole_way_names_its_longest_part_or_what_is_still_before_it(tmp_path):
    steps = "out = ['moved', 'idea'].map((key) => seven.wholeWords(item(key), flow));"
    assert run(tmp_path, steps) == [
        "90 min from the first work to a test version. The longest part: being tested, 50 min.",
        "Once somebody begins, it is usually in a test version after about 3 h 5 min.",
    ]


def test_what_happened_is_told_in_order_and_the_counts_follow(tmp_path):
    steps = """const from = Date.parse("2026-01-15T08:45:00Z"), found = seven.events(flow, from);
out = [found.map((event) => seven.eventWords(event, flow.now)), seven.countsAt(flow, found[0].at),
  seven.countsAt(flow, flow.now)];"""
    words, then, now = run(tmp_path, steps)
    assert words == [
        '09:00. "Change moved" goes into a test version.',
        '09:00. "Change idea" is asked for.',
        '09:40. "Change moved" is out for everybody.',
    ]
    assert (then["checks"], then["main"], then["released"]) == (1, 1, 0)  # its version is still being tested
    assert (now["checks"], now["main"], now["released"]) == (1, 0, 1)


def test_a_change_is_called_what_a_person_calls_it(tmp_path):
    told = change("a", ("checks", at("09:00")), title="fix(web): guard the loader", says="Pages open again")
    steps = "out = [seven.nameOf(flow.items[0]), seven.nameOf(flow.items[1])];"
    assert run(tmp_path, steps, flow(told, BUG)) == ["Pages open again", "The tray loses its icon"]
