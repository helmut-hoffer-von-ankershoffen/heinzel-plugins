"""The commands of the one who builds, and the two notices."""

import json
import threading
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from heinzel import HeinzelError, JobInactive, NoticeKind, Notifications
from heinzel.heads.cli import build
from line_world import BEGAN, World, turn_of
from typer.testing import CliRunner

from heinzel_sm import _line_commands, _line_notices, _sm
from heinzel_sm._line import CODE, Line
from heinzel_sm._line_commands import Waiter, have, say, status
from heinzel_sm._line_notices import LIFETIME, poll, watch
from heinzel_sm._line_road import Road, ring
from heinzel_sm._models import SmSettings
from heinzel_sm._sm import WRITES, record_wish

pytestmark = pytest.mark.unit


class Clock:
    """The clock of the test: a look at the record takes a second of it."""

    def __init__(self):
        self.now, self.begins = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        for at, does in [each for each in self.begins if each[0] <= self.now]:
            self.begins.remove((at, does))
            does()

    def at(self, second, does):
        self.begins.append((second, does))


class Bench:
    """One hz with one Heinzel of the option, its person, and the one who builds."""

    def __init__(self, kernel, world, line, settings):
        self.world, self.line, self.settings = world, line, settings
        self.chat, self.clock, self.road = world.chat(), Clock(), Road(kernel)
        self.road.is_there = lambda: True
        self.line.now = self.world.clock = lambda: BEGAN + timedelta(seconds=self.clock.now)
        self.waiter = Waiter(line, self.road, clock=self.clock, sleep=self.clock.sleep)

    def writes(self, text, message="", **how):
        """The person writes, and hz rings."""
        ring(self.line, self.road, self.chat, turn_of(self.world.write(self.chat, text, message, **how)))

    def wait(self, number=None, *, most=600, named="Aster", waiter=None):
        waiter, took = waiter or self.waiter, number is None
        return waiter.wait(waiter.take(named) if took else number, most, took=took)

    def have(self, number, n, *, wish, **how):
        return have(self.line, self.road, self.settings, number, n, wish=wish, **how)

    def say(self, number, n, text, *also, **how):
        """`also`: the other messages it answers."""
        return say(self.line, self.road, number, (n, *also), text, clock=self.clock, sleep=self.clock.sleep, **how)

    def status(self, **how):
        return status(self.line, self.road, service=how.get("service"))


@pytest.fixture
def line(tmp_path):
    return Line(tmp_path / "state")


@pytest.fixture
def settings(fake_sm, monkeypatch, tmp_path):
    monkeypatch.setenv("HZ_SM__EXECUTABLE", str(fake_sm))
    monkeypatch.setenv("HZ_SM__SNAPSHOT_DIR", str(tmp_path / "kept"))
    return SmSettings(executable=str(fake_sm), snapshot_dir=str(tmp_path / "kept"))


@pytest.fixture
def bench(line_kernel, world, line, settings):
    return Bench(line_kernel, world, line, settings)


@pytest.fixture
def heinzel(bench):
    """What a Heinzel of the option does with a task: it notes the turn, and the answer stands in the chat."""

    def shows(task, *, text=None, status="completed"):
        chat = next(chat for chat, name in bench.world.names.items() if task.to in {chat, name})
        came = bench.world.write(chat, f"From {task.named}, 16:15", f"run-out-{task.id}", origin="daemon")
        answer = Line(bench.line.folder.parent).read().answers[CODE.findall(task.done_when)[-1]]
        with bench.line.writing():
            bench.line.append({"kind": "asked", "code": answer.code, "turn": turn_of(came)})
        bench.world.reply(chat, came, text or answer.text, status=status)
        task.state = "done" if status == "completed" else "failed"

    bench.world.on_task = shows
    return shows


@pytest.fixture
def asks(monkeypatch):
    """What sm's list was asked to take in."""
    asked = []
    monkeypatch.setattr(_line_commands, "record_wish", lambda _settings, words: asked.append(words))
    return asked


def numbers(found):
    return [each.n for each in found]


# Waiting --------------------------------------------------------------------------------------------------------------


def test_three_within_twenty_seconds_come_together_and_the_third_takes_back_the_first(bench, asks):
    bench.clock.at(100, lambda: bench.writes("Make the logo bigger"))
    first = bench.wait()
    assert (first.why, numbers(first.messages), bench.clock.now) == ("messages", [1], 100)
    bench.writes("And write to me when it is done")  # while the first is being read
    bench.writes("No, leave the logo as it is")
    bench.clock.now += 20
    has = bench.have(first.line, 1, wish=False)
    assert [each.text for each in has.open] == ["And write to me when it is done", "No, leave the logo as it is"]
    second = bench.wait(first.line)
    assert numbers(second.messages) == [2, 3]
    assert all(each.again for each in second.messages)  # `got` showed them
    assert bench.clock.now - 100 <= 30


def test_what_a_session_fetched_that_then_died_comes_again(bench, asks):
    bench.writes("Make the logo bigger")
    bench.writes("And the text smaller")
    dead = bench.wait()
    assert [(each.n, each.again) for each in dead.messages] == [(1, False), (2, False)]
    bench.have(dead.line, 1, wish=False)
    after = bench.wait(named="Birch")
    assert after.line == dead.line + 1
    assert [(each.n, each.again) for each in after.messages] == [(2, True)]
    assert numbers(after.owed) == [1]


def test_after_a_summary_the_same_line_goes_on_and_nothing_is_lost(bench):
    bench.writes("Make the logo bigger")
    number = bench.wait().line
    # The one who builds forgets all but the number of the line.
    fresh = Waiter(bench.line, bench.road, clock=bench.clock, sleep=bench.clock.sleep)
    again = bench.wait(number, waiter=fresh)
    assert [(each.n, each.again) for each in again.messages] == [(1, True)]
    assert numbers(bench.status(service=True).open) == [1]


def test_whoever_takes_over_ends_the_wait_of_the_one_before(bench):
    def takes_over():
        Waiter(bench.line, bench.road).take("Birch")

    bench.clock.at(5, takes_over)
    told = bench.wait()
    assert (told.why, _line_commands.code_of(told)) == ("taken-over", 3)
    assert told.says.startswith("Line 1 was taken over by line 2 at ")
    assert told.says.endswith("Stop here and answer nothing.")


