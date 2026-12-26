"""The flow in words: the stories, the measures, the past, the seven steps and the way of one change."""

import json

import pytest
from flow_sample import BUG, IDEA, MOVED, TRAINS, at, change, flow
from view_harness import VIEW, run_view_script

pytestmark = pytest.mark.unit
TEST_VERSIONS = (
    "These are test versions for your own Macs. Everybody else gets them with the next stable version, "
    "and nobody has set a day for it."
)
SAID = (None, "Pages open faster.", "Every page is there at once")


def run(tmp_path, steps, data=None):
    """Run steps in Node with the flow's modules; `out` is what the steps set. The reader's clock stands at UTC."""
    folder = VIEW.parent / "flow"
    source = f"""
process.env.TZ = "UTC";
const model = await import({json.dumps((folder / "model.js").as_uri())});
const seven = await import({json.dumps((folder / "steps.js").as_uri())});
const measures = await import({json.dumps((folder / "measures.js").as_uri())});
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
        "Nobody can say when it is ready while it is stuck.",
        "",
        "Once somebody begins, it is usually in a test version after about 3 h 5 min.",  # without the hour in "asked"
        "If the rest goes as usual, it is in a test version in about 35 min.",
    ]
    held = f"flow.isHeld = true; {steps}"  # hz does not pass its own tests: nothing gets in, so no time is told
    assert run(tmp_path, held, flow(BUG, MOVED, IDEA, queued))[3] == (
        "Nobody can say when it is ready: nothing gets in until hz passes its own tests again."
    )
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
    steps = "out = measures.measures(flow).map((row) => [row.text, row.says, row.against, row.targetText, row.better]);"
    assert run(tmp_path, steps, flow(measures=figures)) == [
        [
            "5 h",
            "The usual time of a change that came to your Macs in the last 24 hours.",
            "In the 7 days before: 7 h.", "", True,
        ],
        [
            "6 h 40 min",
            "The same from the moment somebody asked for it, with the wait before the work.",
            "In the 7 days before it was about the same.", "Target: at most 4 h", None,
        ],
        [
            "0.5 an hour", "How many came out in an hour, between 7:00 and 23:00, in the last 24 hours.",
            "In the 7 days before: 0.8 an hour.", "Target: at least 2 an hour", False,
        ],
        [
            "93 %", "Of the changes tested yesterday and today, this share needed no second try.",
            "In the 7 days before: 70 %.", "Target: at least 90 %", True,
        ],
        ["1 bug", "Known and not yet repaired, right now.", "", "", None],
        [
            "4 bugs", "Reported by you in the last 24 hours.",
            "In the 7 days before: about 3 bugs a day.", "", False,
        ],
    ]  # fmt: skip


def test_better_names_the_target_it_has_not_reached(tmp_path):
    figures = {
        "ask_to_candidate": {"now": 300, "before": 400, "target": 240, "unit": "min"},
        "candidates_per_hour": {"now": 2.5, "before": 0.8, "target": 2, "unit": "per hour"},
        "first_try_green": {"now": 0.77, "before": 0.6, "target": 0.9, "unit": "share"},
        "bugs_open": {"now": 4, "before": 8, "target": None, "unit": "bugs"},
    }
    steps = "out = measures.measures(flow).map((row) => [row.better, row.short]);"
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
    steps = "out = measures.measures(flow).map((row) => [row.against, row.better]);"
    assert run(tmp_path, steps, flow(measures=figures)) == [
        ["7 days ago: 8 bugs.", True],
        ["In the 7 days before there were as many.", None],
    ]
    figures["bugs_open"] |= {"before": 4}
    figures["bugs_found_by_owner"] |= {"now": 1, "before": 0.3}
    assert run(tmp_path, steps, flow(measures=figures)) == [
        ["As many as 7 days ago.", None],
        ["In the 7 days before: less than 1 bug a day.", False],
    ]


def test_every_measure_says_behind_its_mark_what_it_counts(tmp_path):
    units = {
        "lead_time": "min", "ask_to_candidate": "min", "candidates_per_hour": "per hour", "first_try_green": "share",
        "bugs_open": "bugs", "bugs_found_by_owner": "bugs", "agents_busy": "agents", "vms_busy": "VMs",
    }  # fmt: skip
    figures = {key: {"now": 1, "before": 1, "target": None, "unit": unit, "cases": 47} for key, unit in units.items()}
    rows = run(tmp_path, "out = measures.measures(flow).map((row) => row.about);", flow(measures=figures))
    assert len(rows) == 6  # who is at work stands under the picture
    for about in rows:
        assert set(about) >= {"source", "worked", "missing"}
        assert all(len(line) < 260 for line in about.values())
    assert "half took less, half took more" in rows[0]["worked"]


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
    assert run(tmp_path, f"out = measures.amount({value}, {json.dumps(unit)});") == words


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
out = [then.stations.map((one) => one.count),
  Object.fromEntries(seven.seven(then).stations.map((one) => [one.id, one.count])),
  model.at(flow, Date.parse("2026-01-15T09:45:00Z")).stations[3].count];"""
    )
    stations, counts, later = run(tmp_path, steps, flow(*lost))
    assert stations == [None, None, None, None, 0, 0, 0, 0]  # at the checks or before them, never behind them
    assert counts == {
        "asked": None, "building": None, "review": None, "checks": None, "main": 0, "candidate": 0,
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
    agents = [{"key": f"a{n}", "kind": "agent", "state": "busy", "doing": doing} for n, doing in enumerate("bbx")]
    built = change("b", ("building", at("09:10")))
    due = {"version": "1.5.0rc9", "began": at("09:40"), "due": at("10:21"), "usual_minutes": 41, "changes": 1}
    waiting = change("w", ("main", at("09:00")), title="Pages open faster")
    data = flow(BUG, IDEA, waiting, built, workers=agents)
    data["stations"][3] |= {"median_before": 60}
    rows = numbers(tmp_path, data, truth={"next": due})
    assert list(rows) == ["asked", "building", "review", "checks", "main", "candidate"]
    assert rows == {
        "asked": (1, "asked for", "Nobody has begun it yet."),
        "building": (1, "being built", "2 agents work on them."),
        "review": (0, "being reviewed", "Nothing waits there."),
        "checks": (
            1,
            "being tested",
            "1 stuck, nobody is on it. The longest step, about 90 min.",
        ),
        "main": (
            1,
            "waits for the next test version",
            'It is ready about 10:21. In it: "Pages open faster".',
        ),
        "candidate": (0, "on your Macs", "In the last 24 hours."),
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
    ("macs", "line"),
    [
        ({"mini": "1.5.0rc8", "pro": "1.5.0rc8"}, ""),
        ({"mini": "1.5.0rc7", "pro": "1.5.0rc8"}, " Mini gets the newest one with its next update."),
    ],
)
def test_the_last_step_says_which_mac_is_behind_and_that_nobody_else_has_it(tmp_path, macs, line):
    ready = change("b", ("candidate", at("09:00")), version="1.5.0rc8")
    today = {
        "macs": [{"name": name.capitalize(), "version": version, "channel": "dev"} for name, version in macs.items()]
        + [{"name": "Old", "version": "1.4.2", "channel": "stable"}],
        "stable": {"name": "Stable", "version": "1.4.2"},
    }
    assert numbers(tmp_path, flow(ready, candidates=TRAINS), today=today)["candidate"] == (
        1, "on your Macs", f"In the last 24 hours.{line} {TEST_VERSIONS}",
    )  # fmt: skip


def test_what_is_no_part_of_hz_comes_in_a_version_of_its_own(tmp_path):
    own = change("own", ("main", at("09:55")), repo="sm")
    waits = change("w", ("main", at("09:50")), title="Pages open faster")
    due = {"version": "", "began": None, "due": None, "usual_minutes": 41, "changes": 1}
    assert numbers(tmp_path, flow(own), truth={"next": due})["main"][2] == "1 comes in a version of its own."
    assert numbers(tmp_path, flow(own, waits), truth={"next": due})["main"][2] == (
        'Nobody has begun it yet; from then on it takes about 41 min. In it: "Pages open faster". '
        "1 comes in a version of its own."
    )


def test_only_what_a_stable_version_holds_is_out_for_everybody(tmp_path):
    """A plugin has versions of its own, and so far they come to the owner's Macs only, like every test version."""
    own = change("own", ("main", at("09:00")), ("released", at("09:20")), repo="plugins", version="0.8.2")
    assert list(numbers(tmp_path, flow(own)))[-1] == "candidate"
    assert numbers(tmp_path, flow(own))["candidate"][0] == 1
    out = numbers(tmp_path, flow(own, MOVED))
    assert (list(out)[-1], out["released"][:2]) == ("released", (1, "out for everybody"))


def test_the_chosen_time_changes_what_happened_and_never_what_is_now(tmp_path):
    data, week = flow(BUG, MOVED), flow(BUG, MOVED)
    week["stations"][3]["count"] = 99
    steps = """const page = %s;
out = ["day", "week"].map((chosen) => {
  const over = seven.over(flow, page, chosen);
  const rows = seven.numbers({...page, flow: over}, chosen, flow.now);
  return Object.fromEntries(rows.map((row) => [row.key, [row.count, row.line]]));
});"""
    told = page(data, week=week, truth={"next": None, "done": {"day": 1, "week": 12}})
    day, long = run(tmp_path, steps % json.dumps(told), data)
    assert (day["candidate"][0], long["candidate"][0]) == (1, 12)
    assert long["candidate"][1].startswith("In the last 7 days.")
    assert day["checks"][0] == long["checks"][0] == 1
    gone = page(data, truth={"next": None, "done": {"day": 1, "week": None}})
    assert run(tmp_path, steps % json.dumps(gone), data)[1]["candidate"] == [None, "In the last 7 days: not there yet."]


def test_what_nobody_told_is_never_a_zero(tmp_path):
    data = flow(BUG)
    for station in data["stations"]:
        station |= {"count": None, "median_minutes": None, "median_before": None, "left": None}
    assert {row[0] for row in numbers(tmp_path, data | {"slowest": None}).values()} == {None}


@pytest.mark.parametrize(
    ("stay", "line"),
    [
        ("1.5.0rc8", "The test version of 09:45 failed its tests, your Macs stay on the one of 09:00."),
        ("", "The test version of 09:45 failed its tests, the one of 09:00 passed."),
    ],
)
def test_a_version_that_failed_is_named_until_a_later_one_passes(tmp_path, stay, line):
    failed = {"version": "1.5.0rc9", "state": "rejected", "began": at("09:45"), "at": at("09:55"), "holds": []}
    passed = failed | {"version": "1.5.0rc10", "state": "accepted", "began": at("09:50"), "at": at("09:58")}
    aboard = change("a", ("candidate", at("09:00")), version="1.5.0rc8")
    truth = {"stay": stay, "next": None}
    now = numbers(tmp_path, flow(aboard, candidates=[*TRAINS, failed]), truth=truth)
    assert now["main"][2] == f"Every change that got in is on your Macs. {line}"
    later = numbers(tmp_path, flow(aboard, candidates=[*TRAINS, failed, passed]), truth=truth)
    assert "failed" not in str(later)


@pytest.mark.parametrize(
    ("mini", "line"),
    [("1.5.0rc8", ""), ("1.5.0rc6", " Mini gets the last good one with its next update.")],
)
def test_a_mac_behind_a_version_that_failed_gets_the_last_good_one(tmp_path, mini, line):
    failed = {"version": "1.5.0rc9", "state": "rejected", "began": at("09:45"), "at": at("09:55"), "holds": []}
    aboard = change("a", ("candidate", at("09:00")), version="1.5.0rc8")
    runs = [
        {"name": name, "version": version, "channel": "dev"} for name, version in (("Pro", "1.5.0rc8"), ("Mini", mini))
    ]
    said = numbers(tmp_path, flow(aboard, candidates=[*TRAINS, failed]), today={"macs": runs, "stable": None})
    assert said["candidate"][2] == f"In the last 24 hours.{line} {TEST_VERSIONS}"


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
        known | {"state": "published", "published": at("08:50")},
        known | {"state": "rejected", "published": at("08:50"), "at": at("09:15")},
        known | {"state": "accepted", "published": at("08:50"), "at": at("09:15")},
    ]
    steps = "out = [4, 5].map((index) => seven.momentWords(item('a'), flow, index));"
    told = [run(tmp_path, steps, flow(aboard, candidates=[one])) for one in trains]
    assert [waits for waits, _ in told] == [
        "08:10. It is in a test version that is still being made.",
        "08:10. It is in the test version of 08:50, which is still being tested.",
        "08:10. It is in the test version of 08:50, which failed its tests; it goes into the next one.",
        "08:10. It gets into the program and waits for the next test version.",
    ]
    assert told[3][1] == "09:15. The test version of 08:50 passed its tests: it can be used on your Macs."


