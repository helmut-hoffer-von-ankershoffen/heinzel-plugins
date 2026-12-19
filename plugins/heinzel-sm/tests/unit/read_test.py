"""sm's JSON becomes the three subjects without any GitHub logic of the plugin's own."""

import json
import subprocess

import pytest
from sm_fakes import FIXTURES, FakeRun

from heinzel_sm._models import SmSettings
from heinzel_sm._present import releases_page, releases_widget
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
    assert [(row.label, row.value) for row in page.sections[0].rows] == [
        ("Version", "v1.4.3"),
        ("Phase", "in flight"),
    ]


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


def test_main_running_remembers_how_the_last_run_ended():
    runs = [{"status": "in_progress", "run": 3, "head": "abc"}, {"status": "completed", "conclusion": "success"}]
    assert main_ci({"runs": runs}).model_dump(include={"state", "last_completed"}) == {
        "state": "running",
        "last_completed": "green",
    }
    assert main_ci({}).state == "unknown"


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
    versions = {row.label: row for row in page.sections[2].rows}
    assert (versions["Published"].value, versions["Live"].value) == ("unknown", "unknown")
    assert versions["Live"].tone == "warn"
    assert versions["Live"].detail == f"Not read: {value.unread}"
    assert page.tone == "warn"
    assert "1.4.2" not in page.sections[2].model_dump_json()
    assert [(row.label, row.value) for row in releases_widget(value).rows][::2] == [
        ("Published", "unknown"),
        ("Live", "unknown"),
    ]