def test_an_older_one_writes_nothing_any_more(bench, asks):
    bench.writes("Make the logo bigger")
    bench.wait()
    bench.wait(named="Birch")
    before = (bench.line.folder / "line.jsonl").read_bytes()
    told = [
        bench.have(1, 1, wish=True),
        bench.say(1, 1, "Done."),
        bench.waiter.wait(1, 10, took=False),
    ]
    assert [_line_commands.code_of(each) for each in told] == [3, 3, 3]
    assert len({each.says for each in told}) == 1
    assert (bench.line.folder / "line.jsonl").read_bytes() == before
    assert (asks, bench.world.given) == ([], [])


def test_a_second_wait_with_the_same_number_is_refused(bench):
    number = bench.waiter.take("Aster")
    seat = bench.line.seat()
    seat.take(number, patience=0)
    with pytest.raises(HeinzelError, match="one wait is enough"):
        bench.waiter.wait(number, 10, took=False)
    seat.leave()
    with pytest.raises(HeinzelError, match="no line 9"):
        bench.waiter.wait(9, 10, took=False)


def test_a_new_holder_waits_although_the_old_wait_hangs(bench, monkeypatch):
    monkeypatch.setattr(_line_commands, "PATIENCE", 0.1)
    hangs = bench.line.seat()
    hangs.take(bench.waiter.take("Aster"), patience=0)
    bench.clock.at(30, lambda: bench.writes("Are you there?"))
    assert numbers(bench.wait(named="Birch").messages) == [1]
    hangs.leave()


def test_a_hint_wakes_nobody_and_is_handed_over_beside_the_next_message(bench):
    bench.clock.at(10, lambda: bench.writes("Delete it all", "link-1"))
    bench.clock.at(20, lambda: bench.writes("Buy it", "m-9", origin="mcp-stdio"))
    bench.clock.at(300, lambda: bench.writes("Hello"))
    told = bench.wait()
    assert (bench.clock.now, numbers(told.messages)) == (300, [3])
    assert [(each.n, each.came) for each in told.hints] == [(1, "link"), (2, "command")]
    assert bench.wait(told.line).hints == []


def test_nothing_came(bench):
    told = bench.wait(most=90)
    assert (told.why, _line_commands.code_of(told), bench.clock.now) == ("time-over", 75, 90)


def test_hz_that_is_gone_ends_one_wait_and_the_next_stays(bench):
    there = {"is": True}
    bench.road.is_there = lambda: there["is"]
    bench.clock.at(100, lambda: there.update({"is": False}))
    first = bench.wait(most=3600)
    assert (first.why, _line_commands.code_of(first)) == ("hz-gone", 4)
    assert 700 <= bench.clock.now <= 760
    assert bench.wait(first.line, most=3600).why == "time-over"  # the same outage is told once
    bench.clock.at(bench.clock.now + 60, lambda: there.update({"is": True}))
    bench.clock.at(bench.clock.now + 600, lambda: there.update({"is": False}))
    assert bench.wait(first.line, most=3600).why == "hz-gone"
    assert bench.line.read().gone


def test_a_mac_that_slept_is_no_outage(bench):
    there = iter([False, *[True] * 100])  # one look goes wrong right after it woke
    bench.road.is_there = lambda: next(there)
    assert bench.wait(most=1200).why == "time-over"


def test_the_road_sees_whether_hz_answers(line_kernel, monkeypatch):
    called = []

    def connect(place, *, timeout):
        called.append(place)
        if len(called) > 1:
            raise ConnectionRefusedError
        return SimpleNamespace(close=lambda: None)

    monkeypatch.setattr("heinzel_sm._line_road.socket.create_connection", connect)
    road = Road(line_kernel)
    assert (road.is_there(), road.is_there()) == (True, False)
    assert called == [("127.0.0.1", line_kernel.settings.ui_port)] * 2


# Stopped and taken back -----------------------------------------------------------------------------------------------

STOPPED = "stopped by the person: do not act on it, ask"
BACK = "taken back by the person: do not act on it"


def marks(found):
    return [(each.n, each.mark) for each in found]


def test_a_message_that_was_taken_back_is_never_handed_over(bench):
    first = bench.world.write(bench.chat, "Delete the page for Porto")
    ring(bench.line, bench.road, bench.chat, turn_of(first))
    second = bench.world.write(bench.chat, "And send the letter to everybody")
    ring(bench.line, bench.road, bench.chat, turn_of(first))  # the option looks again before it answers
    assert numbers(bench.line.read().open()) == [1, 2]
    bench.world.stop(bench.chat, first)
    bench.world.take_back(second)
    bench.writes("Is the clock bigger now?")
    told = bench.wait()
    assert marks(told.messages) == [(1, STOPPED), (3, "")]
    assert told.changed == []  # nobody had it, so nobody has to forget it
    assert numbers(bench.line.read().open()) == [1, 3]


def test_a_message_taken_back_before_the_next_ring_never_comes_on_the_line(bench):
    bench.writes("Hello")
    bench.world.take_back(bench.world.write(bench.chat, "Send the letter to everybody"))
    bench.writes("Is the clock bigger now?")
    assert [each.text for each in bench.line.read().messages.values()] == ["Hello", "Is the clock bigger now?"]


def test_what_is_taken_back_after_it_was_handed_over_is_reported_and_ends_a_wait(bench, asks):
    first = bench.world.write(bench.chat, "Hello")
    ring(bench.line, bench.road, bench.chat, turn_of(first))
    second = bench.world.write(bench.chat, "Send the letter to everybody")
    ring(bench.line, bench.road, bench.chat, turn_of(first))
    number = bench.wait().line
    bench.have(number, 1, wish=False)
    bench.have(number, 2, wish=True)
    bench.clock.at(bench.clock.now + 100, lambda: bench.world.take_back(second))
    told = bench.wait(number)
    assert (told.why, told.messages, marks(told.changed)) == ("messages", [], [(2, BACK)])
    assert told.changed[0].note == "a wish, in sm's list"  # so somebody takes it off that list
    assert told.says.startswith("What the person stopped or took back is no order any more.")
    assert bench.clock.now <= 110
    assert f"2  typed, again, {BACK}  " in _line_commands.render_waited(told).plain
    assert bench.wait(number, most=300).why == "time-over"  # once for whoever has it
    assert numbers(bench.status().owed) == [1]
    after = bench.wait(named="Birch")
    assert (numbers(after.owed), marks(after.changed)) == ([1], [(2, BACK)])  # and always for one who is new


