"""Reading, searching and sending as the person, with their own user token.

The bot sees only what it was invited to; the person's token sees what the person sees, so every result here is the
person's private data and other people's words. Nothing read is stored. Rate limits and cursors are `_web.Web`'s.
"""

import re
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Any

from heinzel import HeinzelError, clean_text
from heinzel.kernel import parse_duration

from heinzel_slack._chat import checked_ts, thread_ts, ts_key, url_of
from heinzel_slack._mine_models import Conversation, Conversations, Found, Kind, Messages, Sent, SlackMessage
from heinzel_slack._mrkdwn import MAX_TEXT, neutralise, readable
from heinzel_slack._slack import SlackUnknown, Transport
from heinzel_slack._web import RateLimited, Web, obj, objs, text_of

MAX_LIMIT = 100
"""Most messages or conversations one page returns."""
MAX_THREAD = 2_000
"""Replies read of one thread."""
SCANNED = 15
"""Conversations looked through when Slack's search is not allowed."""
SCAN_DEPTH = 100
"""Newest messages looked at in each of them."""
ALL_TYPES = "public_channel,private_channel,mpim,im"
_ID = re.compile(r"[CDG][A-Z0-9]{6,20}")
_PERSON = re.compile(r"[UWB][A-Z0-9]{6,20}")
_WORKSPACE = re.compile(r"https://[a-z0-9-]{1,63}(?:\.enterprise)?\.slack\.com/")
_SKIPPED = frozenset({"channel_join", "channel_leave", "channel_topic", "channel_purpose", "channel_name"})


def moment(value: str, now: datetime, *, end: bool = False) -> datetime | None:
    """`7d` or `12h` ago, a date or a date and time (this computer's time zone); None when empty.

    A bare date as an end means the whole of that day.

    Raises:
        HeinzelError: If it is none of these.
    """
    text = value.strip()
    if not text:
        return None
    try:
        return now - parse_duration(text)
    except ValueError:
        pass
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        msg = f"{text!r} is no time: write 12h or 7d (ago), a date like 2026-12-01, or a date and time"
        raise HeinzelError(msg) from None
    if end and len(text) == len("2026-12-01"):
        found = datetime.combine(found.date(), time.min) + timedelta(days=1)
    return found if found.tzinfo else found.astimezone()


def _span(since: str, until: str, now: datetime) -> tuple[float, float]:
    """The time span as Slack timestamps; open ends are the beginning of time and now.

    Raises:
        HeinzelError: If it ends before it starts.
    """
    start, stop = moment(since, now), moment(until, now, end=True)
    first, last = start.timestamp() if start else 0.0, stop.timestamp() if stop else now.timestamp() + 1
    if first > last:
        msg = "The time span ends before it starts"
        raise HeinzelError(msg)
    return first, last


def _from(first: float) -> dict[str, str]:
    """Where a listing begins; nothing for the beginning of time, for Slack refuses a zero (invalid_ts_oldest)."""
    return {"oldest": f"{first:.6f}"} if first else {}


def _bounded(limit: int) -> int:
    return max(1, min(limit, MAX_LIMIT))


def _label(value: object) -> str:
    text = text_of(value)
    return clean_text(text)[:200] if text else ""


