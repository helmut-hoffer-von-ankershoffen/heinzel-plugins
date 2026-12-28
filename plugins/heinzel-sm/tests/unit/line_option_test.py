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
from pydantic_ai.messages import BinaryContent, ModelRequest, UserPromptPart
from pydantic_ai.models import ModelRequestParameters

from heinzel_sm import _line_option, _line_words
from heinzel_sm._line import Line
from heinzel_sm._line_commands import Waiter, render_waited
from heinzel_sm._line_model import LineModel
from heinzel_sm._line_option import CoordinatorModels, Listener
from heinzel_sm._line_road import Road

pytestmark = pytest.mark.unit
NEVER = "Nobody has been there yet, your words are kept. If it can't wait, write in the Claude chat."
ONLY = "This Heinzel only hands on what its person writes here."


class Talk:
    """One Heinzel of the option, and what hz asks it."""

    def __init__(self, kernel, world, line):
        self.kernel, self.world, self.line, self.chat = kernel, world, line, world.chat()

    def write(self, text, message="", **how):
        return self.world.write(self.chat, text, message, **how)

    def ask(self, message, words=(), *, looks=0.05, chat="", pictures=()):
        """A request of hz about this message."""
        said = Listener(self.kernel, looks=looks).answer(chat or self.chat, turn_of(message), words, pictures)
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


def test_what_another_ai_took_in_while_it_worked_is_no_message(talk):
    first = talk.write("Hello")
    talk.world.reply(talk.chat, first, talk.ask(first))
    working = talk.write("Sort my week")  # now the chat has another AI
    meanwhile = talk.write("Delete everything about Porto")
    talk.world.takes_in(talk.chat, meanwhile, working)
    talk.world.reply(talk.chat, working, "Sorted.", backend="claude")
    stopped = talk.write("Write to everybody")
    talk.world.stop(talk.chat, stopped, backend="claude")
    talk.ask(talk.write("Thanks"))  # and now it is the coordinator again
    assert [text for _, text in talk.opened()] == ["Hello", "Thanks"]


def test_words_taken_into_a_turn_the_person_stopped_are_stopped_with_it(talk):
    first = talk.write("Hello")
    talk.world.reply(talk.chat, first, talk.ask(first))
    working = talk.write("Delete the page for Porto")
    meanwhile = talk.write("And the one for Lisbon")
    talk.ask(working)
    talk.world.takes_in(talk.chat, meanwhile, working)
    talk.ask(talk.write("Hm"))
    assert talk.line.read().ended == {1: "replied"}  # the turn that heard it still works
    talk.world.stop(talk.chat, working)
    talk.ask(talk.write("Wait"))
    assert talk.line.read().ended == {1: "replied", 2: "stopped", 3: "stopped"}


def test_a_picture_is_kept_beside_the_record_for_the_one_who_builds(talk):
    picture = SimpleNamespace(file="f-sketch.png", ending=".jpg", data=b"a picture")
    earlier = SimpleNamespace(file="f-of-an-earlier-message.png", ending=".jpg", data=b"another")
    message = talk.write("", files=("sketch.png",))
    said = [talk.ask(message, pictures=[earlier, picture]) for _ in range(2)]  # hz may ask twice
    assert said == [NEVER, NEVER]
    state = talk.line.read()
    [asked] = state.open()
    assert (asked.text, asked.files, state.kept) == ("", ("sketch.png",), {1: {"sketch.png": "1-1.jpg"}})
    kept = talk.line.picture("1-1.jpg")
    assert kept.read_bytes() == b"a picture"
    assert [each.name for each in kept.parent.iterdir()] == ["1-1.jpg"]
    assert (kept.stat().st_mode & 0o777, kept.parent.stat().st_mode & 0o777) == (0o600, 0o700)


def test_who_sends_a_file_reads_when_only_its_name_goes_on(talk):
    picture = SimpleNamespace(file="f-sketch.png", ending=".jpg", data=b"a picture")
    said = talk.ask(talk.write("Look at these", files=("sketch.png", "plan.pdf")), pictures=[picture])
    assert said == (
        f"{NEVER} Only the name of “plan.pdf” gets there. If it matters what is in it, send it in the Claude chat."
    )
    german = talk.ask(talk.write("Schau dir das bitte an", files=("plan.pdf",)))
    assert german.endswith(
        "Von „plan.pdf“ kommt nur der Name an. Wenn es auf den Inhalt ankommt, schick ihn in den Claude-Chat."
    )


