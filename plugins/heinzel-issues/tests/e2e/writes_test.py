"""Every change on the way to a real temporary Beads database, when `bd` is installed."""

import json
import time
from types import SimpleNamespace

import pytest
from heinzel import CurrentUser

from heinzel_issues import IssuesService
from heinzel_issues._identity import authenticated
from heinzel_issues._outbox import Turn, Write

pytestmark = pytest.mark.e2e


@pytest.fixture
def new_board(real_bd, bd_run):
    def create(folder):
        folder.mkdir()
        bd_run(["git", "init", "-q"], folder)
        bd_run([real_bd, "init", "--prefix", "demo", "--stealth", "--skip-agents"], folder)
        return folder

    return create


@pytest.fixture
def board(new_board, tmp_path):
    return new_board(tmp_path / "board")


def until_saved(service):
    end = time.monotonic() + 30
    while service.board().waiting:
        assert time.monotonic() < end
        time.sleep(0.1)


def test_every_change_reaches_real_beads_and_the_board_follows(issues_kernel, real_bd, bd_run, board):
    kernel = issues_kernel(board, real_bd)
    service, current = kernel.resolve(IssuesService), kernel.resolve(CurrentUser)

    def row(key):
        return json.loads(bd_run([real_bd, "show", key, "--json"], board))[0]

    with current.local("cli"), authenticated(current):
        keys = [service.submit(f"Fictional wish {number}").details.id for number in range(2)]
        service.change(keys[1], "first")
        until_saved(service)
        assert [item.id for item in service.board().items] == keys[::-1]
        assert (row(keys[1])["priority"], "next" in row(keys[1])["labels"]) == (1, True)
        service.change(keys[1], "note", "--status=closed")
        service.change(keys[1], "drop")
        until_saved(service)
        found = row(keys[1])
        assert (found["status"], found["close_reason"]) == ("closed", "Not needed any more")
        assert found["notes"].endswith(" --status=closed")
        assert [(item.id, item.where) for item in service.board().items if item.group == "done"] == [
            (keys[1], "not_planned")
        ]
        service.change(keys[1], "reopen")
        until_saved(service)
        found = row(keys[1])
        assert (found["status"], found.get("closed_at"), "next" in found["labels"]) == ("open", None, True)
        again = service.board().items[0]
        assert (again.id, [before.outcome for before in again.reopened]) == (keys[1], ["Not needed any more"])


def test_a_write_that_real_beads_has_already_is_found_and_not_repeated(issues_kernel, real_bd, bd_run, board):
    kernel = issues_kernel(board, real_bd)
    service, current = kernel.resolve(IssuesService), kernel.resolve(CurrentUser)
    with current.local("cli"), authenticated(current):
        copy = service.copy()
        new = Write(
            key=copy.new_key(), what="create", at=service.clock(), actor="human/ada", title="Once", labels=["core"]
        )
        tried = Turn(lambda: setattr(new, "tries", new.tries + 1))
        assert copy.tracker.carry(new, tried)["id"] == copy.tracker.carry(new, tried)["id"] == new.key
        note = Write(key=new.key, what="note", at=service.clock(), actor="human/ada", text="15:20 2026-12-24 Once")
        tried = Turn(lambda: setattr(note, "tries", note.tries + 1))
        copy.tracker.carry(note, tried)
        copy.tracker.carry(note, tried)
        other = new.model_copy(update={"title": "Another"})
        with pytest.raises(Exception, match="Another report has this id"):
            copy.tracker.carry(other, tried)
    rows = json.loads(bd_run([real_bd, "list", "--all", "--json"], board))
    assert [(row["title"], row["notes"]) for row in rows] == [("Once", "15:20 2026-12-24 Once")]


def test_what_waits_follows_a_real_tracker_and_never_reaches_a_new_one_at_its_place(
    issues_kernel, real_bd, bd_run, board, new_board, tmp_path
):
    kernel = issues_kernel(board, real_bd)
    service, current = kernel.resolve(IssuesService), kernel.resolve(CurrentUser)

    def titles(folder):
        return [row["title"] for row in json.loads(bd_run([real_bd, "list", "--all", "--json"], folder))]

    with current.local("cli"), authenticated(current):
        copy = service.copy()
        copy.learn()
        waits = Write(key=copy.new_key(), what="create", at=service.clock(), actor="human/ada", title="It waits")
        copy.outbox.add(waits)
        there = board.rename(tmp_path / "elsewhere")
        new_board(board)
        settings = service.settings
        service.use(settings.model_copy(update={"tracker": "none"}))
        service.use(settings)  # as after a restart
        assert [left.title for left in service.board().left] == ["It waits"]
        service.copy().carrier.settle(1)
        assert (titles(board), titles(there)) == ([], [])
        assert service.connect(SimpleNamespace(write=lambda *_: None), str(there)).ready
        until_saved(service)
        assert (titles(board), titles(there)) == ([], ["It waits"])
