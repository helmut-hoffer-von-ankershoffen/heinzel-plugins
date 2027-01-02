"""The Google Workspace CLI (`gws`) as the backend: run it safely, parse its JSON, page, retry, explain failures.

`gws` signs in with Google (`gws auth login`), keeps its own credentials and talks to Google's APIs; this plugin never
sees a token. It runs `gws <service> <resource> <method> --params <JSON> --format json`: an argument list, never a
shell string, with the executable resolved to an absolute path (`google.gws_path`, which no project hz.toml can set,
or `gws` on an absolute PATH entry), an environment without Heinzelmännchen's credentials, the root directory as its
working directory (gws reads a `.env` from where it runs, which a project could otherwise ship), a timeout that kills
its process group, and at most `MAX_BYTES` of output kept. Every failure becomes a `HeinzelError` that says what to
do; text from `gws` passes `clean_text`, token-shaped strings are redacted whole before anything is cut (ADR 0042).
"""

import contextlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, cast
from urllib.parse import parse_qs, urlsplit

from heinzel import HeinzelError, clean_text

from heinzel_google._models import GoogleSettings

MAX_BYTES = 10_000_000
"""Largest output read from one `gws` run: a long document, a page of 250 events or a spreadsheet stays below it."""
MAX_STDERR = 65_536
"""Bytes of `gws`'s diagnostics kept."""
MAX_SAID = 300
"""Characters of an error text shown, cut after redaction."""
MAX_PAGES = 100
"""Pages followed for one call before asking for a narrower window."""
BUDGET = 25_000_000
"""Bytes read for one call, all pages together, before asking for a narrower window (ADR 0028)."""
RETRIES = 3
"""Times a rate-limited request is retried, after 1, 2 and 4 seconds."""
GRACE = 2.0
"""Seconds a timed-out `gws` gets between SIGTERM and SIGKILL."""
CALENDAR_READ_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
SCOPES = (
    "https://www.googleapis.com/auth/documents.readonly",
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/presentations.readonly",
    "https://www.googleapis.com/auth/drive.metadata.readonly",
    CALENDAR_READ_SCOPE,
)
"""The read-only scopes the adapters need; `LOGIN` asks `gws` for exactly these."""
MAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
"""Gmail's read-only scope, asked for only when `mail` is read from Google: Google classes it as restricted."""
CALENDAR_WRITE_SCOPE = "https://www.googleapis.com/auth/calendar.events"
"""Calendar's scope to create, change and answer events, asked for only when you let hz write your calendar."""
MAIL_WRITE_SCOPE = "https://www.googleapis.com/auth/gmail.modify"
"""Gmail's scope to keep drafts, send them and file mail (never to delete it for good), asked for only when you let hz
write mail; it covers reading too, so it replaces `MAIL_SCOPE`."""
DOCUMENTS_WRITE_SCOPE = "https://www.googleapis.com/auth/documents"
"""Docs' scope to change documents (the `document-write` token exchange needs it), asked for only when you let hz write
your Google Docs; it covers reading too, so reads work with or without it."""
DOCUMENT_WRITE_SCOPES = (
    DOCUMENTS_WRITE_SCOPE,
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/presentations",
    "https://www.googleapis.com/auth/drive",
)
WRITE_SCOPES = {"calendar": CALENDAR_WRITE_SCOPE, "documents": DOCUMENTS_WRITE_SCOPE, "mail": MAIL_WRITE_SCOPE}
"""The scope each capability's `write` mode needs, by capability."""


def login_command(*, mail: bool = False, write: frozenset[str] = frozenset()) -> str:
    """The `gws auth login` that asks for the read-only scopes, Gmail's if `mail`, and the write scopes of `write`."""
    scopes = [*SCOPES]
    if "mail" in write:
        scopes.append(MAIL_WRITE_SCOPE)
    elif mail:
        scopes.append(MAIL_SCOPE)
    if "calendar" in write:
        scopes.append(CALENDAR_WRITE_SCOPE)
    if "documents" in write:
        scopes.extend(DOCUMENT_WRITE_SCOPES)
    return f"gws auth login --scopes {','.join(scopes)}"


