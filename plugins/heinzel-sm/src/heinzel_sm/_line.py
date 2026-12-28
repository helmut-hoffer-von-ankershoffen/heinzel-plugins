"""The record of the line: what a person wrote to the one who builds, who has it, and what came back.

One file, `line.jsonl`, one JSON object a line. It is only appended to, under a lock and with fsync, so a message that
is in it stays in it. Everything else here is read out of it again: the numbers, who holds the line, what is open.
README, "You write to the one who builds", has the format; steuermaschine reads the same file.

Only the standard library, so a program that waits for hours needs nothing else.
"""

import contextlib
import fcntl
import json
import os
import re
import secrets
import stat
import time
from collections.abc import Callable, Generator, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal, cast

VERSION: Final = 1
FOLDER: Final = "sm-line"
RECORD: Final = "line.jsonl"
LOCK: Final = "lock"
WAITING: Final = "waiting"
PICTURES: Final = "pictures"
TRIES: Final = 3
"""So often an answer is given to the Heinzel at most."""
CODE: Final = re.compile(r"\[(\d+-\d+-[0-9a-f]{8})\]")
"""The code of an answer, as it stands in the task that brings it."""

type Came = Literal["typed", "link", "page", "command"]
TYPED: Final = "typed"
REPLIED: Final = "replied"
STOPPED: Final = "stopped"
WITHDRAWN: Final = "withdrawn"
"""How hz's turn for a message ended: it said its sentence, the person stopped it, or they took the message back."""


class LineError(Exception):
    """The record can't be used; the text says why, for a person."""


@dataclass(frozen=True, slots=True)
class Message:
    """One message of the person, under the number it keeps."""

    n: int
    chat: str
    id: str
    seq: int
    heinzel: str
    said_at: str
    came: str
    text: str
    files: tuple[str, ...] = ()

    @property
    def is_typed(self) -> bool:
        """Whether the person typed it here; all else is a hint."""
        return self.came == TYPED


@dataclass(slots=True)
class Answer:
    """One answer to a message, and how far it has come."""

    n: int
    k: int
    code: str
    line: int
    text: str
    urgent: bool
    at: datetime
    also: tuple[int, ...] = ()
    """The other messages it answers."""
    tasks: dict[int, str] = field(default_factory=dict[int, str])
    """The task of each try."""
    turns: set[str] = field(default_factory=set[str])
    """The turns of the Heinzel in which it was given out."""
    is_shown: bool = False
    is_lost: bool = False
    """Whether hz was cut off in every try, so it is not tried again."""
    told: set[tuple[int, bool]] = field(default_factory=set[tuple[int, bool]])
    """The lines whose holder heard that it does not stand in the chat, and whether it was lost by then."""
    why: str = ""
    """What they heard last."""

    @property
    def covers(self) -> tuple[int, ...]:
        """All messages it answers."""
        return (self.n, *self.also)


@dataclass(frozen=True, slots=True)
class Holder:
    """Who took over the line, and when."""

    line: int = 0
    by: str = ""
    at: datetime | None = None


