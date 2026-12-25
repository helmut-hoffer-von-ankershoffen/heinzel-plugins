"""Every test runs with a made-up home and without this computer's keychain, sign-ins or variables."""

import json
import os

import pytest
from heinzel import AccessStatus, Config, Kernel, ModuleRecord, Settings
from heinzel.kernel import Origin, discover
from pydantic.fields import FieldInfo

from tests.fixtures.messages_api import MessagesApi, serving

# The newest released hz has no limits yet, and the plugin offers it nothing (`older_hz_test.py`). The other tests are
# about what an hz with limits gets.
AccessStatus.model_fields.setdefault("limits", FieldInfo(default=False))

import heinzel_anthropic._client  # noqa: E402, F401 - loads the API's package here: it takes seconds, a test has five


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith(("HZ_", "ANTHROPIC_", "CLAUDE")):
            monkeypatch.delenv(name)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HZ_SYSTEM_CREDENTIAL__BACKEND", "environment")
    for name in ("CONFIG_HOME", "DATA_DIR", "CACHE_DIR", "STATE_DIR", "LOG_DIR"):
        monkeypatch.setenv(f"HZ_{name}", str(tmp_path / name.lower()))
    monkeypatch.chdir(tmp_path)
    return home


@pytest.fixture
def api(monkeypatch):
    with serving(MessagesApi()) as running:
        monkeypatch.setenv("HZ_ANTHROPIC__BASE_URL", running.url)
        yield running


@pytest.fixture
def stored_key(api, monkeypatch):
    monkeypatch.setenv("HZ_CREDENTIAL_ANTHROPIC_API_KEY", api.key)
    return api.key


@pytest.fixture
def ant_profile(home):
    """What Anthropic's own program `ant` leaves behind when somebody signs in to it, made up, in the made-up home."""
    folder = home / ".config" / "anthropic"
    told = {
        "configs": {"version": "1.0", "authentication": {"type": "user_oauth"}},
        "credentials": {"type": "oauth_token", "access_token": "made-up-token"},
    }
    for part, content in told.items():
        file = folder / part / "default.json"
        file.parent.mkdir(parents=True, mode=0o700)
        file.write_text(json.dumps(content))
        file.chmod(0o600)


@pytest.fixture
def make_kernel():
    def make(*, builtins=False, **modules):
        config = Config.load()
        records = discover(plugins=False)[0] if builtins else []
        records += [
            ModuleRecord(qualname=name, module=module, origin=Origin("heinzel-anthropic", "0.1.0", builtin=False))
            for name, module in modules.items()
        ]
        return Kernel(config.settings(Settings, "hz"), records, config=config)

    return make


@pytest.fixture
def option(make_kernel):
    """The option "Claude API" as hz builds it."""
    from heinzel_anthropic import NAME, module

    return make_kernel(builtins=True, anthropic=module).ai_models(NAME).adapter
