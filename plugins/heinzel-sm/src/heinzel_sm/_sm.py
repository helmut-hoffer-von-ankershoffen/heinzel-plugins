"""Run sm and reuse each read for a minute; write only through four bead commands the person confirms.

Reads: only the commands in `READ_ONLY` (and `why X.Y.Z`). Writes: only the four shapes `write_allowed` accepts,
built by `bead_add`, `bead_note`, `bead_priority` and `bead_close`; each runs once, uncached, after the app's own
confirmation, and drops the cached bead reads so the tab shows the change at once. Every command gets `--format json`,
sm's own machine output. A failure becomes a `Problem` a person can act on: sm or gh missing, gh signed out, sm without
a Heinzel project, sm busy or too slow, or an sm too old for a command.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING, Any

from heinzel_sm._models import Problem, SmSettings

if TYPE_CHECKING:
    from heinzel_sm._snapshot import Snapshots

VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
READ_ONLY: frozenset[tuple[str, ...]] = frozenset(
    {
        ("release",),
        ("why",),
        ("why", "main"),
        ("queue", "list"),
        ("status", "--runners"),
        ("status", "--activity"),
        ("work", "list", "all"),
    }
)
"""Every read-only sm command this plugin runs; each one is documented by sm as `Changes: nothing`."""
SLOW: frozenset[tuple[str, ...]] = frozenset({("status", "--activity")})
"""Reads that cost sm GitHub searches across repositories: reused for `stats_cache_seconds`."""
BEADS: frozenset[tuple[str, ...]] = frozenset({("work", "list", "all"), ("status", "--activity")})
"""Reads a bead write changes; a write drops them so the next read is fresh."""
KINDS = ("bug", "feature", "documentation", "test", "refactor", "chore")
"""Bead kinds the form creates; decisions, spikes and epics need fields a phone form does not ask for."""
SIZES = ("xs", "s", "m", "l")
REPOS = ("core", "plugin", "sm", "apple", "desktop", "site", "management")
SEVERITIES = ("critical", "major", "minor", "trivial")
BEAD_ID = re.compile(r"[a-z0-9][a-z0-9.-]{1,63}")
AREA = re.compile(r"[a-z][a-z0-9-]*(,[a-z][a-z0-9-]*){0,5}")
TITLE_LENGTH = (12, 110)
TEXT_LENGTH = 2000
BODY_LENGTH = 20000
TIMEOUT_SECONDS = 180
BUSY = 75
"""sm's exit code for "wait and run the same command again"."""
EXTRA_PATH = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")
"""Where uv tools and Homebrew put sm, uvx and gh; a launchd service's PATH often lacks them."""
SIGNED_OUT = re.compile(r"gh auth login|not logged in|authentication required|bad credentials|HTTP 401", re.IGNORECASE)
MISSING_OPTION = re.compile(r"no such option:? '?(--runners|--host|--activity)", re.IGNORECASE)
NO_PROJECT = re.compile(r"no such command '?(status|why|queue|work|release)\b|plugin: none|not loaded", re.IGNORECASE)
GH_MISSING = re.compile(r"gh: (command )?not found|no such file or directory: '?gh\b|gh is not installed", re.I)  # noqa: FURB167

type Runner = Callable[..., subprocess.CompletedProcess[str]]


HOST = re.compile(r"[a-z0-9][a-z0-9.-]{0,62}")
"""A VM host name as sm's `--host NAME` takes it, e.g. `build-mac`."""
MAX_HOSTS = 4


def runners_command(hosts: Sequence[str]) -> tuple[str, ...]:
    """`status --runners`, with `--host NAME` once per host."""
    return ("status", "--runners", *(word for host in hosts for word in ("--host", host)))


def _runners_with_hosts(key: tuple[str, ...]) -> bool:
    names = key[3::2]
    return (
        key[:2] == ("status", "--runners")
        and 0 < len(names) <= MAX_HOSTS
        and len(key) == 2 + 2 * len(names)
        and all(flag == "--host" for flag in key[2::2])
        and all(HOST.fullmatch(name) for name in names)
    )


