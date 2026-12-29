"""The commands of the one who builds: `hz sm line-wait`, `line-got`, `line-say` and `line-status`.

None of them needs an AI, and only an answer needs an hz that runs. Whoever took the line over last holds it: an older
one is told so, and nothing it does counts any more.
"""

import contextlib
import copy
import io
import sys
import time
from collections.abc import Callable, Generator, Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Final, Literal

from heinzel import DaemonAttestation, HeinzelError, Kernel, Module, clean_text
from pydantic import BaseModel, ConfigDict, Field
from rich.console import Console
from rich.text import Text

from heinzel_sm import _line_words
from heinzel_sm._line import (
    STOPPED,
    WITHDRAWN,
    Answer,
    Line,
    LineError,
    Message,
    Seat,
    State,
    answer_code,
    new_code,
)
from heinzel_sm._line_road import NAMED, NEWER, Road, written
from heinzel_sm._models import SmSettings
from heinzel_sm._sm import record_wish

HALF_A_DAY: Final = 43_200
LOOK: Final = 1.0
"""So many seconds between two looks at the record."""
SIGN: Final = 5.0
"""And between two signs of life, and two steps with an answer that is on its way."""
REST: Final = 30.0
"""And after hz refused one, and between two looks whether hz is there."""
GONE: Final = 600.0
"""When hz has not answered for so long, the wait says so."""
PATIENCE: Final = 5.0
"""So long the one before has to stop."""
STANDS: Final = 60.0
"""So long `line-say` waits until the answer stands in the chat."""
STUCK: Final = 60.0
"""When hz has refused an answer for so long, a wait ends to say so; one that ends anyway says it at once."""
FRESH: Final = timedelta(minutes=10)
"""So long a message is looked after every few seconds until hz's turn for it has its end, then more rarely."""
LONGEST: Final = 50_000
_DAY: Final = timedelta(days=1)
_MARKS: Final = {
    STOPPED: "stopped by the person: do not act on it, ask",
    WITHDRAWN: "taken back by the person: do not act on it",
}
_WISHES: Final = {"asked": "a wish, in sm's list", "asking": "a wish, perhaps not in sm's list: look with sm doc asks"}
_UNASKED: Final = "a wish, not in sm's list yet: say --wish again"
_LOST: Final = "hz was cut off three times while the Heinzel gave it out; say it again"

type Why = Literal["messages", "not-shown", "got", "shown", "kept", "taken-over", "hz-gone", "time-over", "wrong-call"]
CODES: Final[dict[str, int]] = {"wrong-call": 2, "taken-over": 3, "hz-gone": 4, "time-over": 75, "kept": 75}
"""How a command ends, besides 0 when it did what it is for, and 1 when it was refused."""


