"""One source, whether the person opens Today or asks a Heinzel for the answer."""

import json

import anyio
import pytest
from fastapi.testclient import TestClient
from heinzel import CurrentUser
from heinzel.heads import api, mcp
from heinzel.heads.cli import build
from heinzel.kernel import OperationLet, chat_tools
from mcp import Client
from typer.testing import CliRunner

from heinzel_example import sample, status, today

pytestmark = pytest.mark.integration


def test_the_answer_to_everything_is_found_and_read_by_a_regular_heinzel(boot):
    kernel = boot()
    with kernel.resolve(CurrentUser).local("cli"):
        [start] = [
            op
            for record, op in kernel.lets(OperationLet)
            if (record.qualname, op.name) == ("system.runner.chat", "open")
        ]
        session = kernel.invoke(start).id
        [answer] = [tool for tool in chat_tools(kernel, session) if tool.name == "example_sample"]
        assert json.loads(answer.call({})) == sample()


def test_terminal_api_and_mcp_share_the_value_shown_in_the_footer_and_today(boot):
    kernel = boot()
    expected = sample()
    assert today(expected).value == str(expected)
    assert status(expected).text == f"Example: {expected}"
    cli = CliRunner().invoke(build(kernel), ["example", "sample", "--json"])
    assert cli.exit_code == 0, cli.output
    assert json.loads(cli.stdout) == expected
    with TestClient(api.build(kernel), base_url="http://localhost") as client:
        assert client.get("/example/sample").json() == expected

    async def read():
        async with Client(mcp.build(kernel)) as connected:
            [tool] = [item for item in (await connected.list_tools()).tools if item.name == "example_sample"]
            assert "answer to everything" in tool.description.lower()
            answer = await connected.call_tool(tool.name)
            assert not answer.is_error
            return json.loads(answer.content[0].text)

    assert anyio.run(read) == expected