def allowed(args: Sequence[str]) -> bool:
    """Whether `args` is one of the read-only sm commands, `why VERSION` or `status --runners --host NAME...`."""
    key = tuple(args)
    if key in READ_ONLY or _runners_with_hosts(key):
        return True
    return len(key) == 2 and key[0] == "why" and bool(VERSION.fullmatch(key[1]))  # noqa: PLR2004


def _text(value: str, limit: int = TEXT_LENGTH) -> bool:
    return bool(value.strip()) and len(value) <= limit and "\x00" not in value


def _bead(value: str) -> bool:
    return bool(BEAD_ID.fullmatch(value))


SOURCE = re.compile(r"owner \d{4}-\d{2}-\d{2} \d{2}:\d{2}")


def _add_allowed(kind: str, priority: str, size: str, repo: str, area: str, rest: Sequence[str]) -> bool:  # noqa: PLR0913, PLR0917
    """`sm work add` with known fields; a bug names its severity first; then the fixed tail and the title."""
    known = kind in KINDS and priority in {"0", "1", "2", "3"} and size in SIZES
    if not known or not set(repo.split(",")) <= set(REPOS) or not AREA.fullmatch(area):
        return False
    tail = list(rest)
    if kind == "bug":
        if tail[:1] != ["--sev"] or tail[1:2] == [] or tail[1] not in SEVERITIES:
            return False
        tail = tail[2:]
    match tail:
        case ["--body-file", "-", "--via", "owner", "--source", source, "--by", "human", "--", title]:
            fits = TITLE_LENGTH[0] <= len(title.strip()) <= TITLE_LENGTH[1]
            return bool(SOURCE.fullmatch(source)) and fits and "\n" not in title
        case _:
            return False


def write_allowed(args: Sequence[str]) -> bool:
    """Whether `args` is exactly one of the four bead writes, with every value checked.

    A person's text is always after `--`, so it can never be read as an option.
    """
    match list(args):
        case ["work", "note" | "done", "--", bead, text]:
            return _bead(bead) and _text(text)
        case ["work", "set", "--by", "human", "--", bead, change, reason]:
            return _bead(bead) and change in {f"priority={n}" for n in range(4)} and _text(reason)
        case ["work", "add", "-k", kind, "-p", priority, "--size", size, "--repo", repo, "--area", area, *rest]:
            return _add_allowed(kind, priority, size, repo, area, rest)
        case _:
            return False


def _named(args: Sequence[str]) -> str:
    """A command as shown in a message: a write by its first two words, never the person's text."""
    return " ".join(args[:2]) if write_allowed(args) else " ".join(args)


def bead_add(  # noqa: PLR0913 - the fields `sm work add` requires
    *, title: str, kind: str, priority: int, size: str, repo: str, area: str, severity: str | None, now: datetime
) -> list[str]:
    """`sm work add` for a person's own bead: via=owner, by=human; the description goes on stdin."""
    sev = ["--sev", severity] if kind == "bug" and severity else []
    return [
        "work", "add", "-k", kind, "-p", str(priority), "--size", size, "--repo", repo, "--area", area, *sev,
        "--body-file", "-", "--via", "owner", "--source", f"owner {now:%Y-%m-%d %H:%M}", "--by", "human",
        "--", " ".join(title.split()),
    ]  # fmt: skip


def bead_note(bead: str, text: str) -> list[str]:
    """`sm work note`: append one dated note."""
    return ["work", "note", "--", bead, " ".join(text.split())]


def bead_priority(bead: str, priority: int, reason: str) -> list[str]:
    """`sm work set ID priority=N WHY`: the reason is recorded as a `Triage` comment."""
    return ["work", "set", "--by", "human", "--", bead, f"priority={priority}", " ".join(reason.split())]


def bead_close(bead: str, reason: str) -> list[str]:
    """`sm work done ID EVIDENCE`: close with the reason as its evidence."""
    return ["work", "done", "--", bead, " ".join(reason.split())]


@dataclass(frozen=True)
class Answer:
    """One sm answer: its JSON document, or why there is none, and when it was read."""

    data: dict[str, Any] | None
    problem: Problem | None
    read_at: datetime