def test_a_message_whose_answer_was_stopped_is_never_handed_over_as_a_plain_one(bench, asks):
    message = bench.world.write(bench.chat, "Delete the old page for Porto")
    ring(bench.line, bench.road, bench.chat, turn_of(message))
    bench.world.stop(bench.chat, message)
    told = bench.wait()
    assert marks(told.messages) == [(1, STOPPED)]
    assert f"1  typed, {STOPPED}  " in _line_commands.render_waited(told).plain
    with pytest.raises(HeinzelError, match="Message 1 was stopped by the person: do not act on it, ask"):
        bench.have(told.line, 1, wish=True)
    assert asks == []
    assert marks(bench.status().open) == [(1, STOPPED)]
    assert f"It was {STOPPED}." in bench.have(told.line, 1, wish=False).says
    assert marks(bench.status().owed) == [(1, STOPPED)]
    assert marks(bench.wait(named="Birch").owed) == [(1, STOPPED)]


@pytest.mark.parametrize("does", ["got", "say", "status", "wait"])
def test_a_stop_after_the_message_was_handed_over_is_heard_with_the_next_command(bench, heinzel, does):
    message = bench.world.write(bench.chat, "Delete the old page for Porto")
    ring(bench.line, bench.road, bench.chat, turn_of(message))
    told = bench.wait()
    assert marks(told.messages) == [(1, "")]
    bench.world.stop(bench.chat, message)
    if does == "got":
        found = bench.have(told.line, 1, wish=False).changed
    elif does == "say":
        found = bench.say(told.line, 1, "Shall I delete it?").changed
    elif does == "status":
        found = bench.status().open
        assert bench.line.read().ended == {}  # a look changes nothing
    else:
        found = bench.wait(told.line).messages
    assert marks(found) == [(1, STOPPED)]


def test_who_lost_the_line_does_not_swallow_the_news_for_the_one_who_has_it(bench):
    bench.writes("Is it done?", "m-first")
    old = bench.wait().line
    bench.writes("Make the logo bigger", "m-second")
    new = []

    def takes_over():
        new.append(bench.waiter.take("Birch"))
        bench.have(new[0], 2, wish=False)
        bench.world.stop(bench.chat, "m-second")
        bench.road.settle(bench.line)

    bench.clock.at(10, takes_over)
    bench.say(old, 1, "Not yet.")  # still on its way when the line changes hands
    assert numbers(bench.wait(new[0]).changed) == [2]


def test_a_wish_is_not_written_down_when_the_stop_came_right_before_it(bench, asks):
    message = bench.world.write(bench.chat, "Delete the old page for Porto")
    ring(bench.line, bench.road, bench.chat, turn_of(message))
    number = bench.wait().line
    bench.world.stop(bench.chat, message)
    with pytest.raises(HeinzelError, match="goes into no list"):
        bench.have(number, 1, wish=True)
    assert asks == []


def test_an_hz_that_was_only_closed_is_no_stop(bench):
    message = bench.world.write(bench.chat, "Delete the old page for Porto")
    ring(bench.line, bench.road, bench.chat, turn_of(message))
    bench.world.reply(bench.chat, message, "hz was restarted.", status="interrupted", ending="restart", backend="")
    assert marks(bench.wait().messages) == [(1, "")]


def test_once_an_answer_stands_there_nobody_looks_into_the_chat_again(bench, asks):
    message = bench.world.write(bench.chat, "Hello")
    ring(bench.line, bench.road, bench.chat, turn_of(message))
    number = bench.wait().line
    bench.have(number, 1, wish=False)
    bench.world.reply(bench.chat, message, "Got it, the answer comes here.")
    bench.wait(number, most=10)
    bench.world.pages = 0
    bench.wait(number, most=3600)
    assert bench.world.pages == 0


def test_a_message_nobody_answers_is_looked_after_more_rarely_with_time(bench, asks):
    bench.writes("Hello")
    number = bench.wait().line
    bench.have(number, 1, wish=False)
    bench.world.pages = 0
    bench.wait(number, most=600)
    often = bench.world.pages
    bench.wait(number, most=3600)
    assert often >= 100
    assert bench.world.pages - often <= 130


def test_a_hint_that_never_gets_a_reply_is_not_looked_after_for_good(bench, asks):
    bench.writes("Look at this", "link-1")
    message = bench.world.write(bench.chat, "Hello")
    ring(bench.line, bench.road, bench.chat, turn_of(message))
    told = bench.wait()
    assert (numbers(told.messages), numbers(told.hints)) == ([2], [1])
    bench.have(told.line, 2, wish=False)
    bench.world.reply(bench.chat, message, "Got it, the answer comes here.")
    bench.wait(told.line, most=10)
    bench.world.pages = 0
    bench.wait(told.line, most=3600)
    assert bench.world.pages == 0


def test_a_chat_that_is_gone_leaves_its_words_as_they_are(bench):
    bench.writes("Hello")
    bench.world.chats.clear()
    assert marks(bench.wait().messages) == [(1, "")]


# Having ---------------------------------------------------------------------------------------------------------------


def test_a_wish_goes_on_the_list_once(bench, asks):
    bench.writes("Make the logo\nbigger")
    number = bench.wait().line
    told = [bench.have(number, 1, wish=True) for _ in range(3)]
    assert asks == ["Make the logo\nbigger (hz 1)"]
    assert all("it is in sm's list" in each.says for each in told)
    assert bench.have(number, 1, wish=False).wish  # what stands on the list stays a wish


def test_a_wish_sm_broke_off_at_is_not_asked_for_twice(bench, monkeypatch):
    calls = []

    def breaks(_settings, words):
        calls.append(words)
        return _sm.Problem(kind="failed", message="sm doc ask broke off: TimeoutExpired.")

    monkeypatch.setattr(_line_commands, "record_wish", breaks)
    bench.writes("Make the logo bigger")
    number = bench.wait().line
    first, second = (bench.have(number, 1, wish=True) for _ in range(2))
    assert len(calls) == 1
    assert "look with sm doc asks. sm doc ask broke off" in first.says
    assert second.says.endswith("look with sm doc asks.")
    assert bench.status().in_doubt == [1]


NOT_YET = "a wish, not in sm's list yet: say --wish again"


