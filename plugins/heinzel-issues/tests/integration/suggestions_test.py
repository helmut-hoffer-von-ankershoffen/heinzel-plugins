"""What is suggested in Heinzel itself lands in the tracker once, also while that is in use, and says how it stands."""

import inspect
import json
import time
from datetime import UTC, datetime, timedelta

import pytest
from heinzel import Config, CurrentUser, HeinzelError, Issue, Module, Window
from heinzel.conformance import assert_conformant
from heinzel.heads.cli import build
from typer.testing import CliRunner

import heinzel_issues
import heinzel_issues._copy as copy_module
from heinzel_issues import IssuesService, Suggestions
from heinzel_issues._identity import authenticated

pytestmark = pytest.mark.integration

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
CAN_WAIT = "automatic" in inspect.signature(Module.provides).parameters


@pytest.fixture
def board(tmp_path):
    folder = tmp_path / "board"
    (folder / ".beads").mkdir(parents=True)
    return folder


@pytest.fixture
def kernel(issues_kernel, board, fake_bd, tmp_path, monkeypatch):
    monkeypatch.setattr("heinzel_issues._outbox.PAUSES", (0.05,))
    monkeypatch.setattr(copy_module, "ASKED_AGAIN", timedelta())
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "sm"))
    return issues_kernel(board, fake_bd)


@pytest.fixture
def service(kernel):
    return kernel.resolve(IssuesService)


@pytest.fixture
def suggestions(service):
    return Suggestions(service)


def rows(board):
    return {row["id"]: row for row in json.loads((board / ".beads" / "fake.json").read_text())}


def put(board, *found):
    (board / ".beads" / "fake.json").write_text(json.dumps(list(found)))


def hold(board, is_held=True):
    file = board / ".beads" / "held"
    file.touch() if is_held else file.unlink()


def wait_at_most(monkeypatch, seconds, whole=copy_module.Copy.write):
    monkeypatch.setattr("heinzel_issues._copy.Copy.write", lambda self, write, _=0: whole(self, write, seconds))


def until(check, seconds=10):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.02)


def suggest(suggestions, title="A bigger clock", **more):
    """As core's "Suggest a change" files one."""
    given = {"body": f"{title}, please.\n\n- Page: /today", "reporter": "mira", "labels": ["from-hz", "wish"], **more}
    return suggestions.create("heinzel", title, fields={"type": "feature"}, **given)


def lately(**ago):
    now = datetime.now(UTC)
    return Window(since=now - timedelta(**(ago or {"hours": 1})), until=now + timedelta(hours=1))


def test_a_suggestion_becomes_one_report_with_its_picture_and_is_the_owners(kernel, service, suggestions, board):
    current = kernel.resolve(CurrentUser)
    me = current.owner().id
    issue = suggest(suggestions, reporter=me)
    assert (issue.state, issue.closed_at, issue.reporter) == ("open", None, f"human/{me}")
    assert issue.url == f"/plugins/issues/board?report={issue.key}"
    file = suggestions.attach(issue.key, "screen shot.png", PNG, "image/png", me)
    again = suggestions.attach(issue.key, "screen shot.png", PNG + b"1", "image/png", me)
    assert (file.name, file.media_type, file.size) == ("screen-shot.png", "image/png", len(PNG))
    assert [(board / each.ref).read_bytes() for each in (file, again)] == [PNG, PNG + b"1"]
    suggestions.note(issue.key, "Only on the phone.\n", me)
    ((key, row),) = rows(board).items()
    assert (key, row["title"], row["issue_type"], row["created_by"]) == (
        issue.key,
        issue.title,
        "feature",
        issue.reporter,
    )
    assert row["description"] == "A bigger clock, please.\n\n- Page: /today"
    assert row["labels"] == ["heinzel", "from-hz", "wish", "heinzel-issues", "feature", "phase:idea", "core"]
    assert row["metadata"]["by"] == "human"
    with current.local("cli"), authenticated(current):
        (shown,) = service.board().items
    assert (shown.is_yours, len(shown.pictures), [note.text for note in shown.notes]) == (
        True,
        2,
        ["Only on the phone."],
    )


def test_while_the_tracker_is_in_use_nobody_waits_and_everything_arrives_once(suggestions, service, board):
    hold(board)
    began = time.monotonic()
    issue = suggest(suggestions)
    file = suggestions.attach(issue.key, "screen.png", PNG, "image/png", "mira")
    noted = suggestions.note(issue.key, "And in dark.", "mira")
    assert time.monotonic() - began < 5
    assert (issue.state, noted.key, service.copy().outbox.waits) == ("open", issue.key, True)
    assert not (board / ".beads" / "fake.json").exists()
    service._copy = None  # another process, which knows only what is on the disk
    service.copy().carrier.wake()
    hold(board, is_held=False)
    until(lambda: not service.copy().outbox.waits)
    ((key, row),) = rows(board).items()
    assert (key, row["title"]) == (issue.key, issue.title)
    assert row["notes"].count(f"Attachment: {file.ref}") == row["notes"].count("And in dark.") == 1


