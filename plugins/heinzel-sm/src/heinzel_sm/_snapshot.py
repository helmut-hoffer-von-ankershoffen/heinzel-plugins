"""Snapshots: sm's answers written to files by a producer on the Mac that drives Heinzel, read on every Mac.

The producer (`hz sm snapshot`, run every five minutes by a launchd agent in the person's session, where gh can read
the keychain) runs the read-only commands and writes each answer atomically to `<dir>/<command>.json`:
`{format, generated_at, command, exit_code, data | error, problem}`. Every Mac runs its own sm and reads its own files,
so sm's 40 to 100 s answers never hold up a card. A bead write asks for a fresh round by touching `<dir>/refresh`.
"""

import json
import os
import plistlib
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from heinzel_sm._models import Problem, SmSettings

FORMAT = 1
REFRESH = "refresh"
"""Touched after a bead write; the agent watches it and runs a round at once."""
LABEL = "app.heinzel.sm.snapshots"
"""The launchd label of the producer agent."""
INTERVAL_SECONDS = 300
TRANSIENT = frozenset({"timeout", "busy"})
"""Problems that say nothing about the facts: the last good answer stays, with the problem recorded next to it."""

type Runner = Callable[..., subprocess.CompletedProcess[str]]
type Clock = Callable[[], datetime]


def file_name(args: Sequence[str]) -> str:
    """The snapshot file of a command, e.g. `status --runners` -> `status-runners.json`."""
    return re.sub(r"[^a-z0-9.]+", "-", " ".join(args).lower()).strip("-") + ".json"


def directory(settings: SmSettings) -> Path:
    """This Mac's snapshot folder."""
    return Path(settings.snapshot_dir).expanduser()


def _last_good(target: Path) -> dict[str, Any] | None:
    """The file's earlier good answer, if it holds one."""
    try:
        found: object = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(found, dict):
        return None
    document = cast("dict[str, Any]", found)
    return document if document.get("exit_code") == 0 and isinstance(document.get("data"), dict) else None


def save(folder: Path, args: Sequence[str], data: dict[str, Any] | None, problem: Problem | None, at: datetime) -> Path:
    """Write one answer atomically: a reader sees the old file or the new one, never half of one.

    A transient problem (sm too slow or busy) keeps the last good answer with its own, older time, and records the
    problem next to it: the page then shows true facts that age into stale, never a gap or an older version's facts.
    """
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / file_name(args)
    kept = _last_good(target) if problem is not None and problem.kind in TRANSIENT else None
    if kept is not None and problem is not None:
        document = kept | {"last_error": {"at": at.astimezone(UTC).isoformat(), "problem": problem.model_dump()}}
    else:
        document = {
            "format": FORMAT,
            "generated_at": at.astimezone(UTC).isoformat(),
            "command": shlex.join(["sm", "--format", "json", *args]),
            "exit_code": 0 if problem is None else 1,
            **({"data": data} if problem is None else {"error": problem.message, "problem": problem.model_dump()}),
        }
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".", suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        json.dump(document, stream)
    Path(temporary).replace(target)
    return target


def none_yet(settings: SmSettings) -> Problem:
    """No snapshot of a command: the producer is not running on the Mac that should run it."""
    del settings
    return Problem(
        kind="no-snapshot",
        message="No sm snapshot on this Mac yet.",
        fix="Start the producer on this Mac: `hz sm producer-install`.",
    )


class Snapshots:
    """Reads this Mac's snapshot files."""

    def __init__(self, settings: SmSettings) -> None:
        """Nothing is read until a command is asked for."""
        self._settings = settings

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

    def _text(self, name: str) -> tuple[str | None, Problem | None]:
        try:
            return (directory(self._settings) / name).read_text(encoding="utf-8"), None
        except FileNotFoundError:
            return None, None
        except OSError as error:
            return None, Problem(kind="failed", message=f"The snapshot is unreadable: {error.strerror}.")


# The producer agent


def agent_path(home: Path | None = None) -> Path:
    """Where the producer's launchd agent is written."""
    return (home or Path.home()) / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def agent(settings: SmSettings, program: Sequence[str] | None = None) -> dict[str, Any]:
    """The launchd agent: `hz sm snapshot` every five minutes, at login, and whenever `refresh` is touched."""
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