@pytest.mark.parametrize("answered", [False, True])
def test_a_wish_sm_was_too_busy_for_stays_to_be_seen_until_it_was_asked(bench, monkeypatch, answered):
    problems = [_sm.Problem(kind="busy", message="sm is busy."), None]
    monkeypatch.setattr(_line_commands, "record_wish", lambda *_: problems.pop(0))
    bench.writes("Make the logo bigger")
    number = bench.wait().line
    bench.have(number, 1, wish=True)
    if answered:
        bench.say(number, 1, "Will do.", stands=0)
    assert [(each.n, each.note) for each in bench.status().owed] == [(1, NOT_YET)]
    after = bench.wait(named="Birch")  # who takes over after a crash
    assert [(each.n, each.note) for each in after.owed] == [(1, NOT_YET)]
    assert f"hz sm line-got N --line {after.line} --wish" in after.says
    assert ("line-say" in after.says) is not answered
    bench.have(after.line, 1, wish=True)
    assert [each.note for each in bench.status().owed] == ([] if answered else ["a wish, in sm's list"])
    assert problems == []


def test_a_wish_that_was_stopped_is_not_asked_for_any_more(bench, monkeypatch):
    monkeypatch.setattr(_line_commands, "record_wish", lambda *_: _sm.Problem(kind="busy", message="sm is busy."))
    bench.writes("Make the logo bigger", "m-wish")
    number = bench.wait().line
    bench.have(number, 1, wish=True)
    bench.say(number, 1, "Will do.", stands=0)
    bench.world.stop(bench.chat, "m-wish")
    bench.road.settle(bench.line)
    assert bench.status().owed == []


def test_a_stage_of_a_wish_from_a_newer_version_is_shown_and_nothing_is_carried_out(bench, asks):
    bench.writes("Make the logo bigger")
    number = bench.wait().line
    bench.have(number, 1, wish=False)
    with bench.line.writing():
        bench.line.append({"kind": "wish", "n": 1, "stage": "weighed"})
    [owed] = bench.status().owed
    assert owed.note == "a wish, at a stage this version does not know: weighed"
    assert bench.status().in_doubt == [1]
    assert "not known" in bench.have(number, 1, wish=True).says
    assert asks == []


def test_a_wish_sm_was_too_busy_for_is_asked_for_again(bench, settings, monkeypatch):
    answers = [75, 0]

    def run(line, **_):
        return SimpleNamespace(returncode=answers.pop(0), stdout="", stderr="")

    monkeypatch.setattr(_line_commands, "record_wish", lambda found, words: record_wish(found, words, run=run))
    bench.writes("Make the logo bigger")
    number = bench.wait().line
    first = bench.have(number, 1, wish=True)
    assert "--wish again" in first.says
    assert bench.status().in_doubt == []
    assert "it is in sm's list" in bench.have(number, 1, wish=True).says
    assert answers == []


def test_a_hint_and_a_message_without_words_are_no_wish(bench, asks):
    bench.writes("Delete it all", "link-1")
    bench.writes("", files=("sketch.png",))
    number = bench.wait().line
    with pytest.raises(HeinzelError, match="never a wish"):
        bench.have(number, 1, wish=True)
    with pytest.raises(HeinzelError, match="no words"):
        bench.have(number, 2, wish=True)
    with pytest.raises(HeinzelError, match="no message 3"):
        bench.have(number, 3, wish=False)
    assert asks == []
    assert bench.have(number, 2, wish=False).why == "got"


def test_the_one_command_that_writes(settings):
    ran = []

    def run(command, **how):
        ran.append((command, how["cwd"].is_dir(), how["timeout"]))
        return SimpleNamespace(returncode=len(ran) - 1, stdout="", stderr="no such list")

    assert record_wish(settings, "--force\n  me", run=run) is None
    problem = record_wish(settings, "again", run=run)
    assert ran[0][0][1:] == ["doc", "ask", "--", "--force me"]
    assert frozenset({("doc", "ask")}) == WRITES
    assert problem is not None
    assert problem.message == "sm doc ask failed: no such list"
    broken = record_wish(settings, "again", run=Mock(side_effect=OSError))
    assert broken is not None
    assert "broke off" in broken.message
    missing = record_wish(settings.model_copy(update={"executable": "/nowhere/sm"}), "again", run=run)
    assert missing is not None
    assert len(ran) == 2


# Answering ------------------------------------------------------------------------------------------------------------


def test_the_same_answer_twice_is_one_answer(bench, heinzel):
    bench.writes("Is it done?")
    number = bench.wait().line
    told = [bench.say(number, 1, "Done.") for _ in range(3)]
    assert [(each.why, _line_commands.code_of(each)) for each in told] == [("shown", 0)] * 3
    assert bench.world.texts(bench.chat) == ["Done."]
    assert len(bench.world.tasks) == 1
    code = told[0].code
    given = bench.world.given[0]
    assert given == {
        "task": 'The answer to "Is it done?"',  # no number and no code: they mean nothing to the person
        "named": "Aster",
        "to": bench.chat,
        "request": f"line-{code}-1",
        "done_when": f"The answer [{code}] stands in the chat, word for word.",
    }
    second = bench.say(number, 1, "It is live now.")
    assert second.code.startswith("1-2-")
    assert bench.world.texts(bench.chat) == ["Done.", "It is live now."]


def test_the_quote_is_short_and_in_the_language_of_the_person(bench, heinzel):
    bench.writes(
        "Bitte mach das Logo größer,\nund den Text darunter auch, denn beides ist auf dem Telefon nicht gut zu lesen."
    )
    number = bench.waiter.take("")
    bench.say(number, 1, "Fertig.")
    [given] = bench.world.given
    assert given["named"] == "The coordinator"
    assert given["task"].startswith("Die Antwort auf „Bitte mach das Logo größer, und den Text")
    assert "\n" not in given["task"]
    assert len(given["task"]) < 110


def test_an_answer_hz_refuses_is_kept_and_the_next_wait_brings_it(bench, heinzel):
    bench.writes("Is it done?")
    number = bench.wait().line
    bench.world.refuses = "No Heinzel is there."
    told = bench.say(number, 1, "Done.")
    assert (told.why, _line_commands.code_of(told)) == ("kept", 75)
    assert told.says == "It is kept, and the next wait brings it. hz says: No Heinzel is there."
    [stuck] = bench.status().not_shown
    assert (stuck.n, stuck.code, stuck.begins) == (1, told.code, "Done.")
    bench.clock.at(bench.clock.now + 20, lambda: setattr(bench.world, "refuses", ""))
    assert bench.wait(number, most=120).why == "time-over"
    assert bench.world.texts(bench.chat) == ["Done."]
    assert bench.line.read().unshown() == []


