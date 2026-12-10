"""Snapshots: sm's answers written to files by a producer on the Mac that drives Heinzel, read by every Mac.

The producer (`hz sm snapshot`, run about once a minute by a launchd agent in the person's session, where gh can read
the keychain) runs the read-only commands and writes each answer atomically to `<dir>/<command>.json`:
`{format, generated_at, command, exit_code, data | error, problem}`. The plugin reads those files on that Mac, or with
`sm.remote` over `ssh -o BatchMode=yes HOST cat FILE`, so no Mac that only reads needs gh, and sm's 40 to 100 s
answers never hold up a card. A bead write asks for a fresh round by touching `<dir>/refresh`.
"""

import json
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from heinzel_sm._models import Problem, SmSettings

FORMAT = 1
REFRESH = "refresh"
"""Touched after a bead write; the agent watches it and runs a round at once."""
LABEL = "app.heinzel.sm.snapshots"
"""The launchd label of the producer agent."""
INTERVAL_SECONDS = 60
SSH_TIMEOUT_SECONDS = 20
SSH_FAILED = 255

type Runner = Callable[..., subprocess.CompletedProcess[str]]
type Clock = Callable[[], datetime]


def file_name(args: Sequence[str]) -> str:
    """The snapshot file of a command, e.g. `status --runners` -> `status-runners.json`."""
    return re.sub(r"[^a-z0-9.]+", "-", " ".join(args).lower()).strip("-") + ".json"


def directory(settings: SmSettings) -> Path:
    """This Mac's snapshot folder."""
    return Path(settings.snapshot_dir).expanduser()


def remote_path(settings: SmSettings, name: str) -> str:
    """The file on `sm.remote`: a `~/` folder becomes a path from the home folder, where ssh starts."""
    folder = settings.snapshot_dir
    folder = folder.removeprefix("~/")
    return f"{folder.rstrip('/')}/{name}"


def save(folder: Path, args: Sequence[str], data: dict[str, Any] | None, problem: Problem | None, at: datetime) -> Path:
    """Write one answer atomically: a reader sees the old file or the new one, never half of one."""
    folder.mkdir(parents=True, exist_ok=True)
    document = {
        "format": FORMAT,
        "generated_at": at.astimezone(UTC).isoformat(),
        "command": shlex.join(["sm", "--format", "json", *args]),
        "exit_code": 0 if problem is None else 1,
        **({"data": data} if problem is None else {"error": problem.message, "problem": problem.model_dump()}),
    }
    target = folder / file_name(args)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".", suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        json.dump(document, stream)
    Path(temporary).replace(target)
    return target


def ssh(settings: SmSettings, *words: str) -> list[str]:
    """`ssh -o BatchMode=yes HOST WORDS`: never a password prompt; each word quoted for the other shell."""
    program = shutil.which("ssh") or "/usr/bin/ssh"
    return [
        program, "-o", "BatchMode=yes", "-o", f"ConnectTimeout={SSH_TIMEOUT_SECONDS // 2}", "-T", "--",
        str(settings.remote), shlex.join(words),
    ]  # fmt: skip


def none_yet(settings: SmSettings) -> Problem:
    """No snapshot of a command: the producer is not running on the Mac that should run it."""
    where = settings.remote or "this Mac"
    return Problem(
        kind="no-snapshot",
        message=f"No sm snapshot on {where} yet.",
        fix=f"Start the producer on {where}: `hz sm producer-install`.",
    )


