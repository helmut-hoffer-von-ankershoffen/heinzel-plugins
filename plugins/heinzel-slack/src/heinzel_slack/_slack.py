"""Slack itself, behind two small seams so everything else can be tested without it.

`SlackApi` is the Web API (post, update, open the owner's DM); `Listener` is Socket Mode, the websocket Slack
pushes button clicks down. Socket Mode needs no public address: nothing on this machine is reachable from outside.
`_client` implements both with the official `slack-sdk`, never a browser session, and is loaded by the first call that
needs it. A token is only ever handed to the SDK; errors carry Slack's error code and nothing else.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from heinzel import ChannelTarget, Credentials, HeinzelError

from heinzel_slack._late import ensure_client
from heinzel_slack._module import module
from heinzel_slack._settings import SlackSettings

if TYPE_CHECKING:
    from heinzel_slack._web import WebCall

BOT_TOKEN = module.credential(
    "bot-token", purpose="bot token (xoxb-...) of your own Heinzelmännchen Slack app", service="slack"
)
APP_TOKEN = module.credential(
    "app-token", purpose="app-level token (xapp-..., scope connections:write) for button clicks", service="slack"
)
USER_TOKEN = module.credential(
    "user-token",
    purpose="user token (xoxp-...) of your own Heinzelmännchen Slack app, to read and search as you",
    service="slack",
    required=False,
)
NOT_CONNECTED = (
    "Slack is not connected for reading. Sign in under Settings, Connectors, Slack, or copy the User OAuth Token from "
    "your Slack app (OAuth & Permissions) and store it yourself: hz system credential set user-token --service slack"
)


@dataclass(frozen=True, slots=True)
class Identity:
    """Who the bot token is: the workspace and the bot."""

    team_id: str
    team: str
    bot_user: str


class SlackApi(Protocol):
    """The few Web API calls this plugin makes."""

    def identity(self) -> Identity:
        """`auth.test`: the workspace this token belongs to."""
        ...

    def open_dm(self, user: str) -> str:
        """`conversations.open`: the id of the app's direct message with `user`."""
        ...

    def post(self, channel: str, text: str, blocks: list[dict[str, Any]]) -> str:
        """`chat.postMessage` without link unfurling; the new message's `ts`."""
        ...

    def delivery_target(self, owner: str, team: str) -> ChannelTarget:
        """Observe this client's authenticated workspace/account and the configured owner's DM and write scope."""
        ...

    def post_reviewed(
        self, target: ChannelTarget, owner: str, team: str, text: str, blocks: list[dict[str, Any]]
    ) -> str:
        """Verify the exact target and post through the same credential-pinned client, or refuse without posting."""
        ...

    def update(self, channel: str, ts: str, text: str, blocks: list[dict[str, Any]]) -> None:
        """`chat.update`."""
        ...

    def display_name(self, user: str) -> str | None:
        """`users.info` name, or None when the app may not read it."""
        ...


class Listener(Protocol):
    """Something that hands interactive payloads to a handler until stopped."""

    def start(self, handler: Callable[[dict[str, Any]], None]) -> None:
        """Connect and call `handler` for every interactive payload."""
        ...

    def stop(self) -> None:
        """Disconnect."""
        ...


class SlackRefused(HeinzelError):
    """Slack answered and said no: nothing was posted, so trying again is safe."""


class SlackUnknown(HeinzelError):
    """The request may or may not have reached Slack (timeout, dropped connection): never retry on its own."""


def posting_target(identity: Identity, owner: str, channel: str) -> ChannelTarget:
    """The exact workspace/bot account, physical DM and owner-bound posting scope observed by one client."""
    return ChannelTarget(
        account=f"slack:{identity.team_id}:{identity.bot_user}",
        destination=channel,
        scope=f"slack:owner-dm:{owner}:chat.write:v1",
    )


class Transport:
    """Builds the Web API and the listener from the stored tokens; tests replace it."""

    def __init__(self, settings: SlackSettings, credentials: Credentials) -> None:
        """Read nothing yet; tokens are fetched when a call needs them."""
        self._settings = settings
        self._credentials = credentials

    def api(self) -> SlackApi:
        """The Web API with the bot token.

        Raises:
            HeinzelError: If the bot token is not stored or the Slack client cannot be loaded.
        """
        token = self._credentials.require(BOT_TOKEN)
        ensure_client()
        from heinzel_slack._client import WebApi  # noqa: PLC0415 - loaded on first use

        return WebApi(token, self._settings.timeout)

    def web(self, timeout: float | None = None) -> "WebCall":
        """Any Web API method with the bot token (the chat capability's seam), each call bounded by `timeout`.

        `timeout` defaults to `slack.timeout`; a shorter one never exceeds it.

        Raises:
            HeinzelError: If the bot token is not stored or the Slack client cannot be loaded.
        """
        limit = self._settings.timeout if timeout is None else min(timeout, self._settings.timeout)
        token = self._credentials.require(BOT_TOKEN)
        ensure_client()
        from heinzel_slack._client import SdkWeb  # noqa: PLC0415 - loaded on first use

        return SdkWeb(token, limit)

    def user_web(self) -> "WebCall":
        """Any Web API method as the person, with their user token; never with the bot token.

        Raises:
            HeinzelError: If no user token is stored, it is not one, or the Slack client cannot be loaded.
        """
        token = (self._credentials.get(USER_TOKEN) or "").strip()
        if not token:
            raise HeinzelError(NOT_CONNECTED)
        if not token.startswith("xoxp-"):
            msg = "The stored Slack user token is not a user token (xoxp-...); store the User OAuth Token"
            raise HeinzelError(msg)
        ensure_client()
        from heinzel_slack._client import SdkWeb  # noqa: PLC0415 - loaded on first use

        return SdkWeb(token, self._settings.timeout)

    def has_user_token(self) -> bool:
        """Whether a user token is stored; no network."""
        return self._credentials.has(USER_TOKEN)

    def listener(self) -> Listener:
        """A Socket Mode listener with the app-level token.

        Raises:
            HeinzelError: If the app-level token is not stored or the Slack client cannot be loaded.
        """
        token = self._credentials.require(APP_TOKEN)
        ensure_client()
        from heinzel_slack._client import SocketListener  # noqa: PLC0415 - loaded on first use

        return SocketListener(token)

    def has_tokens(self) -> tuple[bool, bool]:
        """Whether the bot token and the app-level token are stored."""
        return self._credentials.has(BOT_TOKEN), self._credentials.has(APP_TOKEN)
