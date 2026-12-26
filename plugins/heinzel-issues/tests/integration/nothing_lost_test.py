"""Nothing a person asked for is lost, done twice, or shown as saved while it is not, whatever the tracker does."""

import fcntl
import json
import subprocess
import threading
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from heinzel import CallIdentity, CurrentUser, Principal
from heinzel.heads import web
from heinzel.heads.cli import build
from typer.testing import CliRunner

import heinzel_issues._beads as beads_module
import heinzel_issues._copy as copy_module
from heinzel_issues import TOASTS, Asked, Attachment, TrackerError, _render_asked, report_fields, setup
from heinzel_issues._identity import authenticated
from heinzel_issues._outbox import LostError, Outbox, Write

pytestmark = pytest.mark.integration

TOKEN = "t" * 43
KEPT = "Kept on this Mac, goes to the tracker as soon as it answers."
MINUTES = timedelta(minutes=1)


@pytest.fixture
def hasty(monkeypatch):
    """Nobody waits for the tracker: what is asked for goes on beside them."""
    whole = copy_module.Copy.write
    monkeypatch.setattr("heinzel_issues._copy.Copy.write", lambda self, write, _patience=0: whole(self, write, 0))


@pytest.fixture
def app(kernel):
    ui = TestClient(web.build(kernel, port=8000, token=TOKEN, static=None), base_url="http://127.0.0.1:8000")
    ui.headers["Authorization"] = f"Bearer {TOKEN}"
    return ui


def shown(service):
    return {item.id: item for item in service.board().items}


def picture():
    return Attachment(name="shot.png", content=b"\x89PNG\r\n\x1a\nfake")


def finding(**more):
    labels = ["size:s", "core", "web"]
    metadata = {"via": "work", "source": "https://example.invalid/1"}
    fields = {"kind": "chore", "priority": 2, "labels": labels, "metadata": metadata, **more}
    return report_fields(json.dumps(fields))


# M1: text that cannot be handed over


def test_what_no_program_can_take_is_cleaned_at_the_door(service, owner, made_up, app):
    made_up.add({"id": "demo-a"})
    found = service.submit("A finding", fields=finding(acceptance="- a\u0000b"))
    assert service.change("demo-a", "note", "The first one behind it").is_saved
    assert made_up.rows[found.details.id]["acceptance_criteria"] == "- ab"
    assert finding(acceptance="- half \ud83d").acceptance == "- half "
    text = rb'{"id": "demo-a", "text": "half \ud83d emoji, whole \ud83d\ude00"}'
    answer = app.post("/api/issues/note", content=text, headers={"Content-Type": "application/json"})
    assert (answer.status_code, answer.json()["is_saved"]) == (200, True), answer.text
    assert service.change("demo-a", "note", "not UTF-8: \udcff!").is_saved
    assert made_up.rows["demo-a"]["notes"].splitlines()[1].endswith("half  emoji, whole \N{GRINNING FACE}")
    assert made_up.rows["demo-a"]["notes"].endswith("not UTF-8: !")
    assert service.board().waiting == 0


def test_one_that_cannot_be_handed_over_goes_aside_and_the_others_go_on(service, owner, made_up, hasty, until):
    made_up.add({"id": "demo-a"})
    outbox = service.copy().outbox
    outbox.add(Write(key="demo-n", what="create", at=datetime.now(UTC), actor="human/ada", title="a\0b"))
    for number in range(3):
        service.change("demo-a", "note", f"note {number}")
    until(lambda: not outbox.waits)
    assert [line[-6:] for line in made_up.rows["demo-a"]["notes"].splitlines()] == ["note 0", "note 1", "note 2"]
    aside = shown(service)["demo-n"]
    assert (aside.saving, aside.refused.what) == (None, "create")
    assert aside.refused.problem == "It cannot be handed to the tracker: embedded null byte"
    service.again(aside.refused.name, is_wanted=False)
    assert "demo-n" not in shown(service)


# M2: answers that get lost


@pytest.mark.parametrize("answer", ["killed", "garbled"])
def test_a_report_whose_answer_got_lost_is_there_once_with_its_picture(service, owner, made_up, until, answer):
    made_up.switch(answer, says="2")
    sent = service.submit("With a picture", uploads=[picture()])
    until(lambda: not service.copy().outbox.waits)
    (row,) = made_up.rows.values()
    assert row["id"] == sent.details.id
    assert (made_up.folder / row["notes"].removeprefix("Attachment: ")).read_bytes().startswith(b"\x89PNG")
    assert shown(service)[row["id"]].refused is None


def test_moving_to_the_front_is_done_once_also_when_its_answer_got_lost(service, owner, made_up, hasty, until):
    made_up.add({"id": "demo-a"})
    made_up.switch("killed", says="9")
    service.change("demo-a", "first")
    until(lambda: not service.copy().outbox.waits)
    assert (shown(service)["demo-a"].refused, made_up.rows["demo-a"]["priority"]) == (None, 1)
    assert (made_up.folder / ".beads" / "calls").read_text().split().count("update") == 1