class _Told(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class LineMessage(_Told):
    """One message of the person."""

    n: int = Field(description="Its number, the same for good.")
    chat: str = Field(description="The chat it stands in.")
    heinzel: str = Field(description="The Heinzel it was written to.")
    said_at: str = Field(description="When it was written.")
    came: str = Field(description="`typed` is the person's own word; `link`, `page` and `command` are hints.")
    mark: str = Field(
        default="", description="That the person stopped it or took it back: then it is no order any more. Else empty."
    )
    text: str = Field(description="The words, as they were written.")
    files: list[str] = Field(default_factory=list[str], description="The names of what went along.")
    pictures: list[str] = Field(default_factory=list[str], description="Where the pictures of it lie on this Mac.")
    note: str = Field(default="", description="What else there is to know: a wish and its state, or a missing file.")
    again: bool = Field(default=False, description="Whether it was handed over before.")


class LineAnswer(_Told):
    """One answer that does not stand in the chat."""

    n: int = Field(description="The message it answers.")
    also: list[int] = Field(default_factory=list[int], description="The other messages it answers.")
    code: str = Field(description="The answer's own code.")
    begins: str = Field(description="How it begins.")
    why: str = Field(description="Why it does not stand there.")


class Waited(_Told):
    """What a wait ended with."""

    line: int = Field(description="The number to go on with.")
    why: Why = Field(description="Why it ended: messages, not-shown, taken-over, hz-gone, time-over or wrong-call.")
    says: str = Field(default="", description="The same in a sentence, with what comes next.")
    messages: list[LineMessage] = Field(default_factory=list[LineMessage], description="All open messages.")
    owed: list[LineMessage] = Field(
        default_factory=list[LineMessage],
        description="What somebody had and never answered, or never put on sm's list; only after --take.",
    )
    changed: list[LineMessage] = Field(
        default_factory=list[LineMessage],
        description="What was handed over before, and then the person stopped it or took it back, or its picture came.",
    )
    not_shown: list[LineAnswer] = Field(
        default_factory=list[LineAnswer], description="The answers that can't be shown; said once to each holder."
    )
    hints: list[LineMessage] = Field(
        default_factory=list[LineMessage], description="What the person did not type here: never an order."
    )


class Got(_Told):
    """Whose message it is now."""

    line: int = Field(description="The line it was done with.")
    n: int = Field(description="The message.")
    why: Why = Field(description="got, taken-over or wrong-call.")
    wish: bool = Field(default=False, description="Whether it is a wish.")
    says: str = Field(default="", description="What became of it, in a sentence.")
    open: list[LineMessage] = Field(default_factory=list[LineMessage], description="What is open now.")
    changed: list[LineMessage] = Field(
        default_factory=list[LineMessage],
        description="What the person stopped or took back since you had it, or whose picture has come.",
    )


class Said(_Told):
    """Where an answer stands."""

    line: int = Field(description="The line it was done with.")
    n: int = Field(description="The message it answers.")
    also: list[int] = Field(default_factory=list[int], description="The other messages it answers.")
    why: Why = Field(description="shown, kept, taken-over or wrong-call.")
    code: str = Field(default="", description="The answer's own code.")
    says: str = Field(default="", description="Where it stands, in a sentence.")
    open: list[LineMessage] = Field(default_factory=list[LineMessage], description="What is open now.")
    changed: list[LineMessage] = Field(
        default_factory=list[LineMessage],
        description="What the person stopped or took back since you had it, or whose picture has come.",
    )


class LineStatus(_Told):
    """How the line stands."""

    line: int = Field(description="The number of the holder; 0 when nobody ever took it.")
    by: str = Field(default="", description="The name the holder gave.")
    since: datetime | None = Field(default=None, description="Since when.")
    waits: bool = Field(description="Whether somebody waits at this moment.")
    last_sign: datetime | None = Field(default=None, description="When somebody was there last.")
    open: list[LineMessage] = Field(description="What nobody has yet.")
    owed: list[LineMessage] = Field(
        description="What somebody has and has not answered, and the wishes that are not in sm's list yet."
    )
    hints: int = Field(description="How many hints nobody has fetched.")
    changed: list[LineMessage] = Field(description="What was stopped or taken back, and its holder has not heard so.")
    not_shown: list[LineAnswer] = Field(description="The answers that do not stand in the chat, and why.")
    in_doubt: list[int] = Field(description="The wishes that may be missing in sm's list: look with `sm doc asks`.")
    hz: bool = Field(description="Whether hz answers on this Mac.")
    service: bool | None = Field(description="Whether hz's background service runs, which sends the notices.")
    damaged: int = Field(default=0, description="How many lines of the record nobody can read.")


def code_of(told: Waited | Got | Said) -> int:
    """How the command ends."""
    return CODES.get(told.why, 0)


@contextlib.contextmanager
def _plainly() -> Generator[None]:
    """Say what is wrong with the record as any command does.

    Raises:
        HeinzelError: If the line can't be read or written.

    Yields:
        Nothing.
    """
    try:
        yield
    except LineError as error:
        raise HeinzelError(str(error)) from error


def _views(line: Line, state: State, found: Iterable[Message]) -> list[LineMessage]:
    return [
        LineMessage(
            n=each.n,
            chat=each.chat,
            heinzel=each.heinzel,
            said_at=each.said_at,
            came=each.came,
            mark=_mark(state, each.n),
            text=each.text,
            files=list(each.files),
            pictures=[str(line.picture(name)) for name in state.kept.get(each.n, {}).values()],
            note=_note(state, each),
            again=each.n in state.handed,
        )
        for each in found
    ]


def _mark(state: State, n: int) -> str:
    """That the person has called it back; empty for one that counts as it stands."""
    return _MARKS.get(state.ended.get(n, ""), "")


def _note(state: State, message: Message) -> str:
    notes: list[str] = []
    if (stage := state.wishes.get(message.n)) is not None:  # a newer version may write stages of its own
        notes.append(_WISHES.get(stage, f"a wish, at a stage this version does not know: {_flat(stage)}"))
    elif message.n in state.unasked():
        notes.append(_UNASKED)
    kept = state.kept.get(message.n, {})
    if bare := [_flat(name) for name in message.files if name not in kept]:
        # hz gives a picture to the AI of the chat, and only in the turn of its own message.
        over = bool(kept) or message.n in state.ended
        notes.append(f"only the name of {', '.join(bare)} came" if over else f"{', '.join(bare)} may still come")
    return "; ".join(notes)


def _answers(found: Iterable[tuple[Answer, str]]) -> list[LineAnswer]:
    return [
        LineAnswer(n=each.n, also=list(each.also), code=each.code, begins=_line_words.begins(each.text), why=why)
        for each, why in found
    ]


def _no_longer(state: State, number: int) -> str:
    """Why this number does not count any more; empty while it holds the line.

    Raises:
        HeinzelError: If nobody ever had this number.
    """
    holder = state.holder
    if number == holder.line and number:
        return ""
    if number not in state.holders or holder.at is None:
        msg = f"There is no line {number}. Take it over: hz sm line-wait --take"
        raise HeinzelError(msg)
    at = _line_words.moment(holder.at, datetime.now().astimezone())
    return f"Line {number} was taken over by line {holder.line} at {at}. Stop here and answer nothing."


def _message(state: State, n: int) -> Message:
    if (found := state.messages.get(n)) is None:
        msg = f"There is no message {n}"
        raise HeinzelError(msg)
    return found


def _now(line: Line, number: int) -> tuple[list[LineMessage], list[LineMessage]]:
    """What is open and what has changed, which the holder has seen with this.

    Whoever no longer holds the line sees nothing, so the news stays for the one who does.
    """
    with written(line) as state:
        if _no_longer(state, number):
            return [], []
        found, changed = _views(line, state, state.open()), _views(line, state, state.changed())
        new = [each.n for each in found if state.handed.get(each.n) != number or each.n in state.news]
        if seen := [*new, *(each.n for each in changed)]:
            line.append({"kind": "handed", "n": seen, "line": number})
    return found, changed


# Waiting --------------------------------------------------------------------------------------------------------------


class Waiter:
    """One wait, from the moment it takes its place to the moment it has something to say."""

    def __init__(
        self,
        line: Line,
        road: Road,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], object] = time.sleep,
    ) -> None:
        """`clock` does not count the time this Mac sleeps."""
        self._line, self._road, self._clock, self._sleep = line, road, clock, sleep
        self._due = dict[str, float]()
        self._rests = dict[str, float]()
        self._refused = dict[str, tuple[float, str]]()
        """Since when hz has refused an answer in this wait, and why."""
        self._silent: tuple[float, datetime] | None = None

    def take(self, named: str) -> int:
        """Take the line over; the number to hold it with."""
        with written(self._line) as state:
            number = state.holder.line + 1
            self._line.append({"kind": "taken", "line": number, "by": named})
        return number

    def wait(self, number: int, most: float, *, took: bool) -> Waited:
        """Until something is open, somebody else has the line, hz is gone or the time is over.

        Raises:
            HeinzelError: If somebody waits with this number already.
        """
        if over := _no_longer(self._line.read(), number):
            return Waited(line=number, why="taken-over", says=over)
        seat = self._line.seat()
        try:
            seated = seat.take(number, patience=PATIENCE)
            if not seated and seat.sits() == number:
                msg = f"Somebody waits with line {number} already; one wait is enough"
                raise HeinzelError(msg)
            return self._goes_on(number, self._clock() + most, seat, seated=seated, took=took)
        finally:
            seat.leave()

    def _goes_on(self, number: int, until: float, seat: Seat, *, seated: bool, took: bool) -> Waited:
        self._bring(self._line.read())  # before all else: on a busy day no wait would ever have the time
        while True:
            state = self._line.read()
            if over := _no_longer(state, number):
                return Waited(line=number, why="taken-over", says=over)
            has = state.open() or state.changed() or (took and state.owed())
            if (has or self._stuck(state, number, at_once=took)) and (told := self._hand(number, took=took)):
                return told
            seated = seated or seat.take(number, patience=0)
            if self._is_due("sign", SIGN):
                self._line.sign()
                self._bring(state)
                self._look(state)
            if self._is_due("hz", REST) and self._is_gone(state):
                since = _line_words.moment(self._silent[1], datetime.now().astimezone()) if self._silent else ""
                says = f"hz has not answered since {since}. Nothing is lost. Look at it, then wait again."
                return Waited(line=number, why="hz-gone", says=says)
            if self._clock() >= until:
                if self._stuck(state, number, at_once=True) and (told := self._hand(number, took=took)):
                    return told
                says = f"Nothing came. Wait again: hz sm line-wait --line {number}"
                return Waited(line=number, why="time-over", says=says)
            self._sleep(LOOK)

    def _is_due(self, what: str, every: float) -> bool:
        now = self._clock()
        if now < self._due.get(what, now):
            return False
        self._due[what] = now + every
        return True

    def _look(self, state: State) -> None:
        """See whether the person stopped or took back what somebody has already."""
        waits = [datetime.fromisoformat(each.said_at) for each in state.unsettled()]
        if waits and (self._line.now() - max(waits) < FRESH or self._is_due("old", REST)):
            self._road.settle(self._line)

    def _hand(self, number: int, *, took: bool) -> Waited | None:
        """All there is to say; None when the person has taken back in this moment what there was."""
        self._road.settle(self._line)  # nobody rings when they press Stop, so this is the time to look
        since = self._line.now() - _DAY if took else None
        with written(self._line) as state:
            if over := _no_longer(state, number):
                return Waited(line=number, why="taken-over", says=over)
            owed = state.owed() if took else []
            changed = [each for each in state.changed(since=since) if each not in owed]
            stuck = self._stuck(state, number, at_once=True)
            messages = state.open()
            if not (messages or owed or changed or stuck):
                return None
            told = Waited(
                line=number,
                why="messages" if messages or owed or changed else "not-shown",
                says=_what_next(
                    number,
                    called_back=any(_mark(state, each.n) for each in (*messages, *owed, *changed)),
                    news=bool(messages),
                    answers=bool(
                        messages
                        or any(each.n not in state.said for each in owed)
                        or any(each.is_lost for each, _ in stuck)
                    ),
                    wishes=any(each.n in state.unasked() for each in owed),
                ),
                messages=_views(self._line, state, messages),
                owed=_views(self._line, state, owed),
                changed=_views(self._line, state, changed),
                not_shown=_answers(stuck),
                hints=_views(self._line, state, state.hints(since=since)),
            )
            rows = list[dict[str, object]]()
            if seen := [each.n for each in (*told.messages, *told.owed, *told.changed, *told.hints)]:
                rows.append({"kind": "handed", "n": seen, "line": number})
            rows += [{"kind": "unshown", "code": each.code, "line": number, "why": why} for each, why in stuck]
            self._line.append(*rows)
        return told

    def _stuck(self, state: State, number: int, *, at_once: bool) -> list[tuple[Answer, str]]:
        """The answers that can't be shown and this holder has not heard of, each with the reason."""
        found = [(each, _LOST) for each in state.lost()]
        for code, (since, why) in self._refused.items():
            answer = state.answers[code]
            if (at_once or self._clock() - since >= STUCK) and not answer.is_shown and not answer.is_lost:
                found.append((answer, why))
        return [(each, why) for each, why in found if (number, each.is_lost) not in each.told]

    def _bring(self, state: State) -> None:
        """Go one step on with each answer hz did not take before."""
        due = [each for each in state.unshown() if self._clock() >= self._rests.get(each.code, 0.0)]
        for answer in due if due and self._road.is_there() else ():
            try:
                self._road.bring(self._line, answer)
            except (HeinzelError, OSError, ImportError) as error:  # hz starts again, is new, or at a limit: it is kept
                since, _ = self._refused.get(answer.code, (self._clock(), ""))
                why = f"hz says: {str(error).rstrip('.')}; it is tried again while you wait"
                self._refused[answer.code] = since, why
                self._rests[answer.code] = self._clock() + REST
            else:
                self._refused.pop(answer.code, None)

    def _is_gone(self, state: State) -> bool:
        """Whether hz has been away for ten minutes and nobody heard of this outage."""
        if self._road.is_there():
            self._silent = None
            if state.gone:
                with written(self._line):
                    self._line.append({"kind": "back"})
            return False
        self._silent = self._silent or (self._clock(), datetime.now(UTC))
        if state.gone or self._clock() - self._silent[0] < GONE:
            return False
        with written(self._line):
            self._line.append({"kind": "gone", "since": self._silent[1].isoformat()})
        return True