LIVE: frozenset[tuple[str, ...]] = frozenset({("work", "list", "all")})
"""Reads that always run sm, also with snapshots: bd needs no gh, and a bead write must show at once."""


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


SSH_FAILED = 255
"""ssh's own exit code when it could not run the command on the other Mac."""
SSH_KEY = re.compile(
    r"permission denied|host key verification failed|no matching host key|too many authentication", re.IGNORECASE
)
SSH_TIMEOUT_SECONDS = 10
REMOTE_PATH = "$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
UVX_SM = "uvx --from steuermaschine --with steuermaschine-heinzel sm"


def remote_command(settings: SmSettings, args: Sequence[str]) -> list[str] | None:
    """`ssh -o BatchMode=yes HOST '...sm --format json ARGS'` for `sm.remote`, or None to run sm on this Mac.

    BatchMode never asks for a password: a Mac without a key fails at once, as a readable state. On the other Mac sm
    is found on its PATH or the usual tool folders, else run through uvx. Every word is quoted for its shell.
    """
    if not settings.remote:
        return None
    ssh = shutil.which("ssh", path=search_path()) or "/usr/bin/ssh"
    words = " ".join(shlex.quote(word) for word in ("--format", "json", *args))
    script = (
        f'PATH="{REMOTE_PATH}"; if command -v sm >/dev/null 2>&1; then exec sm {words}; else exec {UVX_SM} {words}; fi'
    )
    return [
        ssh, "-o", "BatchMode=yes", "-o", f"ConnectTimeout={SSH_TIMEOUT_SECONDS}", "-T", "--", settings.remote, script,
    ]  # fmt: skip


