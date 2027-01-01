"""Run the local sm and reuse each read for five minutes; every command but one is read-only.

Only the commands in `READ_ONLY` (and `why X.Y.Z`) run, each with `--format json`, sm's own machine output. The one that
writes stands in `WRITES`, and only `hz sm line-got --wish` runs it. A failure becomes a `Problem` a person can act on:
sm or gh missing, gh signed out, sm without a Heinzel project, sm busy or too slow, or an sm too old for a command.
Issues are not here: Heinzel's issues go through the Tracker plugin.
"""

import json
import os
import re
import shutil
import subprocess
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING, Any

from heinzel_sm import _flow_wire
from heinzel_sm._models import Problem, SmSettings

if TYPE_CHECKING:
    from heinzel_sm._snapshot import Snapshots

VERSION = _flow_wire.VERSION
"""A release version: a final X.Y.Z or a release candidate X.Y.ZrcN."""
READ_ONLY: frozenset[tuple[str, ...]] = frozenset(
    {
        *_flow_wire.REPORTS,
        ("flow",),
        ("flow", "--hours", "168"),
        ("flow", "--history", "--days", "1"),
        ("flow", "--history", "--days", "90"),
        ("release",),
        ("why",),
        ("why", "main"),
        ("queue", "list"),
        ("status", "--runners"),
        ("status", "--activity"),
        ("status", "--metrics"),
        ("status", "--performance"),
        ("status", "--releases"),
    }
)
"""Every read-only sm command this plugin runs; each one is documented by sm as `Changes: nothing`."""
WRITES: frozenset[tuple[str, ...]] = frozenset({("doc", "ask")})
"""The sm commands of this plugin that write: a wish of the person goes into sm's list, in their own words."""
ASK_SECONDS = 60
SLOW: frozenset[tuple[str, ...]] = frozenset(
    {("status", "--activity"), ("status", "--metrics"), ("status", "--releases")}
)
"""Reads that cost sm GitHub searches across repositories: reused for `stats_cache_seconds`."""
TIMEOUT_SECONDS = 180
WORKER_TIMEOUT_SECONDS = 15
RECALL_SECONDS = 24 * 60 * 60
"""How old a kept answer may be and still be shown while the first fresh one is read."""
BUSY = 75
"""sm's exit code for "wait and run the same command again"."""
EXTRA_PATH = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")
"""Where uv tools and Homebrew put sm, uvx and gh; a launchd service's PATH often lacks them."""
SIGNED_OUT = re.compile(r"gh auth login|not logged in|authentication required|bad credentials|HTTP 401", re.IGNORECASE)
MISSING_OPTION = re.compile(
    r"no such option:? '?(--runners|--host|--activity|--metrics|--performance|--releases|--history|--hours)",
    re.IGNORECASE,
)
MISSING_FLOW = re.compile(r"no such command '?(flow)\b", re.IGNORECASE)
NO_PROJECT = re.compile(r"no such command '?(status|why|queue|work|release)\b|plugin: none|not loaded", re.IGNORECASE)
GH_MISSING = re.compile(r"gh: (command )?not found|no such file or directory: '?gh\b|gh is not installed", re.I)  # noqa: FURB167

type Runner = Callable[..., subprocess.CompletedProcess[str]]


def _outdated(said: str) -> Problem | None:
    """The problem of an sm that lacks a command or an option this plugin reads, in plain words."""
    if MISSING_FLOW.search(said):
        return Problem(
            kind="outdated",
            message="The sm on this Mac does not record the flow yet.",
            fix="Update sm: `uv tool upgrade steuermaschine`. The flow appears here by itself once sm has it.",
        )
    if found := MISSING_OPTION.search(said):
        return Problem(
            kind="outdated",
            message=f"Needs sm ≥ the version with {found[1]}.",
            fix="Update sm: `uv tool upgrade steuermaschine`.",
        )
    return None