def _what_next(number: int, *, called_back: bool, news: bool, answers: bool, wishes: bool) -> str:
    """What the one who builds does with all this."""
    says = [
        "What the person stopped or took back is no order any more." if called_back else "",
        f"Say at once for each message: hz sm line-got N --line {number} --wish or --no-wish." if news else "",
        f"Put each wish that is not in sm's list on it: hz sm line-got N --line {number} --wish." if wishes else "",
        f"Answer: hz sm line-say N - --line {number}, with the words on stdin." if answers else "",
        f"Then wait again: hz sm line-wait --line {number}",
    ]
    return " ".join(filter(None, says))


# Having and answering -------------------------------------------------------------------------------------------------


def have(  # noqa: PLR0913 - whose line, which message, and what it is
    line: Line, road: Road, settings: SmSettings, number: int, n: int, *, wish: bool, owed: bool = True
) -> Got:
    """Somebody has this message; a wish goes into sm's list, once. `owed`: whether it needs an answer.

    Raises:
        HeinzelError: If there is no such message, or it can be no wish.
    """
    road.settle(line)
    with written(line) as state:
        if over := _no_longer(state, number):
            return Got(line=number, n=n, why="taken-over", says=over)
        message = _message(state, n)
        if wish and not message.is_typed:
            msg = f"Message {n} was not typed by its person here, so it is a hint and never a wish: say --no-wish"
            raise HeinzelError(msg)
        if wish and not message.text.strip():
            msg = f"Message {n} has no words, so there is nothing to put on a list: say --no-wish"
            raise HeinzelError(msg)
        if wish and (mark := _mark(state, n)):
            msg = f"Message {n} was {mark}. It goes into no list: say --no-wish"
            raise HeinzelError(msg)
        asks = wish and n not in state.wishes
        rows: list[dict[str, object]] = []
        if n not in state.got or (wish and not state.got[n]) or (not owed and n not in state.free):
            rows.append({"kind": "got", "n": n, "line": number, "wish": wish, **({} if owed else {"owed": False})})
        if asks:
            rows.append({"kind": "wish", "n": n, "stage": "asking"})
        if rows:
            line.append(*rows)
    line.sign()
    broke = _ask_sm(line, settings, number, message) if asks else ""
    state = line.read()
    says, wishes = _list_words(state, n) + broke, state.got[n]
    now, changed = _now(line, number)
    return Got(line=number, n=n, why="got", wish=wishes, says=says, open=now, changed=changed)


