"""The first answers of the Flow page: how the day goes and why, what needs the owner, what comes, what is finished."""

import json
import runpy
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from view_harness import VIEW, run_view_script

from heinzel_sm import _today
from heinzel_sm._flow_page import FlowDocument, document
from heinzel_sm._flow_past import FlowHistory
from heinzel_sm._models import ChannelNow, Problem, Truth, Waiting
from heinzel_sm._performance import PerformanceHost
from heinzel_sm._pulls import Main

pytestmark = pytest.mark.unit
MADE_UP = runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "flow_fixture.py"))
NOW = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
GREEN = Main(state="green", before="green")


def at(clock, day=15):
    return f"2026-01-{day:02d}T{clock}:00Z"


def train(number, state="accepted", ended="09:00", began="08:00", holds=()):
    known = {"published": at("08:30")} if state != "building" else {}
    return {
        "version": f"1.5.0rc{number}",
        "state": state,
        "began": at(began),
        "at": at(ended),
        "holds": list(holds),
    } | known


def change(key, station, since="09:00", **more):
    trail = [{"station": "building", "at": at("07:00")}, {"station": station, "at": at(since)}]
    row = {"key": key, "title": f"Change {key}", "kind": "bug", "repo": "core", "station": station, "since": at(since)}
    return row | {"trail": trail} | more


def flow(*items, trains=(), left=9, **more) -> FlowDocument:
    names = ("asked", "building", "review", "checks", "queue", "main", "candidate", "released")
    data = {
        "format": 1,
        "as_of": at("10:00"),
        "since": at("10:00", 14),
        "stations": [
            {"id": name, "title": name, "count": sum(item["station"] == name for item in items), "median_minutes": 10}
            | {"left": left}
            for name in names
        ],
        "items": list(items),
        "candidates": list(trains),
    }
    found = document(data | more)
    assert found is not None
    return found


def past(*left: int | None) -> FlowHistory:
    """The history with what got in on each day; the last one is the day that runs now."""
    first = NOW - timedelta(days=len(left) - 1)
    slots = [
        {"since": first + timedelta(days=index - 1), "until": first + timedelta(days=index)}
        for index in range(len(left))
    ]
    stays = {"counts": [0.0] * len(left), "minutes": [1.0] * len(left), "left": list(left)}
    return FlowHistory.model_validate({"days": {"slots": slots, "stations": {"queue": stays}}})


def day(document, *, got_in: int | None = 9, waits=2, main=GREEN, history=None):
    truth = Truth(merged_day=got_in, waiting=Waiting(all=waits, needs=0))
    found = _today.build(document, truth, _today.Known(main=main, history=history))
    return found.mood, found.says, f"{found.why} {found.but}".strip()


# How the day goes


def test_a_good_day_says_what_went_well_and_counts_against_a_usual_one():
    document = flow(trains=[train(1), train(2, ended="09:30")], left=12)
    assert day(document, got_in=12, history=past(8, 9, 10, 8, 9, 7, 30, 12)) == (
        "good",
        "Today goes well.",
        (
            "All 2 new test versions passed their tests. "
            "12 changes got into the program within 24 hours, more than on a usual day."
        ),
    )
    assert day(flow(trains=[train(1)], left=9), history=past(8, 9, 10, 8, 9, 7, 30, 9))[2] == (
        "The new test version passed its tests. "
        "9 changes got into the program within 24 hours, as many as on a usual day."
    )


def test_a_usual_day_needs_seven_days_on_record():
    said = day(flow(trains=[train(1)]), history=past(None, 9, 10, 8, 9, 7, 30, 12))[2]
    assert "usual day" not in said
    assert "usual day" not in day(flow(trains=[train(1)]))[2]


@pytest.mark.parametrize(
    ("document", "more", "why"),
    [
        (flow(trains=[train(1)]), {"main": Main(state="red")}, "The program does not pass its tests, and nothing"),
        (
            flow(trains=[train(1)]),
            {"main": Main(state="running", before="red")},
            "The program does not pass its tests, and nothing",
        ),
        (flow(trains=[train(1, "rejected"), train(2, "rejected")]), {}, "None of the 2 new test versions passed"),
        (flow(trains=[train(1, "rejected")]), {}, "The new test version failed its tests."),
        (flow(trains=[train(1)]), {"got_in": 0}, "Nothing got into the program within 24 hours, though 2 wait."),
    ],
)
def test_a_bad_day_says_first_what_is_wrong(document, more, why):
    mood, says, told = day(document, **more)
    assert (mood, says) == ("bad", "Today goes badly.")
    assert told.startswith(why)


def test_what_goes_worse_on_a_good_day_stands_apart():
    measures = {"lead_time": {"now": 145, "before": 108, "unit": "min"}}
    truth = Truth(merged_day=9, waiting=Waiting(all=2, needs=0))
    found = _today.build(flow(trains=[train(1)], measures=measures), truth, _today.Known(main=GREEN))
    assert "longer" not in found.why
    assert found.but == "But a change takes longer until it can be installed: 2 h 25 min instead of 1 h 48 min."


