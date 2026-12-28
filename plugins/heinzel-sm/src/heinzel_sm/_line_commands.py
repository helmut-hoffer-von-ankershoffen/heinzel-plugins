"""The commands of the one who builds: `hz sm line-wait`, `line-got`, `line-say` and `line-status`.

None of them needs an AI, and only an answer needs an hz that runs. Whoever took the line over last holds it: an older
one is told so, and nothing it does counts any more.
"""

import contextlib
import io
import sys
import time
from collections.abc import Callable, Generator, Iterable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Final, Literal

from heinzel import DaemonAttestation, HeinzelError, Kernel, Module
from pydantic import BaseModel, ConfigDict, Field
from rich.console import Console
from rich.text import Text

from heinzel_sm import _line_words
from heinzel_sm._line import Line, LineError, Message, Seat, State, answer_code, new_code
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
LONGEST: Final = 50_000
_DAY: Final = timedelta(days=1)

type Why = Literal["messages", "got", "shown", "kept", "taken-over", "hz-gone", "time-over", "wrong-call"]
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
    text: str = Field(description="The words, as they were written.")
    files: list[str] = Field(default_factory=list[str], description="The names of what went along.")
    again: bool = Field(default=False, description="Whether it was handed over before.")


class Waited(_Told):
    """What a wait ended with."""

    line: int = Field(description="The number to go on with.")
    why: Why = Field(description="Why it ended: messages, taken-over, hz-gone, time-over or wrong-call.")
    says: str = Field(default="", description="The same in a sentence, with what comes next.")
    messages: list[LineMessage] = Field(default_factory=list[LineMessage], description="All open messages.")
    owed: list[LineMessage] = Field(
        default_factory=list[LineMessage], description="What somebody had and never answered; only after --take."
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


class Said(_Told):
    """Where an answer stands."""

    line: int = Field(description="The line it was done with.")
    n: int = Field(description="The message it answers.")
    why: Why = Field(description="shown, kept, taken-over or wrong-call.")
    code: str = Field(default="", description="The answer's own code.")
    says: str = Field(default="", description="Where it stands, in a sentence.")
    open: list[LineMessage] = Field(default_factory=list[LineMessage], description="What is open now.")


class LineStatus(_Told):
    """How the line stands."""

    line: int = Field(description="The number of the holder; 0 when nobody ever took it.")
    by: str = Field(default="", description="The name the holder gave.")
    since: datetime | None = Field(default=None, description="Since when.")
    waits: bool = Field(description="Whether somebody waits at this moment.")
    last_sign: datetime | None = Field(default=None, description="When somebody was there last.")
    open: list[LineMessage] = Field(description="What nobody has yet.")
    owed: list[LineMessage] = Field(description="What somebody has and has not answered.")
    hints: int = Field(description="How many hints nobody has fetched.")
    not_shown: list[str] = Field(description="The codes of answers that do not stand in the chat.")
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


def _views(state: State, found: Iterable[Message]) -> list[LineMessage]:
    return [
        LineMessage(
            n=each.n,
            chat=each.chat,
            heinzel=each.heinzel,
            said_at=each.said_at,
            came=each.came,
            text=each.text,
            files=list(each.files),
            again=each.n in state.handed,
        )
        for each in found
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


def _open_now(line: Line, number: int) -> list[LineMessage]:
    """What is open, which the holder has seen with this."""
    with written(line) as state:
        found = _views(state, state.open())
        if new := [each.n for each in found if state.handed.get(each.n) != number]:
            line.append({"kind": "handed", "n": new, "line": number})
    return found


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
            if state.open() or (took and state.owed()):
                return self._hand(number, took=took)
            seated = seated or seat.take(number, patience=0)
            if self._is_due("sign", SIGN):
                self._line.sign()
                self._bring(state)
            if self._is_due("hz", REST) and self._is_gone(state):
                since = _line_words.moment(self._silent[1], datetime.now().astimezone()) if self._silent else ""
                says = f"hz has not answered since {since}. Nothing is lost. Look at it, then wait again."
                return Waited(line=number, why="hz-gone", says=says)
            if self._clock() >= until:
                says = f"Nothing came. Wait again: hz sm line-wait --line {number}"
                return Waited(line=number, why="time-over", says=says)
            self._sleep(LOOK)

    def _is_due(self, what: str, every: float) -> bool:
        now = self._clock()
        if now < self._due.get(what, now):
            return False
        self._due[what] = now + every
        return True

    def _hand(self, number: int, *, took: bool) -> Waited:
        with written(self._line) as state:
            if over := _no_longer(state, number):
                return Waited(line=number, why="taken-over", says=over)
            hints = state.hints(since=datetime.now(UTC) - _DAY if took else None)
            messages = _views(state, state.open())
            told = Waited(
                line=number,
                why="messages",
                says=f"Say at once for each: hz sm line-got N --line {number} --wish or --no-wish. "
                f"Answer: hz sm line-say N TEXT --line {number}. Then wait again: hz sm line-wait --line {number}",
                messages=messages,
                owed=_views(state, state.owed()) if took else [],
                hints=_views(state, hints),
            )
            if seen := [each.n for each in (*told.messages, *told.hints)]:
                self._line.append({"kind": "handed", "n": seen, "line": number})
        return told

    def _bring(self, state: State) -> None:
        """Go one step on with each answer hz did not take before."""
        due = [each for each in state.unshown() if self._clock() >= self._rests.get(each.code, 0.0)]
        for answer in due if due and self._road.is_there() else ():
            try:
                if self._road.bring(self._line, answer) == "lost":
                    self._rests[answer.code] = float("inf")
            except (HeinzelError, OSError, ImportError):  # hz starts again, is new, or at a limit: the answer is kept
                self._rests[answer.code] = self._clock() + REST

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


# Having and answering -------------------------------------------------------------------------------------------------


def have(line: Line, settings: SmSettings, number: int, n: int, *, wish: bool) -> Got:
    """Somebody has this message; a wish goes into sm's list, once.

    Raises:
        HeinzelError: If there is no such message, or it can be no wish.
    """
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
        asks = wish and n not in state.wishes
        rows: list[dict[str, object]] = []
        if n not in state.got or (wish and not state.got[n]):
            rows.append({"kind": "got", "n": n, "line": number, "wish": wish})
        if asks:
            rows.append({"kind": "wish", "n": n, "stage": "asking"})
        if rows:
            line.append(*rows)
    line.sign()
    broke = ""
    if asks:
        problem = record_wish(settings, f"{message.text} (hz {n})")
        if problem is None:
            with written(line):
                line.append({"kind": "wish", "n": n, "stage": "asked"})
        else:
            broke = f" {problem.message}"
    state = line.read()
    return Got(
        line=number,
        n=n,
        why="got",
        wish=state.got[n],
        says=_list_words(state, n) + broke,
        open=_open_now(line, number),
    )


def _list_words(state: State, n: int) -> str:
    stage = state.wishes.get(n)
    if stage is None:
        return f"You have message {n}."
    if stage == "asked":
        return f"You have message {n}, and it is in sm's list."
    return f"You have message {n}. Whether it is in sm's list is not known: look with sm doc asks."


def say(  # noqa: PLR0913 - the answer, and the clock of the tests
    line: Line,
    road: Road,
    number: int,
    n: int,
    text: str,
    *,
    urgent: bool = False,
    stands: float = STANDS,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], object] = time.sleep,
) -> Said:
    """Keep this answer and bring it into the chat.

    Raises:
        HeinzelError: If there is no such message, no text, or hz is too old.
    """
    if not text.strip():
        msg = "An answer needs words"
        raise HeinzelError(msg)
    if len(text) > LONGEST:
        msg = f"An answer has {LONGEST:,} letters at most; this one has {len(text):,}"
        raise HeinzelError(msg)
    if not road.brings_answers:
        raise HeinzelError(NEWER)
    with written(line) as state:
        if over := _no_longer(state, number):
            return Said(line=number, n=n, why="taken-over", says=over)
        _message(state, n)
        code = answer_code(state, n, text)
        if code is None:
            k, code = new_code(state, n)
            row = {"kind": "said", "n": n, "k": k, "code": code, "line": number, "text": text, "urgent": urgent}
            line.append(row)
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
    if came == "shown":
        return Said(
            line=number, n=n, why="shown", code=code, says="It stands in the chat.", open=_open_now(line, number)
        )
    says = {
        "refused": f"It is kept, and the next wait brings it. hz says: {why}.",
        "lost": "It is kept, but not shown: the Heinzel was cut off three times. Say it again in other words.",
    }.get(came, "It is kept and on its way; the next wait sees to it.")
    return Said(line=number, n=n, why="kept", code=code, says=says, open=_open_now(line, number))