def _ask_sm(line: Line, settings: SmSettings, number: int, message: Message) -> str:
    """Put the wish on sm's list and write down how far that came; what else there is to say."""
    problem = record_wish(settings, f"{message.text} (hz {message.n})")
    stage = "asked" if problem is None else "busy" if problem.kind == "busy" else ""
    if stage:
        with written(line):
            line.append({"kind": "wish", "n": message.n, "stage": stage})
    if problem is None:
        return ""
    if stage:  # surely nothing was written, so the next --wish asks again
        again = f"hz sm line-got {message.n} --line {number} --wish"
        return f" sm was busy, so it is not in sm's list yet: say {again} again."
    return f" {problem.message}"


def _list_words(state: State, n: int) -> str:
    stage, mark = state.wishes.get(n), _mark(state, n)
    says = f"You have message {n}."
    if stage == "asked":
        says = f"You have message {n}, and it is in sm's list."
    elif stage is not None:
        says = f"You have message {n}. Whether it is in sm's list is not known: look with sm doc asks."
    return f"{says} It was {mark}." if mark else says


def say(  # noqa: PLR0913 - the answer, and the clock of the tests
    line: Line,
    road: Road,
    number: int,
    numbers: Sequence[int],
    text: str,
    *,
    urgent: bool = False,
    stands: float = STANDS,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], object] = time.sleep,
) -> Said:
    """Keep this answer to one message or several, and bring it into the chat.

    Raises:
        HeinzelError: If there is no such message, no text, the messages stand in two chats, or hz is too old.
    """
    n, *also = dict.fromkeys(numbers)
    if not text.strip():
        msg = "An answer needs words"
        raise HeinzelError(msg)
    if len(text) > LONGEST:
        msg = f"An answer has {LONGEST:,} letters at most; this one has {len(text):,}"
        raise HeinzelError(msg)
    if not road.brings_answers:
        raise HeinzelError(NEWER)
    road.settle(line)
    with written(line) as state:
        if over := _no_longer(state, number):
            return Said(line=number, n=n, also=also, why="taken-over", says=over)
        if len({_message(state, each).chat for each in (n, *also)}) > 1:
            msg = "These messages stand in more than one chat: answer those of each chat by themselves"
            raise HeinzelError(msg)
        code = answer_code(state, (n, *also), text)
        if code is None:
            k, code = new_code(state, n)
            row = {"kind": "said", "n": n, "k": k, "code": code, "line": number, "text": text, "urgent": urgent}
            line.append(row | ({"also": also} if also else {}))
    line.sign()
    until, why = clock() + stands, ""
    while True:
        try:
            came = road.bring(line, line.read().answers[code])
        except (HeinzelError, OSError) as error:
            came, why = "refused", str(error).rstrip(".")
        if came or clock() >= until:
            break
        sleep(LOOK)
    says = {
        "shown": "It stands in the chat.",
        "refused": f"It is kept, and the next wait brings it. hz says: {why}.",
        "lost": f"It does not stand in the chat: {_LOST}.",
    }.get(came, "It is kept and on its way; the next wait sees to it.")
    now, changed = _now(line, number)
    done: Why = "shown" if came == "shown" else "kept"
    return Said(line=number, n=n, also=also, why=done, code=code, says=says, open=now, changed=changed)


