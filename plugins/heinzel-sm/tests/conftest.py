"""A fake sm that answers from the fictional fixtures, and a kernel with this plugin only."""

import json
import sys
from pathlib import Path

import pytest
from heinzel import Config, Kernel, ModuleRecord, Settings
from heinzel.kernel import Origin, discover

sys.path.insert(0, str(Path(__file__).parent))  # the shared fakes, under --import-mode=importlib

from sm_fakes import ANSWERS, FAKE_SM, FIXTURES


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
