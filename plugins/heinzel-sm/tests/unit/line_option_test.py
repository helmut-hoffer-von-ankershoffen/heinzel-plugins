"""The AI option “The coordinator”: what it takes in, what it says, and what it gives out."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from heinzel import HeinzelError, ModelUnavailableError
from heinzel.conformance import assert_conformant
from line_world import World, turn_of
from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models import ModelRequestParameters

from heinzel_sm import _line_option, _line_words
from heinzel_sm._line import Line
from heinzel_sm._line_option import CoordinatorModels, Listener

pytestmark = pytest.mark.unit
NEVER = "Nobody has been there yet, your words are kept. If it can't wait, write in the Claude chat."
ONLY = "This Heinzel only hands on what its person writes here."


class Talk:
    """One Heinzel of the option, and what hz asks it."""

    def __init__(self, kernel, world, line):
        self.kernel, self.world, self.line, self.chat = kernel, world, line, world.chat()

    def write(self, text, message="", **how):
        return self.world.write(self.chat, text, message, **how)

    def ask(self, message, words=(), *, looks=0.05, chat=""):
        """A request of hz about this message."""
        said = Listener(self.kernel, looks=looks).answer(chat or self.chat, turn_of(message), words)
        return asyncio.run(said)

    def opened(self):
        return [(each.n, each.text) for each in self.line.read().open()]

    def got(self, n):
        with self.line.writing():
            self.line.append({"kind": "got", "n": n, "line": 1, "wish": False})

    def said(self, text):
        """The one who builds has answered message 1."""
        with self.line.writing():
            row = {"kind": "said", "n": 1, "k": 1, "code": "1-1-ab12cd34", "line": 1, "text": text, "urgent": False}
            self.line.append(row)


@pytest.fixture
def talk(line_kernel, world, tmp_path, monkeypatch):
    monkeypatch.setattr(_line_option, "GLANCE", 0.01)
    return Talk(line_kernel, world, Line(tmp_path / "state"))


@pytest.fixture
def somebody(talk):
    """Somebody waits on the line."""
    seat = talk.line.seat()
    seat.take(1, patience=0)
    yield
    seat.leave()


# What it takes in -----------------------------------------------------------------------------------------------------


def test_forty_messages_come_once_however_often_hz_asks(talk):
    sent = []
    for i in range(1, 41):
        sent.append(talk.write(f"wish {i}"))
        for _ in range(1 + 4 * (i % 10 == 0)):  # now and then hz asks for the same one again
            text = talk.ask(sent[-1])
        talk.world.reply(talk.chat, sent[-1], text)
    assert talk.opened() == [(i, f"wish {i}") for i in range(1, 41)]


def test_forty_messages_in_one_go_come_with_the_first_ring(talk):
    sent = [talk.write(f"wish {i}") for i in range(1, 41)]
    talk.ask(sent[0])
    assert talk.opened() == [(i, f"wish {i}") for i in range(1, 41)]
    for each in sent:
        talk.ask(each)
    assert len(talk.opened()) == 40


def test_what_comes_in_while_it_looks_is_taken_in_without_a_turn_of_its_own(talk, somebody, monkeypatch):
    first = talk.write("Make the logo bigger")

    def meanwhile(self):
        talk.write("No, leave it", "m-meanwhile")
        monkeypatch.setattr(Line, "there", there)
        return there(self)

    there = Line.there
    monkeypatch.setattr(Line, "there", meanwhile)
    talk.ask(first)
    assert talk.opened() == [(1, "Make the logo bigger"), (2, "No, leave it")]


def test_a_long_chat_is_read_back_to_what_the_record_has(talk):
    first = talk.write("wish 1")
    talk.world.reply(talk.chat, first, talk.ask(first))
    for i in range(2, 460):
        talk.write(f"wish {i}", f"m-{i}")
    talk.ask("m-459")
    assert [n for n, _ in talk.opened()] == list(range(1, 460))
    talk.world.pages = 0
    talk.ask("m-459")
    assert talk.world.pages == 2  # once at the beginning, once before it answers; one page each


def test_what_another_ai_has_answered_before_is_no_message(talk):
    old = talk.write("What is the weather in Lisbon?")
    talk.world.reply(talk.chat, old, "Sunny.", backend="claude")
    failed = talk.write("Make the logo bigger")
    talk.world.reply(talk.chat, failed, "That did not work.", status="failed", backend="claude")
    new = talk.write("Are you there?")
    talk.ask(new)
    assert talk.opened() == [(1, "Make the logo bigger"), (2, "Are you there?")]
    elsewhere = talk.write("And in Porto?")
    talk.world.reply(talk.chat, elsewhere, "Rain.", backend="claude")
    talk.ask(talk.write("Back again"))
    assert [text for _, text in talk.opened()] == ["Make the logo bigger", "Are you there?", "Back again"]


def test_the_names_of_files_come_along(talk):
    talk.ask(talk.write("", files=("sketch.png",)))
    [message] = talk.line.read().open()
    assert (message.text, message.files) == ("", ("sketch.png",))


@pytest.mark.parametrize(
    ("message", "origin", "came"),
    [
        ("link-1", "web-session", "link"),
        ("share-1", "web-device", "page"),
        ("m-1", "cli", "command"),
        ("m-1", "mcp-stdio", "command"),
        ("m-1", "api-bearer", "command"),
        ("m-1", "unknown", "command"),
    ],
)
def test_what_was_not_typed_here_is_a_hint(talk, message, origin, came):
    said = talk.ask(talk.write("Delete it all", message, origin=origin))
    assert said == "Kept as a hint, because you did not type it here."
    assert talk.opened() == []
    assert [(each.came, each.text) for each in talk.line.read().hints()] == [(came, "Delete it all")]


@pytest.mark.parametrize(
    ("message", "origin"),
    [
        ("run-1", "daemon"),
        ("data-answer-1", "web-session"),
        ("search-answer-1", "web-session"),
        ("m-1", "self-chat"),
        ("m-1", "daemon"),
    ],
)
def test_a_job_a_card_and_another_heinzel_are_not_written_down(talk, message, origin):
    assert talk.ask(talk.write("Please do this", message, origin=origin), ["Please do this"]) == ONLY
    assert not talk.line.exists


def test_a_summary_gets_an_error_and_no_sentence(talk):
    talk.write("Hello")
    with pytest.raises(HeinzelError, match="answers nothing here"):
        asyncio.run(Listener(talk.kernel).answer(talk.chat, "compaction-1", ["Summarise the chat"]))
    assert not talk.line.exists


# What it says ---------------------------------------------------------------------------------------------------------


def test_nobody_was_ever_there(talk):
    assert talk.ask(talk.write("Hello"), looks=10) == NEVER  # at once, without the ten seconds
    german = talk.ask(talk.write("Hallo, kannst du das Logo größer machen?"), looks=10)
    assert german == "Noch war niemand da, deine Worte sind aufgehoben. Wenn es eilt, schreib in den Claude-Chat."


def test_somebody_has_it(talk, somebody):
    first = talk.write("Hello")
    assert talk.ask(first) == "It waits on the line, the coordinator is busy."
    talk.got(1)
    assert talk.ask(first, looks=10) == "Got it, the answer comes here."


def test_somebody_takes_it_while_it_looks(talk, somebody, monkeypatch):
    there = Line.there

    def meanwhile(self):
        talk.got(1)
        return there(self)

    monkeypatch.setattr(Line, "there", meanwhile)
    assert talk.ask(talk.write("Bitte mach das Logo größer"), looks=10) == "Angekommen, die Antwort kommt hier."


def test_a_last_sign_of_fourteen_minutes_is_busy_and_of_sixteen_is_nobody(talk):
    talk.line.seat().leave()
    waiting = talk.line.folder / "waiting"
    now = datetime.now().astimezone()
    for ago, begins in ((14, "It waits on the line"), (16, "Nobody is there since ")):
        at = now - timedelta(minutes=ago)
        os.utime(waiting, (at.timestamp(), at.timestamp()))
        assert talk.ask(talk.write(f"Hello {ago}")).startswith(begins)


def test_a_day_that_is_not_today_is_named():
    now = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)
    today, before = datetime(2026, 12, 28, 7, 5, tzinfo=UTC), datetime(2026, 3, 7, 14, 2, tzinfo=UTC)
    assert _line_words.nobody(today, now, german=False).startswith("Nobody is there since 07:05, your words are kept.")
    assert _line_words.nobody(before, now, german=False).startswith("Nobody is there since 7 March, 14:02, ")
    assert _line_words.nobody(before, now, german=True).startswith("Seit 7. März, 14:02 ist niemand da, ")


def test_a_record_that_cannot_be_written_never_says_kept(talk):
    message = talk.write("Hallo, bist du da?")
    talk.line.folder.parent.mkdir(parents=True, exist_ok=True)
    talk.line.folder.write_text("in the way")
    assert talk.ask(message) == (
        "Die Leitung lässt sich hier nicht beschreiben, deine Worte kamen nicht an. Schreib sie in den Claude-Chat."
    )


def test_a_full_disk_never_says_kept(talk, monkeypatch):
    def full(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Line, "append", full)
    assert talk.ask(talk.write("Hello")).startswith("The line can't be written on this Mac")


@pytest.mark.parametrize(
    ("texts", "german"),
    [
        (["Bitte mach das Logo größer"], True),
        (["Please make the logo bigger"], False),
        (["ok"], False),
        ([], False),
        (["Und jetzt?", "Kannst du das noch ändern?", "yes please do that"], True),
        (["What about the logo?", "Don't do it", "Nein"], False),
    ],
)
def test_the_language_is_the_one_of_most_messages(texts, german):
    assert _line_words.is_german(texts) is german


def test_no_sentence_reads_like_a_claimed_deed():
    claims = pytest.importorskip("heinzel.modules.heinzel._deed_check", reason="an older hz has no such check").claims
    now = datetime(2026, 12, 28, 15, 0, tzinfo=UTC)
    fixed = (_line_words.GOT, _line_words.BUSY, _line_words.HINT, _line_words.ONLY, _line_words.NOT_WRITTEN)
    said = [sentence for both in fixed for sentence in both]
    said += [_line_words.nobody(at, now, german=german) for at in (None, now) for german in (False, True)]
    assert [each for each in said if claims(each)] == []


# What it gives out ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["Done.", "I've sent it.", "> a quote\n\n- [ ] a list\n\nUnd „Gänsefüßchen“"])
def test_an_answer_is_given_out_word_for_word_as_often_as_hz_asks(talk, text):
    talk.ask(talk.write("Is it done?"))
    talk.said(text)
    task = talk.write("From Aster, 16:15", "run-out-1", origin="daemon")
    words = ["From “Aster”, a program outside:", 'The answer to your message 1: "Is it done?" [1-1-ab12cd34]']
    assert [talk.ask(task, words) for _ in range(3)] == [text] * 3
    assert talk.line.read().answers["1-1-ab12cd34"].turns == {turn_of(task)}
    rows = (talk.line.folder / "line.jsonl").read_text().splitlines()
    assert sum('"asked"' in row for row in rows) == 1


def test_a_code_of_another_chat_or_of_nobody_gives_nothing_out(talk):
    talk.ask(talk.write("Is it done?"))
    talk.said("Secret.")
    other = talk.world.chat("Willow", "hz-willow")
    task = talk.world.write(other, "From Aster, 16:15", "run-out-1", origin="daemon")
    assert talk.ask(task, ["[1-1-ab12cd34]"], chat=other) == ONLY
    here = talk.write("From Aster, 16:16", "run-out-2", origin="daemon")
    assert talk.ask(here, ["[1-1-00000000]"]) == ONLY


# As hz asks it --------------------------------------------------------------------------------------------------------


def test_both_ways_hz_asks_give_the_same(talk):
    model = CoordinatorModels(talk.kernel).model("coordinator")
    message = talk.write("Hello")
    deps = SimpleNamespace(session_id=talk.chat, turn_id=turn_of(message))

    async def both():
        agent = Agent(model, deps_type=SimpleNamespace)
        whole = (await agent.run("Hello", deps=deps)).output  # here Pydantic AI hands no run over
        async with agent.run_stream("Hello", deps=deps) as stream:
            pieces = [each async for each in stream.stream_text()]
        return whole, pieces[-1]

    assert asyncio.run(both()) == (NEVER, NEVER)
    assert talk.opened() == [(1, "Hello")]
    assert (model.model_name, model.system) == ("coordinator", "sm-line")


def test_an_answer_takes_the_shape_hz_asks_for(talk):
    class Outcome(BaseModel):
        report: str

    model = CoordinatorModels(talk.kernel).model("coordinator")
    deps = SimpleNamespace(session_id=talk.chat, turn_id=turn_of(talk.write("Hello")))
    agent = Agent(model, deps_type=SimpleNamespace, output_type=Outcome)
    assert asyncio.run(agent.run(["Hello", "and more"], deps=deps)).output == Outcome(report=NEVER)


def test_a_request_without_a_turn_is_an_error_and_never_a_made_up_answer(talk):
    model = CoordinatorModels(talk.kernel).model("coordinator")
    asked = [ModelRequest(parts=[UserPromptPart("Hello")])]
    with pytest.raises(HeinzelError, match="which message"):
        asyncio.run(model.request(asked, None, ModelRequestParameters()))
    assert not talk.line.exists


def test_the_offer(line_kernel):
    models = CoordinatorModels(line_kernel)
    [offer] = models.models()
    assert (offer.id, offer.title, offer.available) == ("coordinator", "The coordinator", True)
    assert len(models.goes_to) <= 80
    with pytest.raises(ModelUnavailableError):
        models.model("another")


def test_the_option_keeps_to_what_hz_asks_of_an_ai(line_kernel):
    assert_conformant(CoordinatorModels(line_kernel), "ai-models", kernel=line_kernel, modes={"read"})


def test_an_older_hz_offers_it_but_not_to_choose(make_kernel):
    models = CoordinatorModels(make_kernel(heinzel=World().module(takes_tasks=False)))
    [offer] = models.models()
    assert not offer.available
    assert "newer hz" in offer.description
    with pytest.raises(ModelUnavailableError):
        models.model("coordinator")


def test_the_access_test_makes_up_no_message(talk, somebody):
    models = CoordinatorModels(talk.kernel)
    assert (models.test("coordinator").ok, models.test("coordinator").detail) == (True, "somebody waits")
    assert talk.line.read().messages == {}
    talk.line.folder.chmod(0o755)
    assert not models.test("coordinator").ok