def status(line: Line, road: Road, *, service: bool | None) -> LineStatus:
    """How the line stands; this changes nothing."""
    state = copy.deepcopy(line.read())
    for row in road.ends(state):
        state.take_in({"at": line.now().isoformat(), **row})
    unshown = [(each, _LOST) for each in state.lost()]
    unshown += [(each, each.why or "it is on its way") for each in state.unshown()]
    waits, last = line.there() if line.exists else (False, None)
    holder = state.holder
    return LineStatus(
        line=holder.line,
        by=holder.by,
        since=holder.at,
        waits=waits,
        last_sign=last,
        open=_views(line, state, state.open()),
        owed=_views(line, state, state.owed()),
        hints=len(state.hints()),
        changed=_views(line, state, state.changed()),
        not_shown=_answers(unshown),
        in_doubt=state.doubtful(),
        hz=road.is_there(),
        service=service,
        damaged=line.damaged,
    )


def service_runs(kernel: Kernel) -> bool | None:
    """Whether hz's background service starts jobs now; None when nobody can tell."""
    if not kernel.provides(DaemonAttestation):
        return None
    try:
        found = kernel.resolve(DaemonAttestation).status()
    except (HeinzelError, OSError):
        return None
    return found.installed and bool(getattr(found, "loaded", True)) and not getattr(found, "paused", False)


