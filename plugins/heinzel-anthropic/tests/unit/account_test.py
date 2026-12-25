"""Which sign-in is used, what people read about it, and what never happens to it."""

import asyncio

import pytest
from heinzel import Credentials, HeinzelError, ModelUnavailableError
from heinzel.kernel import ScriptedPrompter
from heinzel.testing import MemoryBackend
from pydantic import ValidationError
from pydantic_ai import Agent

from heinzel_anthropic import API_KEY, AnthropicSettings, ClaudeApi, module, setup, signed_in
from heinzel_anthropic._account import profile_file
from heinzel_anthropic._words import NOT_SIGNED_IN
from tests.fixtures.messages_api import CREDITS_USED_UP, Refused

pytestmark = pytest.mark.unit


def ask(option):
    return asyncio.run(Agent(option.model("claude-opus-5-6")).run("Hello")).output


def test_nobody_signed_in_says_what_to_do_and_sends_nothing(option, api):
    assert option.summary == NOT_SIGNED_IN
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
    option.keep_key("sk-ant-made-up")
    assert kept.get("anthropic", "api-key") == "sk-ant-made-up"
    after = option.sign_in()
    assert (after["signed_in"], after["key"], after["needs"], after["fix"]) == (True, "kept", "", "")
    assert "sk-ant" not in repr(after)
    option.forget_key()
    assert option.sign_in()["signed_in"] is False


def test_the_setup_keeps_a_key_only_when_somebody_has_one(make_kernel, ant_profile):
    kernel = make_kernel(builtins=True, anthropic=module)
    kernel.bind(Credentials, Credentials(kept := MemoryBackend(), [("anthropic", API_KEY)]))
    credentials = kernel.resolve(Credentials)
    setup(ScriptedPrompter(["n"]), credentials)
    assert kept.get("anthropic", "api-key") is None
    setup(ScriptedPrompter(["y", " sk-ant-made-up "]), credentials)
    assert kept.get("anthropic", "api-key") == "sk-ant-made-up"
    setup(ScriptedPrompter([]), credentials)  # signed in: nothing to ask
    credentials.delete(API_KEY)
    ant_profile()
    setup(ScriptedPrompter([]), credentials)


def test_the_stored_key_comes_first_and_the_other_sign_in_is_named(option, api, stored_key, ant_profile):
    ant_profile()
    assert ask(option) == "OK"
    assert api.headers[0]["x-api-key"] == stored_key
    assert option.summary.startswith("Uses the API key from your keychain.")
    assert "is not used" in option.summary


def test_the_sign_in_of_ant_works_without_any_variable(option, api, ant_profile):
    """As in the daemon: only the home folder leads to it."""
    ant_profile()
    assert ask(option) == "OK"
    assert api.headers[0]["authorization"] == "Bearer made-up-token"
    assert "x-api-key" not in api.headers[0]
    assert option.summary == "Uses the sign-in of ant (default)."


@pytest.mark.parametrize("moved", [False, True])
def test_the_profile_is_looked_for_where_anthropics_package_looks(moved, monkeypatch, tmp_path):
    from anthropic.lib.credentials import CredentialsFile

    if moved:
        monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "elsewhere"))
    assert profile_file("work") == CredentialsFile("work").config_path


def test_another_profile_is_a_setting(option, api, ant_profile, monkeypatch):
    ant_profile("work")
    assert option.summary == NOT_SIGNED_IN
    monkeypatch.setenv("HZ_ANTHROPIC__PROFILE", "work")
    assert ask(option) == "OK"


@pytest.mark.parametrize("damage", ["gone", "refused", "unreadable"])
def test_an_ended_sign_in_says_how_to_sign_in_again(option, api, ant_profile, damage):
    secret = ant_profile(token="old" if damage == "refused" else "made-up-token")
    if damage == "gone":
        secret.unlink()
    if damage == "unreadable":
        secret.write_text("{")
    with pytest.raises(ModelUnavailableError, match="Sign in again with `ant auth login`") as caught:
        ask(option)
    assert str(secret) not in str(caught.value)


def test_a_token_that_ran_out_is_renewed_by_anthropics_package(option, api, ant_profile):
    secret = ant_profile(token="old", ran_out=True)
    assert ask(option) == "OK"
    assert [r["refresh_token"] for r in api.renewals] == ["made-up-refresh"]
    assert "made-up-next" in secret.read_text()
    assert secret.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize(("status", "said"), [(400, "ant auth login"), (503, "Try again in a minute")])
def test_a_renewal_that_fails_says_whether_to_sign_in_again(option, api, ant_profile, status, said):
    ant_profile(token="old", ran_out=True)
    api.renewal = status
    with pytest.raises(ModelUnavailableError, match=said):
        ask(option)
    assert api.requests == []


def test_no_network_is_not_an_ended_sign_in(option, api, ant_profile, monkeypatch):
    ant_profile(token="old", ran_out=True)
    monkeypatch.setenv("HZ_ANTHROPIC__BASE_URL", "http://127.0.0.1:9")  # nobody listens there
    with pytest.raises(ModelUnavailableError, match="Check the network"):
        ask(option)


def test_a_key_in_the_environment_is_named_and_not_used(option, api, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", api.key)
    assert option.summary.endswith("ANTHROPIC_API_KEY is set here and is not used.")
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


def test_doctor_shows_the_sign_in(api, stored_key, monkeypatch, make_kernel):
    from heinzel_anthropic import module

    credentials = make_kernel(builtins=True, anthropic=module).resolve(Credentials)
    assert [c.status.value for c in signed_in(credentials)] == ["up"]
    monkeypatch.delenv("HZ_CREDENTIAL_ANTHROPIC_API_KEY")
    (check,) = signed_in(credentials)
    assert check.status.value == "degraded"
    assert check.fix == "hz system credential set api-key --service anthropic"


def test_a_locked_keychain_is_said_and_never_raised_from_the_summary():
    class Locked:
        def get(self, _let):
            assert _let is API_KEY
            msg = "locked"
            raise HeinzelError(msg)

    assert "can't be read" in ClaudeApi(Locked(), AnthropicSettings).summary


@pytest.mark.parametrize(
    "address", ["https://api.anthropic.com.example.invalid", "http://10.0.0.7", "http://a@localhost"]
)
def test_a_key_goes_nowhere_else(address):
    with pytest.raises(ValidationError, match=r"use https://api\.anthropic\.com"):
        AnthropicSettings(base_url=address)