class _Reader:
    """One call's view of the workspace: names are looked up once, the workspace address once."""

    def __init__(self, web: Web, team: str) -> None:
        self.web = web
        who = web.read("auth.test", {})
        if team and who.get("team_id") != team:
            msg = "The user token belongs to another workspace than slack.team; refusing to use it"
            raise HeinzelError(msg)
        url = who.get("url")
        self.base = url if isinstance(url, str) and _WORKSPACE.fullmatch(url) else None
        self._people: dict[str, tuple[str, str]] = {}

    def person(self, user: str) -> tuple[str, str]:
        """A member's handle and the name they show; both empty when Slack does not say."""
        if not _PERSON.fullmatch(user):
            return "", ""
        if user not in self._people:
            try:
                found = obj(self.web.read("users.info", {"user": user}).get("user"))
            except RateLimited:
                raise
            except HeinzelError:
                found = {}
            self._people[user] = _names(found)
        return self._people[user]

    def name(self, user: str) -> str | None:
        return self.person(user)[1] or None

    def conversation(self, item: dict[str, Any]) -> Conversation | None:
        cid = item.get("id")
        if not isinstance(cid, str) or not _ID.fullmatch(cid):
            return None
        kind: Kind
        if item.get("is_im"):
            user = str(item.get("user") or "")
            handle, shown = self.person(user)
            return Conversation(id=cid, kind="direct message", name=f"@{handle or user}", title=shown)
        if item.get("is_mpim"):
            return Conversation(id=cid, kind="group message", name=_label(item.get("name")) or cid)
        kind = "private channel" if item.get("is_private") else "channel"
        topic = _label(obj(item.get("topic")).get("value"))
        return Conversation(id=cid, kind=kind, name=f"#{_label(item.get('name'))}", title=topic)

    def message(self, cid: str, item: dict[str, Any], where: str = "") -> SlackMessage | None:
        ts = item.get("ts")
        if not isinstance(ts, str) or item.get("subtype") in _SKIPPED:
            return None
        seconds, micros = ts_key(ts)
        raw = item.get("text")
        parent = item.get("thread_ts")
        thread = parent if isinstance(parent, str) and parent != ts else ""
        user = item.get("user")
        author = self.name(user) if isinstance(user, str) else None
        author = author or _label(obj(item.get("bot_profile")).get("name")) or _label(item.get("username"))
        count = item.get("reply_count")
        return SlackMessage(
            conversation=cid,
            where=where,
            id=ts,
            author=author,
            posted_at=datetime.fromtimestamp(seconds, UTC).replace(microsecond=micros),
            text=readable(raw if isinstance(raw, str) else "", self.name),
            thread=thread,
            replies=count if isinstance(count, int) and count > 0 and not thread else 0,
            link=url_of(self.base, cid, ts, thread or None) or "",
        )

    def resolve(self, wanted: str) -> str:
        """The id of `#channel`, `@handle`, a group's name, or an id as it is.

        Raises:
            HeinzelError: If the person is in no such conversation.
        """
        text = wanted.strip()
        if _ID.fullmatch(text):
            return text
        user = self._member(text[1:]) if text.startswith("@") else ""
        types = "im" if user else "mpim" if text.startswith("mpdm-") else "public_channel,private_channel"
        listing = {"types": types, "exclude_archived": "true"}
        for item in self.web.pages("users.conversations", listing, "channels"):
            cid = item.get("id")
            matches = item.get("user") == user if user else item.get("name") == text.removeprefix("#")
            if matches and isinstance(cid, str) and _ID.fullmatch(cid):
                return cid
        msg = f"You are in no Slack conversation called {text}; `hz slack channels` lists them"
        raise HeinzelError(msg)

    def _member(self, handle: str) -> str:
        """The member whose unique handle this is (display names repeat, so they do not count).

        Raises:
            HeinzelError: If nobody has it.
        """
        for item in self.web.pages("users.list", {}, "members"):
            user = item.get("id")
            if item.get("name") == handle and isinstance(user, str) and not item.get("deleted"):
                return user
        msg = f"Nobody in this workspace has the handle @{handle}; `hz slack channels` shows handles"
        raise HeinzelError(msg)


def _names(found: dict[str, Any]) -> tuple[str, str]:
    profile = obj(found.get("profile"))
    handle = _label(found.get("name"))
    shown = _label(profile.get("display_name")) or _label(found.get("real_name")) or handle
    return handle, shown


