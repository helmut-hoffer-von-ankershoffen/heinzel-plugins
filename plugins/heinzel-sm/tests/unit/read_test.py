"""sm's JSON becomes the three subjects without any GitHub logic of the plugin's own."""

import json
import subprocess
from datetime import UTC, datetime

import pytest
from sm_fakes import FIXTURES, FakeRun

from heinzel_sm._models import SmSettings
from heinzel_sm._present import releases_page
from heinzel_sm._read import _key, main_ci, queue, releases, runners, tails
from heinzel_sm._sm import SmClient

pytestmark = pytest.mark.unit


@pytest.fixture
def client(fake_sm):
    return SmClient(SmSettings(executable=str(fake_sm)), run=FakeRun(), background=False)


def test_releases_show_the_flight_and_the_published_accepted_and_live_versions(client):
    value = releases(client)
    assert value.problem is None
    assert (value.active, value.version, value.phase, value.next) == (True, "1.4.3", "candidate CI", "sm why 1.4.3")
    assert (value.newest, value.published, value.accepted, value.live) == ("1.4.3", "1.4.2", "1.4.1", "1.4.2")
    assert [stage.name for stage in value.stages][:3] == ["candidate CI", "merge", "tag and release"]
    assert value.read_at is not None


def test_releases_show_the_candidate_when_why_has_no_active_release(fake_sm):
    why = json.loads((FIXTURES / "why.json").read_text())
    why["release"] = {"active": False, "version": "1.4.0", "phase": "old CI"}
    run = FakeRun({("why",): (0, json.dumps(why), "")})
    value = releases(SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False))
    page = releases_page(value)
    assert page.headline == "v1.4.3: in flight"
    assert "Release actions" not in {section.title for section in page.sections}


def test_a_newest_published_version_needs_no_older_one(fake_sm):
    run = FakeRun({("why", "1.4.3"): (0, (FIXTURES / "why-1.4.2.json").read_text(), "")})
    value = releases(SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False))
    assert (value.published, value.live) == ("1.4.3", "1.4.3")
    assert ["why", "1.4.2"] not in run.sm_calls()


def test_a_blocker_is_the_next_step_when_sm_names_no_command(fake_sm):
    why = json.loads((FIXTURES / "why.json").read_text())
    why["release"] |= {"next": "", "blockers": ["candidate CI failed: Lint"]}
    run = FakeRun({("why",): (0, json.dumps(why), "")})
    value = releases(SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False))
    assert value.next == "candidate CI failed: Lint"


@pytest.mark.parametrize(
    ("line", "version"),
    [
        ("0.9.99 tail: ACCEPTED", "0.9.99"),
        ("0.9.99rc1 tail: tail running", "0.9.99rc1"),
        ("1.0.0rc2 tail: ACCEPTED, acceptance run 7", "1.0.0rc2"),
        ("0.9.99rc12 tail: tail running", "0.9.99rc12"),
    ],
)
def test_tails_read_finals_and_release_candidates(line, version):
    assert list(tails({"tails": [line]})) == [version]


@pytest.mark.parametrize(
    "line", ["0.9.99rc0 tail: x", "0.9.99rc01 tail: x", "0.9.99RC1 tail: x", "0.9.99.dev1 tail: x", "0.9.99rc tail: x"]
)
def test_tails_refuse_other_spellings(line):
    assert tails({"tails": [line]}) == {}


def test_versions_sort_as_pep_440_does():
    order = ["0.9.98", "0.9.99rc1", "0.9.99rc2", "0.9.99rc10", "0.9.99", "0.9.100rc1", "0.9.100", "1.0.0rc2", "1.0.0"]
    shuffled = [order[i] for i in (5, 2, 8, 0, 6, 3, 1, 7, 4)]
    assert sorted(shuffled, key=_key) == order


def test_tails_read_only_well_formed_lines():
    assert tails({"tails": ["1.2.3 tail: ACCEPTED, acceptance run 1", "garbage", 7, "1.2.4 tail: tail running"]}) == {
        "1.2.3": "ACCEPTED",
        "1.2.4": "tail running",
    }


def test_the_queue_lists_each_pull_request_with_its_state_and_reason(client):
    value = queue(client)
    assert [(item.key, item.state) for item in value.items] == [
        ("2041", "queued"),
        ("plugins #87", "queued"),
        ("sm #12", "needs work"),
    ]
    reasons = {item.key: item.reason for item in value.items}
    assert reasons["2041"].startswith("green checks and unmerged for 22 min")
    assert reasons["sm #12"] == "behind main: update it, then ship the new head"
    assert value.advice == ["no override: main's failing job End-to-end web-3 (ubuntu-24.04) is not infrastructure"]
    assert value.main.state == "red"
    assert value.main.failing == ["End-to-end web-3 (ubuntu-24.04)", "CI OK"]
    assert not value.freeze


