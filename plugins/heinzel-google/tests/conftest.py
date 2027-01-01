"""Shared fixtures: a fake Google Workspace CLI behind the plugin's `Gws`, and kernels that use it. Nothing goes online.

heinzel.testing (a pytest plugin, loaded automatically) brings the rest: every test is exactly one of unit,
integration or e2e and gets its level's timeout (docs/CODING_STANDARDS.md#tests), and every test has its own
HZ_CONFIG_HOME, HZ_DATA_DIR, HZ_CACHE_DIR, HZ_STATE_DIR, HZ_LOG_DIR and daemon unit directory, without the developer's
HZ_* variables.
"""

import json
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from heinzel import Config, Kernel, Module, ModuleRecord, Settings
from heinzel.kernel import Origin, discover

from heinzel_google import GoogleSession, GoogleSettings, Gws, Process, _gws
from heinzel_google._gws import config_dir

DOC_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz"
TEST_ORIGIN = Origin(distribution="heinzel-test", version="0", builtin=False)
SIGNED_IN = {"auth_method": "oauth2", "credential_source": "encrypted_credentials", "storage": "keyring"}


@dataclass
class Run:
    """One `gws` run the fake received."""

    executable: str
    arguments: list[str]
    timeout: float

    @property
    def command(self) -> tuple[str, ...]:
        return (
            tuple(self.arguments[: self.arguments.index("--params")])
            if "--params" in self.arguments
            else tuple(self.arguments)
        )

    @property
    def params(self) -> dict[str, Any]:
        return json.loads(self.arguments[self.arguments.index("--params") + 1]) if "--params" in self.arguments else {}

    @property
    def body(self) -> dict[str, Any] | None:
        """The request body (`--json`), or None without one."""
        return json.loads(self.arguments[self.arguments.index("--json") + 1]) if "--json" in self.arguments else None


def output(body: object, exit_code: int = 0, stderr: bytes = b"") -> Process:
    """What `gws` prints: `body` as JSON on stdout."""
    return Process(exit_code, json.dumps(body).encode(), stderr)


@dataclass
class FakeGws(Gws):
    """The Google Workspace CLI in memory: answers per command (and page token), records runs and waits."""

    routes: dict[tuple[tuple[str, ...], str | None], list[Process]] = field(default_factory=dict)
    runs: list[Run] = field(default_factory=list)
    slept: list[float] = field(default_factory=list)
    status: Process = field(default_factory=lambda: output(SIGNED_IN))
    error: OSError | None = None
    fail_after: int = 0
    """Runs that succeed before `error` is raised."""
    login_code: int | None = 0
    version: Process = field(default_factory=lambda: Process(0, b"gws 0.22.5\n"))
    logins: list[list[str]] = field(default_factory=list)
    sign_in_lines: list[str] = field(default_factory=list)
    """What the fake `gws auth login` prints when Heinzel signs it in."""
    sign_in_code: int | None = 0
    sign_ins: list[list[str]] = field(default_factory=list)

    def run(self, executable: str, arguments: Sequence[str], timeout: float) -> Process:
        run = Run(executable, list(arguments), timeout)
        if run.command == ("tasks", "tasklists", "list") and not any(key[0] == run.command for key in self.routes):
            return output({"items": []})  # a test that doesn't script Google Tasks sees no task lists, unrecorded
        self.runs.append(run)
        if self.error is not None and len(self.runs) > self.fail_after:
            raise self.error
        if run.command == ("auth", "status"):
            return self.status
        if run.command == ("--version",):
            return self.version
        about = f"id:{run.params.get('id')}"  # an answer for this one item, else the command's
        queue = self.routes.get((run.command, about)) or self.routes.get((run.command, run.params.get("pageToken")))
        assert queue, f"unexpected gws run: {arguments}"
        return queue.pop(0) if len(queue) > 1 else queue[0]  # the last answer repeats

    def sign_out(self, *, client: bool = True) -> None:
        """Remove gws's stored sign-in, and its OAuth client too unless `client`."""
        directory = config_dir()
        (directory / "credentials.enc").unlink(missing_ok=True)
        if not client:
            (directory / "client_secret.json").unlink(missing_ok=True)

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    def login(self, executable: str, arguments: Sequence[str], timeout: float) -> int | None:
        self.logins.append(list(arguments))
        if self.login_code == 0:
            (config_dir() / "credentials.enc").write_bytes(b"encrypted")
        return self.login_code

    def sign_in(
        self,
        executable: str,
        arguments: Sequence[str],
        on_line: Callable[[str], None],
        stop: threading.Event,
        timeout: float,
    ) -> int | None:
        del executable, stop, timeout
        self.sign_ins.append(list(arguments))
        for line in self.sign_in_lines:
            on_line(line)
        return self.sign_in_code

    def on(self, command: tuple[str, ...], *answers: Process, page: str | None = None, item: str | None = None) -> None:
        """Answer runs of `command` (with page token `page`) with `answers` in turn, the last one from then on.

        With `item`, only the runs that ask for that id: reads that run side by side come in no fixed order.
        """
        self.routes[command, page if item is None else f"id:{item}"] = list(answers)

    def json(self, command: tuple[str, ...], body: object, page: str | None = None, item: str | None = None) -> None:
        self.on(command, output(body), page=page, item=item)

    def file(self, file_id: str, mime: str, name: str = "Plan", version: str = "42") -> None:
        """Drive metadata of a file (the fake answers every `files get` alike)."""
        self.json(("drive", "files", "get"), {"id": file_id, "name": name, "mimeType": mime, "version": version})

    def doc(self, file_id: str = DOC_ID, title: str = "Plan", content: list[object] | None = None) -> None:
        """A Google Doc: Drive metadata and the Docs API's document with one tab."""
        self.file(file_id, "application/vnd.google-apps.document", title)
        body = {
            "content": content
            if content is not None
            else [{"paragraph": {"elements": [{"textRun": {"content": "Hello\n"}}]}}]
        }
        self.json(
            ("docs", "documents", "get"),
            {
                "documentId": file_id,
                "title": title,
                "revisionId": "rev-7",
                "tabs": [{"tabProperties": {"tabId": "t.0", "title": "Tab 1"}, "documentTab": {"body": body}}],
            },
        )

    @property
    def api_runs(self) -> list[Run]:
        return [r for r in self.runs if r.command not in {("auth", "status"), ("--version",)}]