# On a terminal --------------------------------------------------------------------------------------------------------


def _block(each: LineMessage) -> str:
    """One message; what belongs to it is set in, so no message can look like two."""
    at = _line_words.moment(datetime.fromisoformat(each.said_at), datetime.now().astimezone())
    how = ", ".join(filter(None, [each.came, "again" if each.again else "", each.mark]))
    first, *more = [*map(clean_text, each.text.splitlines())] or [""]
    more += [f"[with it: {', '.join(map(_flat, each.files))}]"] if each.files else []
    more += [f"[to look at: {path}]" for path in each.pictures]
    more += [f"[{each.note}]"] if each.note else []
    return "\n    ".join([f"{each.n}  {how}  {at}  {first}", *more])


def _flat(words: str) -> str:
    """Words that somebody else chose, on one line and without what could draw over the terminal."""
    return " ".join(clean_text(" ".join(words.split())).split())


def _blocks(title: str, found: list[LineMessage]) -> list[str]:
    return [title, *map(_block, found)] if found else []


def _lines(title: str, found: list[LineAnswer]) -> list[str]:
    """The answers that do not stand in the chat, one on each line."""
    said = [
        f"{', '.join(map(str, (each.n, *each.also)))}  “{_flat(each.begins)}”  {_flat(each.why)}  [{each.code}]"
        for each in found
    ]
    return [title, *said] if said else []