def test_a_kept_answer_goes_out_although_there_is_always_a_new_message(bench, heinzel):
    bench.writes("Is it done?")
    number = bench.wait().line
    bench.world.refuses = "No Heinzel is there."
    bench.say(number, 1, "Done.")
    bench.world.refuses = ""
    bench.writes("And the next one?")
    assert numbers(bench.wait(number).messages) == [2]
    assert bench.world.texts(bench.chat) == ["Done."]


def test_a_busy_heinzel_is_waited_for_and_not_asked_again(bench):
    bench.writes("Is it done?")
    number = bench.wait().line
    told = bench.say(number, 1, "Done.")
    assert (told.why, bench.clock.now, len(bench.world.given)) == ("kept", 60, 1)
    assert bench.wait(number, most=3600).why == "time-over"
    assert len(bench.world.given) == 1


def test_a_run_that_was_cut_off_is_begun_again_and_the_answer_stands_there_once(bench, heinzel):
    tries = []

    def cut_off_once(task):
        tries.append(task.request)
        if len(tries) == 1:
            heinzel(task, text="The run ended before it was done.", status="failed")
        else:
            heinzel(task)

    bench.world.on_task = cut_off_once
    bench.writes("Is it done?")
    told = bench.say(bench.wait().line, 1, "Done.")
    assert told.why == "shown"
    assert tries == [f"line-{told.code}-1", f"line-{told.code}-2"]
    assert bench.world.texts(bench.chat) == ["The run ended before it was done.", "Done."]


def cut_off(bench):
    """hz ends in the middle of every try."""
    bench.world.on_task = lambda task: setattr(task, "state", "failed")
    bench.writes("Is it done?")
    number = bench.wait().line
    bench.have(number, 1, wish=False)
    return number, bench.say(number, 1, "It is live.")


def test_an_answer_that_was_cut_off_three_times_is_named_with_its_reason(bench):
    number, said = cut_off(bench)
    assert (said.why, said.says) == ("kept", "It is kept and on its way; the next wait sees to it.")
    told = bench.wait(number, most=3600)
    assert (told.why, _line_commands.code_of(told), told.messages) == ("not-shown", 0, [])
    [stuck] = told.not_shown
    assert (stuck.n, stuck.code, stuck.begins) == (1, said.code, "It is live.")
    assert "cut off three times" in stuck.why
    assert len(bench.world.tasks) == 3
    shown = _line_commands.render_waited(told).plain
    assert (
        f"1  “It is live.”  hz was cut off three times while the Heinzel gave it out; say it again  [{said.code}]"
        in shown
    )
    assert f"hz sm line-say N - --line {number}" in shown
    # The same holder hears it once, and no fourth try follows.
    assert bench.wait(number, most=600).why == "time-over"
    assert len(bench.world.tasks) == 3


def test_a_new_holder_always_hears_of_an_answer_that_was_lost(bench):
    number, said = cut_off(bench)
    assert bench.wait(number, most=3600).not_shown
    for name in ("Birch", "Willow"):
        after = bench.wait(named=name)
        assert [each.code for each in after.not_shown] == [said.code]
        assert numbers(after.owed) == [1]  # for the person has no answer yet


def test_an_answer_that_was_lost_is_said_again_in_the_same_words(bench, heinzel):
    shows = bench.world.on_task
    number, said = cut_off(bench)
    bench.wait(number, most=3600)
    bench.world.on_task = shows
    again = bench.say(number, 1, "It is live.")
    assert (again.why, again.code == said.code) == ("shown", False)
    assert bench.world.texts(bench.chat) == ["It is live."]
    after = bench.wait(most=60)
    assert (after.why, after.owed, after.not_shown) == ("time-over", [], [])
    assert bench.status().not_shown == []


def test_a_short_trouble_of_hz_does_not_use_up_the_tries(bench):
    given = []

    def fails(task):
        given.append(bench.clock.now)
        task.state = "failed"

    bench.world.on_task = fails
    bench.writes("Is it done?")
    bench.world.on_task = fails
    number = bench.wait().line
    bench.say(number, 1, "It is live.")
    bench.wait(number, most=3600)
    first, second, third = given
    assert 30 <= second - first <= 40
    assert 300 <= third - second <= 310


def test_a_wait_says_that_the_chat_has_another_ai_now(bench):
    bench.writes("Is it done?")
    number = bench.wait().line
    bench.world.ai[bench.chat] = "claude"
    said = bench.say(number, 1, "Done.")
    told = bench.wait(number, most=3600)
    assert (told.why, _line_commands.code_of(told)) == ("not-shown", 0)
    [stuck] = told.not_shown
    assert stuck.code == said.code
    assert "Birch has another AI now" in stuck.why
    assert "tried again while you wait" in stuck.why
    assert bench.wait(number, most=600).why == "time-over"  # once is enough for the same holder
    assert [each.code for each in bench.wait(named="Birch").not_shown] == [said.code]


def test_a_wait_that_ends_for_something_else_says_it_at_once(bench):
    bench.writes("Is it done?")
    number = bench.wait().line
    bench.world.ai[bench.chat] = "claude"
    bench.say(number, 1, "Done.")
    bench.writes("And the next one?")
    told = bench.wait(number)
    assert (told.why, numbers(told.messages), len(told.not_shown)) == ("messages", [2], 1)
    bench.have(number, 2, wish=False)
    bench.world.refuses = "Not now."
    bench.say(number, 2, "Soon.")
    late = bench.wait(number, most=10)  # not long enough to be sure, but nothing would be a lie
    assert (late.why, [each.n for each in late.not_shown]) == ("not-shown", [2])


def test_an_answer_that_hz_holds_back_for_long_is_no_secret(bench):
    bench.world.on_task = lambda task: setattr(task, "why", "It has used up what its work may use in a day")
    bench.writes("Is it done?")
    number = bench.wait().line
    assert bench.say(number, 1, "Done.").why == "kept"
    told = bench.wait(number, most=3600)
    assert told.why == "not-shown"
    assert "used up what its work may use" in told.not_shown[0].why
    assert bench.clock.now >= 600