def test_a_report_sent_before_its_id_was_known_is_closed_under_its_first_name(service, owner, made_up, hasty, until):
    first = service.submit("The bell rings twice").details.id
    until(lambda: not service.copy().outbox.waits)
    assert first.startswith("unnamed.")
    service.close(first)
    assert [row["status"] for row in made_up.rows.values()] == ["closed"]


def test_a_tracker_that_always_ends_early_gets_no_report_and_the_person_keeps_it(service, owner, made_up, hasty, until):
    made_up.add({"id": "demo-a"})
    made_up.switch("dies")
    service.submit("With a picture", uploads=[picture()])
    until(lambda: not service.copy().outbox.waits)
    ((key, refused),) = ((key, item.refused) for key, item in shown(service).items() if item.refused)
    assert (refused.what, refused.problem) == ("create", "The tracker ended 5 times without an answer.")
    assert list(made_up.rows) == ["demo-a"]
    assert len(list((made_up.folder / ".beads" / "attachments").rglob("shot.png"))) == 1
    made_up.switch("dies", is_on=False)
    assert service.again(refused.name, is_wanted=True).is_saved
    assert made_up.rows[key]["title"] == "With a picture"


def test_the_pictures_of_a_refused_report_go_with_it_under_either_name(service, owner, made_up):
    made_up.add({"id": "demo-a"})
    made_up.switch("refuses", says="no room")
    with pytest.raises(TrackerError, match="no room"):
        service.submit("With a picture", uploads=[picture()])
    assert list((made_up.folder / ".beads" / "attachments").rglob("*.png")) == []


# M3 and S5: a tracker that does not answer at all, as during a push


@pytest.mark.parametrize("knows", ["an export", "an earlier answer", "nothing"])
def test_a_report_is_kept_at_once_while_the_tracker_says_nothing(service, owner, made_up, until, knows):
    made_up.add({"id": "demo-a"})
    if knows == "an export":
        made_up.export(datetime.now(UTC))
    if knows == "an earlier answer":
        service.board()
        service._copy = None  # hz was started again since
    made_up.switch("hangs")
    began = time.monotonic()
    sent = service.submit("The bell rings twice", uploads=[picture()])
    assert time.monotonic() - began < 6  # nobody waits for the 30 seconds one call may take
    assert (sent.is_saved, sent.status) == (False, "Kept on this Mac")
    assert [write.title for _, write in service.copy().outbox.all()] == ["The bell rings twice"]
    assert sent.details.id.startswith("unnamed." if knows == "nothing" else "demo-")
    made_up.switch("hangs", is_on=False)
    until(lambda: not service.copy().outbox.waits)
    (key,) = set(made_up.rows) - {"demo-a"}
    assert key.startswith("demo-") and key.endswith(sent.details.id[-5:])
    assert made_up.rows[key]["notes"] == f"Attachment: .beads/attachments/{key}/shot.png"
    assert [path.name for path in service.copy().sent_with(made_up.rows[key])] == ["shot.png"]
    assert (made_up.folder / ".beads" / "attachments" / key / "shot.png").exists()
    assert service.get(sent.details.id).details.id == key  # the first name still finds it
    assert service.change(sent.details.id, "note", "And at night").is_saved
    assert made_up.rows[key]["notes"].endswith("And at night")


@pytest.mark.parametrize("has_seen_it", [True, False])
def test_a_change_is_on_the_disk_before_the_tracker_is_asked_anything(service, owner, made_up, until, has_seen_it):
    made_up.add({"id": "demo-a"})
    if has_seen_it:
        assert set(shown(service)) == {"demo-a"}
    made_up.switch("hangs")
    began = time.monotonic()
    assert not service.change("demo-a", "drop").is_saved
    if has_seen_it:
        found = service.board()  # what it said last, with the change on it
        assert ([(item.id, item.group) for item in found.items], found.waiting) == ([("demo-a", "done")], 1)
    assert time.monotonic() - began < 9
    assert len(service.copy().outbox.all()) == 1
    made_up.switch("hangs", is_on=False)
    until(lambda: not service.copy().outbox.waits)
    assert made_up.rows["demo-a"]["status"] == "closed"


def test_who_may_change_an_item_nobody_here_knows_is_checked_before_it_is_changed(
    service, kernel, made_up, until, hasty
):
    made_up.add({"id": "demo-a"}, {"id": "demo-b", "created_by": "human/u-" + "a" * 32})
    made_up.switch("held")
    guest = Principal("u-" + "a" * 32)
    signed_in = CallIdentity(guest, "web-session", "fixture", "hz-web", frozenset({"private:read", "private:write"}))
    current = kernel.resolve(CurrentUser)
    with current.using(signed_in), authenticated(current):
        for key in ("demo-a", "demo-b"):
            assert not service.change(key, "drop").is_saved
        with pytest.raises(TrackerError, match="Only the owner"):
            service.change("demo-b", "note", "x")
        made_up.switch("held", is_on=False)
        until(lambda: not service.copy().outbox.waits)
        assert {key: row["status"] for key, row in made_up.rows.items()} == {"demo-a": "open", "demo-b": "closed"}
    with current.local("cli"), authenticated(current):
        assert shown(service)["demo-a"].refused is None  # not the owner's to hear


