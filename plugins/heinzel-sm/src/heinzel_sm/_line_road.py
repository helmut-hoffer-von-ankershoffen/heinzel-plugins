"""The way between the line and hz: reads a chat's own record, and has an answer written into the chat.

hz's own record of the chat says what the person wrote and what stands there; the plugin believes nothing else. An
answer goes in as a task (`hz heinzel task-give`), which the option then answers word for word.
"""

import contextlib
import hashlib
import socket
from collections.abc import Callable, Generator, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final

from heinzel import HeinzelError, Kernel
from heinzel.kernel import OperationLet

from heinzel_sm import _line_words
from heinzel_sm._line import TRIES, TYPED, Answer, Line, LineError, Message, State, message_rows

OPTION: Final = "sm-line"
"""The AI option's name, as hz writes it beside each reply."""
NAMED: Final = "The coordinator"
"""What the one who answers is called, when they gave no name."""
NEWER: Final = "Your hz can't bring an answer into a chat yet: this needs a newer hz, one with `hz heinzel task-give`"
_PAGE: Final = 200
_FAR: Final = 3 * _PAGE
"""So far back it looks for the message of a turn: what hz asks beside them, such as a summary, has none."""
_NOBODY: Final = "hz-00000000000000000000000000"
_NO_TASK: Final = "task-" + "0" * 32
_GOES_ON: Final = frozenset({"waiting", "working"})
_BY_HZ: Final = ("run-", "data-answer-", "search-answer-")
"""How the ids begin of what hz writes itself: a job's run, a task, a card that was pressed."""
_NOT_WRITTEN_HERE: Final = frozenset({"daemon", "self-chat"})
_SCREENS: Final = frozenset({"web-session", "web-device"})
"""Where a person types: the app and the page of this Mac, and a paired phone."""


@dataclass(frozen=True, slots=True)
class Entry:
    """One message or reply of a chat, as hz's record has it."""

    id: str
    seq: int
    is_reply: bool
    came: str
    """How a message came in; empty for a reply, and for what no person wrote."""
    at: str
    text: str
    files: tuple[str, ...] = ()
    turn: str = ""
    is_answer: bool = False
    """Whether it is a reply, and no report that the turn failed."""
    is_whole: bool = False
    """Whether it is an answer that came to its end."""
    backend: str = ""


@dataclass(frozen=True, slots=True)
class Chat:
    """A chat's record, oldest first, as far back as somebody asked for."""

    id: str
    name: str
    entries: tuple[Entry, ...]

    def asked_by(self, turn: str) -> Entry | None:
        """The message this turn of the Heinzel answers; None for a turn that answers none, such as a summary."""
        return next((each for each in self.entries if not each.is_reply and turn_of(each.id) == turn), None)

    def replied(self, turn: str) -> Entry | None:
        """The whole reply of this turn."""
        return next((each for each in self.entries if each.is_whole and each.turn == turn), None)


def turn_of(message: str) -> str:
    """The turn that answers this message, as hz names it."""
    return "interactive-" + hashlib.sha256(message.encode()).hexdigest()


def _came(message: str, origin: str) -> str:
    """How a message came in: typed, or a hint; empty when no person wrote it."""
    if message.startswith(_BY_HZ) or origin in _NOT_WRITTEN_HERE:
        return ""
    if message.startswith("link-"):
        return "link"
    if origin == "web-device" and message.startswith("share-"):
        return "page"
    return TYPED if origin in _SCREENS else "command"


def _entry(said: Any) -> Entry | None:  # noqa: ANN401 - hz's own message, which a plugin has no type for
    if said.role not in {"user", "assistant"}:
        return None
    is_reply = said.role == "assistant"
    binding = said.backend_binding
    named = [thing.name for thing in getattr(said, "things", ())]
    return Entry(
        id=said.id,
        seq=said.seq,
        is_reply=is_reply,
        came="" if is_reply else _came(said.id, said.origin),
        at=said.at.isoformat(),
        text=said.text,
        files=tuple(named or said.attachment_ids),
        turn=(said.turn_id or "") if is_reply else "",
        is_answer=is_reply and said.status == "completed",
        is_whole=is_reply and said.status == "completed" and getattr(said, "ending", None) is None,
        backend=binding.backend if binding is not None else "",
    )