@pytest.fixture(autouse=True)
def gws_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """gws's configuration directory with an OAuth client and a sign-in, as `gws auth login` leaves it."""
    directory = tmp_path / "gws-config"
    directory.mkdir()
    (directory / "client_secret.json").write_text("{}", encoding="utf-8")
    (directory / "credentials.enc").write_bytes(b"encrypted")
    monkeypatch.setenv("GOOGLE_WORKSPACE_CLI_CONFIG_DIR", str(directory))
    return directory


@pytest.fixture(autouse=True)
def no_homebrew(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    """Empty stand-ins for Homebrew's directories, so the host's own gws or node never answers a test."""
    bins = (str(tmp_path / "homebrew-arm" / "bin"), str(tmp_path / "homebrew-intel" / "bin"))
    monkeypatch.setattr(_gws, "HOMEBREW_BINS", bins)
    return bins


@pytest.fixture
def gws_path(tmp_path: Path) -> str:
    """An executable file standing in for `gws`; the fake never starts it."""
    path = tmp_path / "bin" / "gws"
    path.parent.mkdir()
    path.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def fake_gws() -> FakeGws:
    """A fresh fake Google Workspace CLI."""
    return FakeGws()


@pytest.fixture
def calendar_access(fake_gws: FakeGws) -> None:
    """Google accepts the Calendar probe after a test sign-in."""
    fake_gws.json(("calendar", "events", "list"), {"kind": "calendar#events"})


@pytest.fixture
def session(fake_gws: FakeGws, gws_path: str) -> GoogleSession:
    """A session whose `gws` is the fake."""
    return GoogleSession(GoogleSettings(gws_path=gws_path), fake_gws)


@pytest.fixture
def boot() -> Callable[..., Kernel]:
    """Boot a kernel the way the `hz` command does: Heinzelmännchen's built-in modules plus every installed plugin."""

    def make(**settings: object) -> Kernel:
        records, errors = discover()
        return Kernel(Settings(**settings), records, errors)

    return make


@pytest.fixture
def google_kernel(fake_gws: FakeGws, gws_path: str, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Kernel]:
    """A kernel with every installed plugin, extra test-only modules, the given configuration and the fake `gws`."""
    monkeypatch.setenv("HZ_GOOGLE__GWS_PATH", gws_path)

    def make(config: Config | None = None, **modules: Module) -> Kernel:
        records, errors = discover()
        records += [ModuleRecord(qualname=name, module=module, origin=TEST_ORIGIN) for name, module in modules.items()]
        kernel = Kernel(Settings(), records, errors, config or Config.empty())
        kernel.bind(Gws, fake_gws)
        return kernel

    return make


@pytest.fixture
def make_kernel():
    def make(*, builtins=False, settings_=None, config=None, **modules):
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
        return Kernel(settings_ or config.settings(Settings, "hz"), records, config=config)

    return make


@pytest.fixture
def file_adapter_models(monkeypatch):
    """Provide the writable SDK's result shapes for adapter tests on a host without Files.

    Only the adapter's local model bindings change. Kernel registration and native read-only hosts
    keep their installed contracts. Direct calls with the original host models are tested separately.
    """
    import heinzel

    if hasattr(heinzel, "Files"):
        return

    from heinzel_google import _files

    class FileContent(_files.FileContent):
        full_fidelity: bool = False

    class StoredFile(_files.StoredFile):
        all_children_visible: bool = False

    monkeypatch.setattr(_files, "FileContent", FileContent)
    monkeypatch.setattr(_files, "StoredFile", StoredFile)