def ssh_problem(settings: SmSettings, said: str) -> Problem:  # also for snapshot reads over ssh
    """Why ssh to `sm.remote` failed: no key it accepts, or the Mac does not answer."""
    if SSH_KEY.search(said):
        return Problem(
            kind="ssh-key",
            message=f"ssh to {settings.remote} needs a key: it refused this Mac.",
            fix=f"Add this Mac's key on {settings.remote} (`ssh-copy-id {settings.remote}`), then check "
            f"`ssh -o BatchMode=yes {settings.remote} true`.",
        )
    return Problem(
        kind="unreachable",
        message=f"{settings.remote} does not answer over ssh.",
        fix=f"Check that {settings.remote} is awake and on the network: `ssh -o BatchMode=yes {settings.remote} true`.",
    )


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
    ) -> None:
        """Nothing runs until a command is asked for.

        With `snapshots`, reads other than `LIVE` come from the producer's files; `record` gets every live answer
        (the producer writes it to a file).
        """
        self._settings = settings
        self._snapshots = snapshots
        self._record = record
        self._run = run
        self._clock = clock
        self._background = background
        self._lock = threading.Lock()
        self._answers: dict[tuple[str, ...], tuple[float, Answer]] = {}
        self._running: dict[tuple[str, ...], threading.Lock] = {}

    def read(self, *args: str) -> Answer:
        """Sm's JSON answer to `args`, at most `cache_seconds` old, or a stale one while it refreshes.

        Raises:
            ValueError: If `args` is not a read-only command.
        """
        if not allowed(args):
            msg = f"sm {' '.join(args)} is not a read-only command this plugin may run"
            raise ValueError(msg)
        with self._lock:
            cached = self._answers.get(args)
            gate = self._running.setdefault(args, threading.Lock())
        if cached is not None and self._clock() - cached[0] < self._ttl(args):
            return cached[1]
        if cached is not None and self._background:
            if gate.acquire(blocking=False):
                threading.Thread(target=self._refresh, args=(args, gate), daemon=True).start()
            return cached[1]
        with gate:
            with self._lock:  # another caller may have refreshed it while this one waited
                cached = self._answers.get(args)
            if cached is not None and self._clock() - cached[0] < self._ttl(args):
                return cached[1]
            return self._store(args)

    def _ttl(self, args: tuple[str, ...]) -> int:
        return self._settings.stats_cache_seconds if args in SLOW else self._settings.cache_seconds

    def write(self, args: Sequence[str], stdin: str | None = None) -> Answer:
        """Run one allowed bead write, uncached, then drop the bead reads it changes.

        Raises:
            ValueError: If `args` is not one of the allowed writes.
        """
        key = tuple(args)
        if not write_allowed(key) or (stdin is not None and (key[1] != "add" or not _text(stdin, BODY_LENGTH))):
            msg = f"sm {' '.join(key[:2])} is not a write this plugin may run"
            raise ValueError(msg)
        try:
            return self._ask(key, stdin=stdin)
        finally:
            with self._lock:
                for read in BEADS:
                    self._answers.pop(read, None)
            if self._snapshots is not None:
                self._snapshots.refresh()

    def _refresh(self, args: tuple[str, ...], gate: threading.Lock) -> None:
        try:
            self._store(args)
        finally:
            gate.release()

    def _store(self, args: tuple[str, ...]) -> Answer:
        if self._snapshots is not None and args not in LIVE:
            now = datetime.now(UTC)
            answer = Answer(*self._snapshots.load(args, now))
        else:
            answer = self._ask(args)
            if self._record is not None:
                self._record(args, answer)
        with self._lock:
            self._answers[args] = (self._clock(), answer)
        return answer

    def _ask(self, args: tuple[str, ...], *, stdin: str | None = None) -> Answer:
        now = datetime.now(UTC)
        line = remote_command(self._settings, args)
        if line is None:
            command = executable(self._settings)
            if command is None:
                return Answer(None, missing(self._settings), now)
            line = [*command, "--format", "json", *args]
        environment = dict(os.environ) | {"PATH": search_path(), "NO_COLOR": "1"}
        try:
            done = self._run(
                line,
                capture_output=True,
                text=True,
                check=False,
                timeout=TIMEOUT_SECONDS,
                env=environment,
                cwd=Path.home(),
                **({"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}),
            )
        except subprocess.TimeoutExpired:
            problem = Problem(
                kind="timeout",
                message=f"sm {_named(args)} gave no answer within {TIMEOUT_SECONDS} s.",
                fix="It is tried again at the next refresh.",
            )
            return Answer(None, problem, now)
        except OSError as error:
            problem = Problem(kind="failed", message=f"sm could not start: {error.strerror or error}.")
            return Answer(None, problem, now)
        data = _document(done.stdout)
        if done.returncode == 0 and data is not None and "error" not in data:
            return Answer(data, None, now)
        return Answer(None, self._problem(args, done, data), now)

    def _problem(  # noqa: PLR0911 - one return per kind of problem
        self, args: tuple[str, ...], done: subprocess.CompletedProcess[str], data: dict[str, Any] | None
    ) -> Problem:
        said = str((data or {}).get("error") or "").strip() or _last_line(done.stderr) or _last_line(done.stdout)
        remote = self._settings.remote
        if remote and done.returncode == SSH_FAILED and data is None:
            return ssh_problem(self._settings, said)
        if found := MISSING_OPTION.search(said):
            return Problem(
                kind="outdated",
                message=f"Needs sm ≥ the version with {found[1]}.",
                fix="Update sm: `uv tool upgrade steuermaschine`.",
            )
        if NO_PROJECT.search(said):
            return Problem(
                kind="unconfigured",
                message=f"sm has no Heinzel project on {remote or 'this Mac'}.",
                fix="Install steuermaschine-heinzel and name the project in ~/.config/steuermaschine/config.toml "
                "(check with `sm self config`).",
            )
        if done.returncode == BUSY:
            return Problem(kind="busy", message="sm is busy.", fix="It is tried again at the next refresh.")
        where = remote or "this Mac"
        # On another Mac only sm's own words count: gh there may keep its token in the login keychain ssh can't open.
        if GH_MISSING.search(said) or (not remote and not shutil.which("gh", path=search_path())):
            return Problem(
                kind="gh-missing",
                message=f"The GitHub CLI (gh) is not installed on {where}.",
                fix="Install it with `brew install gh`, then sign in with `gh auth login`.",
            )
        if SIGNED_OUT.search(said) or (not remote and not self._signed_in()):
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


def _document(text: str) -> dict[str, Any] | None:
    try:
        value: object = json.loads(text)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None  # pyright: ignore[reportUnknownVariableType]


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""