def test_a_day_on_which_nothing_can_get_in_says_so_once():
    told = day(flow(trains=[train(1)]), main=Main(state="red", held="merge freeze is on"))[2]
    assert told.count("nothing gets in") == 1
    assert "Nothing gets in" not in told


def test_a_mixed_day_says_both_sides():
    trains = [train(1), train(2, "rejected", ended="09:40")]
    assert day(flow(trains=trains)) == (
        "mixed",
        "Today is mixed.",
        (
            "The newest test version failed its tests. 1 of 2 new test versions passed their tests. "
            "9 changes got into the program within 24 hours."
        ),
    )
    held = day(flow(trains=[train(1)]), main=Main(state="green", held="merge freeze is on"))
    assert held[2].startswith("Nothing gets in now, somebody holds it.")
    few = day(flow(trains=[train(1)], left=2), got_in=2, history=past(8, 9, 10, 8, 9, 7, 30, 2))
    assert few[0] == "mixed"
    assert few[2].startswith("Only 2 changes got into the program within 24 hours, fewer than on a usual day.")


@pytest.mark.parametrize(
    ("now", "before", "mood", "says"),
    [
        (145, 108, "good", "But a change takes longer until it can be installed: 2 h 25 min instead of 1 h 48 min."),
        (300, 100, "mixed", "A change takes longer until it can be installed: 5 h instead of 1 h 40 min."),
        (50, 100, "good", "A change can be installed sooner: after 50 min instead of 1 h 40 min."),
        (100, 104, "good", None),
    ],
)
def test_slower_than_before_is_said_and_much_slower_makes_the_day_mixed(now, before, mood, says):
    measures = {"lead_time": {"now": now, "before": before, "unit": "min"}}
    found = day(flow(trains=[train(1)], measures=measures))
    assert found[0] == mood
    assert says in found[2] if says else "install" not in found[2]


def test_a_day_nobody_recorded_is_not_called_good():
    assert day(flow(), got_in=None) == ("unknown", "Nobody can say yet how today goes.", "")
    old = train(1) | {"at": at("09:00", 13), "began": at("08:00", 13)}
    assert day(flow(trains=[old]), got_in=None)[0] == "unknown"


def test_only_what_a_person_must_do_needs_the_owner():
    gone = Problem(kind="signed-out", message="gh is signed out on Mini.", fix="Sign in on Mini.")
    busy = Problem(kind="busy", message="sm is busy.", fix="It is tried again at the next refresh.")
    needs = _today.build(flow(), Truth(), _today.Known(problems=[gone, busy, None, gone])).needs
    assert [(need.says, need.how) for need in needs] == [("gh is signed out on Mini.", "Sign in on Mini.")]


# The cards


def run(tmp_path, steps, document, **more):
    """Run steps in Node with the page; `out` is what they set. The reader's clock stands at UTC."""
    hosts = more.pop("macs", [])
    channels = [ChannelNow(name="Stable", version="1.4.2", age="9 d 5 h")]
    truth = Truth(waiting=more.pop("waiting", None))
    today = _today.build(document, truth, _today.Known(macs=hosts, channels=channels, **more))
    page = {
        name: one.model_dump(mode="json") for name, one in {"flow": document, "truth": truth, "today": today}.items()
    }
    source = f"""
process.env.TZ = "UTC";
const today = await import({json.dumps((VIEW.parent / "flow" / "today.js").as_uri())});
const view = await import({json.dumps((VIEW.parent / "flow" / "flow.js").as_uri())});
const page = {json.dumps(page)}, now = Date.parse(page.flow.as_of);
let out;
{steps}
console.log(JSON.stringify(out));
"""
    return json.loads(run_view_script(tmp_path, source))


def test_the_work_shows_what_you_asked_for_first_and_leaves_out_what_got_in(tmp_path):
    items = [
        change("a", "checks", "09:30", stuck="a test failed: Lint"),
        change("b", "building", asked_by="owner"),
        change("c", "main"),
        change("d", "asked"),
    ]
    found = run(tmp_path, "out = today.working(page.flow);", flow(*items))
    assert found["count"] == 2
    assert [(row["title"], row["note"]) for row in found["rows"]] == [
        ("Change b", "being built for 60 min"),
        ("Change a", "needs somebody: a test failed: Lint"),
    ]


def test_needs_you_says_when_nothing_does_and_whose_turn_it_is(tmp_path):
    steps = "const {rows, says, note} = today.yours(page); out = [rows.map((row) => row.says), says, note];"
    assert run(tmp_path, steps, flow(), waiting=Waiting(all=4, needs=3)) == [
        [],
        "Nothing here waits for you.",
        "The 3 changes that need somebody need the one who builds them, not you.",
    ]
    gone = Problem(kind="signed-out", message="gh is signed out on Mini.", fix="Sign in on Mini.")
    assert run(tmp_path, steps, flow(), problems=[gone]) == [["gh is signed out on Mini."], "", ""]


def mac(name, version, channel="dev"):
    return PerformanceHost(host=name, version=version, channel=channel, sampled_at=NOW)