FAILED = {"status": "completed", "conclusion": "failure", "run": 9100000201, "head": "fedcba98"}


@pytest.fixture
def client_of(fake_sm):
    """A client of an sm that answers some commands in its own way."""

    def make(answers):
        return SmClient(SmSettings(executable=str(fake_sm)), run=FakeRun(answers), background=False)

    return make


def mending(client_of, *entries, claims=None, state=None):
    """Who mends a red main, when the queue and the taken issues say this."""
    return broken(client_of, *entries, claims=claims, state=state).repair


def broken(client_of, *entries, claims=None, state=None, **more):
    """A red main as the page knows it: `runs` of it, how long one `usual`ly takes, and the `assigned` issues."""
    runs, usual = more.get("runs", [FAILED]), more.get("usual")
    listed = {"eta": {"main_ci_minutes": usual}} if usual else {}
    listed |= {"entries": [{"key": str(n), "status": "queued"} | entry for n, entry in enumerate(entries)]}
    answers = {
        ("why", "main"): (0, json.dumps({"queue_state": "red", "runs": runs}), ""),
        ("queue", "list"): (0, json.dumps(listed), ""),
        ("why",): (0, json.dumps({"queue": state or {}}), ""),
        ("work", "list"): claims if isinstance(claims, tuple) else (0, json.dumps({"rows": claims or []}), ""),
        ("work", "stats", "--by", "worktree"): (0, json.dumps({"assignments": more.get("assigned", [])}), ""),
    }
    return queue(client_of(answers)).main


def taken(**more):
    return {"bead": "demo-a1b", "status": "in_progress", "repo": ["core"], "title": "A test fails", "notes": []} | more


@pytest.mark.parametrize(
    ("claims", "said"),
    [
        ([], "nobody"),
        ([taken()], "nobody"),  # somebody is at work, but not on this
        ([taken(description="Main is red since this morning.")], "agent"),
        ([taken(description="This holds main red.", repo=["sm"])], "nobody"),  # another program has a main of its own
        ([taken(notes=[{"text": "Run 9100000201 fails"}], repo=["sm"])], "agent"),  # it names the very run
        ([taken(notes=[{"text": "since fedcba98765"}])], "agent"),
        ([taken(description="Main is red.", status="open")], "nobody"),  # written down, but nobody has taken it
        ((1, "", "disk full"), "unknown"),
    ],
)
def test_who_mends_a_red_main_is_known_from_the_taken_issues_or_nobody_can_say(client_of, claims, said):
    assert mending(client_of, claims=claims) == said


def test_a_repair_in_the_queue_says_more_than_a_taken_issue(client_of):
    fix = {"fixes_main": True}
    assert mending(client_of, fix) == "tested"
    assert mending(client_of, fix | {"status": "needs work"}) == "failing"
    assert mending(client_of, fix | {"status": "merged"}) == "nobody"  # it got in earlier, and main is red again
    assert mending(client_of, state={"red_main": {"fixed_by": ["1990"]}}) == "in"


@pytest.mark.parametrize(
    ("assigned", "since"),
    [
        ([{"bead": "demo-a1b", "assigned_at": "2026-01-15T09:20:00Z"}], "09:20"),
        ([{"bead": "demo-a1b", "assigned_at": "2026-01-15T07:00:00Z"}], None),  # taken for another reason, before
        ([{"bead": "demo-c2d", "assigned_at": "2026-01-15T09:20:00Z"}], None),
        ([{"bead": "demo-a1b", "assigned_at": ""}], None),
    ],
)
def test_since_when_somebody_is_on_it_is_the_time_he_took_it(client_of, assigned, since):
    red = FAILED | {"created": "2026-01-15T09:00:00Z"}
    main = broken(client_of, claims=[taken(description="Main is red.")], runs=[red], assigned=assigned)
    assert main.repair == "agent"
    assert (main.helped and f"{main.helped:%H:%M}") == since


def test_a_run_that_judges_main_again_has_the_usual_time(client_of):
    again = {"status": "in_progress", "conclusion": "", "run": 9100000202, "created": "2026-01-15T09:30:00Z"}
    main = broken(client_of, runs=[again, FAILED], usual=18.0)
    assert (main.state, f"{main.due:%H:%M}") == ("running", "09:48")
    assert broken(client_of, runs=[again, FAILED]).due is None  # without the usual time nobody can say
    assert broken(client_of, usual=18.0).due is None  # and none runs


