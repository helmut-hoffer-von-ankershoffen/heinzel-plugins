"""The same disposable Linux browser and source snapshot for authors and CI."""

import contextlib
import hashlib
import json
import os
import selectors
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from enum import StrEnum
from pathlib import Path

from heinzel_plugin_tools.privacy import (
    MOST_LINES,
    RENDER_INTEGRITY_EXIT,
    RENDER_MISMATCH_EXIT,
    CaptureError,
    RenderComparison,
    _confidentiality_module,
    regular_bytes,
    safe_path,
)

IMAGE = (
    "mcr.microsoft.com/playwright/python:v1.64.1-noble@sha256:"
    "330d401ae23c905896a0c26c66c36fc971b621519e7b11b435a8328d7bf6e031"
)
PLATFORM = "linux/amd64"
BOOTSTRAP_WHEEL = "uv-0.13.7-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl"
BOOTSTRAP_SHA256 = "2c9bdc4a872b60a93c5f26c0791089ea11585a4f9d3b3c017d78eb8487505e25"
BOOTSTRAP_URL = (
    "https://files.pythonhosted.org/packages/b9/93/0e053a2ca4523ee9825ccbedeb7121470d0a188933f11688b6d90d7f5c08/"
    + BOOTSTRAP_WHEEL
)
BOOTSTRAP_LIMIT = 20 * 1024 * 1024
OUTPUT_LIMIT = 4 * 1024 * 1024


class RenderStage(StrEnum):
    WORKER = "worker"
    PROTOCOL = "protocol"
    CAPTURE = "capture"
    SOURCE_INTEGRITY = "source-integrity"
    COMPARISON = "comparison"
    UNKNOWN = "unknown"


class RenderCheckFailure(CaptureError):
    """A public failure with a host-defined stage; of the worker's data only scene names of the plan and numbers."""

    def __init__(self, stage: RenderStage, comparison: RenderComparison | None = None, places: str = "") -> None:
        self.stage = stage
        self.comparison = (
            comparison if stage is RenderStage.COMPARISON and isinstance(comparison, RenderComparison) else None
        )
        diagnostic = f" [{self.comparison.value}]" if self.comparison is not None else ""
        self.places = places
        diagnostic += f" at {places}" if places else ""
        super().__init__(
            f"Zero-secret rendering comparison failed ({stage.value}){diagnostic}; "
            "no private-policy approval or publication"
        )


def unique_render_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Refuse conflicting JSON members instead of silently trusting the last occurrence."""
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate render worker fields")
    return fields


def differing_places(found: object, committed: dict[str, int]) -> str:
    """`scene.txt:12,31` for each scene of `committed` (its number of lines); anything else breaks the protocol."""
    if not isinstance(found, dict) or not found or not found.keys() <= committed.keys():
        raise RenderCheckFailure(RenderStage.PROTOCOL)
    for scene, numbers in found.items():
        if (
            not isinstance(numbers, list)
            or not 0 < len(numbers) <= MOST_LINES
            or any(type(number) is not int or not 0 < number <= committed[scene] for number in numbers)
        ):
            raise RenderCheckFailure(RenderStage.PROTOCOL)
    return "; ".join(f"{scene}.txt:{','.join(map(str, found[scene]))}" for scene in committed if scene in found)


def require_render_match(returncode: int, report: object, committed: dict[str, int] | None = None) -> None:
    """Classify the worker protocol after checking both source snapshots; `committed`: lines of each scene's text."""
    if not isinstance(report, dict):
        raise RenderCheckFailure(RenderStage.PROTOCOL)
    if (
        returncode == 0
        and report.get("ok") is True
        and report.get("verified") is True
        and "comparison_mismatch" not in report
        and "comparison" not in report
    ):
        return
    base_fields = {"ok", "comparison_mismatch"}
    if report.get("ok") is False:
        if returncode == RENDER_MISMATCH_EXIT and report.get("comparison_mismatch") is True:
            places = differing_places(report.pop("lines"), committed or {}) if "lines" in report else ""
            if set(report) == base_fields:
                raise RenderCheckFailure(RenderStage.COMPARISON, places=places)
            if set(report) == base_fields | {"comparison"} and isinstance(report["comparison"], str):
                try:
                    comparison = RenderComparison(report["comparison"])
                except ValueError:
                    raise RenderCheckFailure(RenderStage.PROTOCOL) from None
                raise RenderCheckFailure(RenderStage.COMPARISON, comparison, places)
        if returncode == 1 and set(report) == base_fields and report["comparison_mismatch"] is False:
            raise RenderCheckFailure(RenderStage.CAPTURE)
    raise RenderCheckFailure(RenderStage.PROTOCOL)


