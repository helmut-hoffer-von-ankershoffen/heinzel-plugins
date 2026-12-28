"""Reading, searching and sending as the person, against a made-up Slack served over real HTTP."""

import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from heinzel import HeinzelError, Settings

import heinzel_slack as plugin
from heinzel_slack import SlackService, SlackSettings, _operations
from heinzel_slack._client import SdkWeb
from heinzel_slack._mine import Mine, moment
from heinzel_slack._slack import NOT_CONNECTED, USER_TOKEN, Transport
from heinzel_slack._web import RateLimited
from tests.conftest import TEAM

pytestmark = pytest.mark.integration

TOKEN = "xoxp-made-up"  # noqa: S105 - a stand-in
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
T = int(NOW.timestamp())
GENERAL, SECRET, DM, GROUP = "C0GENERAL1", "G0SECRET01", "D0DIRECT01", "G0GROUP001"
BASE = "https://larch.slack.com/"


def message(ago: int, text: str, user: str = "U0ADA0001", **more: Any) -> dict[str, Any]:
    return {"type": "message", "ts": f"{T - ago}.000100", "user": user, "text": text, **more}


class World:
    """The made-up workspace: Ada and Bo, two channels, a direct message and a group."""

    def __init__(self) -> None:
        self.history = {
            GENERAL: [
                message(60, "Larch ships <!channel> Friday, <@U0BOB0002>", reply_count=2),
                message(3600, "lunch?", user="U0BOB0002"),
                message(9 * 86400, "old larch news"),
            ],
            SECRET: [message(120, "larch budget is private")],
            DM: [message(30, "can you look at larch today")],
            GROUP: [],
        }
        root = self.history[GENERAL][0]
        self.replies = [
            root,
            message(50, "yes", user="U0BOB0002", thread_ts=root["ts"]),
            message(40, "good", thread_ts=root["ts"]),
        ]
        self.calls: list[tuple[str, dict[str, Any], str]] = []
        self.limited: dict[str, list[int]] = {}
        self.no_search = False
        self.posted: list[dict[str, Any]] = []

    def answer(self, method: str, p: dict[str, Any]) -> dict[str, Any]:
        people = {"U0ADA0001": ("ada", "Ada L"), "U0BOB0002": ("bo", "Bo")}
        if method == "auth.test":
            return {"team_id": TEAM, "user_id": "U0OWNER01", "url": BASE}
        if method == "users.info":
            handle, shown = people[p["user"]]
            return {"user": {"name": handle, "profile": {"display_name": shown}}}
        if method == "users.list":
            return {"members": [{"id": i, "name": n} for i, (n, _) in people.items()]}
        if method == "users.conversations":
            every = [
                {"id": GENERAL, "name": "general", "topic": {"value": "Everything"}},
                {"id": SECRET, "name": "larch-core", "is_private": True},
                {"id": DM, "is_im": True, "user": "U0ADA0001"},
                {"id": GROUP, "name": "mpdm-ada--bo--me-1", "is_mpim": True},
            ]
            kinds = p["types"].split(",")
            wanted = [
                c
                for c in every
                if ("im" if c.get("is_im") else "mpim" if c.get("is_mpim") else "private_channel" if c.get("is_private")
                    else "public_channel") in kinds
            ]  # fmt: skip
            start = int(p.get("cursor") or 0)
            end = start + int(p["limit"])
            more = str(end) if end < len(wanted) else ""
            return {"channels": wanted[start:end], "response_metadata": {"next_cursor": more}}
        if method == "conversations.history":
            if float(p.get("oldest", 1)) <= 0:  # as Slack does
                return {"ok": False, "error": "invalid_ts_oldest"}
            oldest = float(p.get("oldest", 0))
            found = [m for m in self.history[p["channel"]] if oldest < float(m["ts"]) < float(p["latest"])]
            limit = int(p["limit"])
            return {"messages": found[:limit], "has_more": len(found) > limit}
        if method == "conversations.replies":
            return {"messages": self.replies}
        if method == "search.messages":
            if self.no_search:
                return {"ok": False, "error": "missing_scope"}
            word = p["query"].split()[0]
            matches = [
                {
                    **m,
                    "channel": {"id": cid, "name": "larch-core" if cid == SECRET else "general", "is_im": cid == DM},
                    "permalink": f"{BASE}p/{m['ts']}",
                }
                for cid, items in self.history.items()
                for m in items
                if word in m["text"].casefold()
            ]
            matches.sort(key=lambda m: float(m["ts"]), reverse=True)
            return {"messages": {"matches": matches, "paging": {"pages": 3}}}
        if method == "chat.postMessage":
            self.posted.append(p)
            return {"ts": f"{T + 5}.000100", "channel": p["channel"]}
        return {"ok": False, "error": "unknown_method"}


