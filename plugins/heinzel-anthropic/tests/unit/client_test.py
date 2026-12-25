"""What goes to the Claude API and what comes back, against a server as strict as the real one."""

import asyncio

import pytest
from heinzel import ModelUnavailableError
from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelAPIError, ModelConnectionError, ModelHTTPError, ModelRateLimitError
from pydantic_ai.messages import ModelResponse, ThinkingPart

from heinzel_anthropic import _client
from tests.fixtures.messages_api import CREDITS_USED_UP, Refused, call, say

pytestmark = pytest.mark.unit

MODELS = ["claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"]
ENGINE = {
    "max_tokens": 16384,
    "anthropic_thinking": {"type": "adaptive"},
    "anthropic_effort": "medium",
    "anthropic_cache_instructions": True,
    "anthropic_cache_tool_definitions": True,
}
"""What hz's engine sets on each request (`effort_settings`)."""


class Reply(BaseModel):
    report: str


def refuse(status, kind, message):
    def script(_body, _number):
        raise Refused(status, kind, message)

    return script


def run(  # noqa: PLR0913 - one turn's choices
    option, model="claude-opus-5-6", output=str, *, history=None, tools=(), stream=False
):
    agent = Agent(option.model(model), output_type=output, instructions="Be brief.", tools=tools)

    async def streamed():
        async with agent.iter("Hello", message_history=history, model_settings=ENGINE) as turn:
            async for node in turn:
                if Agent.is_model_request_node(node):
                    async with node.stream(turn.ctx) as events:
                        async for _ in events:
                            pass
            return turn.result

    if stream:
        return asyncio.run(streamed())
    return asyncio.run(agent.run("Hello", message_history=history, model_settings=ENGINE))


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("model", MODELS)
def test_a_tool_and_a_typed_answer_are_accepted(option, api, stored_key, model, stream):
    api.script = lambda _body, number: call("look", {}) if number == 1 else say('{"report": "done"}')

    def look() -> str:
        """Look."""
        return "seen"

    result = run(option, model, Reply, tools=[look], stream=stream)
    assert result.output == Reply(report="done")
    assert api.refusals == []
    first, second = api.requests
    assert first["model"] == model
    assert first["thinking"] == {"type": "adaptive"}
    assert first["output_config"]["effort"] == "medium"
    assert first["output_config"]["format"]["type"] == "json_schema"  # no tool is forced for a typed answer
    assert first.get("tool_choice", {"type": "auto"})["type"] == "auto"
    assert not {"temperature", "top_p", "top_k"} & first.keys()
    assert [b["type"] for b in second["messages"][1]["content"]] == ["thinking", "tool_use"]
    assert {h["x-api-key"] for h in api.headers} == {stored_key}


def test_caching_is_asked_for_and_shows_in_the_usage(option, api, stored_key):
    assert run(option).usage.cache_write_tokens == 900
    again = run(option)
    assert again.usage.cache_read_tokens == 900
    assert any("cache_control" in block for block in api.requests[0]["system"])


@pytest.mark.parametrize("model", ["claude-sonnet-5-6", "claude-opus-5-6"])
@pytest.mark.filterwarnings("ignore:.*rejected a replayed thinking block")
def test_a_shortened_conversation_goes_on_without_its_old_thinking(option, api, stored_key, model):
    """hz drops the oldest turns of a long conversation (`capped`), which every later thinking block notices."""
    first = run(option, model)
    second = run(option, model, history=first.all_messages())
    assert api.refusals == []
    shortened = second.all_messages()[2:]
    assert any(isinstance(p, ThinkingPart) for m in shortened if isinstance(m, ModelResponse) for p in m.parts)
    third = run(option, model, history=shortened)
    assert third.output == "OK"
    assert len(api.refusals) == 1
    run(option, model, history=third.all_messages())
    assert len(api.refusals) == 1  # the drop is remembered with the conversation: no second refusal


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    ("stop", "said"), [("refusal", "Claude declined this request"), ("schema_enforcement_failed", "broke off")]
)
def test_an_answer_that_is_none_never_counts(  # noqa: PLR0913, PLR0917 - fixtures and cases
    option, api, stored_key, stop, said, stream
):
    ran = []

    def note() -> str:
        """Note."""
        ran.append(1)
        return "noted"

    for script in (lambda _b, _n: say("Half an ans", stop=stop), lambda _b, _n: call("note", {}, stop=stop)):
        api.script = script
        with pytest.raises(ModelUnavailableError, match=said) as caught:
            run(option, tools=[note], stream=stream)
        assert caught.value.response.usage.output_tokens == 7  # it was paid for, so hz can count it
    assert ran == []


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    ("status", "kind", "message", "said"),
    [
        (400, "invalid_request_error", CREDITS_USED_UP, "credits are used up"),
        (402, "billing_error", "Payment required", "credits are used up"),
        (401, "authentication_error", "invalid x-api-key", "refused the API key"),
        (403, "permission_error", "Not for you", "may not use this model"),
        (429, "rate_limit_error", "slow down", "Try again in a minute"),
        (529, "overloaded_error", "Overloaded", "Try again in a minute"),
    ],
)
def test_a_failure_says_what_to_do_and_nothing_of_the_api(  # noqa: PLR0913, PLR0917 - fixtures and cases
    option, api, stored_key, status, kind, message, said, stream
):
    api.script = refuse(status, kind, message)
    with pytest.raises(ModelUnavailableError, match=said) as caught:
        run(option, stream=stream)
    assert message not in str(caught.value)
    assert stored_key not in repr(caught.value)


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("status", [429, 500, 529])
def test_a_refused_request_is_sent_again_and_answered(option, api, stored_key, status, stream):
    def script(body, number):
        return refuse(status, "overloaded_error", "Overloaded")(body, number) if number < 3 else say("OK")

    api.script = script
    assert run(option, stream=stream).output == "OK"
    assert len(api.requests) == 3


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("status", [408, 504])
def test_a_request_claude_worked_on_is_not_sent_again(option, api, stored_key, status, stream):
    """It may have been billed: hz has to hear of it, and to ask its limits before it asks once more."""
    api.script = refuse(status, "timeout_error", "Too long")
    with pytest.raises(ModelAPIError):
        run(option, stream=stream)
    assert len(api.requests) == 1


@pytest.mark.parametrize(("phase", "times"), [("pool", 3), ("connect", 3), ("write", 1), ("read", 1), (None, 1)])
def test_only_a_request_that_never_left_is_sent_again(monkeypatch, phase, times):
    monkeypatch.setattr(_client, "PAUSES", (0, 0))
    sent, broken = [], ModelConnectionError("m", "broken", phase=phase)

    async def send():
        sent.append(1)
        raise broken

    with pytest.raises(ModelConnectionError):
        asyncio.run(_client._asked(send))
    assert len(sent) == times


def test_a_long_wait_is_the_persons_to_decide():
    busy = ModelRateLimitError("m", "later", retry_after=60)
    assert _client._pause(busy, 0.5) is None
    assert _client._pause(ModelHTTPError(429, "m", retry_after=3), 0.5) == 3
    assert _client._pause(ModelHTTPError(429, "m", headers={"x-should-retry": "false"}), 0.5) is None
    assert _client._pause(ModelHTTPError(529, "m", in_stream=True), 0.5) is None


def test_headers_meant_for_another_program_stay_out(option, api, stored_key, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "X-Gateway: secret\nAuthorization: Bearer other\nx-api-key: other")
    assert run(option).output == "OK"
    sent = api.headers[0]
    assert "x-gateway" not in sent
    assert "authorization" not in sent
    assert sent["x-api-key"] == stored_key
