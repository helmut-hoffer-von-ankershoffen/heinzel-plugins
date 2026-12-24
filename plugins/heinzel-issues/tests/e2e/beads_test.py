"""The same journey against a real temporary Beads database, when `bd` is installed."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from heinzel import Window
from heinzel.heads.cli import build
from typer.testing import CliRunner

from heinzel_issues import IssuesService, Suggestions

pytestmark = pytest.mark.e2e


def test_a_creator_can_close_a_report_in_real_beads(issues_kernel, real_bd, bd_run, tmp_path):
    folder = tmp_path / "board"
    folder.mkdir()
    bd_run(["git", "init", "-q"], folder)
    bd_run([real_bd, "init", "--prefix", "demo", "--stealth", "--skip-agents"], folder)
    cli = build(issues_kernel(folder, real_bd))
    sent = CliRunner().invoke(cli, ["issues", "submit", "A fictional report", "--json"])
    assert sent.exit_code == 0, sent.output
    task_id = json.loads(sent.stdout)["details"]["id"]
    closed = CliRunner().invoke(cli, ["issues", "close", task_id, "--json"])
    assert closed.exit_code == 0, closed.output
    assert json.loads(closed.stdout)["state"] == "done"


def test_submit_work_finish_and_release_with_real_beads(issues_kernel, real_bd, bd_run, journey, tmp_path):
    folder = tmp_path / "board"
    folder.mkdir()
    bd_run(["git", "init", "-q"], folder)
    bd_run([real_bd, "init", "--prefix", "demo", "--stealth", "--skip-agents"], folder)
    journey(issues_kernel(folder, real_bd), folder, real_bd, tmp_path)


def test_option_like_text_other_work_and_other_people_stay_out_with_real_beads(
    issues_kernel, real_bd, bd_run, probes, tmp_path
):
    folder = tmp_path / "board"
    folder.mkdir()
    bd_run(["git", "init", "-q"], folder)
    bd_run([real_bd, "init", "--prefix", "demo", "--stealth", "--skip-agents"], folder)
    probes(issues_kernel(folder, real_bd), folder, real_bd)


def test_a_suggestion_with_its_picture_and_a_note_lands_in_real_beads(issues_kernel, real_bd, bd_run, tmp_path):
    folder = tmp_path / "board"
    folder.mkdir()
    bd_run(["git", "init", "-q"], folder)
    bd_run([real_bd, "init", "--prefix", "demo", "--stealth", "--skip-agents"], folder)
    suggestions = Suggestions(issues_kernel(folder, real_bd).resolve(IssuesService))
    issue = suggestions.create(
        "heinzel", "Crash on save", "It crashes.", "mira", ["from-hz", "bug"], fields={"type": "bug"}
    )
    suggestions.attach(issue.key, "screen.png", b"\x89PNG\r\n\x1a\n", "image/png", "mira")
    suggestions.note(issue.key, "Only on the phone.", "mira")
    window = Window(since=datetime.now(UTC) - timedelta(hours=1), until=datetime.now(UTC) + timedelta(hours=1))
    (found,) = suggestions.issues_updated("heinzel", window)
    assert (found.key, found.state, found.reporter) == (issue.key, "open", "human/mira")
    bd_run([real_bd, "close", issue.key, "--reason", "Not needed any more"], folder)
    (row,) = json.loads(bd_run([real_bd, "list", "--all", "--json"], folder))
    assert (row["issue_type"], row["title"]) == ("bug", "Crash on save")
    assert f"Attachment: .beads/attachments/{issue.key}/screen.png" in row["notes"]
    assert row["notes"].endswith("Only on the phone.")


def test_a_report_lands_in_real_beads_with_its_schema_fields_in_one_create(issues_kernel, real_bd, bd_run, tmp_path):
    folder = tmp_path / "board"
    folder.mkdir()
    bd_run(["git", "init", "-q"], folder)
    bd_run([real_bd, "init", "--prefix", "demo", "--stealth", "--skip-agents"], folder)
    cli = build(issues_kernel(folder, real_bd))
    sent = CliRunner().invoke(cli, ["issues", "submit", "The app crashes on save", "--kind", "bug", "--usable", "no"])
    assert sent.exit_code == 0, sent.output
    (row,) = json.loads(bd_run([real_bd, "list", "--all", "--json"], folder))
    assert (row["issue_type"], row["priority"]) == ("bug", 1)
    assert set(row["labels"]) == {"heinzel-issues", "bug", "phase:idea", "core", "cli", "sev:critical"}
    assert row["metadata"]["by"] == "human"
    assert row["metadata"]["via"] == "hz-issues"
    assert row["metadata"]["inferred"] == "incomplete"
    assert row["created_by"].startswith("human/")
