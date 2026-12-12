"""sm's answers in words, and a first view that does not wait for sm."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sm_fakes import FIXTURES, FakeRun

from heinzel_sm._models import Releases, SmSettings, Stage
from heinzel_sm._overview import plain_blocker
from heinzel_sm._present import plain_reason, releases_page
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
