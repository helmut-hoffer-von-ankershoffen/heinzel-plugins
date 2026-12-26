"""The first sentence of every tab: one judgement, what is wrong first, and what got worse on a good day."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from view_harness import VIEW, run_view_script

from heinzel_sm import _first
from heinzel_sm._first import Known, sentence, spoken
from heinzel_sm._flow_page import FlowDocument, document
from heinzel_sm._models import Need, Problem, Waiting
from heinzel_sm._pulls import Main

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
GREEN = Main(state="green", before="green")


def ago(hours: float) -> str:
    return (NOW - timedelta(hours=hours)).isoformat()


def train(number, state="accepted", ended=1.0, took=1.0, holds=()):
    row = {"version": f"1.5.0rc{number}", "state": state, "began": ago(ended + took), "at": ago(ended)}
    return row | {"published": ago(ended + took / 2), "holds": list(holds)}


def change(key, station, since=1.0):
    return {"key": key, "title": f"Change {key}", "station": station, "since": ago(since)} | {
        "trail": [{"station": station, "at": ago(since)}]
    }


def flow(*items, trains=(), waiting=0, **more) -> FlowDocument:
    names = ("asked", "building", "review", "checks", "queue", "main", "candidate", "released")
    stations = [{"id": name, "title": name, "count": waiting if name == "main" else 0} for name in names]
    data = {"format": 1, "as_of": ago(0), "since": ago(24), "stations": stations, "items": list(items)}
    found = document(data | {"candidates": list(trains)} | more)
    assert found is not None
    return found


def known(day=None, *, week=None, merged=9, waits=2, **more) -> Known:
    """A day on which all is well, but for what a test says; `left`: of what waits, left for days."""
    day = day or flow(trains=[train(1)])
    waiting = Waiting(all=waits, needs=0, left=more.pop("left", 0))
    spans = {"day": day} | ({"week": week} if week else {})
    done = {"day": more.pop("done", 7), "week": 55}
    return Known(day, spans, {"day": merged, "week": 60}, done, waiting, **{"main": GREEN} | more)


def measures(**figures):
    units = {"first_try_green": "share", "candidates_per_hour": "per hour", "lead_time": "min"}
    return {
        name: {"now": now, "before": before, "unit": units.get(name, "bugs")} for name, (now, before) in figures.items()
    }


# How it goes


def test_a_good_time_says_so_with_what_came_to_the_macs_and_whose_turn_it_is():
    day, week = (sentence(span, known()) for span in ("day", "week"))
    assert (day.mood, day.lead, day.but, day.rest) == (
        "good",
        "Today goes well.",
        "",
        "7 changes came to your Macs. You need do nothing.",
    )
    assert (week.lead, week.rest) == ("This week went well.", "55 changes came to your Macs. You need do nothing.")


@pytest.mark.parametrize(
    ("facts", "mood", "lead"),
    [
        (known(main=Main(state="red")), "bad", "Stuck."),
        (known(main=Main(state="running", before="red")), "bad", "Stuck."),
        (known(main=Main(state="running")), "unknown", "The program is being tested."),
        (known(main=Main(state="unknown")), "unknown", "Nobody can say whether the program passes its tests."),
        (known(merged=0), "bad", "Nothing got in within 24 hours."),
        (
            known(flow(trains=[train(1, "rejected"), train(2, "rejected")])),
            "bad",
            "No test version passed its tests within 24 hours.",
        ),
        (known(needs=[Need(says="gh is signed out on Mini.", how="")]), "mixed", "One thing waits for you."),
        (
            known(main=Main(state="green", held="merge freeze is on")),
            "mixed",
            "Somebody holds everything back.",
        ),
        (
            known(flow(change("a", "checks", 30), trains=[train(1)])),
            "mixed",
            "1 change stands still for more than a day.",
        ),
        (
            known(flow(trains=[train(1, ended=3), train(2, "rejected")])),
            "mixed",
            "The newest test version failed its tests.",
        ),
    ],
)
def test_what_is_wrong_comes_first(facts, mood, lead):
    found = sentence("day", facts)
    assert (found.mood, found.lead) == (mood, lead)


def test_nothing_waits_for_a_reader_whose_turn_it_is():
    found = sentence("day", known(needs=[Need(says="gh is signed out on Mini.", how="")]))
    assert found.rest == "gh is signed out on Mini. 7 changes came to your Macs."


def test_what_the_picture_calls_stuck_and_nobody_is_on_is_named_first():
    stuck = {"stuck": "nobody has put it into the merge queue"}
    left = change("left", "building") | {"is_left": True}
    items = [change("a", "review") | stuck, change("b", "checks") | stuck, change("c", "asked") | stuck, left]
    busy = {"key": "x", "kind": "agent", "title": "Builder", "state": "busy", "doing": "b", "since": None}
    trains = [train(1)]
    both = sentence("day", known(flow(*items, trains=trains)))
    assert (both.mood, both.lead) == ("mixed", "2 changes are stuck and nobody is on them.")
    one = sentence("day", known(flow(*items, trains=trains, workers=[busy])))
    assert one.lead == "1 change is stuck and nobody is on it."
    assert sentence("day", known(flow(*items[1:], trains=trains, workers=[busy]))).mood == "good"


def test_what_is_stuck_says_since_when_who_mends_it_and_what_waits():
    red = Main(state="red", since=NOW - timedelta(hours=1), repair="agent")
    stuck = sentence("day", known(flow(trains=[train(1)]), main=red))
    assert (stuck.lead, stuck.what, stuck.since) == ("Stuck.", "hz does not pass its own tests.", red.since)
    assert (stuck.mends, stuck.is_alone) == ("An agent is on it.", False)
    assert stuck.rest == (
        "Until it is mended, the 2 changes being tested cannot get in and no new test version begins. "
        "You need do nothing."
    )  # no number of the day beside it
    assert spoken(stuck) == "Stuck: hz does not pass its own tests."
    assert _first.lines(stuck)[:2] == ["An agent is on it.", "When it is mended is not known yet."]
    assert sentence("day", known(main=red, waits=0)).rest.startswith("Until it is mended, no new test version begins.")


@pytest.mark.parametrize(
    ("facts", "when"),
    [
        ({"repair": "agent"}, "When it is mended is not known yet."),
        ({"repair": "tested"}, "When it is mended is not known yet."),
        ({"repair": "nobody"}, ""),  # that nobody is on it says enough
        ({"repair": "in", "due": NOW + timedelta(minutes=9)}, ""),  # then there is a time
    ],
)
def test_one_time_says_when_to_look_again_or_that_nobody_knows_it(facts, when):
    found = sentence("day", known(main=Main(state="red", **facts)))
    assert (found.when, found.due) == (when, facts.get("due"))


@pytest.mark.parametrize(
    ("repair", "said", "is_alone"),
    [
        ("nobody", "Nobody is on it.", True),
        ("tested", "There is a repair, it is being tested.", False),
        ("failing", "There is a repair, but it does not pass its tests yet.", False),
        ("in", "A repair got in, its tests run.", False),
        ("unknown", "Nobody can say whether somebody is on it.", False),
    ],
)
def test_only_what_sm_knows_is_said_of_a_repair(repair, said, is_alone):
    found = sentence("day", known(main=Main(state="red", repair=repair)))
    assert (found.mends, found.is_alone) == (said, is_alone)


def test_a_test_version_that_was_begun_before_does_not_wait():
    made = flow(trains=[train(1), train(2, "building", ended=0)])
    found = sentence("day", known(made, main=Main(state="red"), waits=1))
    assert found.rest == "Until it is mended, the one change being tested cannot get in. You need do nothing."


def test_a_quiet_night_is_no_fault():
    assert sentence("day", known(merged=0, waits=0)).mood == "good"  # nothing got in, and nothing waits


def test_what_was_left_for_days_is_no_alarm():
    old = flow(change("a", "checks", 300), change("b", "review", 2), trains=[train(1)])
    assert sentence("day", known(old, left=1)).mood == "good"
    assert sentence("day", known(old)).mood == "mixed"


def test_a_fault_of_yesterday_colours_only_the_week():
    failed = train(1, "rejected", ended=30)
    week = flow(trains=[failed])
    found = known(flow(trains=[train(2)]), week=week)
    assert sentence("day", found).mood == "good"
    assert sentence("week", found).mood == "bad"


def test_a_time_nobody_recorded_is_not_called_good():
    found = sentence("day", Known(flow(), {"day": flow()}, {"day": None}, {"day": None}))
    assert (found.mood, found.lead) == ("unknown", "Nobody can say yet how it goes.")


# What got worse all the same


def test_a_good_day_names_the_two_things_that_got_worse_the_most():
    figures = measures(
        lead_time=(145, 108), first_try_green=(0.7, 0.78), bugs_found_by_owner=(12, 3.3), candidates_per_hour=(0.7, 0.3)
    )
    found = sentence("day", known(flow(trains=[train(1)], measures=figures)))
    assert found.mood == "good"
    assert spoken(found) == "Today goes well, but slower than in the days before, and more bugs were found."
    week = known(week=flow(trains=[train(1)], measures=measures(bugs_open=(9, 4))))
    assert spoken(sentence("week", week)) == "This week went well, but more bugs are open than a week ago."


@pytest.mark.parametrize(
    "figures",
    [
        {},
        {"lead_time": (100, 108), "bugs_open": (4, 9), "candidates_per_hour": (0.6, 0.3)},  # all better
        {"lead_time": (108, 100), "first_try_green": (0.77, 0.78)},  # worse, but by less than a tenth
        {"lead_time": (None, 100), "bugs_open": (9, None)},
    ],
)
def test_without_anything_worse_there_is_no_but(figures):
    found = sentence("day", known(flow(trains=[train(1)], measures=measures(**figures))))
    assert found.but == ""
    assert "but" not in spoken(found)


def test_one_bug_after_none_is_worse_and_a_stop_is_too():
    figures = measures(bugs_found_by_owner=(1, 0), candidates_per_hour=(0, 0.5))
    assert sentence("day", known(flow(trains=[train(1)], measures=figures))).but == (
        "with fewer test versions than in the days before, and more bugs were found"
    )


def test_a_time_that_is_not_good_has_no_but():
    figures = measures(lead_time=(300, 100))
    found = sentence("day", known(flow(trains=[train(1, "rejected")], measures=figures)))
    assert (found.mood, found.but) == ("bad", "")


# What comes next


def test_the_next_test_version_is_due_after_the_usual_time():
    done = [train(index, ended=index * 3, took=1) for index in (1, 2, 3)]
    made = train(9, "building", ended=0, took=0.5, holds=["a", "b"])
    coming = _first.coming(known(flow(trains=[made, *done])))
    assert coming is not None
    assert (coming.version, coming.changes) == ("1.5.0rc9", 2)
    assert coming.due == NOW + timedelta(minutes=30)
    few = _first.coming(known(flow(trains=[made, *done[:2]])))
    assert few is not None
    assert few.due is None  # two are no rule


def test_what_waits_for_a_version_nobody_began_has_no_time():
    waiting = _first.coming(known(flow(trains=[train(1)], waiting=5)))
    assert waiting is not None
    assert (waiting.version, waiting.began, waiting.due, waiting.changes) == ("", None, None, 5)
    assert _first.coming(known(flow(trains=[train(1)]))) is None


def test_only_what_a_person_must_do_needs_the_owner():
    gone = Problem(kind="signed-out", message="gh is signed out on Mini.", fix="Sign in on Mini.")
    busy = Problem(kind="busy", message="sm is busy.", fix="It is tried again at the next refresh.")
    needs = _first.needs([gone, busy, None, gone])
    assert [(need.says, need.how) for need in needs] == [("gh is signed out on Mini.", "Sign in on Mini.")]


# In the view


def words(tmp_path, truth, chosen="day"):
    source = f"""
