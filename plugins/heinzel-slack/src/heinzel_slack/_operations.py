"""`hz slack channels`, `read`, `thread`, `search` and `send`: Slack as the person sees it.

Each is private and, on a Heinzel that knows the kind of data `messages`, offered to the person's own Heinzel: reading
after their yes, sending as a card they press (Core ADR 0193). On an older one they stay the person's own commands.
Core's MCP server asks nobody, so no program connected to it gets one of the reads, and `send` it refuses.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from inspect import signature
from typing import Annotated, Any, cast

from pydantic import Field

from heinzel_slack._mine import MAX_LIMIT, Mine
from heinzel_slack._mine_models import Conversations, Found, Messages, Sent
from heinzel_slack._module import module
from heinzel_slack._settings import SlackSettings
from heinzel_slack._slack import Transport

KIND = "messages"
PERSON = frozenset({"cli", "web"})
READERS = PERSON | {"heinzel-turn"}
"""Who reads: the person, and the turns of their own Heinzel (Core ADR 0194); an older Core has none of those turns."""
SENDING: dict[str, Any] = (
    {"agents": "approve"} if "agents" in signature(module.operation).parameters else {"heads": PERSON}
)
"""What keeps an agent from sending by itself; a Core too old to know `agents` offers `send` to none."""
refused_kind: list[str] = []
"""Why Heinzel does not offer these to the person's Heinzel; empty when it does."""

Conversation = Annotated[
    str, Field(description="#channel, @handle, a group's mpdm- name, or an id from `hz slack channels`.")
]
Since = Annotated[str, Field(description="From when: 12h or 7d ago, a date (2026-12-01) or a date and time.")]
Until = Annotated[str, Field(description="Up to when, written like since; a date includes that day.")]
Limit = Annotated[int, Field(description=f"How many to return, at most {MAX_LIMIT}.", ge=1, le=MAX_LIMIT)]
Before = Annotated[str, Field(description="The `before` of the last page, for the next older one.")]


def _private[F: Callable[..., Any]](**kwargs: Any) -> Callable[[F], F]:  # noqa: ANN401 - operation options
    """A private operation of the kind `messages`; without the kind where Core has none yet."""
    operation: Callable[..., Any] = module.operation  # a Core before `messages` has no `data` argument at all

    def register(func: F) -> F:
        try:
            return cast("F", operation(private=True, data=KIND, **kwargs)(func))
        except (TypeError, ValueError) as error:
            refused_kind.append(str(error))
            return cast("F", operation(private=True, **kwargs)(func))

    return register


def _mine(settings: SlackSettings, transport: Transport) -> Mine:
    return Mine(transport, settings.team, lambda: datetime.now(UTC))


@_private(heads=READERS)
def channels(settings: SlackSettings, transport: Transport, limit: Limit = 50, cursor: str = "") -> Conversations:
    """List the Slack channels and direct messages the person is in, one page at a time."""
    return _mine(settings, transport).conversations(limit, cursor)


@_private(heads=READERS)
def read(  # noqa: PLR0913, PLR0917 - its services and a page's bounds
    settings: SlackSettings,
    transport: Transport,
    conversation: Conversation,
    since: Since = "",
    until: Until = "",
    limit: Limit = 30,
    before: Before = "",
) -> Messages:
    """Read a Slack channel or direct message the person is in, newest first, with who wrote what and links."""
    return _mine(settings, transport).read(conversation, since, until, limit, before)


@_private(heads=READERS)
def thread(  # noqa: PLR0913, PLR0917 - its services and a page's bounds
    settings: SlackSettings,
    transport: Transport,
    conversation: Conversation,
    ts: Annotated[str, Field(description="The id of the thread's first message, as `read` or `search` shows it.")],
    since: Since = "",
    until: Until = "",
    limit: Limit = 30,
    before: Before = "",
) -> Messages:
    """Read a Slack thread, newest first: its first message and the replies."""
    return _mine(settings, transport).thread(conversation, ts, since, until, limit, before)


@_private(heads=READERS)
def search(  # noqa: PLR0913, PLR0917 - its services and a search's bounds
    settings: SlackSettings,
    transport: Transport,
    query: Annotated[str, Field(description="Words to find.")],
    conversation: Annotated[str, Field(description="Only there; everywhere the person is when empty.")] = "",
    since: Since = "",
    until: Until = "",
    limit: Limit = 20,
    page: Annotated[int, Field(description="Which page of results.", ge=1)] = 1,
) -> Found:
    """Search the person's Slack messages, newest first; without search permission, only the recent ones."""
    return _mine(settings, transport).search(query, conversation, since, until, limit, page)


@_private(read_only=False, **SENDING)
def send(
    settings: SlackSettings,
    transport: Transport,
    to: Annotated[str, Field(description="#channel, @handle or a group's mpdm- name, as `channels` shows it.")],
    text: Annotated[str, Field(description="The message, in the person's voice.")],
    thread: Annotated[str, Field(description="The id of the thread's first message, to answer in it.")] = "",
) -> Sent:
    """Send or answer in Slack as the person: everyone there sees it under their name."""
    return _mine(settings, transport).send(to, text, thread)