def test_a_main_that_is_well_asks_nobody_who_mends_it(fake_sm):
    green = {"runs": [{"status": "completed", "conclusion": "success", "run": 1, "head": "abc"}]}
    run = FakeRun({("why", "main"): (0, json.dumps(green), "")})
    client = SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False)
    assert queue(client).main.repair == ""
    assert ["work", "list"] not in run.sm_calls()


def test_red_begins_with_the_first_run_that_failed():
    ended = [("failure", "11"), ("cancelled", "10"), ("failure", "09"), ("success", "08")]
    runs = [
        {"status": "completed", "conclusion": how, "run": int(hour), "created": f"2026-01-15T{hour}:00:00Z"}
        for how, hour in ended
    ]
    assert main_ci({"runs": runs}).since == datetime(2026, 1, 15, 9, tzinfo=UTC)
    assert main_ci({"runs": runs[3:]}).since is None


def test_main_running_remembers_how_the_last_run_ended():
    runs = [{"status": "in_progress", "run": 3, "head": "abc"}, {"status": "completed", "conclusion": "success"}]
    assert main_ci({"runs": runs}).model_dump(include={"state", "last_completed"}) == {
        "state": "running",
        "last_completed": "green",
    }
    assert main_ci({}).state == "unknown"


def run_of(conclusion, status="completed", **more):
    return {"status": status, "conclusion": conclusion, "head": "cc3d1e7e", "run": 7, "failing": []} | more


GOOD_MAIN = [run_of("success"), run_of("success", head="30c35711"), run_of("success", head="ca01ac4b")]
"""As sm answered on 26 December at 09:43, when a page of made-up answers had said that main fails."""


@pytest.mark.parametrize(
    ("answer", "state", "before"),
    [
        ({"queue_state": "green", "not_judged": "", "next": "", "runs": GOOD_MAIN}, "green", "green"),
        ({"runs": GOOD_MAIN}, "green", "green"),  # an sm without its own verdict
        ({"queue_state": "red", "runs": [run_of("failure"), *GOOD_MAIN]}, "red", "red"),
        ({"queue_state": "red", "runs": [run_of("timed_out"), *GOOD_MAIN]}, "red", "red"),
        ({"queue_state": "red", "runs": [run_of("", "in_progress"), run_of("failure")]}, "running", "red"),
        ({"queue_state": "green", "runs": [run_of("cancelled"), *GOOD_MAIN]}, "green", "green"),  # it judged nothing
        ({"queue_state": "unknown", "runs": [run_of("cancelled")]}, "unknown", "unknown"),
        ({"queue_state": "unknown", "runs": [run_of("failure"), *GOOD_MAIN]}, "unknown", "unknown"),
        (
            {"queue_state": "green", "runs": [run_of("failure"), *GOOD_MAIN]},
            "green",
            "green",
        ),  # sm lets it pass
        ({"queue_state": "red", "not_judged": "not judged yet", "runs": GOOD_MAIN}, "unknown", "unknown"),
        (
            {"queue_state": "red", "not_judged": "not judged yet", "runs": [run_of("", "in_progress"), *GOOD_MAIN]},
            "running",
            "unknown",
        ),
    ],
)
def test_main_is_red_only_after_a_run_that_ended_and_failed(answer, state, before):
    found = main_ci(answer)
    assert (found.state, found.last_completed) == (state, before)


def test_runners_count_and_filter_the_label(client):
    value = runners(client, "heinzel-mac")
    assert [runner.name for runner in value.runners] == ["runner-a", "runner-b", "runner-c"]
    assert [job.job for job in value.jobs_now] == ["macOS-specific tests", "Test (macOS, CI)"]
    assert (value.jobs_total, value.jobs_succeeded, value.jobs_failed, value.jobs_cancelled) == (41, 37, 3, 1)
    assert [job.job for job in value.recent] == ["Unit", "End-to-end web-1", "macOS-specific tests"]
    assert (value.macos_queued, value.macos_wait_median, value.macos_wait_max) == (2, 6.0, 19.0)


def test_runners_in_an_unknown_shape_are_a_problem(fake_sm):
    run = FakeRun({("status", "--runners"): (0, '{"runners": [{"labels": []}]}', "")})
    value = runners(SmClient(SmSettings(executable=str(fake_sm)), run=run), "heinzel-mac")
    assert value.problem.kind == "failed"
    assert "unknown shape" in value.problem.message


@pytest.mark.parametrize("subject", [releases, queue])
def test_a_problem_of_any_command_is_the_subjects_problem(fake_sm, subject):
    run = FakeRun({("why",): (75, "", "")})
    value = subject(SmClient(SmSettings(executable=str(fake_sm)), run=run))
    assert value.problem.kind == "busy"