process.env.TZ = "UTC";
const {{firstWords}} = await import({json.dumps((VIEW.parent / "first.js").as_uri())});
console.log(JSON.stringify(firstWords({json.dumps(truth)}, {json.dumps(chosen)}, Date.parse("{NOW.isoformat()}"))));
"""
    found = json.loads(run_view_script(tmp_path, source))
    return found["mood"], " ".join(
        filter(None, (found["lead"] + found["but"], found["mends"], found["when"], found["rest"]))
    )


def test_the_view_says_the_judgement_since_when_and_what_comes(tmp_path):
    good = {"mood": "good", "lead": "Today goes well.", "rest": "9 changes got in.", "since": None}
    worse = good | {"mood": "good", "lead": "This week went well.", "but": "slower than in the week before"}
    bad = good | {"mood": "bad", "lead": "Nothing gets in.", "since": ago(3), "but": ""}
    due = {"began": ago(0.5), "due": ago(-0.5)}
    assert words(tmp_path, {"first": {"day": good | {"but": ""}}, "next": due}) == (
        "good",
        "Today goes well. 9 changes got in. Next: a test version, about 10:30.",
    )
    both = {"first": {"day": bad, "week": worse}, "next": None}
    assert words(tmp_path, both, "week") == (
        "good",
        "This week went well, but slower than in the week before. 9 changes got in.",
    )
    assert words(tmp_path, both) == ("bad", "Nothing gets in since 07:00. 9 changes got in.")
    stuck = bad | {"lead": "Stuck.", "what": "hz does not pass its own tests.", "mends": "Nobody is on it.", "rest": ""}
    assert words(tmp_path, {"first": {"day": stuck | {"is_alone": True}}, "next": due}) == (
        "bad",
        (
            "Stuck since 07:00: hz does not pass its own tests. Nobody is on it. "
            "The test version that was begun before still comes, about 10:30."
        ),
    )
    helped = stuck | {"mends": "An agent is on it.", "helped": ago(2.5), "when": "When it is mended is not known yet."}
    assert words(tmp_path, {"first": {"day": helped}, "next": None})[1].endswith(
        "An agent is on it since 07:30. When it is mended is not known yet."
    )
    again = stuck | {"mends": "A repair got in, its tests run.", "due": ago(-0.25)}
    told = words(tmp_path, {"first": {"day": again}, "next": None})[1]
    assert told.endswith("A repair got in, its tests run. Its tests should be through about 10:15.")
    late = words(tmp_path, {"first": {"day": again | {"due": ago(0.1)}}, "next": None})[1]
    assert late.endswith("Its tests take longer than usual.")  # never a time that is over
    old = stuck | {"since": "2026-01-02T07:00:00Z"}
    assert words(tmp_path, {"first": {"day": old}, "next": None})[1].startswith("Stuck since 2 January: hz")
    assert words(tmp_path, {"first": {"day": stuck}, "next": {"began": None}})[1].endswith("Nobody is on it.")


@pytest.mark.parametrize(
    ("coming", "said"),
    [
        ({"began": None, "due": None}, "Next: a test version, nobody has begun it yet."),
        ({"began": ago(1), "due": ago(0.2)}, "Next: a test version, later than planned."),
        ({"began": ago(1), "due": None}, "Next: a test version, being made for 60 min."),
    ],
)
def test_what_comes_has_a_time_only_where_somebody_can_know_it(tmp_path, coming, said):
    assert words(tmp_path, {"first": {}, "next": coming}) == ("unknown", f"Nobody can say yet how it goes. {said}")


def test_slower_is_said_only_when_no_way_to_the_macs_got_faster():
    slow = measures(lead_time=(164, 88)) | measures(bugs_found_by_owner=(11, 3))
    split = {"ask_to_candidate": {"now": 780, "before": 827, "unit": "min"}}  # the page calls that faster
    both = {"ask_to_candidate": {"now": 820, "before": 827, "unit": "min"}}  # and that the same
    one, all_of_it = (sentence("day", known(flow(trains=[train(1)], measures=slow | more))) for more in (split, both))
    assert one.but == "a begun change takes longer than in the days before, and more bugs were found"
    assert all_of_it.but == "slower than in the days before, and more bugs were found"
    assert _first.lines(one)[:2] == [
        "But a begun change takes longer than in the days before.",
        "And more bugs were found.",
    ]


@pytest.mark.parametrize("name", ["bugs_found_by_owner", "candidates_per_hour"])
def test_what_the_page_prints_alike_did_not_get_worse(name):
    now, before = {"bugs_found_by_owner": (3, 2.6), "candidates_per_hour": (0.26, 0.34)}[name]
    assert sentence("day", known(flow(trains=[train(1)], measures=measures(**{name: (now, before)})))).but == ""


def test_a_version_that_failed_is_named_with_what_the_macs_do():
    day = flow(trains=[train(1, ended=3), train(2, "rejected")])
    assert sentence("day", known(day, stay="1.5.0rc1")).rest.startswith("Your Macs stay on the one before.")
    assert sentence("day", known(day)).rest.startswith("What it held goes into the next one.")