def test_a_note_to_an_item_that_does_not_exist_is_not_lost_in_silence(service, owner, made_up, until, hasty):
    made_up.switch("held")
    service.change("demo-typo", "note", "Three long paragraphs")
    made_up.switch("held", is_on=False)
    until(lambda: not service.copy().outbox.waits)
    item = shown(service)["demo-typo"]
    assert (item.refused.problem, item.acts) == ("There is no item demo-typo.", [])
    assert item.refused.text == "Three long paragraphs"


def test_what_the_tracker_refused_is_counted_for_whom_it_concerns_until_it_is_put_away(
    service, kernel, made_up, hasty, until
):
    current = kernel.resolve(CurrentUser)
    signed_in = CallIdentity(
        Principal("u-" + "a" * 32), "web-session", "fixture", "hz-web", frozenset({"private:read", "private:write"})
    )
    made_up.add({"id": "demo-a"})
    made_up.switch("refuses", says="the disk is full")
    with current.using(signed_in), authenticated(current):
        service.submit("From a guest")
        until(lambda: not service.copy().outbox.waits)
        assert (service.board().waiting, service.board().refused) == (0, 1)
    with current.local("cli"), authenticated(current):
        service.change("demo-a", "note", "Three long paragraphs")
        until(lambda: not service.copy().outbox.waits)
        board = service.board()
        named = [item.refused.name for item in board.items if item.refused]
        assert (board.refused, len(named)) == (2, 2)  # a report nobody has is for the owner too
        for left, name in ((1, named[0]), (0, named[1])):
            service.again(name, is_wanted=False)
            assert service.board().refused == left
    with current.using(signed_in), authenticated(current):
        assert service.board().refused == 0


def test_the_words_of_what_was_refused_can_be_read_before_they_are_put_away(service, owner, made_up, hasty, until):
    made_up.add({"id": "demo-a"})
    made_up.switch("refuses", says="the disk is full")
    long = "The bell rings twice. " + "Every word counts. " * 1000
    service.submit(long)
    for text in ("First note\nwith two lines", "Second note"):
        service.change("demo-a", "note", text)
    service.change("demo-typo", "note", "To nobody")
    service.change("demo-typo", "note", "To nobody again")
    until(lambda: not service.copy().outbox.waits)
    items = shown(service)
    ((sent, report),) = ((key, item) for key, item in items.items() if item.refused and item.refused.what == "create")
    assert (report.is_cut, report.body.split()) == (False, long.split())  # it is nowhere else
    read = []
    while said := [item.refused for key, item in shown(service).items() if item.refused and key != sent]:
        read += [refused.text for refused in said]
        service.again(said[0].name, is_wanted=False)
    assert set(read) == {"First note\nwith two lines", "Second note", "To nobody", "To nobody again"}


def test_a_toast_says_only_what_is_true_before_the_tracker_has_it(service, owner, made_up, hasty, until):
    made_up.add({"id": "demo-a"})
    made_up.switch("refuses", says="the disk is full")
    service.change("demo-a", "note", "Hello")
    until(lambda: not service.copy().outbox.waits)
    refused = shown(service)["demo-a"].refused.name
    made_up.switch("refuses", is_on=False)
    made_up.switch("hangs")
    clicked = {
        "note": lambda: service.change("demo-a", "note", "Again"),
        "first": lambda: service.change("demo-a", "first"),
        "reopen": lambda: service.change("demo-a", "reopen"),
        "retry": lambda: service.again(refused, is_wanted=True),
    }
    assert set(clicked) == set(TOASTS)
    for name, click in clicked.items():
        assert not click().is_saved
        # Core says these words whatever the answer was; it takes 40 characters.
        assert TOASTS[name][1] == "Kept, goes to the tracker by itself"
        assert all(len(words) <= 40 for words in TOASTS[name])


# M4: every reader shows the tracker and what is on its way there


def test_a_saved_change_stays_on_the_page_whoever_else_looks(service, owner, made_up, monkeypatch):
    made_up.add({"id": "demo-a"}, {"id": "demo-b", "labels": ["heinzel-issues"], "created_by": owner.owner().id})
    made_up.export(datetime.now(UTC) - 3 * MINUTES)
    new = service.submit("Clock").details.id
    assert service.change("demo-a", "drop").is_saved
    assert service.get("demo-b").title == "demo-b"
    service.overview()
    found = shown(service)
    assert (set(found), found["demo-a"].group) == ({"demo-a", "demo-b", new}, "done")
    assert service.close("demo-b").status == "Done"
    assert shown(service)["demo-b"].group == "done"  # closed on the command line: the page has it too


def test_a_saved_change_stays_on_the_page_without_sm(service, owner, made_up, monkeypatch):
    monkeypatch.setattr(copy_module, "ASKED_AGAIN", timedelta(minutes=1))
    made_up.add({"id": "demo-a", "labels": ["heinzel-issues"], "created_by": owner.owner().id})
    assert shown(service)["demo-a"].group == "next"
    assert service.change("demo-a", "drop").is_saved
    assert [report.status for report in service.overview().reports] == ["Done"]  # as Today reads it
    assert shown(service)["demo-a"].group == "done"