def test_the_whole_way_names_its_longest_part_or_what_is_still_before_it(tmp_path):
    steps = "out = ['moved', 'idea'].map((key) => seven.wholeWords(item(key), flow));"
    assert run(tmp_path, steps) == [
        "3 h 10 min from the first work to your Macs.",
        "Once somebody begins, it is usually in a test version after about 3 h 5 min.",
    ]


def test_while_the_past_plays_the_last_step_is_told(tmp_path):
    steps = """out = ["08:50", "09:05", "10:00"].map((clock) => {
  const event = seven.lastEvent(flow, Date.parse(`2026-01-15T${clock}:00Z`));
  return event && seven.eventWords(event, flow.now);
});"""
    assert run(tmp_path, steps) == [
        '08:30. "The tray loses its icon" is being tested.',
        '09:00. "Change moved" goes into a test version.',
        '09:40. "Change moved" is out for everybody.',
    ]


def test_a_change_is_called_what_a_person_calls_it(tmp_path):
    told = change("a", ("checks", at("09:00")), title="fix(web): guard the loader", says="Pages open again")
    steps = "out = [seven.nameOf(flow.items[0]), seven.nameOf(flow.items[1])];"
    assert run(tmp_path, steps, flow(told, BUG)) == ["Pages open again", "The tray loses its icon"]