@dataclass(slots=True)
class State:
    """What the record says, read from its first line to its last."""

    holders: dict[int, Holder] = field(default_factory=dict[int, Holder])
    chats: dict[str, int] = field(default_factory=dict[str, int])
    messages: dict[int, Message] = field(default_factory=dict[int, Message])
    written: dict[int, datetime] = field(default_factory=dict[int, datetime])
    """When each message came into the record."""
    numbers: dict[tuple[str, str], int] = field(default_factory=dict[tuple[str, str], int])
    handed: dict[int, int] = field(default_factory=dict[int, int])
    """The newest line each message was handed to."""
    got: dict[int, bool] = field(default_factory=dict[int, bool])
    """Which messages somebody has, and whether each is a wish."""
    free: set[int] = field(default_factory=set[int])
    """Those of them that need no answer."""
    wishes: dict[int, str] = field(default_factory=dict[int, str])
    ended: dict[int, str] = field(default_factory=dict[int, str])
    """How hz's turn for each message ended; after that nobody can stop it or take it back any more."""
    back: dict[int, datetime] = field(default_factory=dict[int, datetime])
    """When the record heard that the person took a message back."""
    kept: dict[int, dict[str, str]] = field(default_factory=dict[int, dict[str, str]])
    """The pictures that came with a message: what the person's file is called, and the one beside the record."""
    news: set[int] = field(default_factory=set[int])
    """The messages somebody had already when one of these three changed, and has not heard so."""
    answers: dict[str, Answer] = field(default_factory=dict[str, Answer])
    told: set[str] = field(default_factory=set[str])
    alarmed: bool = False
    """Whether the person has heard that nobody picks up their words, and nobody has since."""
    gone: bool = False
    """Whether a wait has ended because hz was gone, and hz has not come back since."""

    @property
    def holder(self) -> Holder:
        """Who has the line now; line 0 when nobody ever took it."""
        return self.holders[max(self.holders)] if self.holders else Holder()

    @property
    def said(self) -> set[int]:
        """The messages that have an answer; one that was lost is none."""
        return {n for each in self.answers.values() if not each.is_lost for n in each.covers}

    def newest(self, chat: str) -> int:
        """The highest place of this chat the record has."""
        seqs = [each.seq for each in self.messages.values() if each.chat == chat]
        return max([self.chats.get(chat, 0), *seqs])

    def open(self) -> list[Message]:
        """What the person typed and did not take back, and nobody has yet, oldest first."""
        over = self.said | self.got.keys() | self.back.keys()
        return [each for n, each in sorted(self.messages.items()) if each.is_typed and n not in over]

    def owed(self) -> list[Message]:
        """What somebody has and has not finished: no answer although one is needed, or a wish still to ask."""
        over = self.said | self.free | self.back.keys()
        found = (self.got.keys() - over) | set(self.unasked())
        return [self.messages[n] for n in sorted(found) if n in self.messages]

    def unasked(self) -> list[int]:
        """The wishes sm was never asked for, as it was too busy; one the person called back is none any more."""
        return sorted(
            n
            for n, wish in self.got.items()
            if wish and n not in self.wishes and self.ended.get(n) not in {STOPPED, WITHDRAWN}
        )

    def changed(self, *, since: datetime | None = None) -> list[Message]:
        """What somebody had already, and then it was stopped or taken back, or its picture came.

        Each is told once; with `since` also what was taken back from then on, for one who is new. What is open is not
        among them: that is handed over again anyway.
        """
        back = {n for n, at in self.back.items() if since is not None and at >= since and self._was_had(n)}
        still = {each.n for each in self.open()}
        return [self.messages[n] for n in sorted((self.news | back) - still) if n in self.messages]

    def unsettled(self) -> list[Message]:
        """The messages of which the record does not know yet how hz's turn ended.

        A hint counts until it was handed over: it is no order anyway, and one of another program may never get a reply.
        """
        return [
            each for n, each in self.messages.items() if n not in self.ended and (each.is_typed or n not in self.handed)
        ]

    def _was_had(self, n: int) -> bool:
        return n in self.handed or n in self.got

    def hints(self, *, since: datetime | None = None) -> list[Message]:
        """What came in another way and was not handed over yet; with `since` also what was, from then on."""
        over = self.said | self.got.keys() | self.back.keys()
        return [
            each
            for n, each in sorted(self.messages.items())
            if not each.is_typed
            and n not in over
            and (n not in self.handed or (since is not None and self.written[n] >= since))
        ]

    def unfetched(self) -> list[Message]:
        """The open messages nobody has seen, but for those whose answer the person stopped."""
        return [each for each in self.open() if each.n not in self.handed and self.ended.get(each.n) != STOPPED]

    def unshown(self) -> list[Answer]:
        """The answers that do not stand in the chat yet and are still tried, oldest first."""
        return [each for each in self.answers.values() if not each.is_shown and not each.is_lost]

    def lost(self) -> list[Answer]:
        """The answers that were given up, but for those a later one took the place of."""
        said, found = self.said, [each for each in self.answers.values() if each.is_lost]
        newest = {each.covers: each for each in found}
        return [each for each in newest.values() if not said.issuperset(each.covers)]

    def doubtful(self) -> list[int]:
        """The wishes of which nobody knows whether they are on the list."""
        return sorted(n for n, stage in self.wishes.items() if stage != "asked")

    def take_in(self, row: Mapping[str, Any]) -> None:  # noqa: C901 - one short branch for each kind of line
        """Go on with one line of the record; a kind nobody knows changes nothing."""
        at = _moment(row["at"])
        match row["kind"]:
            case "taken":
                self.holders[int(row["line"])] = Holder(int(row["line"]), str(row.get("by", "")), at)
            case "chat":
                self.chats.setdefault(str(row["chat"]), int(row["after"]))
            case "message":
                self._message(row, at)
            case "handed":
                self.handed |= {int(n): int(row["line"]) for n in row["n"]}
                self.news -= {int(n) for n in row["n"]}
                self.alarmed = False
            case "got":
                self._got(row)
                self.alarmed = False
            case "ended" | "kept":
                self._changed(row, at)
            case "wish":
                self._wished(row)
            case "said":
                self._said(row, at)
                self.alarmed = False
            case "asked" | "given" | "shown" | "lost" | "unshown":
                self._went(row)
            case "told":
                self.told.add(str(row["key"]))
                self.alarmed = self.alarmed or str(row["key"]).startswith(ALARM)
            case "gone" | "back":
                self.gone = row["kind"] == "gone"
            case _:
                pass

    def _message(self, row: Mapping[str, Any], at: datetime) -> None:
        said = Message(
            n=int(row["n"]),
            chat=str(row["chat"]),
            id=str(row["id"]),
            seq=int(row["seq"]),
            heinzel=str(row.get("heinzel", "")),
            said_at=str(row["said_at"]),
            came=str(row["came"]),
            text=str(row.get("text", "")),
            files=tuple(str(name) for name in row.get("files", ())),
        )
        if (said.chat, said.id) not in self.numbers:
            self.numbers[said.chat, said.id] = said.n
            self.messages[said.n] = said
            self.written[said.n] = at

    def _got(self, row: Mapping[str, Any]) -> None:
        n = int(row["n"])
        self.got[n] = bool(row["wish"]) or self.got.get(n, False)
        if row.get("owed") is False:
            self.free.add(n)

    def _wished(self, row: Mapping[str, Any]) -> None:
        """How far sm is with a wish; one it was too busy for counts as not asked."""
        n = int(row["n"])
        if row["stage"] == "busy":
            self.wishes.pop(n, None)
        else:
            self.wishes[n] = str(row["stage"])

    def _changed(self, row: Mapping[str, Any], at: datetime) -> None:
        """Hz's turn for a message ended, or what went along with it has come."""
        n = int(row["n"])
        if row["kind"] == "kept":
            self.kept[n] = {str(name): str(kept) for name, kept in row["pictures"]}
        elif n in self.ended:
            return
        else:
            self.ended[n] = str(row["how"])
            if self.ended[n] == WITHDRAWN:
                self.back[n] = at
        if self._was_had(n) and self.ended.get(n) != REPLIED:
            self.news.add(n)

    def _said(self, row: Mapping[str, Any], at: datetime) -> None:
        code = str(row["code"])
        also = tuple(int(n) for n in row.get("also", ()))
        self.answers.setdefault(
            code,
            Answer(
                n=int(row["n"]),
                k=int(row["k"]),
                code=code,
                line=int(row["line"]),
                text=str(row["text"]),
                urgent=bool(row.get("urgent")),
                at=at,
                also=also,
            ),
        )

    def _went(self, row: Mapping[str, Any]) -> None:
        if (answer := self.answers.get(str(row["code"]))) is None:
            return
        if row["kind"] == "asked":
            answer.turns.add(str(row["turn"]))
        elif row["kind"] == "given":
            answer.tasks[int(row["try"])] = str(row["task"])
        elif row["kind"] == "unshown":
            answer.told.add((int(row["line"]), answer.is_lost))
            answer.why = str(row["why"])
        elif row["kind"] == "lost":
            answer.is_lost = not answer.is_shown
        else:
            answer.is_shown, answer.is_lost = True, False