def test_every_reader_shows_what_is_still_on_its_way(service, kernel, owner, made_up, hasty):
    made_up.add({"id": "demo-a", "labels": ["heinzel-issues"], "created_by": owner.owner().id})
    made_up.export(datetime.now(UTC) - 47 * MINUTES)
    made_up.switch("held")
    new = service.submit("Clock").details.id
    service.change("demo-a", "drop")
    board, listed = service.board(), service.overview()
    assert {item.id: (item.group, item.saving) for item in board.items} == {
        "demo-a": ("done", "drop"),
        new: ("next", "create"),
    }
    assert (board.is_old, listed.is_old, board.waiting) == (True, True, 2)
    expected = {"demo-a": ("Done", False), new: ("Kept on this Mac", False)}
    assert {report.details.id: (report.status, report.is_saved) for report in listed.reports} == expected
    assert {key: (service.get(key).status, service.get(key).is_saved) for key in expected} == expected
    table = CliRunner().invoke(build(kernel), ["issues", "list"]).output
    assert "Kept on this Mac" in table and "the tracker does not answer" in " ".join(table.split())


# M5: the words of the command line


def test_the_command_line_says_where_a_report_is(kernel, made_up, monkeypatch, hasty, until):
    made_up.add({"id": "demo-a"})
    made_up.switch("held")
    cli = build(kernel)

    def said(*args):
        answer = CliRunner().invoke(cli, ["issues", *args])
        assert answer.exit_code == 0, answer.output
        return answer.output

    assert said("submit", "The bell rings twice").splitlines() == ["The bell rings twice", KEPT]
    sent = json.loads(said("submit", "Its light stays on", "--json"))
    assert (sent["is_saved"], sent["status"]) == (False, "Kept on this Mac")
    assert said("note", "demo-a", "Hello").strip() == KEPT
    assert "Not started yet" not in said("show", sent["details"]["id"])
    made_up.switch("held", is_on=False)
    until(lambda: all(report["is_saved"] for report in json.loads(said("list", "--json"))["reports"]))
    assert said("show", sent["details"]["id"]).splitlines() == ["Its light stays on", "Not started yet"]


@pytest.mark.parametrize("as_data", [False, True])
def test_the_command_line_reads_the_answer_as_plain_data_too(as_data):
    for is_saved, words in ((True, "Saved."), (False, KEPT)):
        asked = Asked(id="demo-a", is_saved=is_saved)  # a core from 0.9.99 on hands over plain data
        assert str(_render_asked(asked.model_dump(mode="json") if as_data else asked)) == words


def test_a_report_that_was_refused_does_not_read_as_received(kernel, service, owner, made_up, hasty, until):
    made_up.add({"id": "demo-a"})
    made_up.switch("refuses", says="the disk is full")
    service.submit("The bell rings twice")
    until(lambda: not service.copy().outbox.waits)
    (report,) = service.overview().reports
    problem = "The tracker refused: the disk is full"
    assert (report.status, report.is_saved, report.problem) == ("Not sent", False, problem)


# M6 and S7: what is old, or from the future, says nothing about now


@pytest.mark.parametrize("away", [-540 * MINUTES, 43200 * MINUTES])
def test_a_flow_of_another_time_names_nobody_beside_a_fresh_export(service, owner, made_up, away):
    now = datetime.now(UTC)
    made_up.add({"id": "demo-a", "status": "in_progress"})
    step = {"bead": "a", "station": "review", "since": now.isoformat(), "worker": "w"}
    workers = [{"key": "w", "title": "Builder", "place": "Pro"}]
    made_up.export(now, {"as_of": (now + away).isoformat(), "items": [step], "workers": workers})
    found = service.board()
    assert (found.is_old, found.has_flow) == (False, False)
    assert (found.items[0].station, found.items[0].worker) == (None, None)


def test_an_export_from_the_future_is_none(service, owner, made_up):
    made_up.add({"id": "demo-a"})
    now = datetime.now(UTC)
    made_up.export(now + 43200 * MINUTES)
    assert service.change("demo-a", "drop").is_saved
    made_up.add({"id": "demo-b"})
    found = service.board()
    assert {item.id: item.group for item in found.items} == {"demo-a": "done", "demo-b": "next"}
    assert abs(found.as_of - now) < MINUTES
    assert len(service.copy().outbox.all()) == 1  # still remembered


# S1, S2, S4, S8


def test_a_name_no_file_can_have_costs_only_itself(service, owner, made_up, app):
    notes = "Attachment: a\0b\n12:00 0001-01-01 Hello"
    made_up.add({"id": "demo-a"}, {"id": "demo-b", "notes": notes, "labels": ["heinzel-issues"]})
    answer = app.get("/api/issues/board")
    assert answer.status_code == 200, answer.text
    assert {item["id"] for item in answer.json()["items"]} == {"demo-a", "demo-b"}


def test_blocked_is_not_locked(service, kernel, owner, made_up):
    needs = [{"depends_on_id": "demo-a", "type": "blocks"}]
    mine = {"labels": ["heinzel-issues"], "created_by": owner.owner().id}
    made_up.add({"id": "demo-a"}, {"id": "demo-b", "dependencies": needs, **mine})
    said = CliRunner().invoke(build(kernel), ["issues", "close", "demo-b"])
    words = " ".join(said.output.split())
    assert said.exit_code != 0
    assert "The tracker says: cannot close blocked issue: demo-b is blocked by [demo-a]" in words
    assert not any(wrong in words for wrong in ("in use", "without an answer", "--force"))


