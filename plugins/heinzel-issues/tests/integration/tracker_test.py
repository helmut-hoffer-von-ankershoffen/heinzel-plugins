"""What a report carries into Beads, what is logged of it, and what a Heinzel's own finding must bring."""

import json
import logging

import pytest
from heinzel import CurrentUser
from heinzel.heads.cli import build
from typer.testing import CliRunner

import heinzel_issues
from heinzel_issues import IssuesService
from heinzel_issues._identity import authenticated
from heinzel_issues._schema import running_version

pytestmark = pytest.mark.integration


@pytest.fixture
def board(tmp_path):
    folder = tmp_path / "board"
    (folder / ".beads").mkdir(parents=True)
    return folder


def test_submit_goes_through_the_tracker_and_logs_without_the_text(issues_kernel, board, fake_bd, caplog):
    kernel = issues_kernel(board, fake_bd)
    caplog.set_level(logging.INFO, logger="heinzel_issues")
    sent = CliRunner().invoke(build(kernel), ["issues", "submit", "Secret words in the footer", "--json"])
    assert sent.exit_code == 0, sent.output
    task_id = json.loads(sent.stdout)["details"]["id"]
    row = json.loads((board / ".beads" / "fake.json").read_text())[0]
    assert (row["id"], row["labels"]) == (task_id, ["heinzel-issues", "feature", "phase:idea", "core", "cli"])
    assert (row["issue_type"], row["priority"]) == ("feature", 2)
    assert row["metadata"] == {
        "by": "human",
        "via": "hz-issues",
        "found_in": running_version(),
        "inferred": "incomplete",
    }
    assert row["created_by"].startswith("human/")  # the actor Beads recorded, as the schema writes it
    events = [(r.event, getattr(r, "outcome", None)) for r in caplog.records if hasattr(r, "event")]
    assert events == [("issues.submit.start", None), ("issues.submit.outcome", "ok")]
    assert caplog.records[-1].tracker == "beads"
    assert caplog.records[-1].duration_ms >= 0
    assert "Secret" not in caplog.text
    assert all("Secret" not in json.dumps(r.__dict__, default=str) for r in caplog.records)


def test_a_failed_submit_and_watch_log_their_outcome(issues_kernel, board, tmp_path, caplog):
    kernel = issues_kernel(board, str(tmp_path / "no-bd"))
    service = kernel.resolve(IssuesService)
    current = kernel.resolve(CurrentUser)
    caplog.set_level(logging.INFO, logger="heinzel_issues")
    with current.local("cli"), authenticated(current):
        with pytest.raises(heinzel_issues.TrackerError):
            service.submit("Secret words")
        with pytest.raises(heinzel_issues.TrackerError):
            service.watch(None)
    outcomes = [(r.event, r.outcome) for r in caplog.records if r.event.endswith(".outcome")]
    assert outcomes == [("issues.submit.outcome", "failed"), ("issues.watch.outcome", "failed")]
    assert "Secret" not in caplog.text


AGENT = {
    "kind": "bug",
    "priority": 1,
    "labels": ["size:s", "core", "web", "sev:major"],
    "metadata": {"source": "demo-7", "target": "0.9.60"},
    "acceptance": "- Saving no longer crashes",
}
BUG = "Saving crashes\n\n## Steps to Reproduce\n1. Save.\n\n## Expected\nSaved.\n\n## Actual\nA crash."


def rows(board):
    return json.loads((board / ".beads" / "fake.json").read_text())


def test_a_heinzel_agent_files_the_whole_schema_in_one_create(issues_kernel, board, fake_bd):
    cli = build(issues_kernel(board, fake_bd))
    sent = CliRunner().invoke(cli, ["issues", "submit", BUG, "--fields", json.dumps(AGENT), "--json"])
    assert sent.exit_code == 0, sent.output
    (row,) = rows(board)
    assert row["labels"] == ["heinzel-issues", "bug", "phase:idea", "size:s", "core", "web", "sev:major"]
    assert (row["issue_type"], row["priority"], row["acceptance_criteria"]) == ("bug", 1, AGENT["acceptance"])
    assert row["metadata"] == {
        "by": "heinzel",
        "source": "demo-7",
        "target": "0.9.60",
        "via": "work",
        "found_in": running_version(),
    }
    assert row["created_by"].startswith("heinzel/")
    shown = CliRunner().invoke(cli, ["issues", "list", "--json"])
    assert [r["title"] for r in json.loads(shown.stdout)["reports"]] == ["Saving crashes"]  # still the sender's


def test_an_agents_incomplete_finding_is_refused_and_nothing_is_written(issues_kernel, board, fake_bd):
    cli = build(issues_kernel(board, fake_bd))
    fields = json.dumps({**AGENT, "labels": ["core"]})
    sent = CliRunner().invoke(cli, ["issues", "submit", "Saving crashes", "--fields", fields, "--json"])
    assert sent.exit_code != 0
    assert "exactly one size is required" in sent.output
    assert "## Steps to Reproduce" in sent.output
    assert not (board / ".beads" / "fake.json").exists()
