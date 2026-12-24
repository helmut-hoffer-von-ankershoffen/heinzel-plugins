"""Nothing a person asked for is lost, done twice, or shown as saved while it is not, whatever the tracker does."""

import json
import subprocess
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from heinzel import CallIdentity, CurrentUser, Principal
from heinzel.heads import web
from heinzel.heads.cli import build
from typer.testing import CliRunner

import heinzel_issues._copy as copy_module
from heinzel_issues import Asked, Attachment, TrackerError, _render_asked, report_fields, setup
from heinzel_issues._identity import authenticated
from heinzel_issues._outbox import Write

pytestmark = pytest.mark.integration

TOKEN = "t" * 43
KEPT = "Kept on this Mac, goes to the tracker as soon as it answers."
MINUTES = timedelta(minutes=1)


@pytest.fixture
def hasty(monkeypatch):
    """Nobody waits for the tracker: what is asked for goes on beside them."""
    whole = copy_module.Copy.write
    monkeypatch.setattr("heinzel_issues._copy.Copy.write", lambda self, write: whole(self, write, 0))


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
    assert "Three long paragraphs" in item.body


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
    assert "Received" not in said("show", sent["details"]["id"])
    made_up.switch("held", is_on=False)
    until(lambda: all(report["is_saved"] for report in json.loads(said("list", "--json"))["reports"]))
    assert said("show", sent["details"]["id"]).splitlines() == ["Its light stays on", "Received"]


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
    assert said.exit_code != 0
    assert "it is blocked by demo-a" in said.output and "in use" not in said.output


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
