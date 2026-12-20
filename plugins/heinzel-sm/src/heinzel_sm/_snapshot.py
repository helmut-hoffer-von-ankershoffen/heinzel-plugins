"""Snapshots: sm's answers written to files by a producer on the Mac that drives Heinzel, read on every Mac.

The launchd producer wakes every minute in the person's session, where gh can read the keychain. It reads the local
worker report between five-minute rounds. Each command's answer is written atomically to `<dir>/<command>.json`:
`{format, generated_at, command, exit_code, data | error, problem}`. By default every Mac runs its own sm and reads its
own files, so sm's 40 to 100 s answers never hold up a card. A bead write asks for a fresh round by touching
`<dir>/refresh`. With `sm.snapshot_host` a Mac reads that Mac's files over SSH instead and runs no round of its own, so
one producer serves every Mac and GitHub is asked once.
"""

import fcntl
import json
import os
import plistlib
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Any, Literal, cast

from heinzel_sm._models import Problem, SmSettings

FORMAT = 1
REFRESH = "refresh"
"""Touched after a bead write; the agent watches it and coalesces requests within a minute."""
LABEL = "app.heinzel.sm.snapshots"
"""The launchd label of the producer agent."""
WORKER_SECONDS = 60
ROUND_SECONDS = 300
TRANSIENT = frozenset({"timeout", "busy"})
"""Problems that say nothing about the facts: the last good answer stays, with the problem recorded next to it."""
REMOTE_SECONDS = 60
"""How long a file read from another Mac is reused, so a page view does not open one SSH connection per card."""
UNREACHABLE = 255
"""ssh's exit code for a connection that did not happen."""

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
    where = settings.snapshot_host or "this Mac"
    return Problem(
        kind="no-snapshot",
        message=f"No sm snapshot on {where} yet.",
        fix=f"Start the producer on {where}: `hz sm producer-install`.",
    )


class Snapshots:
    """Reads this Mac's snapshot files."""

    def __init__(
        self, settings: SmSettings, *, run: Runner = subprocess.run, clock: Callable[[], float] = monotonic
    ) -> None:
        """Nothing is read until a command is asked for; `run` and `clock` serve the reads from another Mac."""
        self._settings = settings
        self._run = run
        self._clock = clock
        self._remote: dict[str, tuple[float, str]] = {}

    def load(
        self, args: Sequence[str], now: datetime, *, retained: bool = False
    ) -> tuple[dict[str, Any] | None, Problem | None, datetime]:
        """The data or the problem of the last round, and when the producer read it."""
        name = file_name(args)
        if retained and self._settings.snapshot_host:
            cached = self._remote.get(name)
            text, problem = (cached[1] if cached else None), None
        else:
            text, problem = self._text(name)
        if problem is not None or text is None:
            return None, problem or none_yet(self._settings), now
        try:
            document = json.loads(text)
            at = datetime.fromisoformat(document["generated_at"])
        except (ValueError, KeyError, TypeError):
            return None, Problem(kind="failed", message=f"The snapshot of sm {' '.join(args)} is unreadable."), now
        if retained and (
            document.get("format") != FORMAT
            or document.get("command") != shlex.join(["sm", "--format", "json", *args])
            or at.tzinfo is None
        ):
            return None, Problem(kind="failed", message="The retained receipt has no verified source."), now
        if document.get("exit_code") == 0 and isinstance(document.get("data"), dict):
            if document.get("last_error") and tuple(args) == ("status", "--runners"):
                # Keep the last sample and its timestamp without leaking the failed command's diagnostic.
                return {**document["data"], "_refresh_failed": True}, None, at
            return document["data"], None, at
        try:
            problem = Problem.model_validate(document["problem"])
        except (KeyError, ValueError):
            problem = Problem(kind="failed", message=f"sm {' '.join(args)} failed: {document.get('error') or '?'}")
        return None, problem, at

    def _text(self, name: str) -> tuple[str | None, Problem | None]:
        if self._settings.snapshot_host:
            return self._fetched(name)
        try:
            return (directory(self._settings) / name).read_text(encoding="utf-8"), None
        except FileNotFoundError:
            return None, None
        except OSError as error:
            return None, Problem(kind="failed", message=f"The snapshot is unreadable: {error.strerror}.")

    def _fetched(self, name: str) -> tuple[str | None, Problem | None]:
        """The file on `snapshot_host`, over SSH. While that Mac does not answer, the last text read ages on."""
        kept = self._remote.get(name)
        if kept is not None and self._clock() - kept[0] < REMOTE_SECONDS:
            return kept[1], None
        host = self._settings.snapshot_host
        # a path under the home folder is the other Mac's home: ssh starts there
        path = f"{self._settings.snapshot_dir.removeprefix('~/')}/{name}"
        options = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=5"]
        try:
            done = self._run(
                ["/usr/bin/ssh", *options, host, f"cat -- {shlex.quote(path)}"],
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired):
            done = None
        if done is not None and done.returncode == 0:
            self._remote[name] = (self._clock(), done.stdout)
            return done.stdout, None
        if done is not None and done.returncode != UNREACHABLE:
            return None, None  # it answered and has no such file
        if kept is not None:
            return kept[1], None
        return None, Problem(
            kind="failed",
            message=f"No SSH connection to {host}, where the sm snapshots are.",
            fix=f"Check that `ssh {host} true` works on this Mac.",
        )


# The producer agent


@contextmanager
def producer_lock(folder: Path, *, wait: bool) -> Generator[bool]:
    """Keep live snapshots single-writer across CLI and launchd processes.

    Yields:
        Whether this process is holding the producer lock.
    """
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".producer.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True  # closing the file releases the lock, including on failure


def _modified(path: Path) -> float:
    with suppress(FileNotFoundError):
        return path.stat().st_mtime
    return float("-inf")


def producer_round(folder: Path, at: datetime, *, scheduled: bool) -> Literal["full", "workers"] | None:
    """Select and record the next attempt under the producer lock, even if a command will fail."""
    stamp = at.timestamp()
    full = folder / ".last-full"
    workers = folder / ".last-workers"
    last_full = _modified(full)
    request = _modified(folder / REFRESH)
    full_due = not 0 <= stamp - last_full < ROUND_SECONDS
    requested = last_full < request <= stamp and stamp - last_full >= WORKER_SECONDS
    mode: Literal["full", "workers"]
    if not scheduled or full_due or requested:
        full.touch()
        os.utime(full, (stamp, stamp))
        mode = "full"
    elif 0 <= stamp - _modified(workers) < WORKER_SECONDS:
        return None
    else:
        mode = "workers"
    workers.touch()
    os.utime(workers, (stamp, stamp))
    return mode


def agent_path(home: Path | None = None) -> Path:
    """Where the producer's launchd agent is written."""
    return (home or Path.home()) / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def agent(settings: SmSettings, program: Sequence[str] | None = None) -> dict[str, Any]:
    """Wake the producer every minute, at login, and whenever `refresh` is touched."""
    folder = directory(settings)
    return {
        "Label": LABEL,
        # Imports must not write bytecode while the updater is verifying the same tool.
        "ProgramArguments": [*(program or [sys.executable, "-B", "-m", "heinzel", "sm", "snapshot"]), "--scheduled"],
        "StartInterval": WORKER_SECONDS,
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