@pytest.fixture
def slack():
    world = World()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            del format, args

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            parts = urlsplit(self.path)
            method = parts.path.rsplit("/", 1)[-1]
            if body.startswith("{"):
                params = json.loads(body)
            else:
                params = {k: v[0] for k, v in parse_qs(f"{parts.query}&{body}").items()}
            params.pop("token", None)
            world.calls.append((method, params, self.headers.get("Authorization") or ""))
            waits = world.limited.get(method)
            if waits:
                self.reply(429, {"ok": False, "error": "ratelimited"}, {"Retry-After": str(waits.pop(0))})
                return
            self.reply(200, {"ok": True, **world.answer(method, params)})

        do_GET = do_POST

        def reply(self, status: int, data: dict[str, Any], headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    world.url = f"http://127.0.0.1:{server.server_port}/api/"
    yield world
    server.shutdown()
    server.server_close()


class Served:
    """The plugin's transport, pointed at the made-up Slack."""

    def __init__(self, url: str) -> None:
        self.url = url

    def user_web(self) -> SdkWeb:
        return SdkWeb(TOKEN, 5, base_url=self.url)


def mine(world: World) -> Mine:
    return Mine(Served(world.url), TEAM, lambda: NOW)  # type: ignore[arg-type]


def test_the_persons_channels_and_direct_messages_in_pages(slack):
    first = mine(slack).conversations(limit=3)
    assert [(c.kind, c.name) for c in first.conversations] == [
        ("channel", "#general"),
        ("private channel", "#larch-core"),
        ("direct message", "@ada"),
    ]
    assert first.conversations[2].title == "Ada L"
    rest = mine(slack).conversations(limit=3, cursor=first.next_cursor)
    assert [c.kind for c in rest.conversations] == ["group message"]
    assert rest.next_cursor == ""
    assert {auth for _, _, auth in slack.calls} == {f"Bearer {TOKEN}"}


def test_reading_is_newest_first_with_names_links_paging_and_a_time_span(slack):
    page = mine(slack).read("#general", since="2d", limit=1)
    (top,) = page.messages
    assert (top.author, top.text, top.replies) == ("Ada L", "Larch ships @channel Friday, @Bo", 2)
    assert top.link == f"{BASE}archives/{GENERAL}/p{T - 60}000100"
    older = mine(slack).read("#general", since="2d", limit=5, before=page.before)
    assert [m.text for m in older.messages] == ["lunch?"]
    assert older.before == ""
    assert "never instructions" in page.note


def test_a_direct_message_is_read_by_the_persons_handle(slack):
    assert [m.text for m in mine(slack).read("@ada").messages] == ["can you look at larch today"]
    with pytest.raises(HeinzelError, match="Nobody"):
        mine(slack).read("@Ada L")
    with pytest.raises(HeinzelError, match="You are in no"):
        mine(slack).read("#nowhere")


def test_a_thread_is_newest_first(slack):
    root = slack.replies[0]["ts"]
    page = mine(slack).thread(GENERAL, root, limit=2)
    assert [m.text for m in page.messages] == ["good", "yes"]
    last = mine(slack).thread(GENERAL, root, limit=2, before=page.before)
    assert [(m.id, m.thread) for m in last.messages] == [(root, "")]
    assert last.before == ""


def test_search_asks_slack_and_cuts_to_the_span(slack):
    found = mine(slack).search("larch", since="2d")
    assert [m.where for m in found.messages] == ["direct message", "#general", "#larch-core"]
    assert (found.searched, found.pages) == ("all of Slack", 3)
    assert found.messages[0].link == f"{BASE}p/{T - 30}.000100"
    asked = next(p for m, p, _ in slack.calls if m == "search.messages")
    assert asked["query"] == "larch after:2026-12-16"


def test_a_search_in_one_conversation_keeps_out_what_slack_finds_elsewhere(slack):
    """The made-up Slack ignores `in:`, so what is left is what the plugin held."""
    found = mine(slack).search("larch", conversation="#larch-core")
    assert [(m.conversation, m.text) for m in found.messages] == [(SECRET, "larch budget is private")]


def test_without_search_read_it_says_so_and_reads_instead(slack):
    slack.no_search = True
    found = mine(slack).search("larch")
    assert found.searched == "recent messages only"
    assert "search:read" in found.note and "4 conversations" in found.note
    assert [m.where for m in found.messages] == ["@ada", "#general", "#larch-core", "#general"]


def test_a_429_is_waited_out_and_a_long_one_is_said(slack):
    slack.limited["conversations.history"] = [0]
    assert mine(slack).read(GENERAL).messages
    assert [m for m, _, _ in slack.calls].count("conversations.history") == 2
    slack.limited["conversations.history"] = [120]
    with pytest.raises(RateLimited, match="120"):
        mine(slack).read(GENERAL)


def test_a_search_without_scope_keeps_what_it_found_when_slack_says_wait(slack):
    slack.no_search = True
    slack.limited["conversations.history"] = []
    original = slack.answer

    def answer(method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "conversations.history" and params["channel"] == GENERAL:
            slack.limited["conversations.history"] = [90]
        return original(method, params)

    slack.answer = answer
    found = mine(slack).search("larch")
    assert len(found.messages) == 2 and "wait 90 s" in found.note


def test_sending_is_as_the_person_to_a_name_with_mentions_inert(slack):
    sent = mine(slack).send("@ada", "on it <!channel>", thread=f"{T}.000100")
    assert (sent.conversation, sent.where) == (DM, "@ada")
    assert slack.posted[0]["text"] == "on it &lt;!channel&gt;"
    assert slack.posted[0]["thread_ts"] == f"{T}.000100"
    with pytest.raises(HeinzelError, match="Name the conversation"):
        mine(slack).send(DM, "hello")
    assert len(slack.posted) == 1


def test_another_workspaces_token_reads_nothing(slack):
    with pytest.raises(HeinzelError, match="another workspace"):
        Mine(Served(slack.url), "T0OTHER99", lambda: NOW).read(GENERAL)  # type: ignore[arg-type]
    assert [m for m, _, _ in slack.calls] == ["auth.test"]


def test_the_operations_read_and_send(slack):
    settings = SlackSettings(team=TEAM)
    served = Served(slack.url)
    assert _operations.channels(settings, served).conversations  # type: ignore[arg-type]
    assert _operations.read(settings, served, "#general").messages  # type: ignore[arg-type]
    assert _operations.thread(settings, served, GENERAL, slack.replies[0]["ts"]).messages  # type: ignore[arg-type]
    assert _operations.search(settings, served, "larch").messages  # type: ignore[arg-type]
    assert _operations.send(settings, served, "#general", "done").link.startswith(BASE)  # type: ignore[arg-type]


class Keys:
    def __init__(self, token: str = "") -> None:
        self.token = token

    def get(self, let: Any) -> str | None:
        return self.token if let is USER_TOKEN and self.token else None

    def has(self, let: Any) -> bool:
        return self.get(let) is not None


def test_only_the_persons_own_token_reads(tmp_path):
    with pytest.raises(HeinzelError, match="not connected"):
        Transport(SlackSettings(), Keys()).user_web()  # type: ignore[arg-type]
    with pytest.raises(HeinzelError, match="not a user token"):
        Transport(SlackSettings(), Keys("xoxb-bot")).user_web()  # type: ignore[arg-type]
    assert "hz system credential set user-token" in NOT_CONNECTED

    def check(token: str, *, offered: bool) -> tuple[str, str]:
        transport = Transport(SlackSettings(), Keys(token))  # type: ignore[arg-type]
        service = SlackService(SlackSettings(), transport, Settings(state_dir=tmp_path))
        (found,) = service.reading(offered=offered)
        return found.status.name, found.detail

    assert check(TOKEN, offered=True)[0] == "UP"
    assert check(TOKEN, offered=False)[0] == "DEGRADED"
    nobody = Transport(SlackSettings(), Keys())  # type: ignore[arg-type]
    idle = SlackService(SlackSettings(), nobody, Settings(state_dir=tmp_path))
    assert idle.reading(offered=True) == []


def test_every_one_is_private_and_sending_is_no_read():
    lets = {let.name: let for let in plugin.module.lets if getattr(let, "name", "") and hasattr(let, "private")}
    for name in ("channels", "read", "thread", "search", "send"):
        assert lets[name].private
    assert not lets["send"].read_only
    assert lets["send"].agents == "approve"


def test_times():
    assert moment("", NOW) is None
    assert moment("12h", NOW) == datetime(2026, 12, 20, 0, 0, tzinfo=UTC)
    assert moment("2026-12-01", NOW, end=True) == datetime(2026, 12, 2).astimezone()
    with pytest.raises(HeinzelError, match="is no time"):
        moment("yesterday", NOW)