def test_what_comes_names_the_next_version_each_mac_and_the_stable_one(tmp_path):
    steps = "out = today.coming(page, now).map((row) => [row.title, row.note]);"
    passed = [train(index, ended="08:43", began=f"08:0{index}") for index in (1, 2, 3)]
    made = train(4, "published", ended="09:50", began="09:30", holds=["a", "b"])
    items = [change("a", "candidate"), change("b", "candidate"), change("c", "main")]
    macs = [mac("mini", "1.5.0rc3"), mac("pro", "1.5.0rc3"), mac("air", "1.5.0rc1"), mac("old", "1.4.2", "stable")]
    assert run(tmp_path, steps, flow(*items, trains=[*passed, made]), macs=macs) == [
        [
            "RC4 comes next, with 2 changes",
            'It is being tested for 90 min and is usually ready about 10:11. In it: "Change a" and "Change b".',
        ],
        ["Mini and Pro have RC3", "That is the newest test version."],
        ["Air has RC1", "RC3 is ready and comes with its next update."],
        ["Old has 1.4.2", "That is the newest stable version."],
        [
            "2 changes wait for the next stable version",
            "Nobody has set a day for it. The one of now, 1.4.2, is 9 days old.",
        ],
    ]
    assert run(tmp_path, steps, flow(change("c", "main"), trains=passed))[0] == [
        "1 change waits for the next test version",
        'Nobody has begun it yet; from then on it usually takes 41 min. In it: "Change c".',
    ]
    many = [change(name, "main") for name in "cdef"]
    assert run(tmp_path, steps, flow(*many, trains=passed))[0][1].endswith('In it: "Change c", "Change d" and 2 more.')
    assert run(tmp_path, steps, flow(trains=passed[:1])) == [["Every change that got in is in a test version", ""]]


def test_finished_is_what_can_be_used_and_only_since_the_last_look(tmp_path):
    items = [
        change("a", "candidate", "08:20", version="1.5.0rc1"),
        change("b", "candidate", "09:20", version="1.5.0rc2"),
        change("c", "candidate", "09:40", version="1.5.0rc3"),
        change("d", "released", "09:30"),
        change("e", "main", "09:50"),
    ]
    trains = [train(1), train(2, ended="09:45"), train(3, "rejected", ended="09:50")]
    steps = """
const since = (clock) => today.finished(page.flow, Date.parse(`2026-01-15T${clock}:00Z`)).rows
  .map((row) => [row.title, row.note]);
out = [since("07:00"), since("09:25")];"""
    every, late = run(tmp_path, steps, flow(*items, trains=trains))
    assert every == [
        ["Change d", "30 min ago"],
        ["Change b", "in RC2, 40 min ago"],
        ["Change a", "in RC1, 1 h 40 min ago"],
    ]
    assert late == [["Change d", "30 min ago"]]


def test_a_short_break_is_the_same_look(tmp_path):
    steps = """
const ago = (minutes) => now - minutes * 60000;
out = [[ago(180), ago(900)], [ago(5), ago(180)], [ago(5)], []].map((looks) => {
  const found = view.lastLook(looks, now);
  return found === null || found === undefined ? null : Math.round((now - found) / 60000);
});"""
    assert run(tmp_path, steps, flow()) == [180, 180, None, None]


# About these numbers


def test_about_says_at_most_four_lines_in_one_order(tmp_path):
    source = f"""
const {{linesOf}} = await import({json.dumps((VIEW.parent / "about.js").as_uri())});
const about = {{missing: "4", worked: "3", counted: "2", source: "1", more: "never"}};
console.log(JSON.stringify([linesOf(about), linesOf({{counted: "2", missing: ""}}), linesOf(null)]));
"""
    assert json.loads(run_view_script(tmp_path, source)) == [
        [["From", "1"], ["Counted", "2"], ["How", "3"], ["Missing", "4"]],
        [["Counted", "2"]],
        [],
    ]


def test_what_is_behind_each_mark_names_its_source_and_when_it_was_read(tmp_path):
    steps = """
const {measures} = await import(VIEWS + "/flow/model.js");
out = [...Object.values(today.abouts(page, now)), ...measures(page.flow).map((row) => row.about)];"""
    figures = {name: {"now": 1, "before": 1, "unit": unit} for name, unit in MEASURED.items()}
    steps = steps.replace("VIEWS", json.dumps(VIEW.parent.as_uri()))
    found = run(tmp_path, steps, flow(measures=figures), macs=[mac("mini", "1.5.0rc1")])
    assert len(found) == 5 + len(MEASURED)
    for about in found:
        assert set(about) <= {"source", "counted", "worked", "missing"}
        assert about["source"]
        assert all(len(line) < 260 for line in about.values())
    assert "today at 10:00" in found[0]["source"]


MEASURED = {
    "lead_time": "min",
    "ask_to_candidate": "min",
    "candidates_per_hour": "per hour",
    "first_try_green": "share",
    "bugs_open": "bugs",
    "bugs_found_by_owner": "bugs",
    "agents_busy": "agents",
    "vms_busy": "VMs",
}
