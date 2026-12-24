"""The outbox: kept before it is sent, one at a time and in order, never twice, and nothing lost when hz stops."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from heinzel_issues._contract import TrackerError
from heinzel_issues._outbox import KEPT, Carrier, HeldError, Outbox, Write, lay_over

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 24, 15, 0, tzinfo=UTC)
LATER = NOW + timedelta(seconds=5)


def write(key="demo-a", what="note", **more):
    return Write(key=key, what=what, at=NOW, actor="human/ada", **more)


@pytest.fixture
def outbox(tmp_path):
    return Outbox(tmp_path / "state", tmp_path / "board")


def carry(outbox, perform, at=LATER):
    return outbox.flush(perform, lambda: at)


def taken(write, turn):
    turn.remember()
    return {"id": write.key, "title": "T", "status": "open", "notes": write.text}


def test_a_write_is_on_the_disk_before_anybody_carries_it_and_readable_by_its_owner_only(outbox, tmp_path):
    name = outbox.add(write(text="hello"))
    path = outbox.folder / f"{name}.json"
    assert path.stat().st_mode & 0o777 == 0o600
    again = Outbox(tmp_path / "state", tmp_path / "board")  # hz stopped and started again
    assert [(found, entry.text) for found, entry in again.all()] == [(name, "hello")]
    assert Outbox(tmp_path / "state", tmp_path / "other").all() == []  # another tracker never gets it


def test_writes_go_in_order_and_each_once(outbox):
    for number in range(3):
        outbox.add(write(text=str(number)))
    seen = []
    assert carry(outbox, lambda entry, turn: seen.append(entry.text) or taken(entry, turn))
    assert carry(outbox, lambda *_: pytest.fail("nothing waits any more"))
    assert seen == ["0", "1", "2"]
    assert {entry.state for _, entry in outbox.all()} == {"done"}


def test_a_held_tracker_keeps_the_order_and_a_refusal_lets_the_next_one_pass(outbox):
    outbox.add(write(text="first"))
    outbox.add(write("demo-b", text="second"))

    def held(entry, turn):
        turn.remember()
        raise HeldError("in use")

    assert not carry(outbox, held)
    assert [(entry.state, entry.tries) for _, entry in outbox.all()] == [("trying", 1), ("waiting", 0)]

    def picky(entry, turn):
        if entry.text == "first":
            raise TrackerError("no such item")
        return taken(entry, turn)

    assert carry(outbox, picky)
    (first, failed), (_, done) = outbox.all()
    assert (failed.state, failed.problem, done.state) == ("failed", "no such item", "done")
    assert outbox.again(first)
    assert not outbox.again(first)  # it waits already
    assert not outbox.again("nothing")
    assert carry(outbox, taken)
    assert outbox.get(first).state == "done"


def test_what_belongs_to_a_report_that_could_not_be_saved_fails_with_it(outbox):
    outbox.add(write(what="create", title="T"))
    outbox.add(write(text="a note to it"))

    def refuse(_write, _turn):
        raise TrackerError("no room")

    assert carry(outbox, refuse)
    assert [entry.problem for _, entry in outbox.all()] == ["no room", "the report itself could not be saved"]


def test_only_one_carries_at_a_time(outbox):
    outbox.add(write())

    def nested(entry, turn):
        assert turn.lock >= 0
        assert not carry(outbox, lambda *_: pytest.fail("somebody else has the lock"))
        return taken(entry, turn)

    assert carry(outbox, nested)


def test_what_the_export_has_and_what_is_too_old_is_forgotten(outbox):
    outbox.add(write(text="done"))
    carry(outbox, taken)
    outbox.add(write(text="waits"))
    outbox.tidy(LATER, LATER)  # taken at the same moment: it may lack it
    assert len(outbox.all()) == 2
    outbox.tidy(LATER + timedelta(seconds=1), LATER)
    assert [entry.text for _, entry in outbox.all()] == ["waits"]
    carry(outbox, taken)
    outbox.tidy(NOW, LATER + KEPT + timedelta(minutes=1))
    assert outbox.all() == []


def test_a_file_that_cannot_be_read_is_left_alone_and_a_full_disk_is_said(outbox, monkeypatch, tmp_path):
    outbox.add(write())
    (outbox.folder / "00-broken.json").write_text("{")
    assert len(outbox.all()) == 1
    blocked = Outbox(tmp_path / "file", tmp_path / "board")
    (tmp_path / "file").write_text("")
    with pytest.raises(TrackerError, match="could not be kept on this computer"):
        blocked.add(write())
    assert blocked.all() == []


def test_the_carrier_waits_for_a_quick_answer_and_goes_on_without_it(outbox, monkeypatch):
    import heinzel_issues._outbox as module

    monkeypatch.setattr(module, "PAUSES", (0.01,))
    held = [True, True]

    def perform(entry, turn):
        if held:
            held.pop()
            raise HeldError("in use")
        return taken(entry, turn)

    carrier = Carrier(outbox, perform)
    name, found = carrier.ask(write(text="x"), 0)
    assert found.state in {"waiting", "trying"}
    assert carrier.settle(5)
    assert (outbox.get(name).state, outbox.get(name).tries) == ("done", 1)
    held += [True] * 1000
    carrier.ask(write(text="y"), 0)
    assert not carrier.settle(0)
    held.clear()
    assert carrier.settle(5)
    assert carrier.result("gone", 5) is None


def test_an_answer_that_never_ends_costs_nobody_else_anything(outbox, monkeypatch):
    import heinzel_issues._outbox as module

    monkeypatch.setattr(module, "PAUSES", (0.01,))
    broken = [True]

    def flush(perform, now, whole=outbox.flush):
        if broken:
            broken.pop()
            raise OSError("the disk is away")
        return whole(perform, now)

    monkeypatch.setattr(outbox, "flush", flush)
    _, found = Carrier(outbox, taken).ask(write(), 5)
    assert found.state == "done"


ROW = {
    "id": "demo-a",
    "title": "T",
    "status": "open",
    "priority": 3,
    "labels": ["core"],
    "notes": "old",
    "dependencies": [1],
}


def over(outbox, rows=(ROW,), taken_at=NOW):
    rows, laid = lay_over(rows, outbox.all(), taken_at)
    return {row["id"]: row for row in rows}, laid


def test_each_change_shows_at_once(outbox):
    for what, more in [("note", {"text": "new"}), ("first", {}), ("drop", {})]:
        outbox.add(write(what=what, **more))
    rows, laid = over(outbox)
    row = rows["demo-a"]
    assert (row["notes"], row["priority"], row["labels"], row["metadata"]) == (
        "old\nnew",
        1,
        ["core", "next"],
        {"next_at": NOW.isoformat()},
    )
    assert (row["status"], row["close_reason"]) == ("closed", "Not needed any more")
    assert [entry.what for entry in laid["demo-a"]] == ["note", "first", "drop"]
    outbox.add(write(what="reopen"))
    row = over(outbox)[0]["demo-a"]
    assert (row["status"], row["closed_at"], row["labels"]) == ("open", None, ["core"])


def test_a_new_report_shows_with_everything_it_will_have(outbox):
    fields = {"type": "bug", "priority": "1", "metadata": json.dumps({"by": "human"})}
    outbox.add(write("demo-new", "create", title="New", text="New\nmore", labels=["core"], fields=fields))
    row = over(outbox)[0]["demo-new"]
    assert (row["title"], row["issue_type"], row["priority"], row["metadata"]) == ("New", "bug", 1, {"by": "human"})
    outbox.add(write("demo-bare", "create", title="Bare"))
    assert over(outbox)[0]["demo-bare"]["issue_type"] == "task"


def test_a_refused_change_leaves_the_item_as_it_was_and_a_refused_report_stays(outbox):
    outbox.add(write(what="drop"))
    outbox.add(write("demo-new", "create", title="New"))
    outbox.add(write("demo-gone"))

    def refuse(*_):
        raise TrackerError("no")

    carry(outbox, refuse)
    rows, laid = over(outbox)
    assert rows["demo-a"] == ROW
    assert laid["demo-a"][0].problem == "no"
    assert rows["demo-new"]["title"] == "New"
    assert "demo-gone" not in rows and "demo-gone" not in laid


def test_a_written_change_stays_until_the_export_has_it(outbox):
    outbox.add(write(text="new"))
    carry(outbox, taken)
    rows, laid = over(outbox)
    assert (rows["demo-a"]["notes"], rows["demo-a"]["dependencies"]) == ("new", [1])
    assert laid["demo-a"][0].state == "done"
    rows, laid = over(outbox, taken_at=LATER + timedelta(seconds=1))
    assert (rows["demo-a"], laid) == (ROW, {})
