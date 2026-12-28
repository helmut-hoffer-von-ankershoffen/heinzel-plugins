"""The AI option “The coordinator”: a Heinzel that hands on what you write to the one who builds.

It is no AI. A request of hz only rings the bell: the option takes in what the person wrote from the chat's own record,
waits ten seconds at most whether somebody picks it up, and says in one sentence where the words are. It holds no line
open, so the next message goes through at once. The answer comes later as a task of its own (`_line_road.py`), and then
the option gives it out word for word.
"""

import asyncio
import contextlib
import time
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Final

from heinzel import AccessTest, HeinzelError, Kernel, ModelOffer, ModelUnavailableError, Module

from heinzel_sm import _line_words
from heinzel_sm._line import CODE, Line, LineError
from heinzel_sm._line_road import NEWER, OPTION, Road, is_german, ring, written

if TYPE_CHECKING:
    from heinzel_sm._line_model import LineModel, Picture

MODEL: Final = "coordinator"
LOOKS: Final = 10.0
"""So many seconds it waits for somebody to pick a message up."""
GLANCE: Final = 0.5
AWAY: Final = timedelta(minutes=15)
"""So long after their last sign somebody still counts as there, though busy."""


class Listener:
    """Answers one request of hz: takes in what was written, and says where it is."""

    def __init__(self, kernel: Kernel, *, looks: float = LOOKS) -> None:
        """`looks` is how many seconds it waits for somebody."""
        self._kernel, self._looks = kernel, looks

    async def answer(self, chat: str, turn: str, asked: Iterable[str], pictures: "Sequence[Picture]" = ()) -> str:
        """What stands in the chat for this turn; `asked` is what hz hands to its AI, for the code of an answer.

        `pictures` are the ones it hands over with it: hz gives a picture to the AI of its chat and to nobody else.

        Raises:
            HeinzelError: If this turn answers no message, or hz can't read the chat.
        """
        line, road = Line(self._kernel.settings.state_dir), Road(self._kernel)
        came = {each.file: (each.ending, each.data) for each in pictures}
        try:
            entry, number = await asyncio.to_thread(ring, line, road, chat, turn, came)
            if number is None:
                return await asyncio.to_thread(self._given_out, line, chat, turn, "\n".join(asked), entry.text)
            german = is_german(line.read(), chat, entry.text)
            if entry.came != "typed":
                return _line_words.said(_line_words.HINT, german=german)
            sentence = await self._where(line, number, german=german)
            # Once more: what came in during these seconds is with the one who builds before this answer stands here.
            await asyncio.to_thread(ring, line, road, chat, turn)
        except LineError:
            german = await asyncio.to_thread(_is_german, road, chat, turn)
            return _line_words.said(_line_words.NOT_WRITTEN, german=german)
        bare = [name for file, name in zip(entry.ids, entry.files, strict=True) if file not in came]
        return f"{sentence} {_line_words.only_names(bare, german=german)}" if bare else sentence

    async def _where(self, line: Line, number: int, *, german: bool) -> str:
        """Which of the three sentences is true for this message."""
        until = time.monotonic() + self._looks
        while True:
            state = await asyncio.to_thread(line.read)
            if number in state.got or number in state.said:
                return _line_words.said(_line_words.GOT, german=german)
            waits, last = await asyncio.to_thread(line.there)
            now = datetime.now().astimezone()
            if not waits and (last is None or now - last > AWAY):
                return _line_words.nobody(last, now, german=german)
            if time.monotonic() >= until:
                return _line_words.said(_line_words.BUSY, german=german)
            await asyncio.sleep(GLANCE)

    @staticmethod
    def _given_out(line: Line, chat: str, turn: str, asked: str, title: str) -> str:
        """The answer whose code the task names, word for word; else that this Heinzel does nothing by itself."""
        state = line.read()
        known = [state.answers[code] for code in CODE.findall(asked) if code in state.answers]
        here = [each for each in known if state.messages[each.n].chat == chat]
        if not here:
            german = is_german(state, chat, title)
            return _line_words.said(_line_words.ONLY, german=german)
        answer = here[-1]  # the person's own words before it may hold another one
        if turn not in answer.turns:
            with written(line):
                line.append({"kind": "asked", "code": answer.code, "turn": turn})
        return answer.text


def _is_german(road: Road, chat: str, turn: str) -> bool:
    """Whether the person writes German, from hz's record alone: the line's own can't be used."""
    with contextlib.suppress(HeinzelError):
        found = road.chat(chat, bool)
        asked = found.asked_by(turn)
        typed = [each.text for each in found.entries if each.came == "typed"][-_line_words.LAST :]
        return _line_words.is_german(asked.text if asked is not None else "", typed)
    return False


class CoordinatorModels:
    """The one “model” of this option, chosen for one Heinzel in that Heinzel's settings."""

    title = "The coordinator"
    summary = "Hands on what you write to the one who builds; the answer comes back into the chat. No AI of its own."
    billing = "plan"
    goes_to = "the one who builds, on this Mac"

    def __init__(self, kernel: Kernel) -> None:
        """Nothing is read yet."""
        self._kernel = kernel

    def models(self) -> list[ModelOffer]:
        """The one offer; not available on an hz into whose chats no answer can be brought."""
        return [
            ModelOffer(
                id=MODEL,
                title=self.title,
                description=self.summary if Road(self._kernel).brings_answers else f"{NEWER}.",
                context_window=1_000_000,
                available=Road(self._kernel).brings_answers,
            )
        ]

    def model(self, model_id: str) -> "LineModel":
        """The model that hands on.

        Raises:
            ModelUnavailableError: For any other id, and on an hz that is too old.
        """
        if model_id != MODEL:
            raise ModelUnavailableError(model_id, [MODEL])
        if not Road(self._kernel).brings_answers:
            raise ModelUnavailableError(model_id, reason=NEWER)
        from heinzel_sm._line_model import LineModel  # noqa: PLC0415 - Pydantic AI, only for a turn

        return LineModel(MODEL, Listener(self._kernel).answer)

    def test(self, model_id: str) -> AccessTest:
        """Whether the line can be written here; no message is made up for it."""
        line = Line(self._kernel.settings.state_dir)
        try:
            with written(line):
                waits, last = line.there()
        except LineError as error:
            return AccessTest(ok=False, detail=str(error), model=model_id)
        now = datetime.now().astimezone()
        seen = f"last seen {_line_words.moment(last, now)}" if last is not None else "nobody has been there yet"
        return AccessTest(ok=True, detail="somebody waits" if waits else f"nobody waits now, {seen}", model=model_id)


def register(module: Module) -> None:
    """Offer the option beside the person's AIs; nobody gets it who does not choose it."""
    module.provides("ai-models", modes={"read"}, hosts=[], name=OPTION)(CoordinatorModels)