@pytest.mark.parametrize(
    ("code", "last", "said"),
    [
        (1, "cannot do this: it is odd (use --odd to do it)", "The tracker says: cannot do this: it is odd"),
        (1, "", "The tracker ended without an answer."),
        (2, "goroutine 1 [running]:", "The tracker ended without an answer."),
        (-9, "half a line", "The tracker ended without an answer."),
    ],
)
def test_what_the_tracker_says_last_is_passed_on_but_is_no_refusal(service, owner, monkeypatch, code, last, said):
    ended = subprocess.CompletedProcess([], code, stdout="", stderr=f"Warning: old\n{last}" if last else "")
    monkeypatch.setattr("heinzel_issues._beads.subprocess.run", lambda *_, **__: ended)
    with pytest.raises(LostError) as error:
        service.copy().tracker.run(["close", "demo-a"])
    assert str(error.value) == said


def test_another_folder_waits_until_nothing_is_only_here(service, owner, made_up, hasty, until, tmp_path):
    made_up.add({"id": "demo-a"})
    other = tmp_path / "other"
    (other / ".beads").mkdir(parents=True)
    saved = {}
    editor = SimpleNamespace(write=saved.__setitem__)
    made_up.switch("held")
    service.submit("The bell rings twice")
    with pytest.raises(TrackerError, match="1 change is only on this Mac, for the tracker in .*board"):
        service.connect(editor, str(other))
    said, answers = [], iter(["beads", str(other)])
    prompter = SimpleNamespace(
        choice=lambda *_, **__: next(answers), text=lambda *_, **__: next(answers), say=said.append
    )
    setup(service.settings, prompter, editor, service)  # the same in a terminal
    assert said[0].startswith("1 change is only on this Mac") and said[0].endswith("Nothing was saved.")
    assert (saved, service.board().waiting) == ({}, 1)
    made_up.switch("held", is_on=False)
    until(lambda: not service.copy().outbox.waits)
    assert service.connect(editor, str(other)).folder == str(other)
    assert service.connect(editor, str(made_up.folder)).ready


def moved(made_up, tmp_path, project):
    """The tracker folder at another place; `project` is what the one there says it is."""
    there = tmp_path / "elsewhere"
    made_up.folder.rename(there)
    (there / ".beads" / "metadata.json").write_text(json.dumps({"project_id": project}))
    made_up.folder = there
    return there


def test_what_waits_moves_along_with_the_folder(service, owner, made_up, hasty, until, tmp_path):
    made_up.add({"id": "demo-a"})
    (made_up.folder / ".beads" / "metadata.json").write_text('{"project_id": "p-1"}')
    assert shown(service)
    made_up.switch("held")
    sent = service.submit("The bell rings twice", uploads=[picture()])
    there = moved(made_up, tmp_path, "p-1")
    time.sleep(0.5)  # it is tried again meanwhile; that the folder is gone is no refusal
    assert (service.board().waiting, service.board().refused) == (1, 0)
    made_up.switch("held", is_on=False)
    assert service.connect(SimpleNamespace(write=lambda *_: None), str(there)).ready
    assert sent.details.id in shown(service)
    until(lambda: not service.copy().outbox.waits)
    assert made_up.rows[sent.details.id]["title"] == "The bell rings twice"
    assert shown(service)[sent.details.id].pictures[0].name == "shot.png"


def test_another_tracker_does_not_get_what_waits_for_one_that_is_gone(service, owner, made_up, hasty, tmp_path):
    made_up.add({"id": "demo-a"})
    (made_up.folder / ".beads" / "metadata.json").write_text('{"project_id": "p-1"}')
    made_up.switch("held")
    service.submit("The bell rings twice")
    before, outbox = made_up.folder, service.copy().outbox
    there = moved(made_up, tmp_path, "p-2")
    made_up.switch("held", is_on=False)
    with pytest.raises(TrackerError) as said:
        service.connect(SimpleNamespace(write=lambda *_: None), str(there))
    assert str(said.value).startswith(f"1 change is only on this Mac, for the tracker that was in {before}.")
    assert "put away on the Issues page" in str(said.value)
    assert (len(outbox.all()), list(made_up.rows)) == (1, ["demo-a"])


NOWHERE = SimpleNamespace(write=lambda *_: None)


@pytest.fixture
def waiting(service, owner, made_up, hasty):
    """A tracker with an id of its own, and one report that waits for it; how the folder was called."""
    made_up.add({"id": "demo-a"})
    (made_up.folder / ".beads" / "metadata.json").write_text('{"project_id": "p-1"}')
    assert shown(service)
    made_up.switch("held")
    return service.submit("The bell rings twice").details.id


@pytest.fixture
def restarted(service):
    """Issues as it is after a restart: nothing of what it knew but its settings and the disk."""

    def restart(*, is_off=False):
        settings = service.settings
        service.use(settings.model_copy(update={"tracker": "none"}))
        if not is_off:
            service.use(settings)
        return service

    return restart


