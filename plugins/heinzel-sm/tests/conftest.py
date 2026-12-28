"""A fake sm that answers from the fictional fixtures, and a kernel with this plugin only."""

import json
import sys
from pathlib import Path

import pytest
from heinzel import Config, CurrentUser, Kernel, ModuleRecord, Settings
from heinzel.kernel import Origin, discover

sys.path.insert(0, str(Path(__file__).parent))  # the shared fakes, under --import-mode=importlib

from line_world import World
from sm_fakes import ANSWERS, FAKE_SM, FIXTURES

import heinzel_sm


@pytest.fixture
def fake_sm(tmp_path):
    """An executable fake `sm` program answering from the fixtures; it refuses any other command."""
    path = tmp_path / "sm"
    answers = json.dumps({" ".join(key): value for key, value in ANSWERS.items()})
    path.write_text(FAKE_SM.format(python=sys.executable, answers=answers, fixtures=str(FIXTURES)))
    path.chmod(0o755)
    return path


@pytest.fixture
def make_kernel():
    def make(*, builtins=False, config=None, **modules):
        config = config or Config.empty()
        records = discover(plugins=False)[0] if builtins else []
        records += [
            ModuleRecord(
                qualname=name.replace("__", "."),
                module=module,
                origin=Origin("heinzel-contract-fixture", "1.0.0", builtin=False),
            )
            for name, module in modules.items()
        ]
        return Kernel(config.settings(Settings, "hz"), records, config=config)

    return make


@pytest.fixture
def world():
    """The chats of a small hz, for the line."""
    return World()


@pytest.fixture
def line_kernel(make_kernel, world, tmp_path, monkeypatch):
    """That hz with this plugin, asked by its person."""
    monkeypatch.setenv("HZ_STATE_DIR", str(tmp_path / "state"))
    kernel = make_kernel(heinzel=world.module(), sm=heinzel_sm.module)
    with kernel.resolve(CurrentUser).local("cli"):
        yield kernel