def test_it_says_how_a_suggestion_stands_and_never_calls_one_done_that_is_not_wanted(suggestions, board):
    keys = [suggest(suggestions, title).key for title in ("Waits", "Rests", "Runs", "Sticks", "Ends", "Falls")]
    waits, rests, runs, sticks, ends, falls = (rows(board)[key] for key in keys)
    now = datetime.now(UTC).isoformat()
    rests["status"], runs["status"], sticks["status"] = "deferred", "in_progress", "blocked"
    ends |= {"status": "closed", "closed_at": now, "close_reason": "Fixed in #7"}
    falls |= {"status": "closed", "closed_at": now, "close_reason": "Not needed any more"}
    other = {**waits, "id": "demo-other", "labels": ["heinzel"], "title": "Private work"}
    put(board, waits, rests, runs, sticks, ends, falls, other)
    found = {issue.title: issue for issue in suggestions.issues_updated("heinzel", lately())}
    assert {title: issue.state for title, issue in found.items()} == {
        "Waits": "open",
        "Rests": "deferred",
        "Runs": "in_progress",
        "Sticks": "blocked",
        "Ends": "closed",
        "Falls": "not planned",
    }
    assert [title for title, issue in found.items() if issue.closed_at] == ["Ends", "Falls"]
    assert (found["Ends"].released_in, found["Falls"].released_in) == ("0.9.27", None)
    assert suggestions.issues_updated("elsewhere", lately()) == []
    put(board, waits, runs, {**ends, "status": "open", "closed_at": None}, falls)
    again = {issue.title: issue for issue in suggestions.issues_updated("heinzel", lately())}
    assert (again["Ends"].state, again["Ends"].closed_at) == ("open", None)


class Told(Issue):
    """An issue as a core knows it that shows what was done; older ones have no field for it."""

    outcome: str | None = None


def test_whoever_suggested_it_is_told_what_was_done_or_why_not(suggestions, service, board, monkeypatch):
    assert not hasattr(suggest(suggestions), "outcome") or "outcome" in Issue.model_fields
    monkeypatch.setattr("heinzel_issues._adapter.Issue", Told)
    keys = [suggest(suggestions, title).key for title in ("Ends", "Falls", "Silent", "Runs")]
    ends, falls, silent, runs = (rows(board)[key] for key in keys)
    closed = {"status": "closed", "closed_at": datetime.now(UTC).isoformat()}
    ends |= {**closed, "close_reason": "The week view shows\nthe numbers."}
    falls |= {**closed, "close_reason": "Not planned: the calendar app has it."}
    silent |= {**closed, "close_reason": "Closed"}
    put(board, ends, falls, silent, runs)
    found = {issue.title: issue.outcome for issue in suggestions.issues_updated("heinzel", lately())}
    assert found == {
        "Ends": "The week view shows the numbers.",
        "Falls": "Not planned: the calendar app has it.",
        "Silent": None,
        "Runs": None,
    }
    wait_at_most(monkeypatch, 0)
    (board / ".beads" / "refuses").write_text("no room")
    lost = suggest(suggestions, "Refused").key
    until(lambda: not service.copy().outbox.waits)
    found = {issue.key: issue for issue in suggestions.issues_updated("heinzel", lately())}
    assert (found[lost].state, "no room" in found[lost].outcome) == ("not saved", True)


def test_getting_into_a_version_is_a_change_of_its_own(suggestions, board, tmp_path):
    issue, now = suggest(suggestions), datetime.now(UTC)
    row = rows(board)[issue.key]
    old = (now - timedelta(days=3)).isoformat()
    row |= {"status": "closed", "created_at": old, "updated_at": old, "closed_at": old, "close_reason": "Done"}
    folder = tmp_path / "sm" / "steuermaschine" / "harbor"
    folder.mkdir(parents=True)
    table = {"format": 1, "taken_at": now.isoformat(), "tracker": str(board), "beads": [row], "ready": None}
    (folder / "tracker.json").write_text(json.dumps(table))
    assert suggestions.issues_updated("heinzel", lately()) == []
    step = {
        "bead": issue.key,
        "repo": "core",
        "station": "candidate",
        "version": "0.9.99rc54",
        "since": now.isoformat(),
    }
    flow = {"format": 1, "as_of": now.isoformat(), "workers": [], "items": [step]}
    (folder / "flow.json").write_text(json.dumps(flow))
    (moved,) = suggestions.issues_updated("heinzel", lately())
    assert (moved.key, moved.state, moved.released_in) == (issue.key, "closed", "0.9.99rc54")