def bootstrap_wheel() -> bytes:
    """Cache only a hash-locked public wheel; the worker never sees or writes this host cache."""
    cache = Path.home() / ".cache/heinzel-plugin-tools/bootstrap"
    path = cache / BOOTSTRAP_WHEEL
    if path.exists() or path.is_symlink():
        data = regular_bytes(path, BOOTSTRAP_LIMIT)
    else:
        try:
            with urllib.request.urlopen(BOOTSTRAP_URL, timeout=60) as response:  # noqa: S310 - fixed public HTTPS URL
                data = response.read(BOOTSTRAP_LIMIT + 1)
        except (OSError, urllib.error.URLError) as error:
            raise CaptureError(
                "Cannot fetch the hash-locked public capture bootstrap wheel; retry when transport recovers"
            ) from error
    if len(data) > BOOTSTRAP_LIMIT or hashlib.sha256(data).hexdigest() != BOOTSTRAP_SHA256:
        raise CaptureError(
            "Public capture bootstrap wheel hash differs; remove the invalid cached wheel before retrying"
        )
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as handle:
            handle.write(data)
            temporary = Path(handle.name)
        try:
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    return data


def configured_terms() -> str:
    """Require the real external scanner policy; never put its contents in command arguments or logs."""
    checker = _confidentiality_module()
    terms = checker.load_terms() if checker else []
    if not terms:
        raise CaptureError("Canonical capture requires configured confidential terms, including on an author's machine")
    return "\n".join(terms) + "\n"