class Road:
    """What the line asks of hz, all through the public Kernel."""

    def __init__(self, kernel: Kernel) -> None:
        """Nothing is asked yet."""
        self._kernel = kernel
        self._operations: dict[str, OperationLet] = {}

    def _operation(self, name: str) -> OperationLet | None:
        if name not in self._operations:
            found = [
                let
                for record, let in self._kernel.lets(OperationLet)
                if record.qualname == "heinzel" and let.name.replace("_", "-") == name
            ]
            if not found:
                return None
            self._operations[name] = found[0]
        return self._operations[name]

    @property
    def brings_answers(self) -> bool:
        """Whether this hz takes a task from outside, so an answer can come at all."""
        return self._operation("task-give") is not None

    def _ask(self, name: str, **words: object) -> Any:  # noqa: ANN401 - whatever hz answers
        """Ask one operation of hz.

        Raises:
            HeinzelError: If this hz does not have it, or refuses.
        """
        operation = self._operation(name)
        if operation is None:
            raise HeinzelError(NEWER)
        return self._kernel.invoke(operation, **words)

    # The chat ---------------------------------------------------------------------------------------------------------

    def chat(self, chat: str, enough: Callable[[Sequence[Entry]], bool]) -> Chat:
        """The newest part of this chat's record, page by page back until it is enough or begins.

        Raises:
            HeinzelError: If hz can't read it.
        """
        entries, cursor, name = list[Entry](), None, ""
        while True:
            page = self._ask("session", session_id=chat, cursor=cursor, limit=_PAGE)
            name = name or page.name
            entries = [*filter(None, map(_entry, page.messages)), *entries]
            cursor = page.earlier_cursor
            if cursor is None or (entries and enough(entries)):
                return Chat(chat, name, tuple(entries))

    def back_to(self, chat: str, seq: int) -> Chat:
        """The chat from behind this place on."""
        return self.chat(chat, lambda entries: entries[0].seq <= seq + 1)

    # An answer --------------------------------------------------------------------------------------------------------

    def bring(self, line: Line, answer: Answer) -> str:
        """Go one step on with this answer: `shown`, `lost`, or empty while it is on its way.

        Its task alone proves nothing. It stands in the chat when hz's record has the whole reply of a turn that gave
        it out; a run that was cut off is begun again under the next number, and three times are enough.

        Raises:
            HeinzelError: If hz refuses, or is not there, or another AI answers in this chat now.
        """
        state = line.read()
        message = state.messages[answer.n]
        chat = self.back_to(message.chat, message.seq)
        if self._stands(line, chat, answer):
            return "shown"
        tries, by = len(answer.tasks), name_of(state, answer)
        if tries:
            told = self._ask("task-wait", task=answer.tasks[tries], named=by, most=0)
            if told.state in _GOES_ON:
                return ""
            # It may have ended between the two looks.
            if self._stands(line, self.back_to(message.chat, message.seq), answer):
                return "shown"
            if tries >= TRIES:
                return "lost"
        if not self._answers_here(message.chat):
            msg = f"{chat.name} has another AI now, which would answer in its own words: choose “The coordinator” again"
            raise HeinzelError(msg)
        words = _line_words.brings(message.n, message.text, answer.code, german=is_german(state, message.chat))
        given = self._ask("task-give", task=words, named=by, to=chat.name, request=f"line-{answer.code}-{tries + 1}")
        with line.writing():
            line.append({"kind": "given", "code": answer.code, "try": tries + 1, "task": given.task})
        return ""

    def _answers_here(self, chat: str) -> bool:
        """Whether this option is what answers in the chat now; another AI would take the answer for a question."""
        view = self._ask("level", session_id=chat)
        return bool((view.provider if view.runs_as is None else view.runs_as.provider) == OPTION)

    @staticmethod
    def _stands(line: Line, chat: Chat, answer: Answer) -> bool:
        """Whether the chat has it; that is written down once."""
        answer = line.read().answers[answer.code]
        if not answer.is_shown and any(chat.replied(turn) for turn in answer.turns):
            with line.writing() as state:
                if not state.answers[answer.code].is_shown:
                    line.append({"kind": "shown", "code": answer.code})
        return line.read().answers[answer.code].is_shown

    def look(self, line: Line, answer: Answer) -> bool:
        """Whether this answer stands in its chat; nothing is given to anybody."""
        message = line.read().messages[answer.n]
        return bool(answer.turns) and self._stands(line, self.back_to(message.chat, message.seq), answer)

    # hz itself --------------------------------------------------------------------------------------------------------

    def is_there(self) -> bool:
        """Whether hz answers at its place on this Mac."""
        with contextlib.suppress(OSError):
            socket.create_connection(("127.0.0.1", self._kernel.settings.ui_port), timeout=2.0).close()
            return True
        return False

    def warm_up(self, named: str, chat: str) -> None:
        """Load all that a long wait may need: an update of hz may replace the files on the disk meanwhile.

        `chat` is one the line knows; empty for none, and then there is no answer to bring either.
        """
        self.is_there()
        for name, words in (
            ("session", {"session_id": chat or _NOBODY, "limit": 1}),
            ("level", {"session_id": chat or _NOBODY}),
            ("task-wait", {"task": _NO_TASK, "named": named, "most": 0}),
        ):
            with contextlib.suppress(HeinzelError, OSError):
                self._ask(name, **words)


