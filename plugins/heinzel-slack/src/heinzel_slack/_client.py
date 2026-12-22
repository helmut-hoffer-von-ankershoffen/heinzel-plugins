# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportOptionalSubscript=false, reportOptionalMemberAccess=false, reportUnnecessaryIsInstance=false
# slack-sdk's replies are loosely typed JSON; this file is the one boundary where that is read, and it reads ids only.
"""The Slack seams of `_slack` and `_web` implemented with the official SDK: Web API, Socket Mode, any method.

Import it only after `_late.ensure_client`: this module and `_sdk` are the ones that load the bundled SDK, which is
most of the plugin's code and needed only once something is sent to or read from Slack.
"""

import contextlib
import math
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from heinzel import ChannelTarget, HeinzelError

from heinzel_slack._sdk import SDK_LOGGER, sdk_proxy, sdk_web_client
from heinzel_slack._slack import Identity, SlackRefused, SlackUnknown, posting_target
from heinzel_slack._vendor.slack_sdk import WebClient
from heinzel_slack._vendor.slack_sdk.errors import SlackApiError
from heinzel_slack._vendor.slack_sdk.socket_mode import SocketModeClient
from heinzel_slack._vendor.slack_sdk.socket_mode.client import BaseSocketModeClient
from heinzel_slack._vendor.slack_sdk.socket_mode.request import SocketModeRequest
from heinzel_slack._vendor.slack_sdk.socket_mode.response import SocketModeResponse
from heinzel_slack._web import RateLimited


def refusal(action: str, error: SlackApiError) -> SlackRefused:
    """A definite refusal for Slack's known error codes; any other answer raises `SlackUnknown` (never retried).

    Raises:
        SlackUnknown: If Slack's answer does not prove that nothing happened.
    """
    code = str(error.response.get("error", "unknown")) if error.response is not None else "unknown"
    if code not in {
        "invalid_auth",
        "token_revoked",
        "missing_scope",
        "not_allowed_token_type",
        "channel_not_found",
        "not_in_channel",
        "is_archived",
        "msg_too_long",
        "no_text",
    }:
        raise SlackUnknown("Slack did not provide a definite refusal; do not retry") from None
    hint = {
        "invalid_auth": " The bot token is not valid; store a new one with `hz system credential set bot-token`.",
        "token_revoked": " The token was revoked; reinstall the app and store the new token.",
        "missing_scope": " The app lacks a scope; reinstall it from the manifest in `hz slack manifest`.",
        "not_allowed_token_type": " That token type cannot do this.",
    }.get(code, "")
    return SlackRefused(f"Slack refused {action} ({code}).{hint}")


@dataclass(frozen=True, slots=True, init=False)
class WebApi:
    """`SlackApi` over one immutable credential selection; every SDK call explicitly uses that pinned token."""

    _client: WebClient = field(repr=False)
    _token: str = field(repr=False)

    def __init__(self, token: str, timeout: float, base_url: str = "https://slack.com/api/") -> None:
        """Create the client; no request is made. `base_url` exists so tests can point at a local server."""
        object.__setattr__(self, "_token", token.strip())
        object.__setattr__(
            self, "_client", sdk_web_client(token=token, timeout=int(timeout), base_url=base_url, proxy=sdk_proxy())
        )

    def identity(self) -> Identity:  # noqa: D102
        try:
            reply = self._client.auth_test(token=self._token)
        except SlackApiError as error:
            raise refusal("auth.test", error) from None
        except Exception:  # noqa: BLE001 - never expose SDK or token-bearing transport errors
            raise HeinzelError("Slack identity could not be verified") from None
        team = reply.get("team_id")
        if not isinstance(team, str) or not re.fullmatch(r"T[A-Z0-9]{6,20}", team):
            raise HeinzelError("Slack returned an invalid workspace identity")
        user = reply.get("user_id")
        if not isinstance(user, str) or not re.fullmatch(r"[UW][A-Z0-9]{6,20}", user):
            raise HeinzelError("Slack returned an invalid posting account identity")
        return Identity(team, str(reply.get("team", "")), user)

    def open_dm(self, user: str) -> str:  # noqa: D102
        try:
            reply = self._client.conversations_open(users=[user], token=self._token)
        except SlackApiError as error:
            raise refusal("opening the direct message", error) from None
        except Exception:  # noqa: BLE001 - never expose SDK or token-bearing transport errors
            raise HeinzelError("Slack direct message could not be verified") from None
        data = reply.get("channel")
        channel = data.get("id") if isinstance(data, dict) else None
        if not isinstance(channel, str) or not re.fullmatch(r"D[A-Z0-9]{6,20}", channel):
            msg = "Slack did not open a direct message; refusing to post anywhere else"
            raise HeinzelError(msg)
        return channel

    def post(self, channel: str, text: str, blocks: list[dict[str, Any]]) -> str:  # noqa: D102
        try:
            reply = self._client.chat_postMessage(
                channel=channel,
                text=text,
                blocks=blocks,
                unfurl_links=False,
                unfurl_media=False,
                link_names=False,
                token=self._token,
            )
        except SlackApiError as error:
            raise refusal("the message", error) from None
        except Exception as error:  # noqa: BLE001 - the SDK raises transport errors of several types
            msg = f"Slack did not answer the message ({type(error).__name__}); it may or may not have been posted"
            raise SlackUnknown(msg) from None
        ts = reply.get("ts")
        if not isinstance(ts, str) or not re.fullmatch(r"[0-9]+\.[0-9]{1,6}", ts) or reply.get("channel") != channel:
            raise SlackUnknown("Slack returned an ambiguous message acknowledgement; do not retry")
        return ts

    def delivery_target(self, owner: str, team: str) -> ChannelTarget:  # noqa: D102
        if not owner or not team:
            raise SlackRefused("A Slack owner and workspace are required before selecting a posting target")
        who = self.identity()
        if who.team_id != team:
            raise SlackRefused("The bot token does not match slack.team; refusing to select a posting target")
        return posting_target(who, owner, self.open_dm(owner))

    def post_reviewed(
        self, target: ChannelTarget, owner: str, team: str, text: str, blocks: list[dict[str, Any]]
    ) -> str:  # noqa: D102
        # No credential read or fresh client follows verification: the exact client/token performs the mutation.
        if self.delivery_target(owner, team) != target:
            raise SlackRefused("Slack posting account, destination or scope changed; review the target again")
        return self.post(target.destination, text, blocks)

    def update(self, channel: str, ts: str, text: str, blocks: list[dict[str, Any]]) -> None:  # noqa: D102
        try:
            self._client.chat_update(channel=channel, ts=ts, text=text, blocks=blocks, token=self._token)
        except SlackApiError as error:
            raise refusal("the update", error) from None
        except Exception:  # noqa: BLE001 - never expose SDK or token-bearing transport errors
            raise HeinzelError("Slack did not confirm the message update") from None

    def display_name(self, user: str) -> str | None:  # noqa: D102
        try:
            reply = self._client.users_info(user=user, token=self._token)
        except SlackApiError:
            return None
        except Exception:  # noqa: BLE001 - never expose SDK or token-bearing transport errors
            raise HeinzelError("Slack display name could not be read") from None
        profile = reply.get("user")
        if not isinstance(profile, dict):
            raise HeinzelError("Slack returned an invalid display name response")
        return str(profile.get("real_name") or profile.get("name") or "") or None


