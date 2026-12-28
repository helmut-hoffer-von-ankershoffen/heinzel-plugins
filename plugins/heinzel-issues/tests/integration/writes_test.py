"""The board and every change to it, through the app and the command line, with a tracker that is sometimes in use."""

import base64
import json
import time
from datetime import UTC, datetime, timedelta

import anyio
import pytest
from fastapi.testclient import TestClient
from heinzel import CallIdentity, CurrentUser, Notifications, Principal
from heinzel.heads import mcp, web
from heinzel.heads.cli import build
from mcp import Client
from typer.testing import CliRunner

import heinzel_issues._copy as copy_module
from heinzel_issues import TrackerError, watch
from heinzel_issues._identity import authenticated

pytestmark = pytest.mark.integration

TOKEN = "t" * 43


def rows(board):
    return {row["id"]: row for row in json.loads((board / ".beads" / "fake.json").read_text())}


def add(board, *items):
    """Put items into the tracker that others wrote."""
    file = board / ".beads" / "fake.json"
    found = json.loads(file.read_text()) if file.exists() else []
    now = datetime.now(UTC).isoformat()
    for item in items:
        found.append(
            {"title": item["id"], "status": "open", "labels": [], "created_at": now, "updated_at": now, **item}
        )
    file.write_text(json.dumps(found))


def hold(board, is_held=True):
    file = board / ".beads" / "held"
    file.touch() if is_held else file.unlink()


def shown(service, key):
    return next(item for item in service.board().items if item.id == key)


def until(check, seconds=10):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.02)


def test_the_owner_steers_every_report_from_the_app(kernel, board):
    add(board, {"id": "demo-a"}, {"id": "demo-b", "labels": ["next"]})
    ui = TestClient(web.build(kernel, port=8000, token=TOKEN, static=None), base_url="http://127.0.0.1:8000")
    ui.headers["Authorization"] = f"Bearer {TOKEN}"

    def ask(operation, **values):
        answer = ui.post(f"/api/issues/{operation}", json=values)
        assert answer.status_code == 200, answer.text
        assert answer.json() == {"id": values["id"], "is_saved": True}

    ask("first", id="demo-a")
    row = rows(board)["demo-a"]
    assert (row["priority"], row["labels"]) == (1, ["next"])
    assert datetime.fromisoformat(row["metadata"]["next_at"]) <= datetime.now(UTC)
    ask("note", id="demo-a", text=" Only on the phone.\n")
    assert rows(board)["demo-a"]["notes"].endswith(f"{datetime.now():%Y-%m-%d} Only on the phone.")  # noqa: DTZ005 - as a clock on the wall
    ask("drop", id="demo-a")
    assert rows(board)["demo-a"]["close_reason"] == "Not needed any more"
    ask("reopen", id="demo-a")
    assert (rows(board)["demo-a"]["status"], rows(board)["demo-a"]["labels"]) == ("open", ["next"])
    found = ui.get("/api/issues/board").json()
    assert [item["id"] for item in found["items"]] == ["demo-a", "demo-b"]  # priority 1 stays
    assert found["items"][0]["notes"][0]["text"] == "Only on the phone."
    assert found["items"][0]["acts"] == ["note", "first", "drop"]
    (before,) = found["items"][0]["reopened"]
    assert (before["outcome"], before["is_by_you"]) == ("Not needed any more", True)
    assert before["done_at"] <= before["at"]
    ask("drop", id="demo-a")
    ask("reopen", id="demo-a")
    assert len(ui.get("/api/issues/board").json()["items"][0]["reopened"]) == 2
    assert ui.post("/api/issues/note", json={"id": "demo-a", "text": "  "}).status_code != 200
    assert "no item demo-x" in ui.post("/api/issues/first", json={"id": "demo-x"}).text


def test_a_change_waits_for_a_held_tracker_and_shows_at_once(service, owner, board, monkeypatch):
    monkeypatch.setattr(
        "heinzel_issues._copy.Copy.write",
        lambda self, write, _=0, whole=copy_module.Copy.write: whole(self, write, 0.2),
    )
    add(board, {"id": "demo-a", "priority": 3}, {"id": "demo-b", "priority": 2})
    assert [item.id for item in service.board().items] == ["demo-b", "demo-a"]
    hold(board)
    assert not service.change("demo-a", "first").is_saved
    found = service.board()
    assert ([item.id for item in found.items], found.waiting) == (["demo-a", "demo-b"], 1)
    assert found.items[0].saving == "first"
    assert rows(board)["demo-a"]["priority"] == 3
    hold(board, is_held=False)
    until(lambda: service.board().waiting == 0)
    assert rows(board)["demo-a"]["priority"] == 1
    assert (shown(service, "demo-a").saving, shown(service, "demo-a").place) == (None, 1)


