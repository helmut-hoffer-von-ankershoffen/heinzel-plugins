"""The record of the line: every message once, under one number, whatever breaks in between."""

import json
import os
import subprocess
import sys
import textwrap
from datetime import UTC, datetime, timedelta

import pytest

from heinzel_sm._line import (
    LOCK,
    RECORD,
    WAITING,
    Line,
    LineError,
    Message,
    answer_code,
    message_rows,
    new_code,
)

pytestmark = pytest.mark.unit
CHAT = "hz-birch"


def message(name, text="Hello", *, seq=1, came="typed", chat=CHAT):
    return Message(0, chat, name, seq, "Birch", "2026-12-28T14:00:00+00:00", came, text)


def take_in(line, *found):
    with line.writing() as state:
        if rows := message_rows(state, found):
            line.append(*rows)
    return line.read()


@pytest.fixture
def line(tmp_path):
    return Line(tmp_path)


def test_forty_messages_get_the_numbers_one_to_forty_and_none_comes_twice(line, tmp_path):
    forty = [message(f"m-{i}", f"wish {i}", seq=i) for i in range(1, 41)]
    for _ in range(5):  # hz asks again after a restart
        take_in(line, *forty)
    take_in(line, *forty[10:20], message("m-41", "one more", seq=41), message("m-41", "one more", seq=41))
    for state in (line.read(), Line(tmp_path).read()):  # as it goes, and read anew
        assert [each.n for each in state.open()] == list(range(1, 42))
        assert [each.text for each in state.open()][:40] == [f"wish {i}" for i in range(1, 41)]


def test_the_same_id_in_another_chat_is_another_message(line):
    state = take_in(line, message("m-1"), message("m-1", chat="hz-willow"))
    assert [(each.n, each.chat) for each in state.open()] == [(1, CHAT), (2, "hz-willow")]
    assert state.newest(CHAT) == 1


def test_what_was_fetched_comes_again_until_somebody_has_it(line):
    take_in(line, message("m-1"), message("m-2", seq=2))
    with line.writing():
        state = line.append({"kind": "handed", "n": [1, 2], "line": 1})
    assert [each.n for each in state.open()] == [1, 2]
    assert state.unfetched() == []
    with line.writing():
        state = line.append({"kind": "got", "n": 1, "line": 1, "wish": False})
    assert ([each.n for each in state.open()], [each.n for each in state.owed()]) == ([2], [1])
    with line.writing() as before:
        k, code = new_code(before, 1)
        said = {"kind": "said", "n": 1, "k": k, "code": code, "line": 1, "text": "Done.", "urgent": False}
        state = line.append(said)
    assert state.owed() == []
    assert (answer_code(state, (1,), "Done."), answer_code(state, (1,), "Later.")) == (code, None)
    assert new_code(state, 1)[0] == 2
    assert [each.code for each in state.unshown()] == [code]


def test_a_hint_is_never_open_and_is_handed_over_once(line):
    state = take_in(line, message("link-1", came="link"), message("m-1", seq=2))
    assert [each.n for each in state.open()] == [2]
    assert [each.n for each in state.hints()] == [1]
    with line.writing():
        state = line.append({"kind": "handed", "n": [1], "line": 1})
    assert state.hints() == []
    today, tomorrow = datetime.now(UTC) - timedelta(days=1), datetime.now(UTC) + timedelta(minutes=1)
    assert [each.n for each in state.hints(since=today)] == [1]
    assert state.hints(since=tomorrow) == []


def test_a_torn_last_line_is_cut_off_and_nothing_else(line, tmp_path):
    take_in(line, message("m-1", "ä" * 70_000))
    record = tmp_path / "sm-line" / RECORD
    whole = record.read_bytes()
    record.write_bytes(whole + b'{"v": 1, "kind": "message", "n": 2, "te' + b"x" * 70_000)
    assert [each.n for each in Line(tmp_path).read().open()] == [1]
    state = take_in(Line(tmp_path), message("m-2", seq=2))
    assert [each.n for each in state.open()] == [1, 2]
    assert record.read_bytes().startswith(whole)
    assert [json.loads(row)["n"] for row in record.read_text().splitlines()] == [1, 2]


def test_a_record_that_is_nothing_but_a_torn_line_begins_anew(line, tmp_path):
    take_in(line, message("m-1"))
    (tmp_path / "sm-line" / RECORD).write_bytes(b'{"v": 1')
    assert [each.n for each in take_in(line, message("m-9")).open()] == [1]


