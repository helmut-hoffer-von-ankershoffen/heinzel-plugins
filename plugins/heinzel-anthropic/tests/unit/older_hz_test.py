"""An hz without limits in dollars gets no way to Claude, no place for a key and one sentence."""

import importlib
import sys

import pytest
from heinzel import AccessStatus, Credentials, HeinzelError
from heinzel.kernel import ScriptedPrompter

pytestmark = pytest.mark.unit

SENTENCE = "This needs hz 0.9.99 or newer."


@pytest.fixture
def plugin(monkeypatch):
    """The plugin as an hz without limits loads it."""
    monkeypatch.delitem(AccessStatus.model_fields, "limits")
    for name in [name for name in sys.modules if name.partition(".")[0] == "heinzel_anthropic"]:
        monkeypatch.delitem(sys.modules, name)
    return importlib.import_module("heinzel_anthropic")


def test_an_older_hz_gets_no_way_and_no_place_for_a_key(plugin, make_kernel, api):
    kernel = make_kernel(builtins=True, anthropic=plugin.module)
    assert not kernel.offers_ai_models(plugin.NAME)
    with pytest.raises(HeinzelError):
        kernel.resolve(Credentials).set(plugin.API_KEY, "sk-ant-made-up")


def test_an_older_hz_sends_nothing_even_with_a_key_there(plugin, make_kernel, api, stored_key):
    credentials = make_kernel(builtins=True, anthropic=plugin.module).resolve(Credentials)
    option = plugin.ClaudeApi(credentials)
    for act in (lambda: option.model("claude-haiku-5-5"), lambda: option.keep_key("sk-ant-made-up")):
        with pytest.raises(HeinzelError):
            act()
    assert option.test("claude-haiku-5-5").ok is False
    assert api.requests == []


def test_an_older_hz_says_what_it_needs_and_asks_for_no_key(plugin, make_kernel, api, stored_key):
    credentials = make_kernel(builtins=True, anthropic=plugin.module).resolve(Credentials)
    (check,) = plugin.key_there(credentials)
    assert (check.status.value, check.detail, check.fix) == ("degraded", SENTENCE, "hz system update")
    plugin.setup(prompter := ScriptedPrompter([]), credentials)  # it asks nothing
    assert prompter.transcript == [SENTENCE]


def test_an_hz_with_limits_gets_the_way(make_kernel):
    from heinzel_anthropic import NAME, module

    assert make_kernel(builtins=True, anthropic=module).offers_ai_models(NAME)
