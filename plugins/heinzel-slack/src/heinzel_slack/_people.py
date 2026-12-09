"""`Chat.message_person` over Slack (Core ADR 0185): one line Core composed, to one workspace member found by email.

Core calls it itself, never an operation or an agent: after the person extends a meeting, it tells whoever runs the
next one. The member is found with `users.lookupByEmail`, which needs the bot scope `users:read.email` (the sign-in's
grant `people-email`); a token without it gets an error that says how to add it. The message goes to the direct
message between the app and that member, from the person's own Heinzelmännchen app, with every mention neutralised.
"""

import re
from collections.abc import Callable

from heinzel import HeinzelError, PostedMessage

from heinzel_slack._chat import SlackChat, checked_ts, url_of
from heinzel_slack._mrkdwn import MAX_TEXT, neutralise
from heinzel_slack._web import RateLimited, Web, obj, text_of

REINSTALL = (
    "needs Slack app reinstall (scope users:read.email): grant Find people by email address under Settings, "
    "Connectors, Slack (`hz system connector connect slack`), or reinstall the app from `hz slack manifest`"
)
_EMAIL = re.compile(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+")
_MEMBER = re.compile(r"[UW][A-Z0-9]{6,20}")
_CODE = re.compile(r"\(([a-z_]+)\)\s*$")


class SlackPeople:
    """`message_person`: find a member by address, open the app's DM with them, post one line."""

    def __init__(self, web: Callable[[], Web], chat: SlackChat) -> None:
        """Wrap the Web API factory and the channel side, for the workspace address; nothing is sent."""
        self._web = web
        self._chat = chat

    def message_person(self, email: str, text: str) -> PostedMessage | None:
        """Send `text` to the member whose address is `email`; None, sending nothing, when nobody has it.

        Raises:
            HeinzelError: If the address or text is invalid, the app lacks `users:read.email`, or Slack refuses.
            SlackUnknown: If the post may or may not have happened; never retry it blindly.
        """
        address = email.strip()
        if not _EMAIL.fullmatch(address):
            msg = "That is not an email address"
            raise HeinzelError(msg)
        if not text.strip():
            msg = "There is nothing to send"
            raise HeinzelError(msg)
        body = neutralise(text.strip())
        if len(body) > MAX_TEXT:
            msg = f"The message is longer than Slack's {MAX_TEXT} characters; shorten it"
            raise HeinzelError(msg)
        web = self._web()
        base = self._chat.workspace(web)
        member = self._member(web, address)
        if member is None:
            return None
        dm = text_of(obj(web.write("conversations.open", {"users": member}).get("channel")).get("id"))
        if dm is None or not dm.startswith("D"):
            msg = "Slack did not open a direct message with that person; refusing to post anywhere else"
            raise HeinzelError(msg)
        params = {"channel": dm, "text": body, "unfurl_links": False, "unfurl_media": False, "link_names": False}
        ts = checked_ts(web.write("chat.postMessage", params))
        return PostedMessage(channel=dm, id=ts, url=url_of(base, dm, ts, None))

    @staticmethod
    def _member(web: Web, address: str) -> str | None:
        """The member id with `address`; None for nobody, a deactivated member or a bot.

        Raises:
            HeinzelError: If the app lacks the scope, or Slack fails.
        """
        try:
            found = web.read("users.lookupByEmail", {"email": address})
        except RateLimited:
            raise
        except HeinzelError as exc:
            code = _CODE.search(str(exc))
            if code is not None and code.group(1) == "users_not_found":
                return None
            if code is not None and code.group(1) == "missing_scope":
                raise HeinzelError(REINSTALL) from None
            raise
        user = obj(found.get("user"))
        member = text_of(user.get("id"))
        if member is None or not _MEMBER.fullmatch(member):
            msg = "Slack returned no member for that address"
            raise HeinzelError(msg)
        if user.get("deleted") is True or user.get("is_bot") is True:
            return None
        return member