def test_one_that_is_refused_later_says_so_and_can_be_sent_again(suggestions, service, kernel, board, monkeypatch):
    wait_at_most(monkeypatch, 0)
    put(board)
    hold(board)
    issue = suggest(suggestions)
    (board / ".beads" / "refuses").write_text("no room")
    hold(board, is_held=False)
    until(lambda: not service.copy().outbox.waits)
    (lost,) = suggestions.issues_updated("heinzel", lately())
    assert (lost.key, lost.state, lost.closed_at is None) == (issue.key, "not saved", False)
    (board / ".beads" / "refuses").unlink()
    current = kernel.resolve(CurrentUser)
    with current.local("cli"), authenticated(current):
        (shown,) = service.board().items
        assert service.again(shown.refused.name, is_wanted=True).is_saved
    (saved,) = suggestions.issues_updated("heinzel", lately())
    assert (saved.key, saved.state, saved.closed_at) == (issue.key, "open", None)
    (board / ".beads" / "refuses").write_text("no room")
    wait_at_most(monkeypatch, 5)
    with pytest.raises(HeinzelError, match="no room"):
        suggest(suggestions, "Refused at once")
    assert len(rows(board)) == 1


def test_only_the_one_who_sent_a_suggestion_adds_to_it(suggestions, board):
    mine = suggest(suggestions).key
    other = {**rows(board)[mine], "id": "demo-other", "labels": ["heinzel", "heinzel-issues"]}
    put(board, rows(board)[mine], other)
    before = rows(board)
    for key, actor in ((mine, "tom"), ("demo-other", "mira"), ("demo-404", "mira"), ("../etc", "mira")):
        with pytest.raises(HeinzelError, match="There is no item"):
            suggestions.note(key, "Hello", actor)
        with pytest.raises(HeinzelError, match="There is no item"):
            suggestions.attach(key, "a.png", PNG, "image/png", actor)
    assert rows(board) == before
    assert not (board / ".beads" / "attachments").exists()


@pytest.mark.parametrize(
    ("act", "problem"),
    [
        (lambda s: suggest(s, title=" \n"), "needs a title"),
        (lambda s: suggest(s, body="x" * 20_001), "at most 20000"),
        (lambda s: suggest(s, labels=["--db=x"]), "label cannot be used"),
        (lambda s: s.create("--db=x", "A", "a", "mira", []), "label cannot be used"),
        (lambda s: s.create("heinzel", "A", "a", "mira", [], fields={"priority": "0"}), "takes no field priority"),
        (lambda s: s.create("heinzel", "A", "a", "mira", [], fields={"type": "epic"}), "a bug or a feature"),
        (lambda s: s.attach("demo-1", "a.svg", b"<svg/>", "image/png", "mira"), "PNG or a JPEG"),
        (lambda s: s.attach("demo-1", "a.png", PNG + b"0" * 3 * 1024 * 1024, "image/png", "mira"), "at most 3 MB"),
        (lambda s: s.note("demo-1", " \n", "mira"), "needs a text"),
    ],
)
def test_what_cannot_be_used_is_refused_before_anything_is_kept(suggestions, service, board, act, problem):
    with pytest.raises(HeinzelError, match=problem):
        act(suggestions)
    assert service.copy().outbox.all() == []
    assert not (board / ".beads" / "fake.json").exists()


def test_without_a_tracker_it_says_what_to_do(make_kernel, tmp_path):
    settings = {"hz": {"state_dir": str(tmp_path / "state")}}
    kernel = make_kernel(config=Config(files=(), data=settings), issues=heinzel_issues.module)
    with pytest.raises(HeinzelError, match="Open Issues on the connected Mac and set up a tracker"):
        suggest(Suggestions(kernel.resolve(IssuesService)))


def test_it_keeps_cores_contract(suggestions, board):
    suggest(suggestions)

    def writes():
        return (board / ".beads" / "calls").read_text().count("create")

    samples = {"issues_updated": {"project": "heinzel", "window": lately()}}
    assert_conformant(suggestions, "tracker", modes={"read", "write"}, samples=samples, writes=writes)


class Hub:
    """A read-only tracker as other plugins bring one."""

    def issues_updated(self, project: str, window: Window) -> list[Issue]:
        return []


def test_issues_takes_no_tracker_away_and_serves_once_it_is_chosen(make_kernel, tmp_path):
    hub = Module("hub", "Test-only read-only tracker adapter.")
    hub.provides("tracker", modes={"read"}, hosts=["hub.invalid"])(Hub)

    def report(*, has_hub, **bindings):
        data = {"hz": {"state_dir": str(tmp_path / "state")}, "capabilities": bindings}
        modules = {"hub": hub} if has_hub else {}
        kernel = make_kernel(builtins=True, config=Config(files=(), data=data), issues=heinzel_issues.module, **modules)
        result = CliRunner().invoke(build(kernel), ["system", "capability", "list", "--json"])
        assert result.exit_code == 0, result.output
        table = json.loads(result.stdout)
        bound = next(each["bound"] for each in table["capabilities"] if each["name"] == "tracker")
        return bound, [each["adapter"] for each in table["adapters"] if each["capability"] == "tracker"]

    own = ["issues"] if CAN_WAIT else []  # an older core cannot let it wait, so it gets none
    assert report(has_hub=False) == (None, own)
    assert report(has_hub=True) == ("hub", ["hub", *own])
    if CAN_WAIT:
        assert report(has_hub=True, tracker="issues") == ("issues", ["hub", "issues"])