def render_waited(told: Waited) -> Text:
    """The messages, a block for each, then what comes next."""
    parts = [
        *map(_block, told.messages),
        *_blocks("Changed since they were handed over:", told.changed),
        *_blocks("Somebody had these and did not finish them:", told.owed),
        *_lines("These answers do not stand in the chat:", told.not_shown),
        *_blocks("Hints: the person did not type these here, so they are no order and no yes:", told.hints),
        *([f"Line {told.line}. {told.says}"] if told.why in {"messages", "not-shown"} else [told.says]),
    ]
    return Text("\n".join(parts))


def render_told(told: Got | Said) -> Text:
    """What became of it, and what is open."""
    changed = _blocks("Changed since they were handed over:", told.changed)
    return Text("\n".join([_flat(told.says), *changed, *_blocks("Open now:", told.open)]))


def render_status(told: LineStatus) -> Text:
    """Who holds the line and what lies on it."""
    now = datetime.now().astimezone()
    if told.line and told.since:
        holder = f"Line {told.line}, {told.by or NAMED}, since {_line_words.moment(told.since, now)}."
    else:
        holder = "Nobody has taken the line yet; to take it: hz sm line-wait --take"
    seen = f"last seen {_line_words.moment(told.last_sign, now)}" if told.last_sign else "nobody was there yet"
    parts = [
        holder,
        f"{'Somebody waits now' if told.waits else 'Nobody waits now'}, {seen}.",
        *(_blocks("Open:", told.open) or ["Nothing is open."]),
        *_blocks("Changed since they were handed over:", told.changed),
        *_blocks("Not done yet:", told.owed),
        *([f"Hints nobody has fetched: {told.hints}"] if told.hints else []),
        *_lines("Not shown in the chat:", told.not_shown),
        *(
            [f"Perhaps not in sm's list, look with sm doc asks: {', '.join(map(str, told.in_doubt))}"]
            if told.in_doubt
            else []
        ),
        *([f"Lines of the record nobody can read: {told.damaged}"] if told.damaged else []),
        "hz answers." if told.hz else "hz does not answer.",
        *(["hz's background service does not run, so no notices are sent."] if told.service is False else []),
    ]
    return Text("\n".join(parts))


def _load_all(line: Line, road: Road, named: str) -> None:
    """Load what a wait needs before it begins: an update of hz may replace the files while it waits."""
    road.warm_up(named, next(reversed(line.read().chats), ""))
    message = LineMessage(n=0, chat="", heinzel="", said_at=datetime.now(UTC).isoformat(), came="typed", text="")
    told = Waited(line=0, why="messages", messages=[message])
    told.model_dump_json()
    Console(file=io.StringIO()).print(render_waited(told))


# The commands ---------------------------------------------------------------------------------------------------------

Holding = Annotated[int | None, Field(ge=1, description="The number you hold the line with, as line-wait said it.")]
Number = Annotated[int, Field(ge=1, description="The message's number.")]
_NO_LINE: Final = "Say which line you hold: --line NUMBER, as line-wait --take gave it."