ALARM: Final = "sm-line:unfetched:"
"""How the key of the notice begins that nobody has picked up the person's words."""


def _moment(text: object) -> datetime:
    found = datetime.fromisoformat(str(text))
    return found if found.tzinfo else found.replace(tzinfo=UTC)


def _row(line: bytes) -> dict[str, Any] | None:
    try:
        found: object = json.loads(line)
    except ValueError:
        return None
    return cast("dict[str, Any]", found) if isinstance(found, dict) else None


class Line:
    """The line of one hz, in the folder `sm-line` of its state."""

    def __init__(self, state_dir: Path, *, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        """Nothing is opened or made until something is read or written; `now` is the time each line gets."""
        self.folder, self.now = state_dir / FOLDER, now
        self._state = State()
        self._read = 0
        self._file: tuple[int, int] | None = None
        self.damaged = 0
        """How many whole lines nobody can read."""

    @property
    def exists(self) -> bool:
        """Whether anybody ever wrote over this line."""
        return os.path.lexists(self.folder / RECORD)

    # Reading ----------------------------------------------------------------------------------------------------------

    def read(self) -> State:
        """What the record says now; only what is new is read again.

        Raises:
            LineError: If the file is not this person's own, private file.
        """
        try:
            _require_folder(self.folder)
            file = self._open(RECORD, os.O_RDONLY)
        except FileNotFoundError:
            self._begin(None)
            return self._state
        with os.fdopen(file, "rb") as record:
            found = os.fstat(record.fileno())
            if self._file != (found.st_dev, found.st_ino) or found.st_size < self._read:
                self._begin((found.st_dev, found.st_ino))
            if found.st_size > self._read:
                record.seek(self._read)
                new = record.read()
                whole = new[: new.rfind(b"\n") + 1]  # a line without its end is being written, or is torn
                for each in whole.splitlines():
                    self._take_in(each)
                self._read += len(whole)
        return self._state

    def _begin(self, file: tuple[int, int] | None) -> None:
        self._state, self._read, self._file, self.damaged = State(), 0, file, 0

    def _take_in(self, line: bytes) -> None:
        row = _row(line)
        try:
            if row is None:
                self.damaged += 1
            else:
                self._state.take_in(row)
        except (KeyError, TypeError, ValueError):
            self.damaged += 1

    # Writing ----------------------------------------------------------------------------------------------------------

    @contextlib.contextmanager
    def writing(self) -> Generator[State]:
        """Hold the record alone; what it says does not change meanwhile but by `append`.

        Raises:
            LineError: If the folder or a file of it is not this person's own and private.

        Yields:
            What the record says.
        """
        self._make()
        with os.fdopen(self._open(LOCK, os.O_RDWR | os.O_CREAT), "rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with os.fdopen(self._open(RECORD, os.O_RDWR | os.O_CREAT), "r+b") as record:
                _cut_torn(record.fileno())
            yield self.read()

    def append(self, *rows: Mapping[str, object]) -> State:
        """Write these lines at the end, all at once, and be sure that they are on the disk. Only inside `writing`."""
        at = self.now().isoformat()
        lines = [json.dumps({"v": VERSION, "at": at, **row}, ensure_ascii=False) + "\n" for row in rows]
        with os.fdopen(self._open(RECORD, os.O_WRONLY | os.O_APPEND), "ab") as record:
            record.write("".join(lines).encode("utf-8", "replace"))
            record.flush()
            os.fsync(record.fileno())
        return self.read()

    def keep(self, n: int, pictures: Iterable[tuple[str, str, bytes]]) -> list[tuple[str, str]]:
        """Put the pictures of a message beside the record, readable by this person alone. Only inside `writing`.

        `pictures`: what each is called, how the name of such a file ends, and what is in it. The answer is what each
        is called, and how it is called here.
        """
        folder, names = self.folder / PICTURES, list[tuple[str, str]]()
        _make(folder)
        for k, (called, ending, picture) in enumerate(pictures, 1):
            name = f"{n}-{k}{ending}"
            # One may lie there from a writer that died before it wrote the message down.
            (folder / name).unlink(missing_ok=True)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
            with os.fdopen(os.open(folder / name, flags, 0o600), "wb") as file:
                file.write(picture)
            names.append((called, name))
        return names

    def picture(self, name: str) -> Path:
        """Where a picture lies that `keep` gave this name."""
        return self.folder / PICTURES / name

    def _make(self) -> None:
        self.folder.parent.mkdir(parents=True, exist_ok=True)
        _make(self.folder)

    def _open(self, name: str, flags: int) -> int:
        """Open one file of the folder, never through a link.

        Raises:
            FileNotFoundError: If it is not there.
            LineError: If it is a link, another user's, or others may read it.
        """
        path = self.folder / name
        try:
            file = os.open(path, flags | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, 0o600)
        except FileNotFoundError:
            raise
        except OSError as error:
            msg = f"{path} can't be opened: {error.strerror or error}"
            raise LineError(msg) from error
        try:
            _require_private(path, os.fstat(file), plain=True)
        except LineError:
            os.close(file)
            raise
        return file

    # Who is there -----------------------------------------------------------------------------------------------------

    def sign(self) -> None:
        """Somebody is there: the time of this file says when that was last."""
        with contextlib.suppress(FileNotFoundError):
            os.utime(self.folder / WAITING, follow_symlinks=False)

    def there(self) -> tuple[bool, datetime | None]:
        """Whether somebody waits at this moment, and the last sign of life; None when there never was one.

        Raises:
            LineError: If the file is not this person's own.
        """
        try:
            file = self._open(WAITING, os.O_RDONLY)
        except FileNotFoundError:
            return False, None
        try:
            last = datetime.fromtimestamp(os.fstat(file).st_mtime, UTC)
            try:
                fcntl.flock(
                    file, fcntl.LOCK_SH | fcntl.LOCK_NB
                )  # shared: two who only look are not in each other's way
            except BlockingIOError:
                return True, last
        finally:
            os.close(file)
        return False, last

    def seat(self) -> "Seat":
        """The place of the one who waits.

        Raises:
            LineError: If the file is not this person's own.
        """
        self._make()
        return Seat(self._open(WAITING, os.O_RDWR | os.O_CREAT))


class Seat:
    """The file that is locked for as long as somebody waits; the system lets go of it when that program ends."""

    def __init__(self, file: int) -> None:
        self._file = file

    def take(self, line: int, *, patience: float) -> bool:
        """Sit down for this line, and wait so many seconds for the one before to get up.

        One of the same line does not get up; a moment is left all the same, for one who only looks holds it as well.
        """
        began = time.monotonic()
        while True:
            try:
                fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if time.monotonic() - began >= min(patience, 1.0 if self.sits() == line else patience):
                    return False
                time.sleep(0.1)
                continue
            os.ftruncate(self._file, 0)
            os.pwrite(self._file, f"{line}\n".encode(), 0)
            return True

    def sits(self) -> int:
        """The line of the one who sits here now or sat here last; 0 when nobody ever did."""
        said = os.pread(self._file, 32, 0).strip()
        return int(said) if said.isdigit() else 0

    def leave(self) -> None:
        """Get up."""
        os.utime(self._file)
        os.close(self._file)


def _make(folder: Path) -> None:
    with contextlib.suppress(FileExistsError):
        folder.mkdir(mode=0o700)
    _require_folder(folder)


def _require_folder(folder: Path) -> None:
    found = folder.lstat()
    if not stat.S_ISDIR(found.st_mode):
        msg = f"{folder} is no folder of its own, so nothing is written or read there"
        raise LineError(msg)
    _require_private(folder, found)


def _require_private(path: Path, found: os.stat_result, *, plain: bool = False) -> None:
    if plain and (not stat.S_ISREG(found.st_mode) or found.st_nlink != 1):
        msg = f"{path} is no plain file of its own"
        raise LineError(msg)
    if found.st_uid != os.getuid():
        msg = f"{path} belongs to another user of this computer"
        raise LineError(msg)
    if found.st_mode & 0o077:
        msg = f"Others on this computer may read or change {path}. Look who did that, then: chmod go-rwx {path}"
        raise LineError(msg)


def _cut_torn(file: int) -> None:
    """Cut off a last line without an end: its writer died in the middle, and nobody was told that it stands there."""
    size = os.fstat(file).st_size
    if not size or os.pread(file, 1, size - 1) == b"\n":
        return
    keep, step = size, 65_536
    while keep:
        start = max(0, keep - step)
        if (found := os.pread(file, keep - start, start).rfind(b"\n")) >= 0:
            keep = start + found + 1
            break
        keep = start
    os.ftruncate(file, keep)
    os.fsync(file)


def answer_code(state: State, covers: tuple[int, ...], text: str) -> str | None:
    """The code this very answer has already; None for a new one, also when the first was lost."""
    same = (each for each in state.answers.values() if each.covers == covers and each.text == text)
    return next((each.code for each in same if not each.is_lost), None)


def new_code(state: State, n: int) -> tuple[int, str]:
    """Which answer to this message it is, and the code nobody can guess."""
    k = 1 + sum(each.n == n for each in state.answers.values())
    return k, f"{n}-{k}-{secrets.token_hex(4)}"


def message_rows(state: State, found: Iterable[Message]) -> list[dict[str, object]]:
    """The lines for the messages the record does not have yet, each with the next number."""
    n, rows = max(state.messages, default=0), list[dict[str, object]]()
    known = set(state.numbers)
    for each in found:
        if (each.chat, each.id) in known:
            continue
        known.add((each.chat, each.id))
        n += 1
        rows.append(
            {
                "kind": "message",
                "n": n,
                "chat": each.chat,
                "id": each.id,
                "seq": each.seq,
                "heinzel": each.heinzel,
                "said_at": each.said_at,
                "came": each.came,
                "text": each.text,
                "files": list(each.files),
            }
        )
    return rows
