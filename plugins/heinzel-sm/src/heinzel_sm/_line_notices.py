"""The two notices of the line: an answer is there, and nobody has picked up what you wrote.

hz's background service runs this once a minute. An answer stands in the chat at once, also at night; only its notice
waits for the morning.
"""

import inspect
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Final, cast

from heinzel import HeinzelError, JobInactive, Kernel, Module, NoticeKind, Notifications

from heinzel_sm import _line_words
from heinzel_sm._line import ALARM, Answer, Line, LineError, Message, State
from heinzel_sm._line_road import Road, written

POLL_SECONDS: Final = 60
LIFETIME: Final = timedelta(minutes=30)
"""How long one run goes on; hz then starts the next."""
NIGHT: Final = (23, 7)
"""From this hour to that one a notice of an answer waits."""
AWAKE: Final = timedelta(minutes=15)
"""Who typed so shortly before the answer is awake."""
UNFETCHED: Final = timedelta(minutes=5)
COMMAND: Final = "hz sm line-status"


def key_of(answer: Answer) -> str:
    """The notice of this answer; each has one of its own."""
    return f"sm-line:answer:{answer.code}"


def _emit(notifications: Notifications, title: str, body: str, *, chat: str, key: str) -> bool:
    """Send it once. The person waits for it, so their working hours do not hold it back; quiet mode does."""
    once = cast("Callable[..., bool]", notifications.emit_once)
    ordered = {"order": key} if "order" in inspect.signature(once).parameters else {}  # an older hz has none
    return once(NoticeKind.PLUGIN, title, body, route=f"/heinzel?chat={chat}", command=COMMAND, key=key, **ordered)


def _waits_for_the_morning(state: State, answer: Answer, now: datetime) -> bool:
    begins, ends = NIGHT
    if answer.urgent or ends <= now.hour < begins:
        return False
    typed = [datetime.fromisoformat(each.said_at) for each in state.messages.values() if each.is_typed]
    return not any(timedelta(0) <= answer.at - at <= AWAKE for at in typed)


def _lies(state: State, now: datetime) -> Message | None:
    """The first message nobody has seen for five minutes, if the person has not heard so already."""
    if state.alarmed:
        return None
    return next((each for each in state.unfetched() if now - datetime.fromisoformat(each.said_at) >= UNFETCHED), None)


def poll(line: Line, road: Road, notifications: Notifications, now: datetime) -> int:
    """Send what is due at this moment, on this Mac's clock; how many went out."""
    state, sent = road.settle(line), 0
    enabled = notifications.enabled(NoticeKind.PLUGIN)
    for answer in list(state.answers.values()):
        if key_of(answer) in state.told:
            continue
        try:
            if not answer.is_shown and not road.look(line, answer):
                continue
        except (HeinzelError, OSError):
            continue
        if enabled and _waits_for_the_morning(state, answer, now):
            continue
        message = state.messages[answer.n]
        title = f"{message.heinzel} has an answer for you"
        wrote = [datetime.fromisoformat(state.messages[n].said_at) for n in answer.covers]
        body = _line_words.answers_what(wrote, now)
        # Who has switched these off does not get them all at once when they switch them on again.
        if not enabled or _emit(notifications, title, body, chat=message.chat, key=key_of(answer)):
            with written(line):
                line.append({"kind": "told", "key": key_of(answer)})
            sent += enabled
    if enabled and (lies := _lies(line.read(), now)) is not None:
        title = "Nobody has picked up your words yet"
        body = "They are kept. If it can't wait, write in the Claude chat."
        key = f"{ALARM}{lies.n}"
        if _emit(notifications, title, body, chat=lies.chat, key=key):
            with written(line):
                line.append({"kind": "told", "key": key})
            sent += 1
    return sent


def watch(
    kernel: Kernel,
    *,
    sleep: Callable[[float], object] = time.sleep,
    clock: Callable[[], datetime] = lambda: datetime.now().astimezone(),
) -> JobInactive | None:
    """Look once a minute; where nobody writes over the line, there is nothing to do."""
    line, road = Line(kernel.settings.state_dir), Road(kernel)
    if not line.exists:
        return JobInactive(reason="Nobody writes to the one who builds here.")
    if not kernel.provides(Notifications):
        return JobInactive(reason="This hz sends no notices.")
    notifications, began = kernel.resolve(Notifications), clock()
    while True:
        try:
            poll(line, road, notifications, clock())
        except LineError as error:
            return JobInactive(reason=str(error))
        if clock() - began >= LIFETIME:
            return None
        sleep(POLL_SECONDS)


def register(module: Module) -> None:
    """Declare the job."""

    @module.job(resident=True, name="line-notices")
    def line_notices(kernel: Kernel) -> JobInactive | None:
        """Say when an answer of the one who builds is there, and when nobody has picked up what you wrote."""
        return watch(kernel)