def register(module: Module) -> None:
    """Declare the four commands. They are typed on this Mac, and no Heinzel may call them."""

    @module.operation(
        name="line-wait",
        read_only=False,
        private=True,
        heads={"cli"},
        agents="never",
        audience="expert",
        render=render_waited,
        exit_code=code_of,
    )
    def line_wait(
        kernel: Kernel,
        take: Annotated[bool, Field(description="Take the line over; whoever had it stops.")] = False,
        named: Annotated[str, Field(max_length=60, description="What you are called, such as Claude.")] = "",
        line: Holding = None,
        most: Annotated[int, Field(ge=0, le=86_400, description="Wait so many seconds at most.")] = HALF_A_DAY,
    ) -> Waited:
        """Wait until the person writes to the one who builds, and hand over all that is open.

        Ends with 0 when there are messages, 3 when somebody else took the line over, 4 when hz has been gone for ten
        minutes, and 75 when the time is over.
        """
        if take == (line is not None):
            says = "Say one of the two: --take to take the line over, or --line NUMBER to go on with it."
            return Waited(line=line or 0, why="wrong-call", says=says)
        name = " ".join(named.split())
        with _plainly():
            record, road = Line(kernel.settings.state_dir), Road(kernel)
            _load_all(record, road, name or NAMED)
            waiter = Waiter(record, road)
            number = waiter.take(name) if line is None else line
            return waiter.wait(number, most, took=take)

    @module.operation(
        name="line-got",
        read_only=False,
        private=True,
        heads={"cli"},
        agents="never",
        audience="expert",
        render=render_told,
        exit_code=code_of,
    )
    def line_got(  # noqa: PLR0913, PLR0917 - what may be said of a message
        kernel: Kernel,
        settings: SmSettings,
        number: Number,
        line: Holding = None,
        wish: Annotated[bool | None, Field(description="Whether it is a wish: that goes into sm's list.")] = None,
        nothing_owed: Annotated[
            bool, Field(description="It needs no answer, such as a thanks; without --wish it is no wish.")
        ] = False,
    ) -> Got:
        """Say that you have a message, and whether it is a wish; the person then reads that it has arrived."""
        if line is None:
            return Got(line=0, n=number, why="wrong-call", says=_NO_LINE)
        if wish is None and not nothing_owed:
            says = "Say --wish if the person wants something done, which goes into sm's list, or --no-wish."
            return Got(line=line, n=number, why="wrong-call", says=says)
        with _plainly():
            record, road = Line(kernel.settings.state_dir), Road(kernel)
            return have(record, road, settings, line, number, wish=bool(wish), owed=not nothing_owed)

    @module.operation(
        name="line-say",
        read_only=False,
        private=True,
        heads={"cli"},
        agents="never",
        audience="expert",
        render=render_told,
        exit_code=code_of,
    )
    def line_say(
        kernel: Kernel,
        numbers: Annotated[  # plain numbers: the oldest hz this runs on has no command for a list of anything finer
            list[int], Field(min_length=1, max_length=100, description="The message's number, or several.")
        ],
        text: Annotated[
            str,
            Field(
                description="- to read your answer from stdin, where no other user of this Mac sees it; or the words."
            ),
        ],
        line: Holding = None,
        urgent: Annotated[bool, Field(description="Send its notice at night, too.")] = False,
    ) -> Said:
        """Answer a message, or several at once: the words stand in the chat, and the person gets a notice.

        Ends with 0 when the answer stands there, and with 75 when it is kept and the next wait brings it.
        """
        if line is None:
            return Said(line=0, n=numbers[0], also=numbers[1:], why="wrong-call", says=_NO_LINE)
        words = sys.stdin.read(LONGEST + 1) if text == "-" else text
        with _plainly():
            return say(Line(kernel.settings.state_dir), Road(kernel), line, numbers, words.strip(), urgent=urgent)

    @module.operation(name="line-status", private=True, heads={"cli"}, audience="expert", render=render_status)
    def line_status(kernel: Kernel) -> LineStatus:
        """Show who holds the line, what is open, and which answers do not stand in the chat yet."""
        with _plainly():
            return status(Line(kernel.settings.state_dir), Road(kernel), service=service_runs(kernel))