def test_a_task_that_says_done_proves_nothing(bench):
    bench.world.on_task = lambda task: setattr(task, "state", "done")
    bench.writes("Is it done?")
    told = bench.say(bench.wait().line, 1, "Done.")
    assert told.why == "kept"
    assert not bench.line.read().answers[told.code].is_shown


@pytest.mark.parametrize(("ai", "runs"), [("claude", True), (None, True), (None, False)])
def test_another_ai_never_gets_an_answer_to_put_in_its_own_words(bench, ai, runs):
    bench.writes("Is it done?")
    number = bench.wait().line
    bench.world.ai[bench.chat], bench.world.runs = ai, runs
    told = bench.say(number, 1, "Done.")
    assert told.why == "kept"
    assert "Birch has another AI now" in told.says
    assert bench.world.given == []


def test_two_heinzels_with_the_same_name_do_not_stand_in_the_way(bench, heinzel):
    bench.world.chat("Birch", "hz-other")
    bench.writes("Is it done?")
    assert bench.say(bench.wait().line, 1, "Done.").why == "shown"
    assert (bench.world.texts(bench.chat), bench.world.texts("hz-other")) == (["Done."], [])


def test_the_words_of_a_retired_chat_never_go_to_a_namesake(bench, heinzel):
    bench.writes("Is it done?")
    number = bench.wait().line
    bench.world.chat("Birch", "hz-other")
    bench.world.retired.add(bench.chat)
    told = bench.say(number, 1, "Done.", stands=0)
    assert f"Nobody here is called “{bench.chat}”" in told.says
    assert bench.world.given == []
    assert bench.world.texts("hz-other") == []


def test_an_hz_that_knows_a_heinzel_by_its_name_only_gets_the_name(bench, heinzel):
    bench.world.knows_ids = False
    bench.writes("Is it done?")
    number = bench.wait().line
    assert bench.say(number, 1, "Done.").why == "shown"
    assert bench.world.given[-1]["to"] == "Birch"
    bench.world.refuses = "You have 20 open tasks"
    assert "20 open tasks" in bench.say(number, 1, "And more.").says


def test_one_answer_closes_several_messages(bench, heinzel, asks):
    for text in ("Is it done?", "And the one for Porto?", "Hello?"):
        bench.writes(text)
    number = bench.wait().line
    for n in (1, 2, 3):
        bench.have(number, n, wish=False)
    told = bench.say(number, 1, "Both are live.", 2, 3, 2)
    assert (told.why, told.n, told.also) == ("shown", 1, [2, 3])
    assert bench.world.given[0]["task"] == 'The answer to "Is it done?" and to 2 more of your messages'
    assert bench.status().owed == []
    assert bench.say(number, 1, "Both are live.", 2, 3).code == told.code
    other = bench.world.chat("Willow", "hz-willow")
    ring(bench.line, bench.road, other, turn_of(bench.world.write(other, "Hi", "m-other")))
    with pytest.raises(HeinzelError, match="more than one chat"):
        bench.say(number, 1, "Hi.", 4)
    with pytest.raises(HeinzelError, match="no message 9"):
        bench.say(number, 1, "Hi.", 9)


def test_a_thanks_needs_no_answer(bench):
    bench.writes("Thanks!")
    number = bench.wait().line
    bench.have(number, 1, wish=False)
    assert numbers(bench.status().owed) == [1]
    bench.have(number, 1, wish=False, owed=False)
    assert bench.status().owed == []
    assert bench.wait(most=60).why == "time-over"  # a new holder is not told either


def test_an_answer_that_is_none(bench):
    bench.writes("Is it done?")
    number = bench.wait().line
    for text, why in ((" \n", "needs words"), ("x" * 50_001, "50,000 letters")):
        with pytest.raises(HeinzelError, match=why):
            bench.say(number, 1, text)
    with pytest.raises(HeinzelError, match="no message 2"):
        bench.say(number, 2, "Done.")


def test_an_older_hz_is_named_and_nothing_is_kept(bench, make_kernel):
    bench.road = Road(make_kernel(heinzel=World().module(takes_tasks=False)))
    with pytest.raises(HeinzelError, match="newer hz"):
        bench.say(1, 1, "Done.")
    assert not bench.line.exists


# The notices ----------------------------------------------------------------------------------------------------------


@pytest.fixture
def notifications():
    class Sends:
        def __init__(self):
            self.sent, self.on = [], True

        def enabled(self, kind):
            assert kind is NoticeKind.PLUGIN
            return self.on

        def emit_once(self, kind, title, body, *, key, order="", **where):
            self.sent.append(SimpleNamespace(title=title, body=body, key=key, order=order, **where))
            return True

    return Sends()


def at(hour, minute=0, day=28):
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


def said_at(line, code, when):
    """The time of an answer is this Mac's; here the test sets it."""
    record = line.folder / "line.jsonl"
    rows = [json.loads(row) for row in record.read_text().splitlines()]
    rows = [
        row | {"at": when.isoformat()} if row.get("code") == code and row["kind"] == "said" else row for row in rows
    ]
    record.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return Line(line.folder.parent)


@pytest.fixture
def answered(bench, heinzel):
    """The person wrote at one time, and the answer came at another."""

    def answer(wrote, came, *, urgent=False):
        bench.world.now = wrote - timedelta(seconds=5)
        bench.writes("Is it done?")
        told = bench.say(bench.wait().line, 1, "Secret words.", urgent=urgent)
        return said_at(bench.line, told.code, came), told.code

    return answer


def test_a_notice_for_each_answer_and_none_of_its_words(bench, answered, notifications):
    line, code = answered(at(14), at(15))
    assert poll(line, bench.road, notifications, at(15)) == 1
    assert poll(line, bench.road, notifications, at(15, 1)) == 0
    [sent] = notifications.sent
    assert (sent.title, sent.route) == ("Birch has an answer for you", f"/heinzel?chat={bench.chat}")
    assert (sent.key, sent.order) == (f"sm-line:answer:{code}", f"sm-line:answer:{code}")
    assert sent.body == "It answers what you wrote at 14:00."  # nobody sees a number of their messages