def command(argv: list[str], *, cwd: Path, capture: bool = False, capture_stderr: bool = False, timeout: int = 900):
    if capture or capture_stderr:
        return bounded_command(argv, cwd=cwd, capture=capture, capture_stderr=capture_stderr, timeout=timeout)
    try:
        return subprocess.run(
            argv,
            cwd=cwd,
            text=True,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture_stderr else None,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CaptureError(
            "Canonical Linux capture needs a running Docker engine and the pinned public image"
        ) from error


def bounded_command(argv, *, cwd, capture, capture_stderr, timeout):
    """Drain captured pipes with a fixed aggregate ceiling and a deadline."""
    import time

    try:
        with subprocess.Popen(
            argv,
            cwd=cwd,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture_stderr else None,
        ) as process:
            try:
                buffers = {"stdout": bytearray(), "stderr": bytearray()}
                deadline = time.monotonic() + timeout
                total = 0
                with selectors.DefaultSelector() as selector:
                    for name in buffers:
                        stream = getattr(process, name)
                        if stream is not None:
                            selector.register(stream, selectors.EVENT_READ, name)
                    while selector.get_map():
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise CaptureError("Canonical capture output timed out")
                        for key, _ in selector.select(min(remaining, 0.1)):
                            data = os.read(key.fileobj.fileno(), 65536)
                            if not data:
                                selector.unregister(key.fileobj)
                                continue
                            total += len(data)
                            if total > OUTPUT_LIMIT:
                                raise CaptureError("Canonical capture output exceeds transfer limit")
                            buffers[key.data].extend(data)
                    process.wait(timeout=max(0.001, deadline - time.monotonic()))
                return subprocess.CompletedProcess(
                    argv,
                    process.returncode,
                    buffers["stdout"].decode() if capture else None,
                    buffers["stderr"].decode() if capture_stderr else None,
                )
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    except (OSError, subprocess.TimeoutExpired, UnicodeError) as error:
        raise CaptureError("Canonical Linux capture returned invalid output or timed out") from error


def copy_draft(source: Path, root: Path, plan: dict) -> None:
    """Import only bounded, validated scene artifacts, never arbitrary container paths."""
    from heinzel_plugin_tools import capture

    draft = source / capture.DRAFT
    manifest = json.loads(regular_bytes(safe_path(draft, capture.DRAFT_MANIFEST), 1024 * 1024))
    capture.draft_artifacts(source, plan, manifest)
    names = [f"{scene['name']}.{ext}" for scene in plan["scenes"] for ext in ("png", "txt", "scan.txt")]
    names += [capture.DRAFT_MANIFEST, "index.html"]
    payload = {name: regular_bytes(safe_path(draft, name), 20 * 1024 * 1024) for name in names}
    target = safe_path(root, capture.DRAFT)
    target.mkdir(parents=True, exist_ok=True)
    destinations = {name: safe_path(target, name) for name in payload}
    for name, data in payload.items():
        destination = destinations[name]
        with tempfile.NamedTemporaryFile(dir=target, delete=False) as handle:
            handle.write(data)
            staged = Path(handle.name)
        try:
            safe_path(target, name)
            os.replace(staged, destination)
        finally:
            staged.unlink(missing_ok=True)


def source_inventory(root: Path) -> bytes:
    """Use repository provenance, or an empty private index for standalone authors."""
    root = root.resolve()
    inventory = ["ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "."]
    try:
        # lexists also catches broken gitfiles/links: damaged repositories must
        # never become standalone sources merely because Git cannot read them.
        repository = any(
            os.path.lexists(parent / ".git")
            or (os.path.lexists(parent / "HEAD") and os.path.lexists(parent / "objects"))
            for parent in (root, *root.parents)
        )
        explicit_repository = any(
            key in os.environ for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
        )
        if repository or explicit_repository:
            listed = subprocess.run(["git", "-C", str(root), *inventory], capture_output=True, check=False, timeout=60)
        else:
            # Never initialize the author directory, load templates/hooks, or
            # consult user configuration for this scoped .gitignore inventory.
            environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
            with tempfile.TemporaryDirectory(prefix="hz-gallery-inventory-") as temporary:
                initialized = subprocess.run(
                    [
                        "git",
                        "-c",
                        f"core.hooksPath={os.devnull}",
                        "init",
                        "--bare",
                        "--quiet",
                        "--template=",
                        temporary,
                    ],
                    env=environment,
                    capture_output=True,
                    check=False,
                    timeout=60,
                )
                if initialized.returncode:
                    raise CaptureError("Cannot initialize the isolated authoring inventory")
                listed = subprocess.run(
                    ["git", f"--git-dir={temporary}", f"--work-tree={root}", *inventory],
                    env=environment,
                    capture_output=True,
                    check=False,
                    timeout=60,
                )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CaptureError("Canonical snapshot requires Git source provenance") from error
    if listed.returncode:
        raise CaptureError("Canonical snapshot requires Git source provenance")
    return listed.stdout


def snapshot_files(root: Path, plan: dict, *, require_definition: bool = True) -> list[str]:
    """Select the same validated authoring allowlist in repositories and standalone sources."""
    from heinzel_plugin_tools import capture

    names = sorted({name for name in source_inventory(root).decode().split("\0") if name})
    package_files = {
        "pyproject.toml",
        "README.md",
        "LICENSE",
        "requirements.lock",
        "plugin-lock.json",
        "hatch_build.py",
        "Makefile",
    }
    required = {"pyproject.toml"}
    if require_definition or safe_path(root, capture.PLAN).exists():
        required.add(capture.PLAN.as_posix())
    required |= capture.fixture_files(plan, names)
    gallery_files = {capture.MANIFEST.as_posix(), (capture.OUTPUT / "index.html").as_posix()}
    gallery_files.update(
        (capture.OUTPUT / f"{scene['name']}.{extension}").as_posix()
        for scene in plan["scenes"]
        for extension in ("png", "txt")
    )
    selected = []
    for name in names:
        path = Path(name)
        if path.as_posix() != name or path.is_absolute() or ".." in path.parts:
            raise CaptureError("Canonical snapshot contains an invalid source path")
        if set(path.parts) & (capture.IGNORED | {".git", ".env", ".netrc", ".npmrc", ".pypirc"}):
            continue
        if any(part.startswith(".env.") for part in path.parts):
            continue
        if name in package_files | required | gallery_files or path.parts[0] in {
            "src",
            "web",
            "assets",
            "static",
            "templates",
            "resources",
            "vendor-provenance",
        }:
            source = safe_path(root, name)
            # A tracked deletion is not an input; dangling links are still refused above.
            if source.exists():
                regular_bytes(source, 20 * 1024 * 1024)
                selected.append(name)
    if not required.issubset(selected):
        raise CaptureError("Canonical snapshot is missing required source provenance")
    return selected


def copy_snapshot(root: Path, project: Path, names: list[str]) -> None:
    """Copy only selected regular files, never directory trees or linked components."""
    project.mkdir()
    for name in names:
        data = regular_bytes(safe_path(root, name), 20 * 1024 * 1024)
        destination = safe_path(project, name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        destination.chmod(0o644 | (safe_path(root, name).stat().st_mode & 0o111))


def run(args) -> dict:
    """Capture a copy without host tools, applications, credentials, sockets or Python environments."""
    from heinzel_plugin_tools import capture

    if args.headed:
        raise CaptureError("Canonical Linux capture is headless; review its generated contact sheet")
    root = args.project.resolve()
    plan = capture.read_plan(root)
    render_check = getattr(args, "render_check", False)
    if not render_check:
        configured_terms()  # Only the trusted host applies private policy; rendering receives none.
    source_files = snapshot_files(root, plan)
    original_inputs = capture.input_digest(root, plan, source_files=source_files)
    if args.verify and not render_check:
        capture.check_capture(root)
    with tempfile.TemporaryDirectory(prefix="hz-gallery-linux-") as scratch:
        work = Path(scratch)
        project = work / "project"
        copy_snapshot(root, project, source_files)
        from heinzel_plugin_tools.capture_worker import fingerprints

        state = fingerprints(project, source_files)
        (work / "source-state.json").write_text(
            json.dumps({name: {"sha256": value["sha256"], "mode": value["mode"]} for name, value in state.items()})
        )
        (work / "source-files.json").write_text(json.dumps(source_files))
        (work / "source-digest.txt").write_text(original_inputs)
        (work / BOOTSTRAP_WHEEL).write_bytes(bootstrap_wheel())
        for directory in ("home", "cache", "python", "bootstrap"):
            (work / directory).mkdir()
        runtime = work / "runtime"
        package = Path(__file__).resolve().parent
        shutil.copytree(package, runtime / "src/heinzel_plugin_tools", ignore=shutil.ignore_patterns("__pycache__"))
        (runtime / "scripts").mkdir()
        shutil.copyfile(Path(_confidentiality_module().__file__), runtime / "scripts/check_confidentiality.py")
        core = args.core
        if core and Path(core).expanduser().is_file():
            selected = Path(core).expanduser()
            (work / "core").mkdir()
            shutil.copyfile(selected, work / "core" / selected.name)
            core = "/capture/core/" + selected.name
        child = [
            "uv",
            "run",
            "--no-project",
            "--script",
            "/capture/runtime/src/heinzel_plugin_tools/capture.py",
            "--project",
            "/capture/project",
            "--container-worker",
            "--json",
            "--verify" if args.verify else "--draft",
        ]
        if core:
            child += ["--core", core]
        if args.strict_images:
            child += ["--strict-images"]
        if render_check:
            child += ["--render-check-worker"]
        print("Capturing inside the isolated Linux worker…", file=sys.stderr, flush=True)
        container = "hz-gallery-" + uuid.uuid4().hex
        try:
            result = command(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--name",
                    container,
                    "--platform",
                    PLATFORM,
                    "--user",
                    f"{os.getuid()}:{os.getgid()}",
                    "--hostname",
                    "demo-host",
                    "--ipc=private",
                    "--shm-size=1g",
                    "--mount",
                    f"type=bind,source={work},target=/capture",
                    "--workdir",
                    "/capture/project",
                    "--env",
                    "LANG=C.UTF-8",
                    "--env",
                    "HOME=/capture/home",
                    "--env",
                    "UV_CACHE_DIR=/capture/cache",
                    "--env",
                    "UV_PYTHON_INSTALL_DIR=/capture/python",
                    "--env",
                    "LC_ALL=C.UTF-8",
                    "--env",
                    "TZ=UTC",
                    "--env",
                    "GITHUB_ACTIONS=true",
                    "--env",
                    "CONFIDENTIALITY_REQUIRED=false",
                    "--env",
                    "CONFIDENTIAL_TERMS_FILE=/dev/null",
                    "--entrypoint",
                    "python",
                    IMAGE,
                    "-c",
                    "import os,subprocess,sys; "
                    "os.environ['PATH']='/capture/bootstrap/bin:'+os.environ['PATH']; "
                    "subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', "
                    "'--no-index', '--no-deps', '--target', '/capture/bootstrap', "
                    f"'/capture/{BOOTSTRAP_WHEEL}'], check=True); "
                    "os.execvp(sys.argv[1], sys.argv[1:])",
                    "python",
                    "-I",
                    "/capture/runtime/src/heinzel_plugin_tools/capture_worker.py",
                    *child,
                ],
                cwd=work,
                capture=True,
                capture_stderr=render_check,
            )
        except CaptureError as error:
            if not render_check:
                raise
            raise RenderCheckFailure(RenderStage.WORKER) from error
        finally:
            with contextlib.suppress(CaptureError):
                command(
                    ["docker", "rm", "--force", container],
                    cwd=work,
                    capture=True,
                    capture_stderr=render_check,
                    timeout=30,
                )
        integrity_failure = RenderCheckFailure(RenderStage.SOURCE_INTEGRITY) if render_check else None
        if integrity_failure and result.returncode == RENDER_INTEGRITY_EXIT:
            raise integrity_failure
        if project.is_symlink() or not project.is_dir() or project.resolve() != work.resolve() / "project":
            if integrity_failure:
                raise integrity_failure
            raise CaptureError("The isolated snapshot directory was replaced; no gallery was changed")
        current_plan = capture.read_plan(root)
        if capture.input_digest(root, current_plan, source_files=snapshot_files(root, current_plan)) != original_inputs:
            if integrity_failure:
                raise integrity_failure
            raise CaptureError("Screenshot inputs changed during canonical capture; capture again")
        # Never execute host Git against worker-writable metadata.
        if capture.input_digest(project, plan, source_files=source_files) != original_inputs:
            if integrity_failure:
                raise integrity_failure
            raise CaptureError("The isolated source snapshot differs from the owning screenshot inputs")
        try:
            report = json.loads(result.stdout, object_pairs_hook=unique_render_fields if render_check else None)
        except (ValueError, TypeError) as error:
            if render_check:
                known_exit = result.returncode in (0, 1, RENDER_MISMATCH_EXIT)
                stage = RenderStage.PROTOCOL if known_exit else RenderStage.WORKER
                raise RenderCheckFailure(stage) from error
            raise CaptureError("Canonical Linux capture returned no result; no gallery was changed") from error
        if render_check:
            texts = {scene["name"]: root / capture.OUTPUT / f"{scene['name']}.txt" for scene in plan["scenes"]}
            committed = {
                name: len(path.read_text(encoding="utf-8").split("\n"))
                for name, path in texts.items()
                if path.is_file()
            }
            require_render_match(result.returncode, report, committed)
            # No unscanned transcript, caption, image or stderr is published by the zero-secret CI mode.
            return {
                "ok": True,
                "render_verified": True,
                "private_scan": False,
                "fresh": False,
                "scope": "render-only",
                "scene_count": len(plan["scenes"]),
                "capture_platform": PLATFORM,
                "browser_image": IMAGE,
            }
        if (project / capture.DRAFT / capture.DRAFT_MANIFEST).is_file():
            copy_draft(project, root, plan)
        if result.returncode or report.get("ok") is not True:
            raise CaptureError(
                capture.safe_failure_message(CaptureError(str(report.get("error", "Canonical Linux capture failed"))))
            )
        if not args.verify and not args.draft:
            report = capture.publish_draft(root)
        report["preview"] = str(root / capture.DRAFT / "index.html")
        if "draft" in report:
            report["draft"] = str(root / capture.DRAFT)
        report["private_scan"] = True
        report["capture_platform"] = PLATFORM
        report["browser_image"] = IMAGE
        return report