def allowed(args: Sequence[str]) -> bool:
    """Whether `args` is one of the read-only sm commands or `why VERSION`."""
    key = tuple(args)
    if key in READ_ONLY:
        return True
    return len(key) == 2 and key[0] == "why" and bool(VERSION.fullmatch(key[1]))  # noqa: PLR2004


def _named(args: Sequence[str]) -> str:
    """A command as shown in a message."""
    return " ".join(args)


@dataclass(frozen=True)
class Answer:
    """One sm answer: its JSON document, or why there is none, and when it was read."""

    data: dict[str, Any] | None
    problem: Problem | None
    read_at: datetime


def search_path() -> str:
    """PATH with the usual tool folders added, so sm, uvx and gh resolve under launchd too."""
    parts = [part for part in os.environ.get("PATH", "").split(os.pathsep) if part]
    for extra in EXTRA_PATH:
        folder = str(Path(extra).expanduser())
        if folder not in parts:
            parts.append(folder)
    return os.pathsep.join(parts)


def executable(settings: SmSettings) -> list[str] | None:
    """The command that runs sm: the setting, else `sm` on PATH, else uvx with the Heinzel plugin; None if none.

    `status` and the other Heinzel commands live in the `steuermaschine-heinzel` plugin package, so uvx adds it.
    """
    path = search_path()
    if settings.executable:
        configured = shutil.which(str(Path(settings.executable).expanduser()), path=path)
        return [configured] if configured else None
    if found := shutil.which("sm", path=path):
        return [found]
    if uvx := shutil.which("uvx", path=path):
        return [uvx, "--from", "steuermaschine", "--with", "steuermaschine-heinzel", "sm"]
    return None


def missing(settings: SmSettings) -> Problem:
    """The problem of an sm that cannot be found."""
    where = f"at {settings.executable}" if settings.executable else "on PATH, and uvx is not installed either"
    return Problem(
        kind="missing",
        message=f"sm is not found {where}.",
        fix="Install it with `uv tool install steuermaschine`, or set the sm path in Settings.",
    )