class Snapshots:
    """Reads snapshot files here or on `sm.remote`."""

    def __init__(
        self, settings: SmSettings, *, run: Runner = subprocess.run, ssh_problem: Callable[..., Problem]
    ) -> None:
        """Nothing is read until a command is asked for."""
        self._settings = settings
        self._run = run
        self._ssh_problem = ssh_problem

    def load(self, args: Sequence[str], now: datetime) -> tuple[dict[str, Any] | None, Problem | None, datetime]:
        """The data or the problem of the last round, and when the producer read it."""
        text, problem = self._text(file_name(args))
        if problem is not None or text is None:
            return None, problem or none_yet(self._settings), now
        try:
            document = json.loads(text)
            at = datetime.fromisoformat(document["generated_at"])
        except (ValueError, KeyError, TypeError):
            return None, Problem(kind="failed", message=f"The snapshot of sm {' '.join(args)} is unreadable."), now
        if document.get("exit_code") == 0 and isinstance(document.get("data"), dict):
            return document["data"], None, at
        try:
            problem = Problem.model_validate(document["problem"])
        except (KeyError, ValueError):
            problem = Problem(kind="failed", message=f"sm {' '.join(args)} failed: {document.get('error') or '?'}")
        return None, problem, at

    def refresh(self) -> None:
        """Ask the producer for a round now; best effort, the next minute's round comes anyway."""
        try:
            if self._settings.remote:
                self._run(
                    ssh(self._settings, "touch", "--", remote_path(self._settings, REFRESH)),
                    capture_output=True, text=True, check=False, timeout=SSH_TIMEOUT_SECONDS,
                    stdin=subprocess.DEVNULL,
                )  # fmt: skip
            else:
                folder = directory(self._settings)
                folder.mkdir(parents=True, exist_ok=True)
                (folder / REFRESH).touch()
        except (OSError, subprocess.TimeoutExpired):
            return

    def _text(self, name: str) -> tuple[str | None, Problem | None]:  # noqa: PLR0911 - local or each ssh outcome
        if not self._settings.remote:
            try:
                return (directory(self._settings) / name).read_text(encoding="utf-8"), None
            except FileNotFoundError:
                return None, None
            except OSError as error:
                return None, Problem(kind="failed", message=f"The snapshot is unreadable: {error.strerror}.")
        try:
            done = self._run(
                ssh(self._settings, "cat", "--", remote_path(self._settings, name)),
                capture_output=True, text=True, check=False, timeout=SSH_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL,
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            return None, self._ssh_problem(self._settings, "timed out")
        except OSError as error:
            return None, Problem(kind="failed", message=f"ssh could not start: {error.strerror or error}.")
        if done.returncode == SSH_FAILED:
            return None, self._ssh_problem(self._settings, (done.stderr or "").strip())
        if done.returncode != 0:
            return None, None  # cat found no file: the producer has not written it yet
        return done.stdout, None


# The producer agent


def agent_path(home: Path | None = None) -> Path:
    """Where the producer's launchd agent is written."""
    return (home or Path.home()) / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def agent(settings: SmSettings, program: Sequence[str] | None = None) -> dict[str, Any]:
    """The launchd agent: `hz sm snapshot` once a minute, at login, and whenever `refresh` is touched."""
    folder = directory(settings)
    return {
        "Label": LABEL,
        "ProgramArguments": list(program or [sys.executable, "-m", "heinzel", "sm", "snapshot"]),
        "StartInterval": INTERVAL_SECONDS,
        "RunAtLoad": True,
        "WatchPaths": [str(folder / REFRESH)],
        "ProcessType": "Background",
        "LowPriorityIO": True,
        "StandardOutPath": str(folder / "producer.log"),
        "StandardErrorPath": str(folder / "producer.log"),
    }


def install(settings: SmSettings, *, run: Runner = subprocess.run, home: Path | None = None) -> Path:
    """Write the agent and load it into this person's session (`launchctl bootstrap gui/UID`), replacing any before.

    Raises:
        RuntimeError: If launchd refuses the agent.
    """
    path = agent_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    directory(settings).mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(agent(settings)))
    domain = f"gui/{os.getuid()}"
    run(["/bin/launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True, text=True, check=False)
    done = run(["/bin/launchctl", "bootstrap", domain, str(path)], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        msg = f"launchd refused the producer agent: {(done.stderr or '').strip() or done.returncode}"
        raise RuntimeError(msg)
    return path


def remove(*, run: Runner = subprocess.run, home: Path | None = None) -> bool:
    """Unload and delete the agent; the snapshot files stay. Whether there was one."""
    path = agent_path(home)
    run(["/bin/launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True, text=True, check=False)
    if not path.exists():
        return False
    path.unlink()
    return True