def test_a_report_sent_while_the_tracker_is_held_is_filed_once_with_its_id(service, owner, board, monkeypatch):
    monkeypatch.setattr(
        "heinzel_issues._copy.Copy.write",
        lambda self, write, _=0, whole=copy_module.Copy.write: whole(self, write, 0.2),
    )
    service.copy().learn()  # as at the start: a slow machine otherwise gives the report a name for now
    hold(board)
    report = service.submit("The door bell rings twice", kind="bug")
    key = report.details.id
    assert (report.status, report.is_saved, key.startswith("demo-")) == ("Kept on this Mac", False, True)
    assert service.get(key).title == "The door bell rings twice"  # its words are here already
    hold(board, is_held=False)
    (board / ".beads" / "cut-off").touch()  # and the first answer of the tracker gets lost
    until(lambda: not service.copy().outbox.waits)
    assert list(rows(board)) == [key]
    assert (board / ".beads" / "calls").read_text().count("create") > 1
    item = shown(service, key)
    assert (item.is_yours, item.group, item.saving, item.refused) == (True, "next", None, None)


def test_a_note_whose_answer_got_lost_is_not_written_twice(service, owner, board):
    add(board, {"id": "demo-a"})
    (board / ".beads" / "cut-off").touch()
    assert service.change("demo-a", "note", "Only once").is_saved
    assert rows(board)["demo-a"]["notes"].count("Only once") == 1


def test_a_refusal_in_time_changes_nothing_and_says_why(service, owner, board):
    add(board, {"id": "demo-a"})
    before = rows(board)
    (board / ".beads" / "refuses").write_text("the disk is full")
    with pytest.raises(TrackerError, match="The tracker refused: the disk is full"):
        service.change("demo-a", "drop")
    with pytest.raises(TrackerError, match="the disk is full"):
        service.submit("With a picture", uploads=[heinzel_upload()])
    assert rows(board) == before
    assert service.copy().outbox.all() == []  # the person was told; nothing is tried behind their back
    assert list((board / ".beads" / "attachments").rglob("*.png")) == []
    assert (shown(service, "demo-a").group, shown(service, "demo-a").refused) == ("next", None)


def heinzel_upload():
    from heinzel_issues import Attachment

    return Attachment(name="shot.png", content=b"\x89PNG\r\n\x1a\nfake")


def test_a_late_refusal_stands_on_the_report_until_it_is_tried_again_or_put_away(service, owner, board, monkeypatch):
    quick = copy_module.Copy.write
    monkeypatch.setattr("heinzel_issues._copy.Copy.write", lambda self, write, _=0: quick(self, write, 0))
    add(board, {"id": "demo-a"}, {"id": "demo-b"})
    service.board()
    hold(board)
    service.change("demo-a", "drop")
    service.change("demo-b", "note", "Hello")
    (board / ".beads" / "refuses").write_text("no room")
    hold(board, is_held=False)
    until(lambda: not service.copy().outbox.waits)
    first, second = shown(service, "demo-a"), shown(service, "demo-b")
    assert (first.group, first.refused.what, first.refused.problem) == ("next", "drop", "The tracker refused: no room")
    assert second.notes == []
    with pytest.raises(TrackerError, match="no room"):
        service.again(first.refused.name, is_wanted=True)
    assert not service.again(second.refused.name, is_wanted=False).is_saved
    assert shown(service, "demo-b").refused is None
    (board / ".beads" / "refuses").unlink()
    assert service.again(first.refused.name, is_wanted=True).is_saved
    assert shown(service, "demo-a").where == "not_planned"
    with pytest.raises(TrackerError, match="no longer here"):
        service.again(first.refused.name, is_wanted=True)


def test_what_a_closed_app_left_behind_is_carried_by_the_background_check(service, kernel, owner, board, monkeypatch):
    add(board, {"id": "demo-a"})
    copy = service.copy()
    monkeypatch.setattr(copy.carrier, "wake", lambda: None)
    monkeypatch.setattr(
        "heinzel_issues._copy.Copy.write", lambda self, write, _=0, whole=copy_module.Copy.write: whole(self, write, 0)
    )
    assert not service.change("demo-a", "first").is_saved
    assert rows(board)["demo-a"]["labels"] == []
    service._copy = None  # another process, with a memory of its own
    with owner.local("daemon"):
        assert watch(service, kernel, owner)["checked"]
    assert rows(board)["demo-a"]["labels"] == ["next"]