class Mine:
    """Slack as the person sees it."""

    def __init__(self, transport: Transport, team: str, clock: Callable[[], datetime]) -> None:
        """Nothing is read and no token looked up until a call needs it."""
        self._transport = transport
        self._team = team
        self._clock = clock

    def _reader(self) -> _Reader:
        return _Reader(Web(self._transport.user_web()), self._team)

    def conversations(self, limit: int = 50, cursor: str = "") -> Conversations:
        """One page of the channels and direct messages the person is in."""
        reader = self._reader()
        params: dict[str, Any] = {"types": ALL_TYPES, "exclude_archived": "true", "limit": _bounded(limit)}
        if cursor:
            params["cursor"] = cursor
        page = reader.web.read("users.conversations", params)
        found = [c for item in objs(page.get("channels")) if (c := reader.conversation(item)) is not None]
        after = text_of(obj(page.get("response_metadata")).get("next_cursor")) or ""
        return Conversations(conversations=found, next_cursor=after)

    def read(  # noqa: PLR0913 - one page's bounds
        self, conversation: str, since: str = "", until: str = "", limit: int = 30, before: str = ""
    ) -> Messages:
        """Newest first: the top level of a conversation."""
        first, last = _span(since, until, self._clock())
        reader = self._reader()
        cid = reader.resolve(conversation)
        params: dict[str, Any] = {
            "channel": cid,
            "latest": thread_ts(before or None) or f"{last:.6f}",
            "limit": _bounded(limit),
        } | _from(first)
        page = reader.web.read("conversations.history", params)
        items = objs(page.get("messages"))
        found = [m for item in items if (m := reader.message(cid, item)) is not None]
        found.sort(key=lambda m: ts_key(m.id), reverse=True)
        stamps = [str(item["ts"]) for item in items if isinstance(item.get("ts"), str)]
        older = min(stamps, key=ts_key) if stamps and page.get("has_more") else ""
        return Messages(messages=found, before=older)

    def thread(  # noqa: PLR0913 - one page's bounds
        self, conversation: str, thread: str, since: str = "", until: str = "", limit: int = 30, before: str = ""
    ) -> Messages:
        """Newest first: a thread's first message and its replies."""
        first, last = _span(since, until, self._clock())
        parent = thread_ts(thread) or ""
        older_than = thread_ts(before or None)
        reader = self._reader()
        cid = reader.resolve(conversation)
        items: list[dict[str, Any]] = []
        cut = False
        for item in reader.web.pages("conversations.replies", {"channel": cid, "ts": parent}, "messages"):
            items.append(item)
            if len(items) >= MAX_THREAD:
                cut = True
                break
        inside = [
            item
            for item in items
            if isinstance(ts := item.get("ts"), str)
            and first <= float(ts) <= last
            and (older_than is None or ts_key(ts) < ts_key(older_than))
        ]
        inside.sort(key=lambda item: ts_key(str(item["ts"])), reverse=True)
        shown = inside[: _bounded(limit)]
        found = [m for item in shown if (m := reader.message(cid, item)) is not None]
        older = str(shown[-1]["ts"]) if len(inside) > len(shown) else ""
        result = Messages(messages=found, before=older)
        if cut:
            result.note = f"Only the first {MAX_THREAD} replies were read. {result.note}"
        return result

    def search(  # noqa: PLR0913 - a search's bounds
        self, query: str, conversation: str = "", since: str = "", until: str = "", limit: int = 20, page: int = 1
    ) -> Found:
        """Messages with the words in `query`, newest first; without search:read, the recent ones only."""
        if not query.strip():
            msg = "There is nothing to search for"
            raise HeinzelError(msg)
        now = self._clock()
        first, last = _span(since, until, now)
        reader = self._reader()
        cid = reader.resolve(conversation) if conversation.strip() else ""
        words = [query.strip()]
        if first:  # Slack's after: and before: leave the named day out, so ask a day wider and cut exactly below
            words.append(f"after:{datetime.fromtimestamp(first, UTC) - timedelta(days=2):%Y-%m-%d}")
        if until.strip():
            words.append(f"before:{datetime.fromtimestamp(last, UTC) + timedelta(days=2):%Y-%m-%d}")
        if cid:
            words.append(f"in:<#{cid}>")
        params: dict[str, Any] = {
            "query": " ".join(words),
            "sort": "timestamp",
            "sort_dir": "desc",
            "count": _bounded(limit),
            "page": max(1, page),
        }
        try:
            reply = obj(reader.web.read("search.messages", params).get("messages"))
        except RateLimited:
            raise
        except HeinzelError as error:
            if not any(code in str(error) for code in ("(missing_scope)", "(not_allowed_token_type)")):
                raise
            return self._scan(reader, query, cid, (first, last), _bounded(limit))
        found: list[SlackMessage] = []
        for match in objs(reply.get("matches")):
            channel = obj(match.get("channel"))
            where_id, ts = str(channel.get("id") or ""), match.get("ts")
            if not _ID.fullmatch(where_id) or not isinstance(ts, str) or not first <= float(ts) <= last:
                continue
            if cid and where_id != cid:  # what `in:` asks for is held here, not left to Slack
                continue
            if channel.get("is_im"):
                where = "direct message"
            else:
                where = _label(channel.get("name"))
                where = where if channel.get("is_mpim") else f"#{where}"
            message = reader.message(where_id, match, where)
            if message is None:
                continue
            link = text_of(match.get("permalink"))
            if link and reader.base and link.startswith(reader.base):
                message.link = link
            found.append(message)
        total = obj(reply.get("paging")).get("pages")
        return Found(messages=found, page=max(1, page), pages=total if isinstance(total, int) and total > 0 else 1)

    def _scan(self, reader: _Reader, query: str, cid: str, span: tuple[float, float], limit: int) -> Found:
        """Look for every word of `query` in the newest messages of a few conversations."""
        words = query.casefold().split()
        if cid:
            places = [(cid, "")]
        else:
            listing = {"types": ALL_TYPES, "exclude_archived": "true", "limit": SCANNED}
            items = objs(reader.web.read("users.conversations", listing).get("channels"))
            places = [(c.id, c.name) for item in items if (c := reader.conversation(item)) is not None]
        found: list[SlackMessage] = []
        looked, stopped = 0, ""
        for place, name in places:
            params: dict[str, Any] = {
                "channel": place,
                "latest": f"{span[1]:.6f}",
                "limit": SCAN_DEPTH,
            } | _from(span[0])
            try:
                items = objs(reader.web.read("conversations.history", params).get("messages"))
                found += [
                    m
                    for item in items
                    if all(word in str(item.get("text") or "").casefold() for word in words)
                    and (m := reader.message(place, item, name)) is not None
                ]
            except RateLimited as limited:
                stopped = f" Slack asked to wait {limited.retry_after:.0f} s, so the rest was not looked at."
                break
            looked += 1
        found.sort(key=lambda m: ts_key(m.id), reverse=True)
        note = (
            f"Slack's search is not allowed for this token (scope search:read), so only the newest {SCAN_DEPTH} "
            f"top-level messages of {looked} conversations were looked at; older ones and replies are missing."
            f"{stopped} {Found(messages=[]).note}"
        )
        return Found(messages=found[:limit], searched="recent messages only", note=note)

    def send(self, to: str, text: str, thread: str = "") -> Sent:
        """Post `text` as the person, to the conversation named `to`, with every mention made inert.

        Raises:
            HeinzelError: If `to` is an id rather than a name, or Slack refuses.
            SlackUnknown: If it may or may not have been sent; never retried.
        """
        if not text.strip():
            msg = "There is nothing to send"
            raise HeinzelError(msg)
        body = neutralise(text)
        if len(body) > MAX_TEXT:
            msg = f"The message is longer than Slack's {MAX_TEXT} characters; shorten it"
            raise HeinzelError(msg)
        name = to.strip()
        if not name.startswith(("#", "@", "mpdm-")):
            # The card the person presses shows these words: an id would not tell them who gets it.
            msg = "Name the conversation as `hz slack channels` shows it: #channel, @handle or a group's mpdm- name"
            raise HeinzelError(msg)
        parent = thread_ts(thread or None)
        reader = self._reader()
        cid = reader.resolve(name)
        params: dict[str, Any] = {
            "channel": cid, "text": body, "unfurl_links": False, "unfurl_media": False, "link_names": False,
        }  # fmt: skip
        if parent:
            params["thread_ts"] = parent
        reply = reader.web.write("chat.postMessage", params)
        ts = checked_ts(reply)
        if reply.get("channel") != cid:
            msg = "Slack acknowledged the message for another conversation; do not retry"
            raise SlackUnknown(msg)
        return Sent(
            conversation=cid, where=name, id=ts, thread=parent or "", link=url_of(reader.base, cid, ts, parent) or ""
        )


__all__ = ["MAX_LIMIT", "SCANNED", "SCAN_DEPTH", "Mine", "moment"]