def another(made_up, folder):
    """A new tracker in `folder`, with ids that begin the same; the made-up one from now on."""
    (folder / ".beads").mkdir(parents=True)
    (folder / ".beads" / "metadata.json").write_text('{"project_id": "p-2"}')
    made_up.folder = folder
    made_up.add({"id": "demo-new"})
    return folder


def test_it_moves_along_also_when_more_is_asked_for_after_the_move(service, waiting, made_up, until, tmp_path):
    copy = service.copy()
    there = moved(made_up, tmp_path, "p-1")
    for text in ("Once more", "And again"):  # sm's copy of the tracker is still shown, so one can
        copy.write(Write(key="demo-a", what="note", at=datetime.now(UTC), actor="human/ada", text=text))
    made_up.switch("held", is_on=False)
    assert service.connect(NOWHERE, str(there)).ready
    until(lambda: not service.copy().outbox.waits)
    assert (waiting in made_up.rows, made_up.rows["demo-a"]["notes"]) == (True, "Once more\nAnd again")
    # And on to a third place, before anything new was asked for at the second.
    made_up.switch("held")
    service.change("demo-a", "note", "At the second place")
    made_up.folder = made_up.folder.rename(tmp_path / "third")
    made_up.switch("held", is_on=False)
    assert service.connect(NOWHERE, str(made_up.folder)).ready
    until(lambda: not service.copy().outbox.waits)
    assert made_up.rows["demo-a"]["notes"].endswith("At the second place")


@pytest.mark.parametrize("is_chosen", [True, False])
def test_it_moves_along_where_a_link_stays_at_the_old_place(
    service, waiting, made_up, until, tmp_path, restarted, is_chosen
):
    before = made_up.folder
    there = moved(made_up, tmp_path, "p-1")
    before.symlink_to(there)
    made_up.switch("held", is_on=False)
    again = restarted()
    if is_chosen:
        again.connect(NOWHERE, str(there))
    assert waiting in shown(again)
    until(lambda: not again.copy().outbox.waits and waiting in made_up.rows)


def left_behind(service, folder, key, title):
    """What another hz kept for the tracker in `folder` before it ended: nobody carries it now."""
    write = Write(key=key, what="create", at=datetime.now(UTC), actor="human/ada", title=title)
    Outbox(service._state, folder).add(write)


def test_a_new_hz_finds_what_waits_behind_a_link(service, owner, made_up, hasty, until, tmp_path):
    (made_up.folder / ".beads" / "metadata.json").write_text('{"project_id": "p-1"}')
    left_behind(service, made_up.folder, "demo-late1", "It waits")
    before = made_up.folder
    before.symlink_to(moved(made_up, tmp_path, "p-1"))
    assert "demo-late1" in shown(service)
    until(lambda: "demo-late1" in made_up.rows)


def test_what_waits_for_two_trackers_never_gets_mixed(service, owner, made_up, hasty, until, tmp_path):
    first, second = made_up.folder, tmp_path / "elsewhere"
    another(made_up, second)
    left_behind(service, second, "demo-late2", "For the second")
    (first / ".beads" / "metadata.json").write_text('{"project_id": "p-1"}')
    left_behind(service, first, "demo-late1", "For the first")
    second.rename(tmp_path / "away")
    made_up.folder = first
    made_up.add({"id": "demo-a"})
    moved(made_up, tmp_path, "p-1")  # the first one lies now where the second one was
    assert service.connect(NOWHERE, str(second)).ready
    (left,) = service.board().left
    assert left.title == "For the second"
    service.again(left.name, is_wanted=False)
    assert "demo-late1" in shown(service)
    until(lambda: set(made_up.rows) == {"demo-a", "demo-late1"})


def test_a_new_tracker_at_the_old_place_gets_nothing_of_what_waits(
    service, waiting, made_up, until, tmp_path, restarted
):
    before, copy = made_up.folder, service.copy()
    there = moved(made_up, tmp_path, "p-1")
    another(made_up, before)
    copy.carrier.settle(1)
    again = restarted()
    board = again.board()
    assert ([item.id for item in board.items], [left.title for left in board.left]) == (
        ["demo-new"],
        ["The bell rings twice"],
    )
    again.copy().carrier.settle(1)
    assert list(made_up.rows) == ["demo-new"]
    # What is asked for now would wait among it for the wrong tracker.
    with pytest.raises(TrackerError, match="another tracker lies there now"):
        again.submit("For the new one")
    made_up.folder = there
    made_up.switch("held", is_on=False)
    assert again.connect(NOWHERE, str(there)).ready
    until(lambda: not again.copy().outbox.waits)
    assert waiting in made_up.rows


def test_a_new_tracker_at_the_old_place_starts_afresh_once_nothing_waits(
    service, waiting, made_up, until, tmp_path, restarted
):
    made_up.switch("held", is_on=False)
    until(lambda: not service.copy().outbox.waits)
    before = made_up.folder
    moved(made_up, tmp_path, "p-1")
    another(made_up, before)
    again = restarted()
    again.submit("For the new one")
    until(lambda: not again.copy().outbox.waits)
    titles = {"demo-new", "For the new one"}
    assert {row["title"] for row in made_up.rows.values()} == {item.title for item in shown(again).values()} == titles