@pytest.mark.parametrize("is_fresh", [True, False])
def test_looking_at_one_report_loses_nothing_the_copy_does_not_have(
    service, owner, board, tmp_path, monkeypatch, is_fresh
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "sm"))
    now, age = datetime.now(UTC), timedelta(seconds=30) if is_fresh else timedelta(hours=1)
    stamps = {"created_at": (now - timedelta(days=2)).isoformat(), "updated_at": now.isoformat(), "status": "open"}
    row = {"id": "demo-a", "title": "Title a", **stamps}
    add(board, row)
    export(board, tmp_path / "sm" / "steuermaschine" / "harbor", now - age, row)
    new = service.submit("Clock").details.id
    assert service.change("demo-a", "first").is_saved
    service.get(new)
    service.overview()
    hold(board)  # so an old copy is all there is
    found = {item.id: item for item in service.board().items}
    assert set(found) == {"demo-a", new}
    assert "next" in found["demo-a"].labels


class Notices:
    def __init__(self):
        self.sent = []

    def emit(self, kind, title, body="", **fields):
        self.sent.append((title, fields["route"]))
        return object()


def test_the_owner_hears_what_became_of_their_own_requests_and_of_nothing_else(
    service, owner, board, tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "sm"))
    monkeypatch.setattr("heinzel_issues._service.version", lambda _name: "0.9.99rc53")
    folder, now = tmp_path / "sm" / "steuermaschine" / "harbor", datetime.now(UTC)
    stamps = {"created_at": (now - timedelta(days=2)).isoformat(), "updated_at": now.isoformat(), "status": "open"}
    beads = {key: {"id": f"demo-{key}", "title": f"Title {key}", **stamps} for key in "abcd"}
    for key in "abc":
        beads[key]["metadata"] = {"via": "owner"}
    steps = {}
    notices = Notices()

    def check():
        export(board, folder, now, *beads.values())
        flow = {"format": 1, "as_of": now.isoformat(), "workers": []}
        items = [{"bead": key, "repo": "core", **step} for key, step in steps.items()]
        (folder / "flow.json").write_text(json.dumps({**flow, "items": items}))
        before = len(notices.sent)
        service.watch(notices)
        return notices.sent[before:]

    def close(key, reason="Done"):
        beads[key] |= {"status": "closed", "closed_at": now.isoformat(), "close_reason": reason}

    page = "/plugins/issues/board"
    assert check() == []
    steps |= {"a": {"station": "building"}, "d": {"station": "building"}}
    assert check() == [("Work began: Title a", f"{page}?report=demo-a")]
    close("a")
    close("c", "Not needed any more")  # not done, so nobody says that it is
    steps["a"] = {"station": "main"}
    assert check() == [("Done: Title a", f"{page}?report=demo-a")]
    steps |= {"a": {"station": "candidate", "version": "0.9.99rc54"}, "b": {"station": "review"}}
    assert check() == [("2 of your requests moved on", page)]
    monkeypatch.setattr("heinzel_issues._service.version", lambda _name: "0.9.99rc54")
    assert check() == [("On your Mac: Title a", f"{page}?report=demo-a")]
    assert check() == []


def test_done_again_within_a_day_is_told_again(service, kernel, owner, board):
    key = service.submit("Clock").details.id
    notices = kernel.resolve(Notifications)  # core's own, which drop a key they had within a day

    def close(reason):
        row = rows(board)[key]
        now = datetime.now(UTC).isoformat()
        row |= {"status": "closed", "closed_at": now, "updated_at": now, "close_reason": reason}
        (board / ".beads" / "fake.json").write_text(json.dumps([row]))
        service.watch(notices)

    service.watch(notices)
    close("It has numbers")
    service.change(key, "reopen")
    service.watch(notices)
    close("It has bigger numbers")
    said = [notice.body for notice in notices.recent() if notice.title == "Done: Clock"]
    assert sorted(said) == ["You asked for this. It has bigger numbers.", "You asked for this. It has numbers."]


def test_what_an_older_version_remembered_goes_with_the_first_look(service, owner):
    old = service._state / "issues" / "watch.json"  # it held the titles, and nothing reads it any more
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text("{}")
    assert service.watch(Notices()).checked
    assert not old.exists()


def test_a_tracker_in_use_is_looked_at_again_later(service, owner, board):
    report = service.submit("Clock")
    notices = Notices()
    assert service.watch(notices).checked
    hold(board)
    assert not service.watch(notices).checked
    hold(board, is_held=False)
    begun = rows(board)
    begun[report.details.id]["status"] = "in_progress"
    (board / ".beads" / "fake.json").write_text(json.dumps(list(begun.values())))
    assert service.watch(notices).noticed == 1
    assert notices.sent == [("Work began: Clock", f"/plugins/issues/board?report={report.details.id}")]


