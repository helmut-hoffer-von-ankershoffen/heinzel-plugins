"""Beads through the `Tracker` contract (ADR 0141): writes name their actor, claims are atomic, nothing is bound."""

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from heinzel import Config, CurrentUser, HeinzelError, Issue, Module, Tracker, Window
from heinzel.heads.cli import build
from typer.testing import CliRunner

import heinzel_issues
from heinzel_issues import BeadsBoard, BeadsSettings, IssuesService
from heinzel_issues._identity import authenticated
from heinzel_issues._schema import running_version

pytestmark = pytest.mark.integration


@pytest.fixture
def board(tmp_path):
    folder = tmp_path / "board"
    (folder / ".beads").mkdir(parents=True)
    return folder


@pytest.fixture
def tracker(board, fake_bd) -> Tracker:
    return BeadsBoard(BeadsSettings(path=board, bd=fake_bd))


def test_an_issue_round_trips_create_claim_note_attach_and_close(tracker, board):
    issue = tracker.create("heinzel-issues", "Crash on save", "It crashes.", "mira", ["owner-ask"])
    assert (issue.state, issue.reporter, issue.labels) == ("open", "mira", ["heinzel-issues", "owner-ask"])
    assert tracker.claim(issue.key, "builder").assignee == "builder"
    with pytest.raises(HeinzelError, match="already claimed by builder"):
        tracker.claim(issue.key, "reviewer")
    tracker.note(issue.key, "Found the cause.", "builder")
    file = tracker.attach(issue.key, "screen.png", b"\x89PNG\r\n\x1a\n", "image/png", "builder")
    assert (file.size, file.ref) == (8, f".beads/attachments/{issue.key}/screen.png")
    assert (board / file.ref).read_bytes().startswith(b"\x89PNG")
    closed = tracker.close(issue.key, "builder", "Fixed in #7")
    assert closed.state == "closed"
    assert closed.closed_at is not None
    assert [a.name for a in closed.attachments] == ["screen.png"]

    window = Window(since=datetime.now(UTC) - timedelta(hours=1), until=datetime.now(UTC) + timedelta(hours=1))
    assert [i.key for i in tracker.issues_updated("heinzel-issues", window)] == [issue.key]
    assert tracker.issues_updated("elsewhere", window) == []


def test_an_unknown_or_malformed_key_is_refused(tracker):
    with pytest.raises(HeinzelError, match="no issue found"):
        tracker.claim("demo-9", "builder")
    with pytest.raises(HeinzelError, match="not a Beads item id"):
        tracker.close("../etc", "builder", "no")


def test_installing_issues_binds_and_replaces_no_tracker(issues_kernel, board, fake_bd):
    kernel = issues_kernel(board, fake_bd)
    result = CliRunner().invoke(build(kernel), ["system", "capability", "list", "--json"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert [a for a in report["adapters"] if a["module"] == "issues"] == []
    assert [u for u in report["uses"] if u["requester"].startswith("issues")] == []


class Hub:
    """A read-only tracker adapter like GitHub's or Atlassian's."""

    def issues_updated(self, project: str, window: Window) -> list[Issue]:
        return []


def test_another_tracker_stays_bound_automatically_with_issues_installed(make_kernel, tmp_path):
    hub = Module("hub", "Test-only read-only tracker adapter.")
    hub.provides("tracker", modes={"read"}, hosts=["hub.invalid"])(Hub)
    settings = {"hz": {"state_dir": str(tmp_path / "state")}}
    kernel = make_kernel(builtins=True, config=Config(files=(), data=settings), hub=hub, issues=heinzel_issues.module)
    result = CliRunner().invoke(build(kernel), ["system", "capability", "list", "--json"])
    assert result.exit_code == 0, result.output
    tracker = next(c for c in json.loads(result.stdout)["capabilities"] if c["name"] == "tracker")
    assert tracker["bound"] == "hub"
    assert [a["adapter"] for a in json.loads(result.stdout)["adapters"] if a["capability"] == "tracker"] == ["hub"]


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


class OlderBoard(BeadsBoard):
    """A tracker written before `create` took `fields`: Issues creates first, then writes the rest."""

    def create(self, project: str, title: str, body: str, reporter: str, labels: list[str]) -> Issue:  # type: ignore[override]
        return super().create(project, title, body, reporter, labels)


def test_a_board_without_fields_gets_them_in_an_update_right_after_the_create(issues_kernel, board, fake_bd):
    kernel = issues_kernel(board, fake_bd)
    service, current = kernel.resolve(IssuesService), kernel.resolve(CurrentUser)
    with current.local("cli"), authenticated(current):
        report = service.submit("It crashes", board=OlderBoard(service.settings.beads), kind="bug", usable="no")
    (row,) = rows(board)
    assert report.details.id == row["id"]
    assert row["labels"] == ["heinzel-issues", "bug", "phase:idea", "core", "sev:critical"]
    assert (row["issue_type"], row["priority"]) == ("bug", 1)
    assert row["metadata"]["inferred"] == "incomplete"


def test_a_failed_update_leaves_the_report_filed_and_marked_incomplete(issues_kernel, board, fake_bd, monkeypatch):
    kernel = issues_kernel(board, fake_bd)
    service, current = kernel.resolve(IssuesService), kernel.resolve(CurrentUser)
    real = heinzel_issues.BeadsTracker.run

    def refuse_the_fields(self, args, stdin=None):
        if args[0] == "update" and any(arg.startswith("--type=") for arg in args):
            raise heinzel_issues.TrackerError("The tracker refused: unknown flag")
        return real(self, args, stdin)

    monkeypatch.setattr(heinzel_issues.BeadsTracker, "run", refuse_the_fields)
    with current.local("cli"), authenticated(current):
        report = service.submit("I would like a dark theme", board=OlderBoard(service.settings.beads))
    (row,) = rows(board)
    assert (report.state.value, row["issue_type"], row["metadata"]) == ("received", "task", {"inferred": "incomplete"})


def test_the_board_takes_only_the_fields_beads_has_flags_for(tracker, board):
    with pytest.raises(HeinzelError, match="Beads takes no field color; it takes type, priority, metadata, acceptance"):
        tracker.create("heinzel-issues", "Crash on save", "It crashes.", "mira", [], fields={"color": "red"})
    issue = tracker.create("heinzel-issues", "Crash on save", "It crashes.", "mira", [], fields={"priority": "0"})
    (row,) = rows(board)
    assert (issue.key, row["issue_type"], row["priority"]) == (row["id"], "task", 0)