@pytest.mark.parametrize("is_off", [False, True])
def test_what_waits_for_a_tracker_that_is_gone_for_good_can_be_put_away(
    service, waiting, made_up, tmp_path, restarted, kernel, is_off
):
    service.copy().write(Write(key="demo-a", what="note", at=datetime.now(UTC), actor="human/ada", text="Of no use"))
    made_up.folder.rename(tmp_path / "deleted")
    again = restarted(is_off=is_off)
    board = again.board()
    assert (board.ready, [(left.what, left.item, left.title, left.text) for left in board.left]) == (
        False,
        [("create", None, "The bell rings twice", ""), ("note", "demo-a", "", "Of no use")],
    )
    other = another(made_up, tmp_path / "other")
    with pytest.raises(TrackerError, match="put away on the Issues page"):
        again.connect(NOWHERE, str(other))
    with pytest.raises(TrackerError, match="is not there"):
        again.again(board.left[0].name, is_wanted=True)
    rights = frozenset({"private:read", "private:write"})
    guest = CallIdentity(Principal("u-" + "a" * 32), "web-session", "fixture", "hz-web", rights)
    current = kernel.resolve(CurrentUser)
    with current.using(guest), authenticated(current):
        assert again.board().left == []
        with pytest.raises(TrackerError, match="no longer here"):
            again.again(board.left[0].name, is_wanted=False)
    for left in board.left:
        assert not again.again(left.name, is_wanted=False).is_saved
    assert again.board().left == []
    assert again.connect(NOWHERE, str(other)).ready
    assert list(shown(again)) == ["demo-new"]