def test_everybody_else_sees_and_closes_only_their_own(service, kernel, board):
    current = kernel.resolve(CurrentUser)
    add(board, {"id": "demo-a", "metadata": {"via": "owner"}}, {"id": "demo-b"})

    def signed_in(principal, *permissions):
        return CallIdentity(principal, "web-session", "fixture", "hz-web", frozenset(permissions))

    guest = Principal("u-" + "a" * 32)
    with current.using(signed_in(guest, "private:read", "private:write")), authenticated(current):
        own = service.submit("A wish of a guest").details.id
        found = service.board()
        assert [(item.id, item.is_yours, item.acts) for item in found.items] == [(own, True, ["drop"])]
        for act in ("note", "first", "drop", "reopen"):
            with pytest.raises(TrackerError, match="There is no item demo-a"):
                service.change("demo-a", act, "x")
        with pytest.raises(TrackerError, match="Only the owner"):
            service.change(own, "first")
        assert service.change(own, "drop").is_saved
    with current.using(signed_in(current.owner(), "private:read")), authenticated(current):
        found = {item.id: item for item in service.board().items}
        assert set(found) == {"demo-a", "demo-b", own}  # the owner sees the whole tracker; "yours" is their own
        assert (found["demo-a"].is_yours, found["demo-b"].is_yours, found[own].is_yours) == (True, False, False)
        assert all(item.acts == [] for item in found.values())
        with pytest.raises(TrackerError, match="Only the owner"):
            service.change("demo-a", "drop")


def test_a_refused_change_of_the_owner_is_nobody_elses(service, kernel, board, monkeypatch):
    current = kernel.resolve(CurrentUser)
    add(board, {"id": "demo-a"})
    monkeypatch.setattr(
        "heinzel_issues._copy.Copy.write", lambda self, write, _=0, whole=copy_module.Copy.write: whole(self, write, 0)
    )
    with current.local("cli"), authenticated(current):
        (board / ".beads" / "refuses").write_text("no")
        service.change("demo-a", "drop")
        until(lambda: not service.copy().outbox.waits)
        name = shown(service, "demo-a").refused.name
    guest = CallIdentity(Principal("u-" + "a" * 32), "web-session", "fixture", "hz-web", frozenset({"private:write"}))
    with current.using(guest), authenticated(current), pytest.raises(TrackerError, match="no longer here"):
        service.again(name, is_wanted=False)


def test_a_heinzel_in_a_chat_gets_no_new_right(kernel):
    async def scenario():
        async with Client(mcp.build(kernel, transport="stdio")) as agent:
            return {tool.name for tool in (await agent.list_tools()).tools}

    tools = anyio.run(scenario)
    assert "issues_submit" in tools
    assert not tools & {f"issues_{name}" for name in ("board", "note", "first", "reopen", "drop", "retry", "dismiss")}


def test_the_command_line_shows_the_board_and_says_what_became_of_a_change(kernel, board):
    add(board, {"id": "demo-a", "title": "A darker line", "issue_type": "bug"})
    cli = build(kernel)
    listed = CliRunner().invoke(cli, ["issues", "board"])
    assert listed.exit_code == 0, listed.output
    assert "A darker line" in listed.output and "Next" in listed.output
    assert "Saved." in CliRunner().invoke(cli, ["issues", "first", "demo-a"]).output


def export(board, folder, taken_at, *items):
    folder.mkdir(parents=True, exist_ok=True)
    table = {"format": 1, "taken_at": taken_at.isoformat(), "tracker": str(board), "beads": list(items), "ready": None}
    (folder / "tracker.json").write_text(json.dumps(table))


