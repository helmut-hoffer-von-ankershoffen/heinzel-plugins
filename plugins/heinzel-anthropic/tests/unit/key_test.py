"""Where the key comes from, what people read about it, and what never happens to it."""

import asyncio

import pytest
from heinzel import Credentials, HeinzelError, ModelUnavailableError
from heinzel.kernel import ScriptedPrompter
from heinzel.testing import MemoryBackend
from pydantic import ValidationError
from pydantic_ai import Agent

from heinzel_anthropic import API_KEY, AnthropicSettings, ClaudeApi, key_there, module, setup
from heinzel_anthropic._words import NOT_SIGNED_IN, USES_KEY
from tests.fixtures.messages_api import CREDITS_USED_UP, Refused

pytestmark = pytest.mark.unit


def ask(option):
    return asyncio.run(Agent(option.model("claude-opus-5-6")).run("Hello")).output


def test_without_a_key_it_says_what_to_do_and_sends_nothing(option, api):
    assert option.summary.startswith(NOT_SIGNED_IN)
    assert len(option.summary) <= 200
    assert [offer.available for offer in option.models()] == [True] * 3
    with pytest.raises(ModelUnavailableError, match="Add an API key in Settings"):
        option.model("claude-opus-5-6")
    tested = option.test("claude-opus-5-6")
    assert (tested.ok, tested.skipped, tested.detail) == (False, True, NOT_SIGNED_IN)
    assert api.requests == []


def test_settings_shows_the_sign_in_and_takes_the_key(make_kernel, tmp_path):
    kernel = make_kernel(builtins=True, anthropic=module)
    kernel.bind(Credentials, Credentials(kept := MemoryBackend(), [("anthropic", API_KEY)]))
    option = ClaudeApi(kernel.resolve(Credentials))
    before = option.sign_in()
    assert (before["signed_in"], before["key"], before["needs"]) == (False, "missing", "Add an API key")
    option.keep_key(" sk-ant-\nmade-up\n")  # copied from a page, with a break in it
    assert kept.get("anthropic", "api-key") == "sk-ant-made-up"
    assert option.sign_in() == {"signed_in": True, "says": USES_KEY, "key": "kept"}
    option.forget_key()
    assert option.sign_in()["signed_in"] is False


def test_the_setup_keeps_a_key_only_when_somebody_has_one(make_kernel):
    kernel = make_kernel(builtins=True, anthropic=module)
    kernel.bind(Credentials, Credentials(kept := MemoryBackend(), [("anthropic", API_KEY)]))
    credentials = kernel.resolve(Credentials)
    setup(ScriptedPrompter(["n"]), credentials)
    assert kept.get("anthropic", "api-key") is None
    setup(ScriptedPrompter(["y", " sk-ant-made-up "]), credentials)
    assert kept.get("anthropic", "api-key") == "sk-ant-made-up"
    setup(ScriptedPrompter([]), credentials)  # there is one: nothing to ask


def test_the_sign_in_of_anthropics_own_program_is_never_used(option, api, ant_profile, home, monkeypatch):
    """Whoever takes the key away stops the spending: no other account may pay instead."""
    before = {file: file.stat().st_atime_ns for file in (home / ".config").rglob("*.json")}
    assert len(before) == 2
    assert option.sign_in()["signed_in"] is False
    with pytest.raises(ModelUnavailableError, match="Add an API key in Settings"):
        ask(option)
    assert api.requests == []
    monkeypatch.setenv("HZ_CREDENTIAL_ANTHROPIC_API_KEY", api.key)
    assert ask(option) == "OK"
    assert api.headers[0]["x-api-key"] == api.key
    assert "authorization" not in api.headers[0]
    assert {file: file.stat().st_atime_ns for file in before} == before  # nobody opened them


def test_a_key_in_the_environment_is_named_and_not_used(option, api, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", api.key)
    assert option.summary.endswith("ANTHROPIC_API_KEY is set here and not used.")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "made-up")
    assert option.summary.endswith("ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN are set here and not used.")
    assert api.key not in option.summary
    with pytest.raises(ModelUnavailableError):
        ask(option)


def test_the_test_says_ok_or_why_and_marks_no_model_for_the_account(option, api, stored_key):
    good = option.test("claude-haiku-5-5")
    assert (good.ok, good.detail, good.model, good.output_tokens) == (True, "OK", "claude-haiku-5-5", 7)
    assert api.requests[0]["max_tokens"] <= 64

    def script(_body, _number):
        raise Refused(400, "invalid_request_error", CREDITS_USED_UP)

    api.script = script
    poor = option.test("claude-haiku-5-5")
    assert (poor.ok, poor.skipped) == (False, True)
    assert "credits are used up" in poor.detail


def test_doctor_calls_a_missing_key_no_fault(api, stored_key, monkeypatch, make_kernel):
    from heinzel_anthropic import module

    credentials = make_kernel(builtins=True, anthropic=module).resolve(Credentials)
    assert [(c.status.value, c.detail) for c in key_there(credentials)] == [("up", USES_KEY)]
    monkeypatch.delenv("HZ_CREDENTIAL_ANTHROPIC_API_KEY")
    (check,) = key_there(credentials)
    assert (check.status.value, check.fix) == ("up", "")
    assert check.detail.startswith("No key yet.")


def test_a_locked_keychain_is_said_and_never_raised_from_the_summary():
    class Locked:
        def get(self, _let):
            assert _let is API_KEY
            msg = "locked"
            raise HeinzelError(msg)

    assert "can't be read" in ClaudeApi(Locked(), AnthropicSettings).summary


def test_who_gets_the_texts_and_the_key_is_said(option, api):
    """On another address, for a test, whatever listens there gets both."""
    assert api.url in option.summary
    assert "not to Anthropic" in option.summary
    assert option.goes_to == f"{api.url} on this computer"
    assert ClaudeApi(Credentials(MemoryBackend(), []), AnthropicSettings).goes_to == "Anthropic"


@pytest.mark.parametrize(
    "address", ["https://api.anthropic.com.example.invalid", "http://10.0.0.7", "http://a@localhost"]
)
def test_a_key_goes_nowhere_else(address):
    with pytest.raises(ValidationError, match=r"use https://api\.anthropic\.com"):
        AnthropicSettings(base_url=address)