def test_a_reader_passes_over_what_it_does_not_know(line, tmp_path):
    take_in(line, message("m-1"))
    with (tmp_path / "sm-line" / RECORD).open("ab") as record:
        record.write(b'{"v": 2, "at": "2026-12-28T14:00:00", "kind": "sung", "n": 1, "tune": "low"}\n')
        record.write(b"no json\n[1, 2]\n" + b'{"v": 1, "at": "2026-12-28T14:00:00", "kind": "got"}\n')
        record.write(b'{"v": 1, "at": "2026-12-28T14:00:00", "kind": "shown", "code": "9-9-00000000"}\n')
    assert [each.n for each in line.read().open()] == [1]
    assert line.damaged == 3


def test_what_was_written_is_private(line, tmp_path):
    take_in(line, message("m-1"))
    line.seat().leave()
    folder = tmp_path / "sm-line"
    assert folder.stat().st_mode & 0o777 == 0o700
    assert {each.name: each.stat().st_mode & 0o777 for each in folder.iterdir()} == {
        RECORD: 0o600,
        LOCK: 0o600,
        WAITING: 0o600,
    }


@pytest.mark.parametrize("name", [RECORD, LOCK, WAITING])
def test_a_link_in_the_place_of_a_file_is_refused(line, tmp_path, name):
    take_in(line, message("m-1"))
    line.seat().leave()
    place = tmp_path / "sm-line" / name
    place.rename(tmp_path / "elsewhere")
    place.symlink_to(tmp_path / "elsewhere")
    before = (tmp_path / "elsewhere").read_bytes()
    with pytest.raises(LineError, match="can't be opened"):
        line.seat() if name == WAITING else take_in(line, message("m-2"))
    assert (tmp_path / "elsewhere").read_bytes() == before


def test_a_second_name_of_the_file_is_refused(line, tmp_path):
    take_in(line, message("m-1"))
    os.link(tmp_path / "sm-line" / RECORD, tmp_path / "copy")
    with pytest.raises(LineError, match="no plain file"):
        line.read()


@pytest.mark.parametrize(("name", "mode"), [(RECORD, 0o640), ("", 0o755)])
def test_wide_rights_are_refused_and_not_mended_in_silence(line, tmp_path, name, mode):
    take_in(line, message("m-1"))
    place = tmp_path / "sm-line" / name
    place.chmod(mode)
    with pytest.raises(LineError, match="chmod go-rwx"):
        line.read()
    assert place.stat().st_mode & 0o777 == mode


def test_a_file_of_another_user_is_refused(line, monkeypatch):
    take_in(line, message("m-1"))
    monkeypatch.setattr(os, "getuid", lambda: 4711)
    with pytest.raises(LineError, match="another user"):
        line.read()


def test_a_file_in_the_place_of_the_folder_is_refused(line, tmp_path):
    (tmp_path / "sm-line").write_text("not a folder")
    with pytest.raises(LineError, match="no folder"):
        line.read()


def test_the_alarm_rings_again_only_after_somebody_fetched(line):
    take_in(line, message("m-1"))
    with line.writing():
        assert line.append({"kind": "told", "key": "sm-line:unfetched:1"}).alarmed
        assert not line.append({"kind": "handed", "n": [1], "line": 1}).alarmed


TAKES = textwrap.dedent("""
    import sys
    from pathlib import Path
    from heinzel_sm._line import Line, Message, message_rows
    line, who = Line(Path(sys.argv[1])), sys.argv[2]
    for i in range(8):
        with line.writing() as state:
            line.append({"kind": "taken", "line": state.holder.line + 1, "by": who})
        with line.writing() as state:
            each = Message(0, "hz-birch", f"m-{who}-{i}", i, "Birch", "2026-12-28T14:00:00+00:00", "typed", who)
            line.append(*message_rows(state, [each]))
""")


def test_two_programs_at_once_never_get_the_same_number(line, tmp_path):
    each = [subprocess.Popen([sys.executable, "-c", TAKES, str(tmp_path), who]) for who in "ab"]
    assert [program.wait(60) for program in each] == [0, 0]
    state = line.read()
    assert sorted(state.holders) == list(range(1, 17))
    assert [each.n for each in state.open()] == list(range(1, 17))
    assert line.damaged == 0


def test_one_at_a_time_sits_and_everybody_can_see_it(line):
    assert line.there() == (False, None)
    first, second = line.seat(), line.seat()
    assert first.take(1, patience=0)
    waits, last = line.there()
    assert waits
    assert last is not None
    assert not second.take(2, patience=0)
    assert second.sits() == 1
    first.leave()
    assert not line.there()[0]
    assert second.take(2, patience=0)
    second.leave()