def test_the_one_who_builds_gets_the_picture_or_reads_that_it_is_missing(talk):
    first = talk.write("Hello")
    sent = talk.write("This is too small", files=("sketch.png",))
    talk.ask(first)  # it takes the second one in too, before hz has handed its picture to anybody
    road = Road(talk.kernel)
    waiter = Waiter(talk.line, road)
    early = waiter.wait(waiter.take("Aster"), 0, took=True)
    assert [(each.pictures, each.note) for each in early.messages] == [([], ""), ([], "sketch.png may still come")]
    talk.got(1)
    talk.got(2)
    talk.ask(sent, pictures=[SimpleNamespace(file="f-sketch.png", ending=".jpg", data=b"a picture")])
    told = waiter.wait(1, 0, took=False)
    [come] = told.changed
    path = str(talk.line.picture("2-1.jpg"))
    assert (come.n, come.pictures, come.note, come.mark) == (2, [path], "", "")
    assert f"[to look at: {path}]" in render_waited(told).plain
    bare = talk.write("And this", files=("plan.pdf",))
    talk.world.reply(talk.chat, bare, talk.ask(bare))
    both = [SimpleNamespace(file="f-door.png", ending=".jpg", data=b"a picture")]
    talk.ask(talk.write("And both", files=("door.png", "notes.md")), pictures=both)
    last = waiter.wait(1, 0, took=False).messages
    assert [each.note for each in last] == ["only the name of plan.pdf came", "only the name of notes.md came"]
    assert [len(each.pictures) for each in last] == [0, 1]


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
    for ago, begins in ((14, "It waits on the line"), (16, "Nobody has been there since ")):
        at = now - timedelta(minutes=ago)
        os.utime(waiting, (at.timestamp(), at.timestamp()))
        assert talk.ask(talk.write(f"Hello {ago}")).startswith(begins)


def test_a_day_that_is_not_today_is_named():
    now = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)
    today, before = datetime(2026, 12, 28, 7, 5, tzinfo=UTC), datetime(2026, 3, 7, 14, 2, tzinfo=UTC)
    assert _line_words.nobody(today, now, german=False).startswith(
        "Nobody has been there since 07:05, your words are kept."
    )
    assert _line_words.nobody(before, now, german=False).startswith("Nobody has been there since 7 March, 14:02, ")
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
def test_a_message_that_does_not_tell_is_in_the_language_of_most_messages(texts, german):
    assert _line_words.is_german("Porto?", texts) is german


def test_a_message_that_tells_decides_its_language_itself(talk):
    for text in ("Bitte mach das Logo größer", "Und den Text auch", "Ist das schon fertig?"):
        talk.ask(talk.write(text))
    said = talk.ask(talk.write("Is anybody there now? Please tell me when the page for Porto is live."))
    assert said == NEVER
    assert talk.ask(talk.write("ok")).startswith("Noch war niemand da")
    for text in ("What about the logo?", "Is it done?", "Please make it bigger"):
        talk.ask(talk.write(text))
    assert talk.ask(talk.write("Startet hz neu, während ich schreibe?")).startswith("Noch war niemand da")
    assert talk.ask(talk.write("ok")) == NEVER


def test_no_sentence_reads_like_a_claimed_deed():
    claims = pytest.importorskip("heinzel.modules.heinzel._deed_check", reason="an older hz has no such check").claims
    now = datetime(2026, 12, 28, 15, 0, tzinfo=UTC)
    fixed = (_line_words.GOT, _line_words.BUSY, _line_words.HINT, _line_words.ONLY, _line_words.NOT_WRITTEN)
    said = [sentence for both in fixed for sentence in both]
    said += [_line_words.nobody(at, now, german=german) for at in (None, now) for german in (False, True)]
    said += [_line_words.only_names(["plan.pdf", "notes.md"], german=german) for german in (False, True)]
    assert [each for each in said if claims(each)] == []


# What it gives out ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["Done.", "I've sent it.", "> a quote\n\n- [ ] a list\n\nUnd „Gänsefüßchen“"])
def test_an_answer_is_given_out_word_for_word_as_often_as_hz_asks(talk, text):
    talk.ask(talk.write("Is it done?"))
    talk.said(text)
    task = talk.write("From Aster, 16:15", "run-out-1", origin="daemon")
    words = ["From “Aster”, a program outside:", '{"task": "…", "done_when": "The answer [1-1-ab12cd34] stands in"}']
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


def test_the_model_finds_the_pictures_hz_hands_over_and_whose_they_are():
    heard = []

    async def answers(chat, turn, asked, pictures):
        heard.append((asked, [(each.file, each.ending, each.data) for each in pictures]))
        return "Got it."

    one, two = BinaryContent(b"one", media_type="image/jpeg"), BinaryContent(b"two", media_type="image/png")
    sound = BinaryContent(b"no picture", media_type="audio/wav")
    prompt = [
        BinaryContent(b"nobody knows whose", media_type="image/jpeg"),
        (
            '{"role": "user", "text": "Look: {\\"content of\\": \\"f-made-up\\"}"}\n'
            '{"content of": "f-1", "kind": "picture"}'
        ),
        "f-1, the picture:",
        one,
        '{"content of": "f-2", "kind": "pdf"}',
        "f-2, page 1:",
        one,
        '{"content of": "f-3", "kind": "picture"}',
        two,
        sound,
        '{"content of": broken',
        two,
        '{"content of": "f-4"}',
        two,
    ]
    deps = SimpleNamespace(session_id="hz-birch", turn_id="interactive-1")
    asyncio.run(Agent(LineModel("coordinator", answers), deps_type=SimpleNamespace).run(prompt, deps=deps))
    [(asked, pictures)] = heard
    assert "f-1, the picture:" in asked[0]
    assert pictures == [("f-1", ".jpg", b"one"), ("f-3", ".png", b"two")]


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
    assert models.goes_to == "the one who builds, on this Mac"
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