def test_what_is_put_away_while_the_carrier_has_it_in_hand_does_not_come_back(
    service, waiting, made_up, tmp_path, restarted, monkeypatch
):
    in_hand, go_on, begin = threading.Event(), threading.Event(), beads_module._begin

    def held(write, turn):
        in_hand.set()
        assert go_on.wait(30)
        begin(write, turn)

    carrier = service.copy().carrier
    with (carrier.outbox.folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # no try is under way while the tracker comes free
        monkeypatch.setattr(beads_module, "_begin", held)
        made_up.switch("held", is_on=False)
    carrier.wake()
    assert in_hand.wait(30)
    made_up.folder.rename(tmp_path / "deleted")
    again = restarted()
    (left,) = again.board().left
    again.again(left.name, is_wanted=False)
    go_on.set()
    with (carrier.outbox.folder / "lock").open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # the carrier holds it until it is done with what it had in hand
    assert again.board().left == []
    assert again.connect(NOWHERE, str(another(made_up, tmp_path / "other"))).ready


@pytest.mark.parametrize("is_given_up", [False, True])
def test_setup_shows_the_words_and_asks_before_they_are_given_up(service, waiting, made_up, tmp_path, is_given_up):
    made_up.folder.rename(tmp_path / "deleted")
    other, said, asked, saved = another(made_up, tmp_path / "other"), [], [], {}

    def confirm(question, *, default=True):
        asked.append((question, default))
        return is_given_up or len(asked) > 1

    answers = iter(["beads", str(other), ""])
    prompter = SimpleNamespace(
        choice=lambda *_, **__: next(answers), text=lambda *_, **__: next(answers), say=said.append, confirm=confirm
    )
    setup(service.settings, prompter, SimpleNamespace(write=lambda key, value: saved.setdefault(key, value)), service)
    assert "“The bell rings twice”" in " ".join(said)
    assert asked[0] == ("Put it away? Its words are lost then.", False)
    assert ("issues.tracker" in saved, service.only_here() == "") == (is_given_up, is_given_up)


@pytest.fixture
def asks(service):
    """`hz setup issues` for a folder, with `meanwhile` going on while the person thinks: what it said and saved."""

    def run(folder, meanwhile):
        said, saved, answers = [], {}, iter(["beads", str(folder)])

        def text(_question, *, default=""):
            answer = next(answers, None)
            if answer is None:  # the last question, about the clone
                meanwhile()
            return answer or default

        prompter = SimpleNamespace(
            choice=lambda *_, **__: next(answers), text=text, say=said.append, confirm=lambda *_, **__: True
        )
        setup(service.settings, prompter, SimpleNamespace(write=saved.__setitem__), service)
        return said, saved

    return run


def test_setup_gives_up_only_what_it_has_shown(service, waiting, made_up, tmp_path, asks):
    copy = service.copy()
    made_up.folder.rename(tmp_path / "deleted")
    late = Write(key="demo-a", what="note", at=datetime.now(UTC), actor="human/ada", text="Sent from the open app")
    said, saved = asks(another(made_up, tmp_path / "other"), lambda: copy.write(late))
    assert (saved, [left.title or left.text for left in service.stranded()]) == (
        {},
        ["The bell rings twice", "Sent from the open app"],
    )
    assert "Sent from the open app" not in " ".join(said) and said[-1].endswith("Nothing was saved.")


def test_setup_leaves_nothing_behind_when_the_old_tracker_comes_back(service, waiting, made_up, tmp_path, asks):
    before, away = made_up.folder, made_up.folder.rename(tmp_path / "away")
    said, saved = asks(another(made_up, tmp_path / "other"), lambda: away.rename(before))
    assert (saved, len(service.copy().outbox.left), said[-1].endswith("Nothing was saved.")) == ({}, 1, True)


def test_setup_asks_again_when_something_came_that_was_not_there_before(service, owner, made_up, hasty, tmp_path, asks):
    made_up.add({"id": "demo-a"})
    other = tmp_path / "other"
    (other / ".beads").mkdir(parents=True)

    def meanwhile():
        made_up.switch("held")
        service.submit("Sent from the open app")

    said, saved = asks(other, meanwhile)
    assert (saved, len(service.copy().outbox.left)) == ({}, 1)
    assert said[-1].startswith("1 change is only on this Mac") and said[-1].endswith("Nothing was saved.")


def test_switching_it_off_says_what_still_waits(service, owner, made_up, hasty):
    made_up.add({"id": "demo-a"})
    made_up.switch("held")
    service.submit("The bell rings twice")
    said = []
    prompter = SimpleNamespace(choice=lambda *_, **__: "none", say=said.append)
    setup(service.settings, prompter, SimpleNamespace(write=lambda *_: None), service)
    service.use(service.settings.model_copy(update={"tracker": "none"}))
    with pytest.raises(TrackerError, match="Pick that folder again first"):
        service.leave(made_up.folder.parent)
    assert said == [
        "Issue tracking is off. 1 change is kept on this Mac; it goes to the tracker once that is switched on again."
    ]


def test_a_new_id_begins_as_the_tracker_says_not_as_most_items_do(service, owner, made_up):
    made_up.add(*({"id": f"old-{letter}"} for letter in "abc"))
    assert len(service.board().items) == 3
    assert service.submit("The bell rings twice").details.id.startswith("demo-")


def test_a_refused_beginning_is_asked_for_and_the_next_report_goes_through(service, owner, made_up):
    made_up.add(*({"id": f"old-{letter}"} for letter in "abc"))
    made_up.export(datetime.now(UTC))  # it is all that is known, so the tracker was never asked
    with pytest.raises(TrackerError, match="prefix mismatch"):
        service.submit("The bell rings twice")
    assert service.submit("The bell rings twice").details.id.startswith("demo-")


def test_an_id_that_reads_as_an_option_never_reaches_the_tracker(service, owner, made_up):
    made_up.add({"id": "demo-other"}, {"id": "--id=demo-other"})
    made_up.export(datetime.now(UTC))
    with pytest.raises(TrackerError, match="There is no item --id=demo-other"):
        service.change("--id=demo-other", "drop")
    outbox = service.copy().outbox
    name = outbox.add(Write(key="--id=demo-other", what="drop", at=datetime.now(UTC), actor="human/ada"))
    service.copy().carrier.settle(10)
    assert outbox.get(name).problem == "There is no item --id=demo-other."
    assert not (made_up.folder / ".beads" / "calls").exists()


def test_the_tracker_itself_holds_the_lock_while_it_writes(service, owner, made_up, monkeypatch):
    made_up.add({"id": "demo-a"})
    handed, whole = [], subprocess.run

    def run(args, **more):
        handed.append((args[1], len(more["pass_fds"])))
        return whole(args, **more)

    monkeypatch.setattr("heinzel_issues._beads.subprocess.run", run)
    assert service.change("demo-a", "first").is_saved
    assert ("update", 1) in handed  # so hz may end first, and nobody else begins before the tracker is done


# S3: who is meant by "you"


def test_you_are_only_the_person_who_looks(service, kernel, made_up):
    current = kernel.resolve(CurrentUser)
    owner, guest = current.owner().id, "u-" + "a" * 32
    made_up.add(
        {"id": "demo-mine", "created_by": f"human/{owner}", "metadata": {"by": "human"}},
        {"id": "demo-told", "created_by": "agent/builder", "metadata": {"via": "owner"}},
        {"id": "demo-outside", "created_by": "human/ada", "metadata": {"by": "human"}},
        {"id": "demo-agent", "created_by": "agent/builder", "metadata": {"by": "agent", "via": "work"}},
        {"id": "demo-guest", "created_by": f"human/{guest}", "metadata": {"by": "human"}},
        {"id": "demo-found", "created_by": f"heinzel/{owner}", "metadata": {"by": "heinzel", "via": "work"}},
        {"id": "demo-both", "created_by": f"heinzel/{guest}", "metadata": {"by": "heinzel", "via": "work"}},
    )
    with current.local("cli"), authenticated(current):
        mine = {key for key, item in shown(service).items() if item.is_yours}
    assert mine == {"demo-mine", "demo-told", "demo-outside"}  # who that person was, the tracker does not say
    signed_in = CallIdentity(Principal(guest), "web-session", "fixture", "hz-web", frozenset({"private:read"}))
    with current.using(signed_in), authenticated(current):
        assert {key: item.is_yours for key, item in shown(service).items()} == {"demo-guest": True, "demo-both": False}
