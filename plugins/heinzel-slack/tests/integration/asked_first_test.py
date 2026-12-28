"""Who gets these operations from hz, and after what: a connected program none, the person's Heinzel after their yes."""

import json

import anyio
import pytest
from heinzel import Config, CurrentUser, Kernel, ModuleRecord, Settings
from heinzel.heads import mcp as heads
from heinzel.kernel import ChatToolError, OperationLet, Origin, chat_tools, discover
from mcp import Client

import heinzel_slack as plugin
from heinzel_slack import _operations
from heinzel_slack._slack import Transport

pytestmark = pytest.mark.integration

READS = {"slack_channels", "slack_read", "slack_thread", "slack_search"}
OPENS = ("system.runner.chat", "open")
CARD = {"to": "#general", "text": "On it"}


class Larch:
    """A made-up Slack, and the methods it was asked for."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def call(self, method, params, *, write):
        self.calls.append(method)
        return {
            "auth.test": {"team_id": "T0TEAM001", "url": "https://larch.slack.com/"},
            "users.conversations": {"channels": [{"id": "C0GENERAL1", "name": "general"}]},
            "users.info": {"user": {"name": "ada"}},
            "conversations.history": {
                "messages": [{"ts": "1766224800.000100", "user": "U0ADA0001", "text": "Larch ships on Friday"}]
            },
            "chat.postMessage": {"ts": "1766224801.000100", "channel": params.get("channel")},
        }[method]


@pytest.fixture
def larch(monkeypatch) -> Larch:
    found = Larch()
    monkeypatch.setattr(Transport, "user_web", lambda self: found)
    return found


@pytest.fixture
def kernel(larch):
    origin = Origin("heinzel-contract-fixture", "1.0.0", builtin=False)
    records = [*discover(plugins=False)[0], ModuleRecord(qualname="slack", module=plugin.module, origin=origin)]
    config = Config.empty()
    return Kernel(config.settings(Settings, "hz"), records, config=config)


def test_a_connected_program_reads_nothing_and_posts_nothing(kernel, larch):
    async def scenario():
        async with Client(heads.build(kernel, transport="stdio")) as program:
            names = {tool.name for tool in (await program.list_tools()).tools}
            read = await program.call_tool("slack_read", {"conversation": "#general"})
            return names, read, await program.call_tool("slack_send", CARD)

    names, read, sent = anyio.run(scenario)
    assert "slack_info" in names, "the plugin is there"
    assert not READS & names
    assert read.is_error and sent.is_error
    assert "hz slack send" in sent.content[0].text, "it names the command that is the person's"
    assert larch.calls == []


class Rights:
    """What the person's Heinzel may read in one turn, as Core asks it: nothing until `yes`."""

    def __init__(self) -> None:
        self.yes = False
        self.asked: list[str] = []

    def refusal(self, kind):
        self.asked.append(kind)
        return None if self.yes else "Not read: the person is asked"

    def holds(self, kind):
        return self.yes

    def note_read(self, what):
        del what

    def keeps_in(self):
        return False

    def note_kept_in(self):
        raise AssertionError("somebody watches this turn")


def test_the_persons_heinzel_asks_before_it_reads_and_a_message_waits_on_a_card(kernel, larch):
    """A Core that does not know the kind offers a Heinzel none of the five."""
    rights = Rights()
    with kernel.resolve(CurrentUser).local("cli"):
        [opens] = [let for record, let in kernel.lets(OperationLet) if (record.qualname, let.name) == OPENS]
        session = kernel.invoke(opens).id
        if _operations.refused_kind:
            offered = {tool.name for tool in chat_tools(kernel, session, "all", attended=True)}
            assert not {name for name in offered if name in READS | {"slack_send"}}
            return
        tools = {tool.name: tool for tool in chat_tools(kernel, session, attended=True, rights=rights)}
        assert READS | {"slack_send"} <= set(tools)
        for name, arguments in (
            ("slack_channels", {}),
            ("slack_read", {"conversation": "#general"}),
            ("slack_thread", {"conversation": "#general", "ts": "1766224800.000100"}),
            ("slack_search", {"query": "larch"}),
        ):
            with pytest.raises(ChatToolError, match="Not read"):
                tools[name].call(arguments)
        assert (larch.calls, set(rights.asked)) == ([], {"messages"})
        rights.yes = True
        assert "Larch ships on Friday" in json.dumps(tools["slack_read"].call({"conversation": "#general"}))
        assert tools["slack_send"].call(CARD).startswith("Not run")
        assert "chat.postMessage" not in larch.calls


def _let(name: str):
    [found] = [let for let in plugin.module.lets if getattr(let, "name", "") == name and isinstance(let, OperationLet)]
    return found


def test_each_says_what_it_is():
    for name in ("channels", "read", "thread", "search"):
        assert _let(name).read_only and _let(name).private
        assert _let(name).heads == {"cli", "web", "heinzel-turn"}
    assert (_let("send").agents, _let("send").heads) == ("approve", None)
    known = [getattr(_let(name), "data", None) for name in ("channels", "read", "thread", "search", "send")]
    assert known == ([None] * 5 if _operations.refused_kind else ["messages"] * 5)
