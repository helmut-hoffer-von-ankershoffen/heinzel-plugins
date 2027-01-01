"""Runs `google_world.py` in the place of gws: what a test writes stays there and can be looked at."""

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import heinzel
import pytest

from heinzel_google._gws import Gws, Process

WORLD = Path(__file__).with_name("google_world.py")
MONDAY = date(2027, 1, 4)


# The fake provider should exercise exactly what this Core can support.
HAS_FILES = hasattr(heinzel, "Files")
CAN_WRITE = (
    HAS_FILES
    and "full_fidelity" in heinzel.FileContent.model_fields
    and "all_children_visible" in heinzel.StoredFile.model_fields
    and "sheet_id" in heinzel.FileChange.model_fields
)
# When this SDK predates Files, adapter-only tests supply the writable result models locally.
ADAPTER_WRITES = not HAS_FILES or CAN_WRITE
needs_file_writes = pytest.mark.skipif(not ADAPTER_WRITES, reason="Core lacks the safe Files write and Undo contract")


class World(Gws):
    """The program runner, with the stand-in in the place of gws."""

    def __init__(self, folder: Path) -> None:
        self.directory = folder
        self.runs: list[list[str]] = []
        subprocess.run([sys.executable, WORLD, "--seed", folder, f"{MONDAY}"], check=True)

    def run(self, executable, arguments, timeout):
        self.runs.append(list(arguments))
        done = subprocess.run(
            [sys.executable, WORLD, *arguments],
            capture_output=True,
            env={**os.environ, "GOOGLE_WORKSPACE_CLI_CONFIG_DIR": str(self.directory)},
            check=False,
        )
        return Process(done.returncode, done.stdout, done.stderr)

    @property
    def state(self) -> dict:
        return json.loads((self.directory / "world.json").read_text())

    def fault(self, name: str | None) -> None:
        (self.directory / "world.json").write_text(json.dumps(self.state | {"fault": name}))

    def edit(self, kind: str, name: str, **more: object) -> None:
        """Change one of its `events` or `files`, as somebody else would."""
        state = self.state
        state[kind][name] |= more
        (self.directory / "world.json").write_text(json.dumps(state))
