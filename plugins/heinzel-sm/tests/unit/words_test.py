"""sm's answers in words, and a first view that does not wait for sm."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sm_fakes import FIXTURES, FakeRun

from heinzel_sm import _control, _overview
from heinzel_sm._models import Host, Releases, SmSettings, Stage, Vm
from heinzel_sm._overview import plain_blocker
from heinzel_sm._present import _host_row, plain_reason, releases_page
from heinzel_sm._read import queue
from heinzel_sm._read import stages as read_stages
from heinzel_sm._sm import RECALL_SECONDS, SmClient
from heinzel_sm._snapshot import Snapshots, save

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("raw", "said"),
    [
        (
            "merge rule: #7 (e6e116a3) is diverged against main a758a838: update the branch and let CI test it again",
            "main moved on: update the branch and let CI test it again",
        ),
        ("merge rule: #7 (fee07824): required checks not green: CI OK", "required checks not green: CI OK"),
        (
            "green checks and unmerged for 84 min: not armed: checks not settled",
            "checks green, unmerged for 84 min: auto-merge not set: checks not settled",
        ),
        ("checks Unit, CI OK; tests tests/a_test.py::test_x[None-make", "failing checks: Unit, CI OK"),
        ("checks policy, CI OK; no failing test found in the log", "failing checks: policy, CI OK"),
        ("checks pending: plugin (heinzel-google)", "checks pending: plugin (heinzel-google)"),
    ],
)
def test_reasons_drop_commit_and_test_ids(raw, said):
    assert plain_reason(raw) == said


def test_a_held_queue_beside_a_green_main_says_both():
    assert "still holds it" in plain_blocker("main red: pinned failure run 12", main_green=True)
    assert plain_blocker("main red: pinned failure run 12", main_green=False) == "main is red (run 12)"
    assert plain_blocker("merge freeze is on", main_green=True) == "merge freeze is on"


def test_a_pull_request_held_under_two_keys_is_listed_once(fake_sm):
    why = json.loads((FIXTURES / "why.json").read_text())
    why["queue"]["queued"] = []
    entry = {"status": "needs work", "repo": "example-org/heinzel", "pr": "9"}
    listed = {"entries": [entry | {"key": "9"}, entry | {"key": "core #9"}]}
    run = FakeRun({("why",): (0, json.dumps(why), ""), ("queue", "list"): (0, json.dumps(listed), "")})
    value = queue(SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False))
    assert [(item.key, item.url) for item in value.items] == [("9", "https://github.com/example-org/heinzel/pull/9")]


def test_passed_shards_are_one_line_and_a_failed_one_is_named():
    stages = [
        Stage(name="acceptance", result="success", start="2026-01-15T09:00:00Z", end="2026-01-15T09:36:00Z"),
        Stage(name="shard Acceptance shard (a)", result="success"),
        Stage(name="shard Acceptance shard (b)", result="failure"),
    ]
    page = releases_page(Releases(stages=stages, newest="1.0.0"))
    rows = next(section for section in page.sections if section.title.startswith("Stages")).rows
    assert [(row.label, row.value) for row in rows] == [
        ("acceptance", "success"),
        ("Acceptance shards", "1 of 2 passed"),
        ("Acceptance shard (b)", "failure"),
    ]
    assert rows[0].detail is not None
    assert rows[0].detail.endswith("took 36 min")


def test_testflight_receipt_shows_one_milestone_and_collapsed_phase_timings():
    start = "2026-01-15T09:00:00Z"
    end = "2026-01-15T09:04:00Z"
    stages = read_stages(
        {
            "stages": [
                {"name": "iOS (TestFlight)", "result": "clean", "start": start, "end": end},
                *[
                    {"name": f"  ios {phase}", "result": "", "start": start, "end": end}
                    for phase in (
                        "lock wait",
                        "checkout",
                        "archive",
                        "verify",
                        "upload",
                        "ASC listing",
                        "ASC processing",
                        "internal group",
                        "What to Test",
                    )
                ],
            ]
        }
    )
    page = releases_page(Releases(stages=stages, newest="1.0.0"))
    (milestone,) = next(section for section in page.sections if section.title == "Stages of v1.0.0").rows
    assert (milestone.label, milestone.value, milestone.tone) == ("iOS (TestFlight)", "Completed", "ok")
    timings = next(section for section in page.sections if section.title == "iOS and TestFlight timings for v1.0.0")
    assert timings.preview == 0
    assert [row.label for row in timings.rows] == [
        "Wait for iOS build lock",
        "Check out source",
        "Archive iOS app",
        "Verify iOS archive",
        "Upload to TestFlight",
        "Wait for build in App Store Connect",
        "App Store Connect processing",
        "Add build to internal TestFlight group",
        "Set TestFlight What to Test",
    ]
    assert all(row.value == "Finished" and row.tone == "neutral" for row in timings.rows)
    assert all(row.detail and row.detail.endswith("took 4 min") for row in timings.rows)


@pytest.mark.parametrize(
    ("result", "bounds", "value", "tone", "detail"),
    [
        ("", ("", ""), "No status reported", "neutral", ""),
        ("pending", ("", ""), "Pending", "neutral", ""),
        ("", ("2026-01-15T09:00:00Z", ""), "Started", "neutral", "Started"),
        ("running", ("2026-01-15T09:00:00Z", ""), "In progress", "neutral", "Started"),
        ("failure", ("2026-01-15T09:00:00Z", "2026-01-15T09:04:00Z"), "Failed", "bad", "Ended"),
        ("", ("2026-01-15T09:00:00Z", "2026-01-15T08:59:00Z"), "Started", "neutral", "Started"),
    ],
)
def test_testflight_phase_needs_evidence_for_an_outcome(result, bounds, value, tone, detail):
    start, end = bounds
    stages = [
        Stage(name="iOS (TestFlight)", result="NOT-CLEAN"),
        Stage(name="ios archive", result=result, start=start, end=end),
    ]
    page = releases_page(Releases(stages=stages, newest="1.0.0"))
    (parent,) = next(section for section in page.sections if section.title.startswith("Stages")).rows
    assert (parent.value, parent.tone) == ("Failed", "bad")
    (phase,) = next(section for section in page.sections if section.title.startswith("iOS and TestFlight")).rows
    assert (phase.value, phase.tone) == (value, tone)
    if detail:
        assert phase.detail
        assert phase.detail.startswith(detail)
    else:
        assert phase.detail is None


def test_testflight_without_a_receipt_has_no_timing_section():
    page = releases_page(Releases(stages=[Stage(name="iOS (TestFlight)")], newest="1.0.0"))
    (stage,) = next(section for section in page.sections if section.title.startswith("Stages")).rows
    assert stage.value == "No status reported"
    assert not any(section.title.startswith("iOS and TestFlight") for section in page.sections)


@pytest.mark.parametrize(("age", "asked_at_once"), [(120, False), (RECALL_SECONDS + 60, True)])
def test_a_new_process_shows_the_kept_answer_before_sm_answers(tmp_path, fake_sm, age, asked_at_once):
    settings = SmSettings(executable=str(fake_sm), snapshot_dir=str(tmp_path / "kept"))
    at = datetime.now(UTC) - timedelta(seconds=age)
    save(tmp_path / "kept", ("why", "main"), {"runs": [], "kept": True}, None, at)
    run = FakeRun()
    answer = SmClient(settings, run=run, recall=Snapshots(settings)).read("why", "main")
    assert answer.data is not None
    assert ("kept" in answer.data) is not asked_at_once


def test_sm_indents_shard_names_and_they_still_count_as_shards():
    found = read_stages({"stages": [{"name": "  shard Acceptance pins", "result": "success"}]})
    assert [stage.name for stage in found] == ["shard Acceptance pins"]


@pytest.mark.parametrize("live", ["", None])
def test_an_empty_live_field_is_not_recorded_never_not_live(fake_sm, live):
    release = json.loads((FIXTURES / "release.json").read_text())
    release.update(published="1.4.2", live=live, state={"published": "1.4.2", "live": live}, tail_rows=[])
    run = FakeRun({("release",): (0, json.dumps(release), "")})
    settings = SmSettings(executable=str(fake_sm))
    client = SmClient(settings, run=run, background=False)
    now = datetime.now(UTC)
    overview = _overview.build(client, settings, now)
    plane = _control.build(client, settings, now)
    core = overview.delivery[0].live
    assert core is not None
    assert (core.text, core.detail) == ("not recorded", "live version not recorded on this host")
    assert overview.verdict.sentence.startswith("Core 1.4.2 is released; live version not recorded on this host.")
    assert plane.release == "Core live version not recorded on this host · 1.4.3, candidate CI"
    said = overview.model_dump_json() + plane.model_dump_json()
    assert "not live" not in said
    assert "not yet" not in core.model_dump_json()
    section = next(s for s in releases_page(Releases()).sections if s.title == "Versions")
    row = next(row for row in section.rows if row.label == "Live")
    assert (row.value, row.detail) == ("not recorded", "No recorded health check")


def test_a_full_gated_host_keeps_its_reason():
    vms = [{"name": "a"}, {"name": "b"}]
    host = Host(name="mini", availability="gated", reasons=["drain"], slots=2, vms=vms)
    assert "drain" in (_host_row(host, "").detail or "")
    idle = host.model_copy(update={"availability": "idle"})
    assert "drain" not in (_host_row(idle, "").detail or "")


def test_run_ids_survive_the_commit_id_filter():
    said = plain_reason("main red: pinned failure run 44997407130 at 791bc5ea")
    assert said == "main red: pinned failure run 44997407130 at"


def test_the_long_blocked_line_of_sm_reads_in_words():
    raw = (
        "BLOCKED with green checks for 5 min: required check contexts missing from the PR rollup: CI OK; "
        "see RCA trap: checks attached to another suite"
    )
    assert plain_reason(raw) == (
        "blocked for 5 min though checks are green: GitHub is missing the required check CI OK"
    )


def test_release_ci_and_ios_lines_read_in_words():
    notes = [
        "no release in flight",
        "CI release chain: run 7 Release 1.0.1: failure",
        "  Plan: failure",
        "ios: v1.0.1 TestFlight build 6 IN_BETA_TESTING; ios: v1.0.0 NOT-CLEAN superseded by v1.0.1 build 6",
    ]
    page = releases_page(Releases(notes=notes))
    rows = [r for s in page.sections for r in s.rows if r.label in {"Release CI", "iOS"}]
    assert [(row.label, row.value, row.detail) for row in rows] == [
        ("iOS", "v1.0.1 TestFlight build 6 in beta testing", None),
        ("Release CI", "Release 1.0.1 failed", "Plan: failure"),
    ]


def test_a_reason_two_macs_share_is_said_once(fake_sm):
    data = json.loads((FIXTURES / "runners.json").read_text())
    for host in data["hosts"][:2]:
        host.update(availability="idle", busy_slots=0, reasons=["memory: low"], slots=2, vms=[{"name": "a"}], error="")
    run = FakeRun({("status", "--runners"): (0, json.dumps(data), "")})
    settings = SmSettings(executable=str(fake_sm))
    plane = _control.build(SmClient(settings, run=run, background=False), settings, datetime.now(UTC))
    assert plane.consequence.endswith("memory: low (mini, pro)")
    assert [(offer.note, offer.busy, offer.free) for offer in plane.offers[:2]] == [("", 0, 1), ("", 0, 1)]
    assert plane.model_dump_json().count("memory: low") == 1


def test_a_vm_job_reads_as_name_and_branch():
    sm_says = "CI / build  pull_request feat/x  by someone  run 12"
    assert Vm(name="vm", job=sm_says).job == "CI / build on feat/x"
    assert Vm(name="vm", job="Unit").job == "Unit"
