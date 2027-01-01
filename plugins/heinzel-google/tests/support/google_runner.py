"""Runs `google_world.py` in the place of gws: what a test writes stays there and can be looked at."""

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

from heinzel_google._gws import Gws, Process

WORLD = Path(__file__).with_name("google_world.py")
MONDAY = date(2027, 1, 4)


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