LOGIN = login_command()
LOGIN_WITH_MAIL = login_command(mail=True)
INSTALL = "npm install -g @googleworkspace/cli (or set google.gws_path to the gws executable)"
MIN_VERSION = (0, 22, 0)
"""The oldest `gws` this plugin was written and tested against (ADR 0035): its JSON and exit codes are no contract.

There is no upper bound: a newer `gws` is used, and a change in its answers shows as that call's own error."""
HOMEBREW_BINS = ("/opt/homebrew/bin", "/usr/local/bin")
"""Where Homebrew puts `gws` (and the `node` its npm launcher needs) on Apple silicon and on Intel. They are searched
after PATH because a service that launchd or the desktop app starts may run with a PATH that lacks them."""
_VERSION = re.compile(r"\bgws (\d+)\.(\d+)\.(\d+)")
PASSED = frozenset(
    {
        "PATH", "HOME", "USER", "LOGNAME", "LANG", "TMPDIR", "TERM",
        "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",  # gws's keyring on Linux
        "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy",
        "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "SYSTEMROOT",
        # gws's own: where its configuration and keyring live, and the OAuth client `gws auth login` uses.
        "GOOGLE_WORKSPACE_CLI_CONFIG_DIR", "GOOGLE_WORKSPACE_CLI_KEYRING_BACKEND",
        "GOOGLE_WORKSPACE_CLI_CLIENT_ID", "GOOGLE_WORKSPACE_CLI_CLIENT_SECRET", "GOOGLE_WORKSPACE_PROJECT_ID",
    }
)  # fmt: skip
"""Variables `gws` gets (ADR 0035): this allowlist and `LC_*`, nothing else. Not `HZ_CREDENTIAL_*` or any unrelated
secret; and not gws's `GOOGLE_WORKSPACE_CLI_TOKEN` or `_CREDENTIALS_FILE` (another identity), `_SANITIZE_*` (sends
every answer to a Model Armor template in some Cloud project), `_LOG` or `_LOG_FILE` (debug output and logs of the
traffic, anywhere)."""