def name_of(state: State, answer: Answer) -> str:
    """Who gave this answer: hz shows a task only to the one who gave it, by name."""
    holder = state.holders.get(answer.line)
    return (holder.by if holder is not None else "") or NAMED


def is_german(state: State, chat: str) -> bool:
    """Whether the person writes German in this chat."""
    typed = [each.text for _, each in sorted(state.messages.items()) if each.chat == chat and each.is_typed]
    return _line_words.is_german(typed[-_line_words.LAST :])


# What the person wrote ------------------------------------------------------------------------------------------------


def ring(line: Line, road: Road, chat: str, turn: str) -> tuple[Entry, int | None]:
    """Take in all the person has written in this chat; the message this turn is about, and its number.

    A request of hz only rings the bell. What was said is in the chat's own record, so nothing is missed when several
    messages come in a row, and nothing is doubled when hz asks again.

    Raises:
        LineError: If the record can't be read or written.
        HeinzelError: If hz can't read the chat, or this turn answers no message, such as a summary.
    """
    state = line.read()
    if chat in state.chats:
        after = state.newest(chat)
        found = road.chat(
            chat, lambda entries: entries[0].seq <= after + 1 and (_has(entries, turn) or len(entries) >= _FAR)
        )
    else:
        found = road.chat(
            chat, lambda entries: _first(entries, turn) > 0 or (not _has(entries, turn) and len(entries) >= _FAR)
        )
        after = _first(found.entries, turn)
    asked = found.asked_by(turn)
    if asked is None:
        msg = "This Heinzel only hands on what its person writes, so it answers nothing here"
        raise HeinzelError(msg)
    if not asked.came:
        return asked, None
    with written(line) as state:
        rows = [{"kind": "chat", "chat": chat, "after": after}] if chat not in state.chats else []
        rows += _new(state, found, state.newest(chat) if chat in state.chats else after)
        if rows:
            line.append(*rows)
    return asked, line.read().numbers.get((chat, asked.id))


def _new(state: State, chat: Chat, after: int) -> list[dict[str, object]]:
    """The lines for what the person wrote behind this place and no other AI has answered."""
    others = {each.turn for each in chat.entries if each.is_answer and each.backend not in {"", OPTION}}
    return message_rows(
        state,
        [
            Message(0, chat.id, each.id, each.seq, chat.name, each.at, each.came, each.text, each.files)
            for each in chat.entries
            if each.came and each.seq > after and turn_of(each.id) not in others
        ],
    )


def _has(entries: Iterable[Entry], turn: str) -> bool:
    return any(not each.is_reply and turn_of(each.id) == turn for each in entries)


def _first(entries: Sequence[Entry], turn: str) -> int:
    """The place of the last answer to the person before the message of this turn; 0 when there is none.

    The report of a job is no answer to them: what they wrote before it may still wait.
    """
    rang = next((each.seq for each in entries if not each.is_reply and turn_of(each.id) == turn), 0)
    theirs = {turn_of(each.id) for each in entries if each.came}
    return max((each.seq for each in entries if each.is_answer and each.turn in theirs and each.seq < rang), default=0)


@contextlib.contextmanager
def written(line: Line) -> Generator[State]:
    """`line.writing`, with a full or locked disk said in the same words.

    Raises:
        LineError: If nothing can be written.

    Yields:
        What the record says.
    """
    try:
        with line.writing() as state:
            yield state
    except OSError as error:
        msg = f"The line can't be written: {error.strerror or error}"
        raise LineError(msg) from error
