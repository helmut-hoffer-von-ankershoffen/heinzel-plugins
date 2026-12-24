"""The Releases page as data: two sources joined by version, and nothing guessed."""

import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from heinzel_sm import _trains
from heinzel_sm._flow_page import FlowDocument
from heinzel_sm._models import Candidate, ChannelNow, Page, PageRow, Problem, Releases, Stage

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)
READ = NOW - timedelta(minutes=2)
FLOW = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "flow.json").read_text())


def flow(*candidates):
    data = copy.deepcopy(FLOW)
    data["candidates"] = list(candidates)
    return FlowDocument.model_validate(data)


def cut(version, state, **more):
    return {"version": version, "state": state, "at": "2026-01-15T09:30:00Z", "holds": []} | more


def trains(known=None, expected=None, **value):
    return _trains.trains(Releases.model_validate({"read_at": READ} | value), known, expected)


def test_the_flow_gives_the_times_of_a_train():
    building, testing, passed = trains(
        flow(
            cut("1.5.0rc7", "accepted", began="2026-01-15T08:00:00Z", published="2026-01-15T08:20:00Z", holds=["a"]),
            cut("1.5.0rc9", "building"),
            cut("1.5.0rc8", "published", began="2026-01-15T09:00:00Z"),
        )
    )
    assert [one.version for one in (building, testing, passed)] == ["1.5.0rc9", "1.5.0rc8", "1.5.0rc7"]
    half_past = NOW.replace(hour=9, minute=30)
    assert (building.state, building.began, building.published, building.at) == ("building", half_past, None, None)
    assert (testing.state, testing.published, testing.at) == ("testing", half_past, None)
    assert (passed.state, passed.at, passed.changes) == ("accepted", half_past, 1)
    assert building.changes is None  # an empty list says nothing about what it holds


def test_sm_adds_the_step_and_when_it_ends():
    said = Candidate(version="1.5.0rc9", stage="tagged", elapsed_minutes=12, next_stage="published", eta_minutes=20)
    [joined] = trains(flow(cut("1.5.0rc9", "building", began="2026-01-15T09:40:00Z")), candidates=[said])
    assert (joined.stage, joined.next_stage, joined.expected) == ("tagged", "published", READ + timedelta(minutes=20))
    assert joined.began == NOW.replace(hour=9, minute=40)  # the flow's time counts
    [alone] = trains(candidates=[said])
    assert (alone.state, alone.began, alone.changes) == ("building", READ - timedelta(minutes=12), None)


def test_a_time_counts_from_what_sm_says_it_counts_from():
    created = Candidate(version="1.5.0rc9", stage="tail running", elapsed_minutes=9, elapsed_from="release creation")
    [one] = trains(candidates=[created])
    assert (one.state, one.began, one.published) == ("testing", None, READ - timedelta(minutes=9))
    [untimed] = trains(candidates=[Candidate(version="1.5.0rc9", stage="cut")])
    assert (untimed.began, untimed.expected) == (None, None)


def test_the_flow_decides_when_the_two_disagree():
    old = Candidate(version="1.5.0rc9", stage="tail running", elapsed_minutes=9, eta_minutes=4)
    [one] = trains(flow(cut("1.5.0rc9", "rejected")), candidates=[old])
    assert (one.state, one.stage, one.expected) == ("rejected", "", None)


def test_a_release_in_flight_is_a_train_of_its_own_with_what_blocks_it():
    stage = Stage(name="candidate CI", result="", start="2026-01-15T08:20:00Z")
    due = NOW + timedelta(minutes=14)
    facts = {"active": True, "version": "1.4.3", "newest": "1.4.3", "phase": "candidate CI", "stages": [stage]}
    release, _ = trains(flow(cut("1.4.3rc9", "accepted")), due, **facts, blockers=["Lint failed"])
    assert (release.version, release.is_release, release.state) == ("1.4.3", True, "building")
    assert (release.began, release.expected) == (NOW.replace(hour=8, minute=20), due)
    assert release.blockers == ["Lint failed"]


def test_versions_stand_in_the_order_of_their_numbers():
    names = ["1.5.0rc9", "1.10.0rc1", "1.5.0", "1.5.0rc10", "1.4.12"]
    assert sorted(names, key=_trains.order, reverse=True) == ["1.10.0rc1", "1.5.0", "1.5.0rc10", "1.5.0rc9", "1.4.12"]


def test_an_older_sm_names_the_accepted_candidate_and_the_release():
    value = Releases(accepted_rc="1.5.0rc7", live="1.4.2")
    assert _trains.channels(value) == [
        ChannelNow(name="Dev", version="1.5.0rc7"),
        ChannelNow(name="Stable", version="1.4.2"),
    ]
    assert _trains.channels(Releases()) == []


def test_the_page_says_how_old_it_is_and_shows_nothing_while_sm_is_silent():
    page, row = Page(title="Releases", headline="x"), PageRow(label="Core release", value="1.4.3", eta=NOW)
    value = Releases(read_at=NOW - timedelta(minutes=50), active=True, version="1.4.3", phase="merge", live="1.4.2")
    built = _trains.build(value, page, [row], flow(), NOW)
    assert (built.age_minutes, built.is_stale) == (50, True)
    assert built.trains[0].expected == NOW
    assert built.waiting == next(one["count"] for one in FLOW["stations"] if one["id"] == "main")
    silent = value.model_copy(update={"problem": Problem(kind="failed", message="x", fix="")})
    gone = _trains.build(silent, page, [row], None, NOW)
    assert (gone.trains, gone.channels, gone.waiting) == ([], [], None)