def environment(source: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment `gws` runs with: the allowed variables of `source` (the current environment by default)."""
    variables = os.environ if source is None else source
    return {key: value for key, value in variables.items() if key in PASSED or key.startswith("LC_")}


def search_path(path: str | None, *extra: str) -> list[str]:
    """The absolute entries of `path`, then `extra` and `HOMEBREW_BINS`, once each.

    A relative entry is dropped: it would let the working directory choose.
    """
    entries = [entry for entry in (path or "").split(os.pathsep) if entry and Path(entry).is_absolute()]
    return list(dict.fromkeys([*entries, *extra, *HOMEBREW_BINS]))


def run_environment(executable: str, source: Mapping[str, str] | None = None) -> dict[str, str]:
    """`environment(source)` whose PATH also holds `executable`'s directories and `HOMEBREW_BINS`, after PATH.

    `executable`'s directories are its own and the one it links to. npm installs `gws` as a link to a
    `#!/usr/bin/env node` launcher, next to `node` (Homebrew: `/opt/homebrew/bin/gws`); under a short launchd PATH
    that launcher can't find `node` and exits 127 before printing anything.
    """
    env = environment(source)
    path = Path(executable)
    try:
        resolved = str(path.resolve(strict=True).parent)
    except (OSError, RuntimeError):
        resolved = str(path.parent)
    env["PATH"] = os.pathsep.join(search_path(env.get("PATH"), str(path.parent), resolved))
    return env


SIGN_IN_OUTPUT = 65_536
"""Bytes of `gws auth login`'s output looked at for its consent page; the rest is drained unread."""
SIGN_IN_LINE = 8_192
"""Bytes of one output line looked at: a consent page's address with its scopes fits."""
SIGN_IN_POLL = 0.1
"""Seconds between looks at whether a sign-in was stopped."""
SETUP = "hz setup google"
NOT_SIGNED_IN = "gws is not signed in to"


class UnknownWriteError(HeinzelError):
    """The write may have reached Google. Only read back, never send the write again."""


class GwsSignInError(HeinzelError):
    """`gws` is not signed in to Google, or its sign-in expired: the message names the sign-in command."""


CLIENT = "gws auth setup (needs gcloud), or create a Desktop OAuth client as gws's README describes"
NEUTRAL = "/"
"""The working directory of every `gws` run: nowhere a project can put a `.env`."""
_SECRETS = re.compile(r"ya29\.[\w.-]+|1//[\w.-]{20,}|GOCSPX-[\w-]+|eyJ[\w-]{5,}\.[\w-]+\.[\w-]+")
"""Access tokens, refresh tokens, client secrets and JWTs, in case `gws` or Google ever echo one."""
_RATE = frozenset({"rateLimitExceeded", "userRateLimitExceeded", "RATE_LIMIT_EXCEEDED", "quotaExceeded"})
_SCOPE = frozenset({"insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"})
SCOPE_REFUSED = "doesn't give Heinzel permission to read it"
"""The words of the refusal for a missing scope; a caller that must not say "sign in again" looks for them."""
_DISABLED = frozenset({"accessNotConfigured", "SERVICE_DISABLED"})


@dataclass(frozen=True, slots=True)
class Process:
    """How one `gws` run ended: its exit code (None if it was stopped at the timeout) and its output, cut."""

    exit_code: int | None
    stdout: bytes
    stderr: bytes = b""
    truncated: bool = False
    """Whether stdout passed `MAX_BYTES` and was cut."""


class _Capture:
    """Drains a pipe in a thread, keeping at most `limit` bytes."""

    def __init__(self, stream: IO[bytes], limit: int) -> None:
        self.chunks: list[bytes] = []
        self.size = 0
        self._limit = limit
        self._thread = threading.Thread(target=self._drain, args=(stream,), daemon=True)
        self._thread.start()

    def _drain(self, stream: IO[bytes]) -> None:
        with stream:
            while chunk := stream.read(65536):
                if self.size < self._limit:
                    self.chunks.append(chunk[: self._limit - self.size])
                self.size += len(chunk)

    def data(self) -> bytes:
        self._thread.join(GRACE)
        return b"".join(self.chunks)

    @property
    def draining(self) -> bool:
        return self._thread.is_alive()


def _read_lines(stream: IO[bytes], on_line: Callable[[str], None]) -> None:
    """Hand each line of `stream` to `on_line`, up to `SIGN_IN_OUTPUT` bytes in all; then read on without looking.

    A line is read at most `SIGN_IN_LINE` + 1 bytes at a time, so memory stays bounded; a longer line is skipped
    whole. If `on_line` fails, the rest is drained unread, so the writer never blocks.
    """
    seen, looking, skipping = 0, True, False
    with stream:
        while raw := stream.readline(SIGN_IN_LINE + 1):
            seen += len(raw)
            ended = raw.endswith(b"\n")
            overlong = not ended and len(raw) > SIGN_IN_LINE
            if looking and not skipping and not overlong and seen <= SIGN_IN_OUTPUT:
                try:
                    on_line(raw.decode(errors="replace").strip())
                except Exception:  # noqa: BLE001 - stop looking, keep draining: a stuck pipe would hang gws
                    looking = False
            skipping = not ended and (overlong or skipping)


def signal_group(pid: int, signum: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):  # the group may be gone already
        os.killpg(pid, signum)


def _group_exists(pid: int) -> bool:
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _stop_and_reap(process: "subprocess.Popen[bytes]") -> None:
    """Fence cleanup until the owned child is confirmed reaped.

    A deadline ends useful work, not ownership of a still-running child. If killing or waiting fails,
    keep the caller (and its credential lease lock) inside this cleanup fence. Cancellation is delivered
    only after reaping, so an uncertain process cannot escape as an ordinary adapter error.
    """
    interrupted: BaseException | None = None
    while True:
        try:
            signal_group(process.pid, signal.SIGKILL)
            process.wait(GRACE)
            if not _group_exists(process.pid):
                break
        except subprocess.TimeoutExpired:
            pass
        except BaseException as exc:  # noqa: BLE001 - cancellation cannot release an unverified live child
            interrupted = exc
        try:
            process.kill()  # direct-child fallback if signalling the process group failed
        except ProcessLookupError:
            pass
        except BaseException as exc:  # noqa: BLE001 - retain ownership until a later wait proves termination
            interrupted = exc
        try:
            threading.Event().wait(0.01)
        except BaseException as exc:  # noqa: BLE001 - interruption cannot remove the cleanup fence
            interrupted = exc
    if interrupted is not None:
        raise interrupted


class Gws:
    """Starts `gws` and waits; the one place that runs a process or sleeps. Tests replace it through the kernel."""

    at_once: int = 6
    """How many runs one read of many items may have side by side: far below what Google allows a person a second, and
    few enough processes for any Mac. 1 where the runs share one leased credential (`CapturedGwsRead`)."""

    def run(self, executable: str, arguments: Sequence[str], timeout: float) -> Process:
        """Run `executable` with `arguments` in its own session; past `timeout` its process group is stopped.

        Raises:
            OSError: If the executable can't be started.
        """
        return self._run(executable, arguments, timeout, (run_environment(executable), NEUTRAL, MAX_BYTES))

    def _run(
        self,
        executable: str,
        arguments: Sequence[str],
        timeout: float,
        context: tuple[Mapping[str, str], str, int],
    ) -> Process:
        """Run a bounded process using the caller-selected private environment.

        Raises:
            OSError: If the subprocess cannot be started or confirmed stopped.
        """
        env, cwd, limit = context
        process = subprocess.Popen(  # noqa: S603 - an argument list, the executable resolved to an absolute path
            [executable, *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(env),
            cwd=cwd,
            start_new_session=True,
        )
        stdout: _Capture | None = None
        stderr: _Capture | None = None
        try:
            stdout = _Capture(cast("IO[bytes]", process.stdout), limit + 1)
            stderr = _Capture(cast("IO[bytes]", process.stderr), MAX_STDERR)
            try:
                exit_code = process.wait(timeout)
            except subprocess.TimeoutExpired:
                exit_code = None
                signal_group(process.pid, signal.SIGTERM)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(GRACE)
        finally:
            try:
                _stop_and_reap(process)
            finally:
                if stdout is not None:
                    stdout.data()
                if stderr is not None:
                    stderr.data()
        if stdout is None or stderr is None:
            msg = "The Google subprocess output could not be captured"
            raise OSError(msg)
        out = stdout.data()
        cut = len(out) > limit or stdout.draining
        return Process(exit_code, out[:limit], stderr.data(), truncated=cut)

    def sign_in(
        self,
        executable: str,
        arguments: Sequence[str],
        on_line: Callable[[str], None],
        stop: threading.Event,
        timeout: float,
    ) -> int | None:
        """Run `gws auth login` without a terminal: each line it prints goes to `on_line`, nothing is kept.

        Its standard input is empty and its two outputs are one pipe, read to `SIGN_IN_OUTPUT` bytes and then drained
        unread. Its exit code; None if `stop` was set or `timeout` passed first, and then its process group is stopped.

        Raises:
            OSError: If the executable can't be started.
        """
        process = subprocess.Popen(  # noqa: S603 - an argument list, the executable resolved to an absolute path
            [executable, *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=run_environment(executable),
            cwd=NEUTRAL,
            start_new_session=True,
        )
        reader = threading.Thread(target=_read_lines, args=(cast("IO[bytes]", process.stdout), on_line), daemon=True)
        reader.start()
        deadline = time.monotonic() + timeout
        try:
            while not stop.is_set() and time.monotonic() < deadline:
                try:
                    return process.wait(SIGN_IN_POLL)
                except subprocess.TimeoutExpired:
                    continue
            return None
        finally:
            _stop_and_reap(process)
            reader.join(GRACE)

    def login(self, executable: str, arguments: Sequence[str], timeout: float) -> int | None:
        """Run `gws auth login` with the terminal, so the person sees its link and prompts; its exit code.

        None if it was still running after `timeout`.

        Raises:
            OSError: If the executable can't be started.
        """
        process = subprocess.Popen(  # noqa: S603 - an argument list, the executable resolved to an absolute path
            [executable, *arguments],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=run_environment(executable),
            cwd=NEUTRAL,
            start_new_session=True,
        )
        opened = threading.Event()
        gate = threading.Lock()
        approved_scopes: frozenset[str] = frozenset()
        if "--scopes" in arguments:
            index = arguments.index("--scopes") + 1
            if index < len(arguments):
                approved_scopes = frozenset(arguments[index].split(","))
        readers = [
            threading.Thread(
                target=_login_output,
                args=(cast("IO[bytes]", stream), target, opened, gate, approved_scopes),
                daemon=True,
            )
            for stream, target in ((process.stdout, sys.stdout), (process.stderr, sys.stderr))
        ]
        for reader in readers:
            reader.start()
        try:
            return process.wait(timeout)
        except subprocess.TimeoutExpired:
            signal_group(process.pid, signal.SIGTERM)
            try:
                process.wait(GRACE)
            except subprocess.TimeoutExpired:
                signal_group(process.pid, signal.SIGKILL)
                process.wait()
            return None
        finally:
            _stop_and_reap(process)
            for reader in readers:
                reader.join(GRACE)

    def sleep(self, seconds: float) -> None:
        """Wait `seconds` before retrying after a rate limit."""
        time.sleep(seconds)


_IDENTITY_SCOPES = {
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
}
_URL_TEXT = re.compile(r"[!-~]+")


def _oauth_request(query: dict[str, list[str]], approved_scopes: frozenset[str]) -> bool:
    scopes = query.get("scope", [])
    if len(scopes) != 1 or query.get("response_type") != ["code"]:
        return False
    if {"code", "access_token", "id_token", "refresh_token"} & query.keys():
        return False
    requested = set(scopes[0].split()) - _IDENTITY_SCOPES
    return bool(requested and requested <= approved_scopes)


def _oauth_loopback(redirects: list[str]) -> bool:
    if len(redirects) != 1 or _URL_TEXT.fullmatch(redirects[0]) is None:
        return False
    redirect = urlsplit(redirects[0])
    return (
        redirect.scheme == "http"
        and redirect.hostname in {"localhost", "127.0.0.1", "::1"}
        and redirect.username is None
        and redirect.password is None
        and bool(redirect.port)
        and redirect.path in {"", "/"}
        and not redirect.query
        and not redirect.fragment
    )


def _consent_url(line: str, approved_scopes: frozenset[str]) -> str | None:
    """Accept only Google's expected authorization flow for the scopes the user approved."""
    if _URL_TEXT.fullmatch(line) is None:
        return None
    try:
        url = urlsplit(line)
        if (url.scheme, url.netloc, url.path) != ("https", "accounts.google.com", "/o/oauth2/auth") or url.fragment:
            return None
        query = parse_qs(url.query, keep_blank_values=True)
        valid = _oauth_request(query, approved_scopes) and _oauth_loopback(query.get("redirect_uri", []))
    except ValueError:
        return None
    return line if valid else None


def _login_output(
    stream: IO[bytes], target: IO[str], opened: threading.Event, gate: threading.Lock, approved_scopes: frozenset[str]
) -> None:
    """Relay all output promptly while looking at bounded complete lines for one consent URL."""
    pending = b""
    seen = 0
    skipping = False
    with stream:
        while chunk := os.read(stream.fileno(), 4096):
            with contextlib.suppress(OSError, ValueError):
                binary = getattr(target, "buffer", None)
                if binary is None:
                    target.write(chunk.decode(errors="replace"))
                    target.flush()
                else:
                    binary.write(chunk)
                    binary.flush()
            for part in chunk.splitlines(keepends=True):
                seen += len(part)
                ended = part.endswith(b"\n")
                if not skipping and seen <= SIGN_IN_OUTPUT:
                    pending += part
                    if len(pending) > SIGN_IN_LINE:
                        pending, skipping = b"", True
                    elif ended:
                        url = _consent_url(pending.decode(errors="replace").strip(), approved_scopes)
                        if url:
                            with gate:
                                if not opened.is_set():
                                    opened.set()
                                    threading.Thread(target=_open_consent, args=(url,), daemon=True).start()
                        pending = b""
                if ended:
                    pending, skipping = b"", False


def _open_consent(url: str) -> None:
    with contextlib.suppress(Exception):  # browser unavailable: the printed link remains usable
        webbrowser.open(url)


def redact(text: str) -> str:
    """`text` cleaned of control and bidirectional characters, token-shaped strings replaced whole, then cut."""
    return _SECRETS.sub("***", clean_text(text))[:MAX_SAID]


class _TooDeep:
    """JSON nested deeper than Python's parser goes."""


TOO_DEEP = _TooDeep()


def _parse(data: bytes) -> object:
    try:
        return cast("object", json.loads(data))
    except RecursionError:
        return TOO_DEEP
    except ValueError:
        return None


def _output(process: Process, api: str, subject: str, limit: float, *, writing: bool) -> object:
    """The JSON `process` printed, or None if it printed none.

    Raises:
        HeinzelError: If it timed out (for a write: look before retrying), printed too much or nested too deeply.
    """
    error = UnknownWriteError if writing else HeinzelError
    if process.exit_code is None:
        then = "it may have happened: look in Google before trying again." if writing else "retry, or raise"
        msg = f"gws did not answer {subject} within {limit:g} seconds; {then}" + ("" if writing else " google.timeout.")
        raise error(msg)
    warning = " The write may have happened. Check Google before trying again." if writing else ""
    if process.truncated:
        msg = f"{api}'s answer for {subject} is larger than {MAX_BYTES:,} bytes.{warning}"
        raise error(msg)
    data = _parse(process.stdout)
    if data is TOO_DEEP:
        msg = f"{api}'s answer for {subject} nests too deeply to read.{warning}"
        raise error(msg)
    return data


def _unwritable(api: str, subject: str, said: str) -> str:
    """The message for a write the sign-in doesn't allow, with the one short step that allows it."""
    if api not in {"Google Calendar", "Gmail"}:
        return (
            f"{api} refused {subject} ({said}). In Settings, open Connectors and Google, "
            "then allow “Change your Docs, Sheets, Slides and Drive files”."
        )
    capability = "mail" if api == "Gmail" else "calendar"
    return (
        f"{api} refused {subject}: your Google sign-in lets Heinzel read your {capability} but not change it "
        f"({said}). To allow changes, run {SETUP} and let Heinzel change your {capability}."
    )


def _rate_limited(error: Mapping[str, Any], *, writing: bool) -> bool:
    """A rate reason on an uncertain server error does not mean Google refused the write."""
    code = error.get("code")
    return code == 429 or (bool(_reasons(error) & _RATE) and (not writing or code == 403))  # noqa: PLR2004


def _failed(subject: str, process: Process, code: object, said: str, *, writing: bool) -> str:
    """Any other failure.

    Raises:
        UnknownWriteError: If Google did not definitively refuse a write.
    """
    failed = f"gws failed on {subject} (exit {process.exit_code}): {said}"
    refused = isinstance(code, int) and 400 <= code < 500  # noqa: PLR2004 - Google said no: nothing changed
    if writing and not refused:
        msg = f"{failed}. It may have happened: look in Google before trying again."
        raise UnknownWriteError(msg)
    return failed


def config_dir(source: Mapping[str, str] | None = None) -> Path:
    """Follow gws's explicit, current and legacy configuration directory lookup."""
    variables = os.environ if source is None else source
    configured = variables.get("GOOGLE_WORKSPACE_CLI_CONFIG_DIR")
    if configured is not None:
        return Path(NEUTRAL) / configured
    home = Path(variables.get("HOME") or Path.home())
    primary = home / ".config" / "gws"
    xdg = Path(variables.get("XDG_CONFIG_HOME", ""))
    legacy = (
        home / "Library" / "Application Support"
        if sys.platform == "darwin"
        else (xdg if xdg.is_absolute() else home / ".config")
    )
    legacy /= "gws"
    return legacy if not primary.exists() and legacy.is_dir() else primary


def _discard_stale_token_cache(directory: Path) -> None:
    """Drop only gws's derived access-token cache if it predates the saved encrypted login."""
    cache = directory / "token_cache.json"
    try:
        saved = (directory / "credentials.enc").lstat()
        cached = cache.lstat()
    except FileNotFoundError:
        return
    if (
        stat.S_ISREG(saved.st_mode)
        and stat.S_ISREG(cached.st_mode)
        and saved.st_uid == cached.st_uid
        and cached.st_mtime_ns < saved.st_mtime_ns
    ):
        cache.unlink(missing_ok=True)


def _saved_sign_in() -> int:
    """When gws last saved its sign-in, from the file's time alone; 0 without one. Its contents are never read."""
    directory = config_dir()
    for name in ("credentials.enc", "credentials.json"):
        with contextlib.suppress(OSError):
            return (directory / name).stat().st_mtime_ns
    return 0


def _on_path(name: str) -> str | None:
    """`name` on the absolute entries of PATH, then in `HOMEBREW_BINS`."""
    return shutil.which(name, path=os.pathsep.join(search_path(os.pathsep.join(os.get_exec_path()))))


def _unversioned(executable: str, process: Process, limit: float) -> str:
    """Why `gws --version` gave no version, for a person: what is wrong and the one next step."""
    said = redact(process.stderr.decode(errors="replace").strip().splitlines()[0]) if process.stderr.strip() else ""
    detail = f" It said: {said}" if said else ""
    check = f"Run {executable} --version in a terminal to see why."
    if process.exit_code is None:
        return f"Heinzel found gws at {executable}, but it gave no answer within {limit:g} seconds. {check}"
    if process.exit_code == 127 and "node" in said:  # noqa: PLR2004 - env: the interpreter is not found
        return (
            f"gws at {executable} needs Node.js, and Heinzel could not find it. "
            f"Install Node.js (brew install node), then restart Heinzel.{detail}"
        )
    if process.exit_code != 0:
        return f"Heinzel found gws at {executable}, but it failed to start (exit {process.exit_code}). {check}{detail}"
    return (
        f"The program at {executable} gave no gws version, so it is not the Google Workspace CLI. "
        f"Install it: {INSTALL}."
    )


def _error(data: object) -> dict[str, Any]:
    error = cast("dict[str, Any]", data).get("error") if isinstance(data, dict) else None
    return cast("dict[str, Any]", error) if isinstance(error, dict) else {}


def _reasons(error: Mapping[str, Any]) -> set[str]:
    """The reasons given: `gws`'s `reason`, and Google's `errors[].reason` and `details[].reason`."""
    found: set[str] = {str(error["reason"])} if error.get("reason") else set()
    for key in ("errors", "details"):
        entries = error.get(key)
        if isinstance(entries, list):
            found |= {
                str(cast("dict[str, Any]", e)["reason"])
                for e in cast("list[object]", entries)
                if isinstance(e, dict) and cast("dict[str, Any]", e).get("reason")
            }
    return found


class GoogleSession:
    """Reads Google's APIs through `gws` as the user `gws` signed in; one per kernel."""

    def __init__(self, settings: GoogleSettings, gws: Gws) -> None:
        """Create the session; the kernel injects the settings and the runner."""
        self._settings = settings
        self._gws = gws
        self._checked: str | None = None  # the executable whose version was checked
        self._refused: int | None = None  # when the saved sign-in Google refused was saved

    @property
    def settings(self) -> GoogleSettings:
        """An independent snapshot of the owning plugin's effective settings."""
        return self._settings.model_copy(deep=True)

    @property
    def at_once(self) -> int:
        """How many runs one read of many items may have side by side (`Gws.at_once`)."""
        return self._gws.at_once

    def signed_in_at(self) -> int:
        """When `gws` last saved its sign-in (0 without one): what a cache of one account's answers is keyed by."""
        return _saved_sign_in()

    def refused(self) -> bool:
        """Whether Google refused the saved sign-in on this process's latest answered request.

        A newer sign-in or a request that works ends it; nothing is asked of Google to find out.
        """
        return self._refused is not None and self._refused == _saved_sign_in()

    def executable(self) -> str:
        """The absolute path of `gws`: `google.gws_path`, or `gws` on PATH, else where Homebrew installs it.

        Raises:
            HeinzelError: If neither names an executable file: where Heinzel looked, and the fix.
        """
        configured = self._settings.gws_path
        found = configured if configured is not None else _on_path("gws")
        if found is None or not Path(found).is_file() or not os.access(found, os.X_OK):
            if configured:
                where = f"at {configured}, the path in google.gws_path"
            else:
                where = f"on PATH, in {' or '.join(HOMEBREW_BINS)}"
            msg = f"Heinzel can't find the Google Workspace CLI (gws): it looked {where}. Install it: {INSTALL}."
            raise HeinzelError(msg)
        return str(Path(found).absolute())  # symlinks stay: a launcher may need its own name

    def get(  # noqa: PLR0913 - the request and how to report it
        self,
        api: str,
        command: Sequence[str],
        params: Mapping[str, object],
        subject: str,
        timeout: float | None = None,
        *,
        body: Mapping[str, object] | None = None,
    ) -> tuple[dict[str, Any], int]:
        """Run `gws <command> --params <params>` and return the JSON object it prints, and its size in bytes.

        Args:
            api: The API's name for messages, e.g. `Google Docs`.
            command: Service, resource and method, e.g. `("docs", "documents", "get")`.
            params: The method's parameters.
            subject: What was asked for, for messages, e.g. `document 1AbC`.
            timeout: Seconds `gws` may take, at most `google.timeout`; `google.timeout` when not given.
            body: The request body of a read that posts one (`--json`), such as Calendar's free/busy query.

        Raises:
            HeinzelError: If `gws` is missing, not signed in, times out, prints too much, or Google refuses
                (`GwsSignInError` when it is not signed in or its sign-in expired).
        """
        return self._call(api, command, params, body, subject, timeout, writing=False)

    def write(  # noqa: PLR0913, PLR0917 - optional upload and output arguments
        self,
        api: str,
        command: Sequence[str],
        params: Mapping[str, object],
        body: Mapping[str, object] | None,
        subject: str,
        extra: Sequence[str] = (),
    ) -> dict[str, Any]:
        """Run a method that changes something, `gws <command> --params <params> --json <body>`; what it answers.

        A rate-limited write is retried like a read, since Google refused it; one that timed out is not, since it
        may have happened: the message says to look before trying again. An empty answer (a delete) is `{}`.

        Raises:
            HeinzelError: As `get` does; past the timeout with what to check before retrying; a missing scope names
                the sign-in with the write scopes.
        """
        return self._call(api, command, params, body, subject, None, writing=True, extra=extra)[0]

    def _call(  # noqa: PLR0913, PLR0917 - get's and write's arguments
        self,
        api: str,
        command: Sequence[str],
        params: Mapping[str, object],
        body: Mapping[str, object] | None,
        subject: str,
        timeout: float | None,
        *,
        writing: bool,
        extra: Sequence[str] = (),
    ) -> tuple[dict[str, Any], int]:
        limit = self._settings.timeout if timeout is None else min(timeout, self._settings.timeout)
        executable = self.executable()
        if self._checked != executable:
            self.version()
            self._checked = executable
        arguments = [*command, "--params", json.dumps(dict(params), separators=(",", ":"))]
        if body:
            arguments += ["--json", json.dumps(dict(body), separators=(",", ":"))]
        arguments += [*extra, "--format", "json"]
        waits = 0
        while True:
            try:
                process = self._gws.run(executable, arguments, limit)
            except OSError as exc:
                msg = f"Could not start gws for {subject}: {type(exc).__name__}. Check google.gws_path: {INSTALL}."
                raise HeinzelError(msg) from None
            data = _output(process, api, subject, limit, writing=writing)
            error = _error(data)
            if writing and process.exit_code == 0 and not process.stdout.strip():
                self._refused = None
                return {}, 0  # a delete answers nothing
            if process.exit_code == 0 and isinstance(data, dict) and "error" not in cast("dict[str, Any]", data):
                self._refused = None
                return cast("dict[str, Any]", data), len(process.stdout)
            if process.exit_code == 0 and not (isinstance(data, dict) and "error" in cast("dict[str, Any]", data)):
                msg = f"gws answered {subject} with something other than a JSON object; is it the Google Workspace CLI?"
                if writing:
                    msg += " It may have happened: look in Google before trying again."
                    raise UnknownWriteError(msg)
                raise HeinzelError(msg)
            limited = _rate_limited(error, writing=writing)
            if limited and waits < RETRIES:
                self._gws.sleep(float(2**waits))
                waits += 1
                continue
            problem = self._problem(api, subject, process, error, waits, writing=writing)
            raise self._failure(problem)

    def _failure(self, problem: str) -> HeinzelError:
        """The error for `problem`, remembering a refused sign-in."""
        if not problem.startswith(NOT_SIGNED_IN):
            return HeinzelError(problem)
        self._refused = _saved_sign_in()
        return GwsSignInError(problem)

    def pages(
        self, api: str, command: Sequence[str], params: Mapping[str, object], subject: str, items: str
    ) -> Iterator[tuple[list[dict[str, Any]], dict[str, Any]]]:
        """Each page of a list method, following `nextPageToken`, within `MAX_PAGES` and `BUDGET`.

        Stop iterating early to stop running `gws`.

        Yields:
            The objects under `items` of one page, and the whole page for its other fields.

        Raises:
            HeinzelError: As `get` does, and when the pages pass `MAX_PAGES` or `BUDGET`: narrow the window.
        """
        token: str | None = None
        spent = 0
        for _ in range(MAX_PAGES):
            page, size = self.get(api, command, {**params, "pageToken": token} if token else params, subject)
            spent += size
            if spent > BUDGET:
                msg = f"{api}'s answers for {subject} pass {BUDGET:,} bytes; ask for a narrower window."
                raise HeinzelError(msg)
            found = page.get(items, [])
            if not isinstance(found, list):
                msg = f"{api} answered {subject} without a list of {items}."
                raise HeinzelError(msg)
            objects = [cast("dict[str, Any]", item) for item in cast("list[object]", found) if isinstance(item, dict)]
            yield objects, page
            following = page.get("nextPageToken")
            if not isinstance(following, str) or not following:
                return
            token = following
        msg = f"{subject} has more than {MAX_PAGES} pages of results in {api}; ask for a narrower window."
        raise HeinzelError(msg)

    def version(self) -> str:
        """The version of `gws`, from `gws --version`, which needs no network.

        Raises:
            HeinzelError: If `gws` is missing, can't say its version, or is older than `MIN_VERSION`.
        """
        executable = self.executable()
        limit = min(self._settings.timeout, 10.0)
        try:
            process = self._gws.run(executable, ["--version"], limit)
        except OSError as exc:
            msg = f"Could not start gws: {type(exc).__name__}; {INSTALL}."
            raise HeinzelError(msg) from None
        found = _VERSION.search(process.stdout.decode(errors="replace")) if process.exit_code == 0 else None
        if found is None:
            raise HeinzelError(_unversioned(executable, process, limit))
        number = tuple(int(part) for part in found.groups())
        shown = ".".join(found.groups())
        if number < MIN_VERSION:
            minimum = ".".join(map(str, MIN_VERSION))
            msg = f"gws {shown} is older than {minimum}, which this plugin needs; upgrade: {INSTALL}."
            raise HeinzelError(msg)
        return shown

    def verify_sign_in(self, *, calendar: bool) -> None:
        """After gws saves an OAuth grant, refresh stale access tokens and check Calendar if requested.

        Raises:
            HeinzelError: The stale cache could not be cleared or Calendar access could not be verified.
        """
        try:
            _discard_stale_token_cache(config_dir())
        except OSError as exc:
            msg = "Google sign-in was saved, but Heinzel could not refresh the local Google token cache."
            raise HeinzelError(msg) from exc
        if not calendar:
            return
        try:
            self.get(
                "Google Calendar",
                ("calendar", "events", "list"),
                {"calendarId": "primary", "maxResults": 1, "fields": "kind"},
                "Calendar access",
                15.0,
            )
        except HeinzelError as exc:
            if SCOPE_REFUSED in str(exc):
                msg = "Google sign-in was saved, but Calendar permission is missing. Sign in again and allow Calendar."
            else:
                msg = "Google sign-in was saved, but Heinzel could not verify Calendar access. Try again."
            raise HeinzelError(msg) from exc

    def signed_in(self) -> tuple[bool, str]:
        """Whether `gws` has stored credentials, and a detail; from its files alone, so nothing reaches Google.

        `gws auth status` isn't used: it may refresh the token and ask Google who is signed in. The files are those
        `gws` keeps in its configuration directory:
        `credentials.enc` (encrypted, its key in the keyring) or `credentials.json`, and the OAuth client in
        `client_secret.json`. Whether Google still accepts the sign-in shows on the first read.

        Raises:
            HeinzelError: If `gws` is missing or too old (`version`).
        """
        shown = self.version()
        directory = config_dir()
        stored = next((n for n in ("credentials.enc", "credentials.json") if (directory / n).is_file()), None)
        if stored is not None:
            return True, f"gws {shown} has a sign-in ({stored})"
        if (directory / "client_secret.json").is_file():
            return False, f"gws {shown} is not signed in"
        return False, f"gws {shown} has no OAuth client and is not signed in"

    def _problem(  # noqa: PLR0911, PLR0913 - one message per kind of failure
        self, api: str, subject: str, process: Process, error: Mapping[str, Any], waits: int, *, writing: bool = False
    ) -> str:
        """What went wrong, for a person; never a token, and `gws`'s own words cleaned and cut."""
        said = redact(str(error.get("message") or process.stderr.decode(errors="replace").strip() or "no details"))
        code = error.get("code")
        reasons = _reasons(error)
        if _rate_limited(error, writing=writing):
            return f"{api}'s rate limit is reached for {subject} after {waits} retries: retry in a minute."
        if process.exit_code == 2 or code == 401:  # noqa: PLR2004 - gws's auth error, or Unauthorized
            return f"{NOT_SIGNED_IN} Google, or its sign-in expired ({said}). Sign in again: {SETUP}."
        if reasons & _SCOPE and writing:
            return _unwritable(api, subject, said)
        if reasons & _SCOPE:
            return (
                f"{api} refused {subject}: your Google sign-in {SCOPE_REFUSED} ({said}). "
                f"Sign in again and allow it: {SETUP}."
            )
        if reasons & _DISABLED:
            return f"{api} is not enabled in the Google Cloud project of gws's OAuth client ({said}); enable it there."
        if code == 404:  # noqa: PLR2004 - Not Found
            return f"{api} has no {subject}, or the signed-in account can't see it: check the link, or ask for access."
        if code == 409 and writing:  # noqa: PLR2004 - Conflict
            return f"{api} refused {subject}: it exists already or changed meanwhile ({said}); look before retrying."
        if code == 403:  # noqa: PLR2004 - Forbidden
            return f"{api} refused {subject} ({said}); the signed-in account may lack access to it."
        if process.exit_code == 4:  # noqa: PLR2004 - gws could not fetch the API's discovery document
            return f"gws could not load {api}'s API description ({said}); check the network and retry."
        return _failed(subject, process, code, said, writing=writing)