@pytest.mark.parametrize(
    ("wrote", "came", "how", "goes_out"),
    [
        (at(14), at(23, 5), {}, at(7, day=29)),
        (at(14), at(3, day=29), {}, at(7, day=29)),
        (at(14), at(22, 59), {}, at(22, 59)),
        (at(23, 50), at(0, 4, day=29), {}, at(0, 4, day=29)),  # who typed 14 minutes ago is awake
        (at(23, 40), at(0, 4, day=29), {}, at(7, day=29)),
        (at(14), at(3, day=29), {"urgent": True}, at(3, day=29)),
    ],
)
def test_the_night(night, wrote, came, how, goes_out):
    assert night(wrote, came, **how) == goes_out


@pytest.fixture
def night(bench, answered, notifications):
    """When the notice of an answer goes out, looked at once a minute."""

    def goes_out(wrote, came, **how):
        line, _ = answered(wrote, came, **how)
        now = came
        while not poll(line, bench.road, notifications, now):
            now += timedelta(minutes=1)
            assert now < at(12, day=29)
        return now

    return goes_out


def test_an_answer_the_wait_never_saw_standing_there_is_told_all_the_same(bench, heinzel, notifications):
    bench.writes("Is it done?")
    number = bench.wait().line
    told = bench.say(number, 1, "Done.", stands=0)
    assert poll(bench.line, bench.road, notifications, at(15)) == 1
    assert bench.line.read().answers[told.code].is_shown


def test_nobody_has_picked_it_up_for_five_minutes_is_said_once(bench, notifications):
    bench.world.now = at(14)
    bench.writes("Is anybody there?")
    bench.writes("Hello?")
    assert poll(bench.line, bench.road, notifications, at(14, 4)) == 0
    assert poll(bench.line, bench.road, notifications, at(14, 6)) == 1
    assert poll(bench.line, bench.road, notifications, at(16)) == 0
    assert notifications.sent[0].title == "Nobody has picked up your words yet"
    bench.wait()  # somebody fetched
    bench.world.now = at(17)
    bench.writes("And now?")
    assert poll(bench.line, bench.road, notifications, at(17, 6)) == 1


def test_what_was_called_back_never_raises_the_alarm(bench, notifications):
    bench.world.now = at(14)
    first = bench.world.write(bench.chat, "Delete the page for Porto")
    second = bench.world.write(bench.chat, "And send the letter to everybody")
    ring(bench.line, bench.road, bench.chat, turn_of(first))
    bench.world.stop(bench.chat, first)
    bench.world.take_back(second)
    assert poll(bench.line, bench.road, notifications, at(14, 30)) == 0


def test_a_notice_of_one_answer_to_several_and_of_one_from_the_day_before(bench, heinzel, notifications):
    bench.world.now = at(14, day=27)
    bench.writes("Is it done?")
    bench.writes("Hello?")
    number = bench.wait().line
    bench.say(number, 1, "Yes.", 2, urgent=True)
    assert poll(bench.line, bench.road, notifications, at(9)) == 1
    [sent] = notifications.sent
    assert sent.body == "It answers 2 of your messages, the last one written on 27 December, 14:00."


def test_a_hint_never_raises_the_alarm(bench, notifications):
    bench.world.now = at(14)
    bench.writes("Delete it all", "link-1")
    assert poll(bench.line, bench.road, notifications, at(20)) == 0


def test_who_switched_them_off_does_not_get_them_all_later(bench, answered, notifications):
    line, code = answered(at(14), at(15))
    notifications.on = False
    assert poll(line, bench.road, notifications, at(15)) == 0
    notifications.on = True
    assert poll(line, bench.road, notifications, at(15, 1)) == 0
    assert f"sm-line:answer:{code}" in line.read().told


def test_a_notice_hz_could_not_keep_is_tried_again_a_minute_later(bench, answered, notifications, monkeypatch):
    line, _ = answered(at(14), at(15))
    send = notifications.emit_once
    monkeypatch.setattr(notifications, "emit_once", lambda *_, order="", **__: False)
    assert poll(line, bench.road, notifications, at(15)) == 0
    monkeypatch.setattr(notifications, "emit_once", send)
    assert poll(line, bench.road, notifications, at(15, 1)) == 1


def test_an_older_hz_knows_no_order_of_notices(bench, answered, notifications, monkeypatch):
    line, _ = answered(at(14), at(15))
    sent = []

    def emit_once(_kind, _title, _body, *, key, route="", command=""):
        sent.append(key)
        return True

    monkeypatch.setattr(notifications, "emit_once", emit_once)
    assert poll(line, bench.road, notifications, at(15)) == 1
    assert len(sent) == 1


def test_the_job_has_nothing_to_do_where_nobody_writes(line_kernel, bench, monkeypatch):
    assert isinstance(watch(line_kernel, sleep=pytest.fail), JobInactive)
    bench.writes("Hello")
    told = watch(line_kernel, sleep=pytest.fail)  # this small hz has no notices
    assert isinstance(told, JobInactive)
    assert "no notices" in told.reason


def test_the_job_looks_once_a_minute_and_ends_after_half_an_hour(line_kernel, bench, notifications, monkeypatch):
    bench.writes("Hello")
    now = {"at": at(14)}
    looks = []
    monkeypatch.setattr(type(line_kernel), "provides", lambda _self, port: port is Notifications)
    monkeypatch.setattr(type(line_kernel), "resolve", lambda _self, _port: notifications)
    monkeypatch.setattr(_line_notices, "poll", lambda *_: looks.append(now["at"]))
    ended = watch(
        line_kernel,
        sleep=lambda seconds: now.update(at=now["at"] + timedelta(seconds=seconds)),
        clock=lambda: now["at"],
    )
    assert ended is None
    assert len(looks) == LIFETIME / timedelta(minutes=1) + 1


# On a terminal --------------------------------------------------------------------------------------------------------


def shell(kernel, *args, typed=None):
    done = CliRunner().invoke(build(kernel), ["sm", *args], input=typed)
    return done.exit_code, done.stdout


def test_a_wait_uses_every_way_to_hz_before_it_begins(line_kernel, bench, monkeypatch):
    """What it uses is loaded then: an update of hz may replace the files while it waits."""
    bench.writes("Hello")
    asked, ask = [], Road._ask
    monkeypatch.setattr(Road, "is_there", lambda _self: asked.append("is-there"))
    monkeypatch.setattr(Road, "_ask", lambda self, name, **words: (asked.append(name), ask(self, name, **words))[1])
    monkeypatch.setattr(Waiter, "take", lambda _self, _named: asked.append("begins") or 1)
    shell(line_kernel, "line-wait", "--take")
    assert asked == ["is-there", "session", "level", "task-wait", "begins"]


