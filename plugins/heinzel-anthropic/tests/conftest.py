"""Every test runs with a made-up home and without this computer's keychain, sign-ins or variables."""

import json
import os
from pathlib import Path

import pytest
from heinzel import Config, Kernel, ModuleRecord, Settings
from heinzel.kernel import Origin, discover

import heinzel_anthropic._client  # noqa: F401 - loads the API's package here: it takes seconds, a test has five
from tests.fixtures.messages_api import MessagesApi, serving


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
    """What `ant auth login` leaves behind, made up, in the made-up home."""

    def make(name="default", token="made-up-token", *, ran_out=False):  # noqa: S107 - fictional
        folder = home / ".config" / "anthropic"
        config, secret = folder / "configs" / f"{name}.json", folder / "credentials" / f"{name}.json"
        for path in (config, secret):
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        renews = {"client_id": "made-up-client"} if ran_out else {}
        config.write_text(json.dumps({"version": "1.0", "authentication": {"type": "user_oauth", **renews}}))
        config.chmod(0o600)
        old = {"expires_at": 1, "refresh_token": "made-up-refresh"} if ran_out else {}
        secret.write_text(json.dumps({"type": "oauth_token", "access_token": token, **old}))
        secret.chmod(0o600)
        return Path(secret)

    return make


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
