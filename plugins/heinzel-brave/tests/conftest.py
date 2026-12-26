"""Every test runs with a made-up home, without this computer's keychain or variables, and never reaches Brave."""

import http.client
import os

import pytest
from heinzel import Config, Kernel, ModuleRecord, Settings
from heinzel.kernel import Origin, discover

from heinzel_brave import _client, module
from tests.fixtures.brave_api import KEY, BraveApi, serving


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith(("HZ_", "BRAVE_")) or name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HZ_SYSTEM_CREDENTIAL__BACKEND", "environment")
    for name in ("CONFIG_HOME", "DATA_DIR", "CACHE_DIR", "STATE_DIR", "LOG_DIR"):
        monkeypatch.setenv(f"HZ_{name}", str(tmp_path / name.lower()))
    monkeypatch.chdir(tmp_path)
    return home


@pytest.fixture(autouse=True)
def api(monkeypatch):
    """A made-up Brave on this computer; the plugin's own seam leads there, no setting and no variable does."""
    monkeypatch.setattr(_client.time, "sleep", lambda _seconds: None)
    with serving(BraveApi()) as running:
        monkeypatch.setattr(
            _client, "connection", lambda: http.client.HTTPConnection("127.0.0.1", running.port, timeout=2)
        )
        yield running


@pytest.fixture
def stored_key(monkeypatch):
    monkeypatch.setenv("HZ_CREDENTIAL_BRAVE_API_KEY", KEY)
    return KEY


@pytest.fixture
def make_kernel():
    def make():
        config = Config.load()
        records = discover(plugins=False)[0]
        records.append(
            ModuleRecord(qualname="brave", module=module, origin=Origin("heinzel-brave", "0.1.0", builtin=False))
        )
        return Kernel(config.settings(Settings, "hz"), records, config=config)

    return make