def test_a_newest_version_sm_could_not_read_is_unknown_never_the_older_one(fake_sm):
    run = FakeRun({("why", "1.4.3"): subprocess.TimeoutExpired(["sm"], 180)})
    value = releases(SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False))
    assert (value.published, value.live, value.accepted) == (None, None, "1.4.1")
    assert value.unread == "sm why 1.4.3: sm why 1.4.3 gave no answer within 180 s."
    assert ["why", "1.4.2"] not in run.sm_calls()
    page = releases_page(value)
    version_section = next(section for section in page.sections if section.title == "Versions")
    versions = {row.label: row for row in version_section.rows}
    assert (versions["Published"].value, versions["Live"].value) == ("unknown", "unknown")
    assert versions["Live"].tone == "warn"
    assert versions["Live"].detail == f"Not read: {value.unread}"
    assert page.tone == "warn"
    assert "1.4.2" not in version_section.model_dump_json()


def test_release_metrics_age_separately_and_previous_acceptance_stays_version_bound():
    from datetime import UTC, datetime, timedelta

    from heinzel_sm._sm import Answer

    stamp = datetime(2026, 12, 20, 10, tzinfo=UTC)
    older = stamp - timedelta(minutes=7)
    tag = "https://github.com/helmut-hoffer-von-ankershoffen/heinzel/releases/tag/v"
    build = {"version": "1.5.0rc2", "published": True, "accepted": False, "url": tag + "1.5.0rc1"}
    previous = {"version": "1.5.0rc1", "published": True, "accepted": True, "url": tag + "1.5.0rc1"}
    receipts = {
        ("why",): Answer({"release": {}, "queue": {}}, None, stamp),
        ("release",): Answer({}, None, stamp),
        ("status", "--metrics"): Answer({"rc": {"newest": build}}, None, older),
        ("why", "1.5.0rc1"): Answer({"newest": previous}, None, stamp),
        ("why", "1.5.0rc2"): Answer(None, None, stamp),
    }

    class Snapshots:
        def read(self, *args):
            return receipts[args]

    value = releases(Snapshots(), metrics_since=older, recent_versions=["1.5.0rc1", "1.5.0rc2"])
    assert (value.read_at, value.metrics_at, value.accepted_rc) == (stamp, older, "1.5.0rc1")
    assert value.release_links == {"1.5.0rc1": tag + "1.5.0rc1"}
    page = releases_page(value)
    assert page.headline.startswith("v1.5.0rc2")
    assert any(row.label == "v1.5.0rc1" for section in page.sections for row in section.rows)
    stale = releases(Snapshots(), metrics_since=stamp)
    assert (stale.read_at, stale.metrics_at) == (stamp, older)
    assert not stale.candidates
    assert not stale.accepted_rc
    assert not stale.release_links


@pytest.mark.parametrize(
    ("changed", "delay", "state"),
    [
        ({}, 1, "accepted"),
        ({"rejected": True, "accepted": False}, 1, "rejected"),
        ({"version": "1.5.0rc1"}, 1, "tail running"),
        ({"tag": "v1.5.0rc1"}, 1, "tail running"),
        ({"published_at": "2026-12-20T09:00:01Z"}, 1, "tail running"),
        ({"published_at": None}, 1, "tail running"),
        ({"published": False}, 1, "tail running"),
        ({"accepted": "true"}, 1, "tail running"),
        ({}, 0, "tail running"),
        ({}, -1, "tail running"),
    ],
)
def test_only_a_newer_matching_receipt_can_settle_the_candidate_without_refreshing_metrics(changed, delay, state):
    from datetime import UTC, datetime, timedelta

    from heinzel_sm._sm import Answer

    stamp = datetime(2026, 12, 20, 10, tzinfo=UTC)
    build = {
        "version": "1.5.0rc2",
        "tag": "v1.5.0rc2",
        "published": True,
        "published_at": "2026-12-20T09:00:00Z",
        "accepted": False,
        "rejected": False,
    }
    proof = {**build, "accepted": True, **changed}
    receipts = {
        ("why",): Answer({"release": {}, "queue": {}}, None, stamp),
        ("release",): Answer({}, None, stamp),
        ("status", "--metrics"): Answer({"rc": {"newest": build}}, None, stamp),
        ("why", "1.5.0rc2"): Answer({"newest": proof}, None, stamp + timedelta(minutes=delay)),
    }

    class Snapshots:
        def read(self, *args):
            return receipts[args]

    value = releases(Snapshots(), metrics_since=stamp, recent_versions=["1.5.0rc2"])
    assert value.metrics_at == stamp
    assert build["accepted"] is False
    if state == "accepted":
        assert value.accepted_rc == "1.5.0rc2"
        assert not value.candidates
    else:
        assert not value.accepted_rc
        assert [c.stage for c in value.candidates] == [state]