class SmClient:
    """Runs read-only sm commands with a cache; a stale answer is served while one refresh runs."""

    def __init__(  # noqa: PLR0913 - the runner, clock and snapshot seams the tests and the producer use
        self,
        settings: SmSettings,
        *,
        run: Runner = subprocess.run,
        clock: Callable[[], float] = monotonic,
        background: bool = True,
        snapshots: "Snapshots | None" = None,
        record: Callable[[tuple[str, ...], Answer], object] | None = None,
        reuse: "Snapshots | None" = None,
        recall: "Snapshots | None" = None,
        offline: bool = False,
    ) -> None:
        """Nothing runs until a command is asked for.

        With `snapshots`, reads come from the producer's files; `record` gets every live answer
        (the producer writes it to a file); with `reuse` (the producer), a slow command whose file is still
        fresh is not run again; with `recall`, a process that just started shows the last answer on file at once
        (with its own age) and reads a fresh one behind it, instead of making the first view wait for sm.
        For the local worker-only tick, `offline` limits the command to 15 seconds and prevents uvx package requests.
        """
        self._settings = settings
        self._snapshots = snapshots
        self._record = record
        self._reuse = reuse
        self._recall = recall
        self._run = run
        self._clock = clock
        self._background = background
        self._offline = offline
        self._lock = threading.Lock()
        self._answers: dict[tuple[str, ...], tuple[float, Answer]] = {}
        self._running: dict[tuple[str, ...], threading.Lock] = {}

    def saved(self, *args: str) -> Answer | None:
        """Read a retained report without starting a command or scheduling a refresh.

        Raises:
            ValueError: If the requested command is outside the read-only list.
        """
        if not allowed(args):
            msg = f"sm {' '.join(args)} is not a read-only command this plugin may run"
            raise ValueError(msg)
        if self._snapshots is not None:
            return self._store(args)
        with self._lock:
            cached = self._answers.get(args)
        if cached is not None:
            return cached[1]
        if self._recall is not None:
            return Answer(*self._recall.load(args, datetime.now(UTC)))
        return None

    def retained(self, version: str) -> Answer | None:
        """A stage receipt already on this Mac, with no command, refresh, or new SSH read."""
        if not VERSION.fullmatch(version):
            return None
        args = ("why", version)
        if self._snapshots is None:
            with self._lock:
                cached = self._answers.get(args)
            if cached is not None and cached[1].problem is None:
                return cached[1]
        if files := self._snapshots or self._recall or self._reuse:
            return Answer(*files.load(args, datetime.now(UTC), retained=True))
        return None

    def read(self, *args: str, wait: bool = True) -> Answer:
        """Sm's JSON answer to `args`, at most `cache_seconds` old, or a stale one while it refreshes.

        Raises:
            ValueError: If `args` is not a read-only command.
        """
        if not allowed(args):
            msg = f"sm {' '.join(args)} is not a read-only command this plugin may run"
            raise ValueError(msg)
        if self._snapshots is not None:  # a file read is cheap: every view gets the producer's newest answer
            return self._store(args)
        with self._lock:
            cached = self._answers.get(args)
            gate = self._running.setdefault(args, threading.Lock())
        if cached is None:
            cached = self._recalled(args)
        if cached is not None and self._clock() - cached[0] < self._ttl(args):
            return cached[1]
        if self._background and (cached is not None or not wait):
            if gate.acquire(blocking=False):
                threading.Thread(target=self._refresh, args=(args, gate), daemon=True).start()
            return cached[1] if cached is not None else Answer(None, None, datetime.now(UTC))
        with gate:
            with self._lock:  # another caller may have refreshed it while this one waited
                cached = self._answers.get(args)
            if cached is not None and self._clock() - cached[0] < self._ttl(args):
                return cached[1]
            return self._store(args)

    def _recalled(self, args: tuple[str, ...]) -> tuple[float, Answer] | None:
        """The last good answer on file, already due for a refresh; only where a refresh runs in the background."""
        if self._recall is None or not self._background:
            return None
        now = datetime.now(UTC)
        data, problem, at = self._recall.load(args, now)
        if data is None or problem is not None or (now - at).total_seconds() > RECALL_SECONDS:
            return None
        cached = (self._clock() - self._ttl(args), Answer(data, None, at))
        with self._lock:
            return self._answers.setdefault(args, cached)

    def _ttl(self, args: tuple[str, ...]) -> int:
        return self._settings.stats_cache_seconds if args in SLOW else self._settings.cache_seconds

    def _refresh(self, args: tuple[str, ...], gate: threading.Lock) -> None:
        try:
            self._store(args)
        finally:
            gate.release()

    def _store(self, args: tuple[str, ...]) -> Answer:
        if self._snapshots is not None:
            now = datetime.now(UTC)
            answer = Answer(*self._snapshots.load(args, now))
        elif (kept := self._recent(args)) is not None:
            answer = kept
        else:
            answer = self._ask(args)
            if self._record is not None:
                self._record(args, answer)
        with self._lock:
            self._answers[args] = (self._clock(), answer)
        return answer

    def _recent(self, args: tuple[str, ...]) -> Answer | None:
        """The producer's cadence per command: a good answer on file younger than the command's ttl is not re-read.

        So a slow read (the activity statistics) runs every `stats_cache_seconds`, not in every round.
        """
        if self._reuse is None or args not in SLOW:
            return None
        now = datetime.now(UTC)
        data, problem, at = self._reuse.load(args, now)
        if problem is None and data is not None and (now - at).total_seconds() < self._ttl(args):
            return Answer(data, None, at)
        return None

    def _ask(self, args: tuple[str, ...]) -> Answer:
        now = datetime.now(UTC)
        command = executable(self._settings)
        if command is None:
            return Answer(None, missing(self._settings), now)
        line = [*command, "--format", "json", *args]
        environment = dict(os.environ) | {"PATH": search_path(), "NO_COLOR": "1"}
        timeout = WORKER_TIMEOUT_SECONDS if self._offline else TIMEOUT_SECONDS
        if self._offline:
            environment["UV_OFFLINE"] = "1"
        try:
            done = self._run(
                line,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout,
                env=environment,
                cwd=Path.home(),
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            problem = Problem(
                kind="timeout",
                message=f"sm {_named(args)} gave no answer within {timeout} s.",
                fix="It is tried again at the next refresh.",
            )
            return Answer(None, problem, now)
        except OSError as error:
            problem = Problem(kind="failed", message=f"sm could not start: {error.strerror or error}.")
            return Answer(None, problem, now)
        data = _document(done.stdout)
        if done.returncode == 0 and data is not None and "error" not in data:
            if args in _flow_wire.REPORTS:
                data = _flow_wire.project(args, data)
            return Answer(data, None, now)
        if args in _flow_wire.REPORTS:
            problem = (
                _busy()
                if done.returncode == BUSY
                else Problem(kind="failed", message="The sm work report is unavailable.")
            )
            return Answer(None, problem, now)
        return Answer(None, self._problem(args, done, data), now)

    def _problem(
        self, args: tuple[str, ...], done: subprocess.CompletedProcess[str], data: dict[str, Any] | None
    ) -> Problem:
        said = str((data or {}).get("error") or "").strip() or _last_line(done.stderr) or _last_line(done.stdout)
        if (outdated := _outdated(said)) is not None:
            return outdated
        if NO_PROJECT.search(said):
            return Problem(
                kind="unconfigured",
                message="sm has no Heinzel project on this Mac.",
                fix="Install steuermaschine-heinzel and name the project in ~/.config/steuermaschine/config.toml "
                "(check with `sm self config`).",
            )
        if done.returncode == BUSY:
            return _busy()
        where = "this Mac"
        if GH_MISSING.search(said) or not shutil.which("gh", path=search_path()):
            return Problem(
                kind="gh-missing",
                message=f"The GitHub CLI (gh) is not installed on {where}.",
                fix="Install it with `brew install gh`, then sign in with `gh auth login`.",
            )
        if SIGNED_OUT.search(said) or not self._signed_in():
            return Problem(
                kind="signed-out",
                message=f"The GitHub CLI (gh) is signed out on {where}.",
                fix=f"Sign in on {where} with `gh auth login`.",
            )
        detail = said[:200] or f"exit code {done.returncode}"
        return Problem(kind="failed", message=f"sm {_named(args)} failed: {detail}")

    def _signed_in(self) -> bool:
        """Ask gh itself (read only) whether it is signed in, to tell a signed-out gh from any other sm failure."""
        gh = shutil.which("gh", path=search_path())
        if gh is None:
            return False
        try:
            done = self._run(
                [gh, "auth", "status"],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
                env=dict(os.environ) | {"PATH": search_path()},
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired):
            return True  # unknown: report sm's own error rather than guess
        return done.returncode == 0


def record_wish(settings: SmSettings, words: str, *, run: Runner = subprocess.run) -> Problem | None:
    """Put this wish of the person on sm's list; None when sm says that it stands there."""
    [ask] = WRITES
    command = executable(settings)
    if command is None:
        return missing(settings)
    line = [*command, *ask, "--", " ".join(words.split())]  # a row of a table has no line breaks
    try:
        done = run(
            line,
            capture_output=True,
            text=True,
            check=False,
            timeout=ASK_SECONDS,
            env=dict(os.environ) | {"PATH": search_path(), "NO_COLOR": "1"},
            cwd=Path.home(),
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return Problem(kind="failed", message=f"sm doc ask broke off: {type(error).__name__}.")
    if done.returncode == 0:
        return None
    if done.returncode == BUSY:  # nothing was written
        return _busy()
    said = _last_line(done.stderr) or _last_line(done.stdout)
    return Problem(kind="failed", message=f"sm doc ask failed: {said[:200] or f'exit code {done.returncode}'}")


def _busy() -> Problem:
    return Problem(kind="busy", message="sm is busy.", fix="It is tried again at the next refresh.")


def _document(text: str) -> dict[str, Any] | None:
    try:
        value: object = json.loads(text)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None  # pyright: ignore[reportUnknownVariableType]


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""