class SocketListener:
    """`Listener` over Slack's Socket Mode. Every envelope is acknowledged at once; only button clicks are passed on."""

    def __init__(self, app_token: str) -> None:
        """Prepare the client; nothing connects until `start`."""
        self._token = app_token
        self._client: SocketModeClient | None = None
        self._lock = threading.Lock()

    def start(self, handler: Callable[[dict[str, Any]], None]) -> None:  # noqa: D102
        proxy = sdk_proxy()
        client = SocketModeClient(
            app_token=self._token, proxy=proxy, logger=SDK_LOGGER, web_client=sdk_web_client(proxy=proxy, retry=True)
        )
        client.proxy = proxy

        def on_request(socket: BaseSocketModeClient, request: SocketModeRequest) -> None:
            socket.send_socket_mode_response(SocketModeResponse(envelope_id=request.envelope_id))
            if request.type == "interactive" and isinstance(request.payload, dict):
                handler(request.payload)

        client.socket_mode_request_listeners.append(on_request)
        try:
            client.connect()
        except Exception as error:  # noqa: BLE001 - the SDK raises several types; none may carry the token
            with contextlib.suppress(Exception):
                client.close()  # a failed connect may have started the SDK's threads: never leave them running
            msg = f"Could not open Slack's Socket Mode connection ({type(error).__name__}); check the app-level token"
            raise HeinzelError(msg) from None
        with self._lock:
            self._client = client

    def stop(self) -> None:  # noqa: D102
        with self._lock:
            client, self._client = self._client, None
        if client is not None:
            client.close()


def _retry_after(error: SlackApiError) -> float | None:
    response = error.response
    if response is None or response.status_code != 429:  # noqa: PLR2004 - HTTP 429 Too Many Requests
        return None
    raw = (response.headers or {}).get("Retry-After") or (response.headers or {}).get("retry-after")
    try:
        return max(0.0, float(raw)) if raw is not None else 1.0
    except (TypeError, ValueError):
        return 1.0


class SdkWeb:
    """`WebCall` over the official SDK with one pinned bot token: reads form-encoded, writes with a JSON body.

    The SDK sends every method as POST, as Slack accepts; the token travels in the Authorization header only.
    """

    def __init__(self, token: str, timeout: float, base_url: str = "https://slack.com/api/") -> None:
        """Create the client; nothing is sent. `base_url` exists so tests can point at a local server."""
        self._token = token.strip()
        self._client: WebClient = sdk_web_client(
            token=self._token, timeout=max(1, math.ceil(timeout)), base_url=base_url, proxy=sdk_proxy()
        )

    def __repr__(self) -> str:
        """Never show the token."""
        return "SdkWeb()"

    def call(self, method: str, params: dict[str, Any], *, write: bool) -> dict[str, Any]:  # noqa: D102
        # The SDK moves a `token` argument into the Authorization header, never into the URL or the body.
        try:
            if write:
                reply = self._client.api_call(method, json={**params, "token": self._token})
            else:
                reply = self._client.api_call(method, params={**params, "token": self._token})
        except SlackApiError as error:
            wait = _retry_after(error)
            if wait is not None:
                raise RateLimited(wait) from None
            if write:
                raise refusal(method, error) from None
            code = str(error.response.get("error", "unknown")) if error.response is not None else "unknown"
            raise HeinzelError(f"Slack refused {method} ({code})") from None
        except Exception as error:  # noqa: BLE001 - never expose SDK or token-bearing transport errors
            if write:
                msg = f"Slack did not answer {method} ({type(error).__name__}); it may or may not have happened"
                raise SlackUnknown(msg) from None
            raise HeinzelError(f"Slack did not answer {method} ({type(error).__name__})") from None
        data = reply.data
        if not isinstance(data, dict):
            raise HeinzelError(f"Slack returned an invalid reply to {method}")
        return data