def test_a_fresh_export_is_read_an_old_one_only_when_the_tracker_is_silent(
    service, owner, board, tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "sm"))
    folder, now = tmp_path / "sm" / "steuermaschine" / "harbor", datetime.now(UTC)
    stamps = {"created_at": now.isoformat(), "updated_at": now.isoformat(), "status": "open"}
    item = {
        "id": "demo-a",
        "title": "From the export",
        "labels": ["heinzel-issues"],
        "created_by": owner.owner().id,
        **stamps,
    }
    add(board, {"id": "demo-a", "title": "From the tracker"})
    export(board, folder, now, item)
    assert [entry.title for entry in service.board().items] == ["From the export"]
    assert [report.title for report in service.overview().reports] == ["From the export"]
    assert not (board / ".beads" / "calls").exists()  # the tracker itself was left alone
    old = now - timedelta(minutes=47)
    export(board, folder, old, item)
    found = service.board()
    assert ([entry.title for entry in found.items], found.is_old) == (["From the tracker"], False)
    hold(board)
    found = service.board()  # its last answer still stands
    assert ([entry.title for entry in found.items], found.is_old) == (["From the tracker"], False)
    service._copy = None  # and after a restart there is only the old export
    found = service.board()
    assert ([entry.title for entry in found.items], found.is_old, found.as_of) == (["From the export"], True, old)
    (folder / "tracker.json").unlink()
    found = service.board()
    assert (found.ready, found.problem) == (False, "The tracker is in use at the moment; try again in a minute or two.")


@pytest.mark.parametrize("sm_says", ["nothing", "something old"])
def test_without_a_fresh_flow_only_the_tracker_says_what_is_worked_on(
    service, owner, board, tmp_path, monkeypatch, sm_says
):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "sm"))
    folder, now = tmp_path / "sm" / "steuermaschine" / "harbor", datetime.now(UTC)
    stamps = {"created_at": now.isoformat(), "updated_at": now.isoformat()}
    begun = {"id": "demo-a", "title": "Begun", "status": "in_progress", "started_at": now.isoformat(), **stamps}
    waiting = {"id": "demo-b", "title": "Waiting", "status": "open", **stamps}
    export(board, folder, now, begun, waiting)
    step = {"bead": "b", "station": "review", "since": now.isoformat(), "worker": "w"}
    flow = {"format": 1, "items": [step], "workers": [{"key": "w", "title": "Builder"}]}
    if sm_says == "something old":
        (folder / "flow.json").write_text(json.dumps({**flow, "as_of": (now - timedelta(minutes=16)).isoformat()}))
    found = service.board()
    assert (found.has_flow, found.is_old) == (False, False)
    assert {item.title: (item.group, item.station, item.worker) for item in found.items} == {
        "Begun": ("now", None, None),
        "Waiting": ("next", None, None),
    }
    (folder / "flow.json").write_text(json.dumps({**flow, "as_of": now.isoformat()}))
    found = service.board()
    assert found.has_flow
    assert {item.title: item.group for item in found.items} == {"Begun": "now", "Waiting": "now"}


def test_an_old_flow_says_only_what_cannot_have_changed(service, owner, board, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "sm"))
    folder, now = tmp_path / "sm" / "steuermaschine" / "harbor", datetime.now(UTC)
    add(
        board,
        {"id": "demo-a", "status": "in_progress"},
        {"id": "demo-b", "status": "closed", "closed_at": now.isoformat()},
        {"id": "demo-c", "status": "closed", "closed_at": now.isoformat()},
    )
    old = (now - timedelta(hours=1)).isoformat()
    export(board, folder, now - timedelta(hours=1))
    items = [
        {"bead": "a", "station": "review", "since": old, "worker": "w"},
        {"bead": "b", "station": "released", "version": "0.9.98"},
        {"bead": "c", "station": "main"},
    ]
    flow = {"format": 1, "as_of": old, "items": items, "workers": [{"key": "w", "title": "Builder"}]}
    (folder / "flow.json").write_text(json.dumps(flow))
    found = {item.id: item for item in service.board().items}
    assert (found["demo-a"].station, found["demo-a"].worker) == (None, None)
    assert (found["demo-b"].where, found["demo-b"].version) == ("released", "0.9.98")
    assert found["demo-c"].where is None  # it may be in a version by now


def test_a_picture_travels_as_a_preview_and_only_with_ones_own_report(service, owner, board):
    small = b"\xff\xd8\xff" + b"small picture"
    report = service.submit("With files", uploads=[a_file("shot.jpg", small), a_file("log.txt", b"hello")])
    item = shown(service, report.details.id)
    assert [(picture.name, base64.b64decode(picture.data.partition(",")[2])) for picture in item.pictures] == [
        ("shot.jpg", small)
    ]
    assert item.files == ["log.txt"]
    row = rows(board)[report.details.id]
    add(board, {"id": "demo-other", "notes": row["notes"] + "\nAttachment: ../../../etc/hosts"})
    other = shown(service, "demo-other")
    assert [(picture.name, picture.data) for picture in other.pictures] == [("shot.jpg", "")]
    assert other.files == ["log.txt"]  # nothing outside the attachments is even named


def a_file(name, content):
    from heinzel_issues import Attachment

    return Attachment(name=name, content=content)