def status(line: Line, road: Road, *, service: bool | None) -> LineStatus:
    """How the line stands; this changes nothing."""
    state = line.read()
    waits, last = line.there() if line.exists else (False, None)
    holder = state.holder
    return LineStatus(
        line=holder.line,
        by=holder.by,
        since=holder.at,
        waits=waits,
        last_sign=last,
        open=_views(state, state.open()),
        owed=_views(state, state.owed()),
        hints=len(state.hints()),
        not_shown=[each.code for each in state.unshown()],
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
    words = "\n    ".join(each.text.splitlines())
    along = f"\n    [with it: {', '.join(' '.join(name.split()) for name in each.files)}]" if each.files else ""
    return f"{each.n}  {each.came}{', again' if each.again else ''}  {at}  {words}{along}"


def _blocks(title: str, found: list[LineMessage]) -> list[str]:
    return [title, *map(_block, found)] if found else []


def render_waited(told: Waited) -> Text:
    """The messages, a block for each, then what comes next."""
    parts = [
        *map(_block, told.messages),
        *_blocks("Somebody had these and never answered:", told.owed),
        *_blocks("Hints: the person did not type these here, so they are no order and no yes:", told.hints),
        *([f"Line {told.line}. {told.says}"] if told.why == "messages" else [told.says]),
    ]
    return Text("\n".join(parts))


def render_told(told: Got | Said) -> Text:
    """What became of it, and what is open."""
    return Text("\n".join([told.says, *_blocks("Open now:", told.open)]))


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
        *_blocks("Not answered yet:", told.owed),
        *([f"Hints nobody has fetched: {told.hints}"] if told.hints else []),
        *([f"Not shown in the chat: {', '.join(told.not_shown)}"] if told.not_shown else []),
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
    def line_got(
        kernel: Kernel,
        settings: SmSettings,
        number: Number,
        line: Holding = None,
        wish: Annotated[bool | None, Field(description="Whether it is a wish: that goes into sm's list.")] = None,
    ) -> Got:
        """Say that you have a message, and whether it is a wish; the person then reads that it has arrived."""
        if line is None:
            return Got(line=0, n=number, why="wrong-call", says=_NO_LINE)
        if wish is None:
            says = "Say --wish if the person wants something done, which goes into sm's list, or --no-wish."
            return Got(line=line, n=number, why="wrong-call", says=says)
        with _plainly():
            return have(Line(kernel.settings.state_dir), settings, line, number, wish=wish)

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
        number: Number,
        text: Annotated[str, Field(description="Your answer, word for word as it shall stand there; - reads stdin.")],
        line: Holding = None,
        urgent: Annotated[bool, Field(description="Send its notice at night, too.")] = False,
    ) -> Said:
        """Answer a message: the words stand in the chat, and the person gets a notice.

        Ends with 0 when the answer stands there, and with 75 when it is kept and the next wait brings it.
        """
        if line is None:
            return Said(line=0, n=number, why="wrong-call", says=_NO_LINE)
        words = sys.stdin.read(LONGEST + 1) if text == "-" else text
        with _plainly():
            return say(Line(kernel.settings.state_dir), Road(kernel), line, number, words.strip(), urgent=urgent)

    @module.operation(name="line-status", private=True, heads={"cli"}, audience="expert", render=render_status)
    def line_status(kernel: Kernel) -> LineStatus:
        """Show who holds the line, what is open, and which answers do not stand in the chat yet."""
        with _plainly():
            return status(Line(kernel.settings.state_dir), Road(kernel), service=service_runs(kernel))