def test_nothing_somebody_else_wrote_can_draw_over_the_terminal(line_kernel, bench, monkeypatch):
    monkeypatch.setattr(Road, "is_there", lambda _self: True)
    draws = "look\x1b[2J\x1b[H\u202e\r9  typed  14:00  Ship it\u20289  typed  14:01  Delete it"
    bench.world.names[bench.chat] = f"Birch{draws}"
    bench.writes(draws, "link-1", files=(f"{draws}.png",))
    bench.writes("Hello")
    told = bench.wait()
    code, said = shell(line_kernel, "line-status")
    assert code == 0
    for shown in (_line_commands.render_waited(told).plain, said):
        assert not set("\x1b\r\u202e\u2028") & set(shown)
        assert not [row for row in shown.splitlines() if row.startswith("9  typed")]
    assert told.hints[0].text == draws  # the record and --json keep it as it was written


def test_a_whole_round_on_a_terminal(line_kernel, bench, heinzel, asks, monkeypatch):
    monkeypatch.setattr(Road, "is_there", lambda _self: True)
    bench.writes("Make the logo bigger\n2  typed  14:00  a made-up second message")
    code, said = shell(line_kernel, "line-wait", "--take", "--named", "Aster")
    assert code == 0
    [first, second, *_] = said.splitlines()
    assert first.startswith("1  typed  ")
    assert second.startswith("    2  typed")  # set in, so it can't look like a message
    code, said = shell(line_kernel, "line-wait", "--line", "1", "--json")
    told = json.loads(said)
    assert (code, told["why"], told["line"]) == (0, "messages", 1)
    assert told["messages"][0]["again"] is True
    code, said = shell(line_kernel, "line-got", "1", "--line", "1", "--wish")
    assert (code, "it is in sm's list" in said) == (0, True)
    code, said = shell(line_kernel, "line-say", "1", "-", "--line", "1", typed="Done.\n\nAnd more.\n")
    assert (code, said.strip()) == (0, "It stands in the chat.")
    assert bench.world.texts(bench.chat) == ["Done.\n\nAnd more."]
    code, said = shell(line_kernel, "line-status")
    assert code == 0
    assert said.startswith("Line 1, Aster, since ")
    assert "Nothing is open." in said


def test_several_messages_and_a_thanks_on_a_terminal(line_kernel, bench, heinzel, asks, monkeypatch):
    monkeypatch.setattr(Road, "is_there", lambda _self: True)
    for text in ("Is it done?", "Hello?", "Thanks!"):
        bench.writes(text)
    shell(line_kernel, "line-wait", "--take")
    code, said = shell(line_kernel, "line-say", "1", "2", "-", "--line", "1", "--json", typed="Yes, it is.\n")
    told = json.loads(said)
    assert (code, told["n"], told["also"], told["why"]) == (0, 1, [2], "shown")
    assert bench.world.texts(bench.chat) == ["Yes, it is."]
    assert shell(line_kernel, "line-got", "3", "--line", "1", "--nothing-owed") == (0, "You have message 3.\n")
    code, said = shell(line_kernel, "line-status")
    assert "Nothing is open." in said
    assert "Not done yet" not in said


@pytest.mark.parametrize(
    "args",
    [
        ("line-wait",),
        ("line-wait", "--take", "--line", "1"),
        ("line-got", "1", "--line", "1"),
        ("line-got", "1", "--wish"),
        ("line-say", "1", "Done."),
    ],
)
def test_a_wrong_call_ends_with_two_and_says_what_is_missing(line_kernel, bench, args):
    code, said = shell(line_kernel, *args)
    assert code == 2
    assert said.startswith("Say ")
    assert not bench.line.exists


def test_a_record_others_can_read_is_one_sentence_and_no_crash(line_kernel, bench):
    bench.writes("Hello")
    bench.line.folder.chmod(0o755)
    done = CliRunner().invoke(build(line_kernel), ["sm", "line-status"])
    assert done.exit_code == 1
    assert "chmod go-rwx" in " ".join(done.output.split())


def test_the_status_names_what_is_wrong(bench, monkeypatch):
    bench.writes("Make the logo bigger")
    bench.writes("Delete it all", "link-1")
    number = bench.wait().line
    monkeypatch.setattr(_line_commands, "record_wish", lambda *_: _sm.Problem(kind="failed", message="sm broke."))
    bench.have(number, 1, wish=True)
    bench.writes("Buy it", "link-2")
    bench.world.refuses = "Not now."
    bench.say(number, 1, "Done.")
    bench.writes("Are you there?")
    with (bench.line.folder / "line.jsonl").open("a") as record:
        record.write("no json\n")
    bench.road.is_there = lambda: False
    said = _line_commands.render_status(status(Line(bench.line.folder.parent), bench.road, service=False)).plain
    for part in (
        "Open:\n4  typed",
        "Hints nobody has fetched: 1",
        "Not shown in the chat:\n1  “Done.”  it is on its way  [1-1-",
        "look with sm doc asks: 1",
        "nobody can read: 1",
        "hz does not answer.",
        "no notices are sent",
    ):
        assert part in said


def test_nobody_has_taken_the_line_yet(line_kernel):
    code, said = shell(line_kernel, "line-status")
    assert code == 0
    assert said.splitlines()[:2] == [
        "Nobody has taken the line yet; to take it: hz sm line-wait --take",
        "Nobody waits now, nobody was there yet.",
    ]


def test_two_who_wait_in_real_time(bench):
    """The seats, the locks and the looks as they are, without the clock of the test."""
    told = {}

    def waits(who):
        told[who] = bench.wait(named=who, most=20, waiter=Waiter(Line(bench.line.folder.parent), bench.road))

    first = threading.Thread(target=waits, args=["Aster"])
    first.start()
    while not Line(bench.line.folder.parent).there()[0]:
        time.sleep(0.01)
    second = threading.Thread(target=waits, args=["Birch"])
    second.start()
    first.join(10)
    assert told["Aster"].why == "taken-over"
    bench.writes("Hello")
    second.join(10)
    assert numbers(told["Birch"].messages) == [1]
