# /// script
# requires-python = ">=3.12"
# dependencies = ["packaging==26.3"]
# ///
"""One independent plugin at a time: discover, plan, check, build and compose app profiles."""

import argparse
import ast
import functools
import hashlib
import http.client
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.request
import zipfile
from dataclasses import dataclass
from importlib import metadata as distributions
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

if __package__:
    from heinzel_plugin_tools import publishing, vendor
else:
    # Boundary checks also execute this trusted file with the owning interpreter,
    # which need not have the developer toolkit installed as a distribution.
    import publishing
    import vendor

TOOLING_SCRIPT = Path(__file__).resolve()
ROOT = Path(os.environ.get("PLUGIN_SOURCE_ROOT") or Path.cwd()).resolve()


@dataclass(frozen=True)
class Project:
    """Everything about a plugin comes from its own directory."""

    directory: Path
    name: str
    version: str
    metadata: dict

    @property
    def options(self) -> dict:
        return self.metadata.get("tool", {}).get("heinzel", {}).get("plugin", {})


def projects(root: Path = ROOT) -> list[Project]:
    """Read metadata only; never import a project to discover it."""
    paths = sorted((root / "plugins").glob("*/pyproject.toml"))
    if (root / "pyproject.toml").is_file():
        paths.append(root / "pyproject.toml")
    found = []
    for path in paths:
        metadata = tomllib.loads(path.read_text())
        project = metadata.get("project", {})
        if not project.get("entry-points", {}).get("heinzel.modules"):
            continue
        name, version = project["name"], project["version"]
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) > 100:
            raise ValueError(f"{path}: use a canonical distribution name")
        if not isinstance(version, str) or str(Version(version)) != version:
            raise ValueError(f"{path}: use a canonical version")
        found.append(Project(path.parent, name, version, metadata))
    names = [project.name for project in found]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate plugin distribution names")
    return found


def plan(
    changed: list[str],
    inventory: list[Project],
    root: Path = ROOT,
    *,
    contracts: list[str] = (),
    core: str | None = None,
) -> dict:
    """Select changed providers and their public-contract consumers; never select core work."""
    shared = any(
        path.startswith(("scripts/", ".github/", "tests/", "src/heinzel_plugin_tools/"))
        or path in {"pyproject.toml", "uv.lock", ".license-allowlist"}
        for path in changed
    )
    selected = {
        project.name
        for project in inventory
        if shared
        or any(
            project.directory == root or path.startswith(project.directory.relative_to(root).as_posix() + "/")
            for path in changed
        )
    }
    selected |= {
        project.name for project in inventory if set(contracts).intersection(project.options.get("requires", []))
    }
    while True:
        provided = {
            contract
            for project in inventory
            if project.name in selected
            for contract in project.options.get("provides", [])
        }
        consumers = {
            project.name for project in inventory if provided.intersection(project.options.get("requires", []))
        }
        if consumers <= selected:
            break
        selected |= consumers
    version = core_metadata(core)["version"] if core else None
    return {
        "core": False,
        "core_build": False,
        "core_tests": False,
        "tooling": shared,
        "include": [
            {"name": project.name, "path": project.directory.relative_to(root).as_posix()}
            for project in inventory
            if project.name in selected and (version is None or supports_core(project, version))
        ],
    }


def child_environment(env: dict | None = None) -> dict[str, str]:
    """The environment of a child command: ENV (default: this process's) without the GIT_* of a git hook.

    A check's tests run git in their own fixture repositories; an inherited GIT_DIR or GIT_INDEX_FILE would make
    them write to the committing or pushing worktree's index instead.
    """
    source = os.environ if env is None else env
    return {str(key): str(value) for key, value in source.items() if not str(key).startswith("GIT_")}


def command_arguments(command: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    """The argument vector as a tuple of plain strings, refusing an empty command and control characters.

    Raises:
        ValueError: The command is empty or an argument is not a string or carries a NUL or line break.
    """
    if not command:
        raise ValueError("a command needs an executable")
    for argument in command:
        if not isinstance(argument, str) or any(character in argument for character in "\0\n\r"):
            raise ValueError("command arguments must be single-line strings")
    return tuple(command)


def resolve_executable(name: str, env: dict[str, str]) -> str:
    """The absolute executable for NAME on the child's PATH; an option-like or missing name stops the check."""
    if name.startswith("-"):
        raise SystemExit(f"refused to run an option as a command: {name}")
    resolved = shutil.which(name, path=env.get("PATH"))
    if resolved is None:
        raise SystemExit(f"{name}: not found on PATH; install it or run `make setup`")
    return str(Path(resolved).absolute())


def run(command: list[str], *, cwd: Path = ROOT, env: dict | None = None, timeout: int | None = 600) -> None:
    """Print bounded, useful progress and stop at the failing owning command."""
    started = time.monotonic()
    arguments = command_arguments(command)
    environment = child_environment(env)
    executable = resolve_executable(arguments[0], environment)
    print("→ " + " ".join(arguments), flush=True)
    # A resolved executable and a validated argument vector, without a shell.
    result = subprocess.run(  # noqa: S603
        arguments, executable=executable, cwd=cwd, env=environment, check=False, timeout=timeout
    )
    print(f"{'✓' if result.returncode == 0 else '✗'} {arguments[0]}: {time.monotonic() - started:.2f}s", flush=True)
    if result.returncode:
        raise SystemExit(result.returncode)


def requirements(project: Project, group: str) -> list[str]:
    found = []
    groups = project.metadata.get("dependency-groups", {})
    for requirement in groups.get(group, []):
        if isinstance(requirement, str):
            found.append(requirement)
        elif "include-group" in requirement:
            found += requirements(project, requirement["include-group"])
    return found


@functools.cache
def _https_core(source: str) -> bytes:
    with urllib.request.urlopen(source, timeout=60) as response:  # noqa: S310 - explicit HTTPS candidate artifact
        return response.read(128 * 1024 * 1024 + 1)


def core_archive(source: str) -> zipfile.ZipFile:
    """Open the selected built Core artifact, a local wheel or an explicit HTTPS one, within its size limit.

    An HTTPS artifact is downloaded once per run, however many times its metadata and bootstrap are read.
    """
    if source.startswith("https://"):
        content = _https_core(source)
    else:
        local = Path(source).resolve(strict=True)  # a Core artifact is a wheel file the author named, nothing else
        if local.suffix != ".whl" or not local.is_file():
            raise ValueError(f"Select a built Heinzel core wheel, not {source}")
        content = local.read_bytes()
    if len(content) > 128 * 1024 * 1024:
        raise ValueError("Core artifact exceeds its size limit")
    return zipfile.ZipFile(io.BytesIO(content))


def core_metadata(source: str) -> dict:
    """Read dependency metadata from the selected built artifact; never import or build core."""
    from email.parser import Parser

    with core_archive(source) as archive:
        name = next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
        metadata = Parser().parsestr(archive.read(name).decode())
    if canonicalize_name(metadata["Name"]) != "heinzel":
        raise ValueError("Select a built Heinzel core wheel")
    return {
        "version": metadata["Version"],
        "dependencies": sorted(str(Requirement(value)) for value in metadata.get_all("Requires-Dist", [])),
        "requires_python": metadata["Requires-Python"],
    }


def python_floor(requires_python: str | None) -> str:
    """The `major.minor` Python a Core wheel needs, from its own Requires-Python: the one place the toolkit reads it."""
    floors = [
        Version(item.version)
        for item in SpecifierSet(requires_python or "")
        if item.operator in {">=", "~=", "=="} and not item.version.endswith("*")
    ]
    if not floors:
        raise ValueError(f"The Core wheel declares no minimum Python (Requires-Python {requires_python!r})")
    newest = max(floors)
    return f"{newest.major}.{newest.minor}"


def dependency_inputs(project: Project) -> list[str]:
    return sorted(
        [
            *project.metadata["project"].get("dependencies", []),
            *requirements(project, "test"),
            *requirements(project, "dev"),
            *requirements(project, "tooling"),
            *project.metadata["build-system"]["requires"],
        ]
    )


def supports_core(project: Project, version: str) -> bool:
    """Compatibility is declared by the owning package, never inferred from its repository or name."""
    matches = [
        Requirement(value)
        for value in project.metadata["project"].get("dependencies", [])
        if canonicalize_name(Requirement(value).name) == "heinzel"
    ]
    return bool(matches) and all(Version(version) in item.specifier for item in matches)


def registry_json(url: str) -> dict:
    """A PyPI JSON document; a transient transport failure (such as a TLS handshake timeout) is tried again."""
    _, body = publishing.fetch_bytes(url, hosts={"pypi.org"}, timeout=30, limit=16 * 1024 * 1024, sleep=time.sleep)
    return json.loads(body)


def released_core(project: Project) -> str:
    """Find a compatible stable registry wheel so authors need no manual artifact download."""
    try:
        payload = registry_json("https://pypi.org/pypi/heinzel/json")
    except (OSError, http.client.HTTPException) as error:
        raise ValueError(
            f"Cannot resolve the newest released core ({error}). Offline, pass CORE=<compatible-core-wheel>."
        ) from error
    candidates = {
        Version(version): files
        for version, files in payload["releases"].items()
        if not Version(version).is_prerelease and supports_core(project, version)
    }
    for version in sorted(candidates, reverse=True):
        for artifact in candidates[version]:
            if artifact["filename"].endswith("-py3-none-any.whl") and not artifact.get("yanked", False):
                return artifact["url"]
    raise ValueError("No compatible released core is available. Pass CORE=<candidate-core-wheel>.")


def recorded_core(project: Project) -> str | None:
    """The registry wheel of the Core the committed gallery was captured with, if still installable and allowed.

    A gallery comparison against this Core proves the plugin's own change; drift caused by a newer Core is the
    recapture workflow's job (gallery-refresh.yml), so a Core release cannot turn an unrelated plugin PR red.
    None means: no usable record, fall back to the newest released Core.
    """
    try:
        version = json.loads((project.directory / "docs/assets/screenshots/capture.json").read_text())["core_version"]
        parsed = Version(version)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if str(parsed) != version or parsed.is_prerelease or parsed.is_devrelease or not supports_core(project, version):
        return None
    try:
        files = registry_json(f"https://pypi.org/pypi/heinzel/{version}/json")["urls"]
    except (OSError, http.client.HTTPException, ValueError, KeyError):
        return None
    return next(
        (
            item["url"]
            for item in files
            if item["filename"] == f"heinzel-{version}-py3-none-any.whl"
            and not item.get("yanked", False)
            and item["url"].startswith("https://")
        ),
        None,
    )


def lock(project: Project, core: str | None = None) -> None:
    """Resolve one portable dependency lock against a compatible candidate, keeping its wheel path out of the lock."""
    core = core or released_core(project)
    metadata = core_metadata(core)
    inputs = dependency_inputs(project)
    plugin_api(project)
    if not supports_core(project, metadata["version"]):
        raise ValueError(f"{project.name} does not allow core {metadata['version']}")
    with tempfile.TemporaryDirectory(prefix="hz-plugin-lock-") as temporary:
        directory = Path(temporary)
        source = directory / "requirements.in"
        source.write_text("\n".join(inputs) + "\n")
        override = directory / "core.in"
        location = Path(core).resolve().as_uri() if Path(core).is_file() else core
        override.write_text(f"heinzel @ {location}\n")
        floor = python_floor(metadata["requires_python"])
        run(
            [
                "uv",
                "pip",
                "compile",
                str(source),
                "--overrides",
                str(override),
                "--universal",
                "--python-version",
                floor,
                "--generate-hashes",
                "--no-emit-package",
                "heinzel",
                "--no-header",
                "--no-annotate",
                "--output-file",
                str(project.directory / "requirements.lock"),
            ]
        )
    check_contract(project, locked_versions(project), metadata)
    record = {"format": 2, "sdk": 1, "inputs": inputs, "core": {"version": metadata["version"]}}
    (project.directory / "plugin-lock.json").write_text(json.dumps(record, indent=2) + "\n")


# What each Core plugin API number promises plugins besides the kernel API: the majors of the libraries plugins
# import through Core without declaring them (ADR 0003). A new major of either is a new plugin API number.
PLUGIN_API = {1: {"pydantic": 2, "rich": 15}}


# A universal lock serves every supported target, so a Core requirement counts when any target needs it; the host that
# runs the check never decides. Plugins install Core without extras.
def lock_targets(requires_python: str | None) -> tuple[dict[str, str], ...]:
    """The environments a lock serves: the Python Core's own Requires-Python names, on each supported platform."""
    floor = python_floor(requires_python)
    target = {
        "python_version": floor,
        "python_full_version": f"{floor}.0",
        "implementation_name": "cpython",
        "platform_python_implementation": "CPython",
        "implementation_version": f"{floor}.0",
        "os_name": "posix",
        "platform_release": "",
        "platform_version": "",
        "extra": "",
    }
    return (
        target | {"sys_platform": "darwin", "platform_system": "Darwin", "platform_machine": "arm64"},
        target | {"sys_platform": "linux", "platform_system": "Linux", "platform_machine": "x86_64"},
        target | {"sys_platform": "linux", "platform_system": "Linux", "platform_machine": "aarch64"},
    )


LOCK_FORMATS = {1, 2}  # format 1 also records Core's dependency list, which is no longer compared


def plugin_api(project: Project) -> int:
    """The one Core plugin API this plugin declares in `[tool.heinzel.plugin] requires`."""
    numbers = {
        int(found.group(1))
        for value in project.options.get("requires", [])
        if (found := re.fullmatch(r"core:plugin-api@([0-9]+)", value))
    }
    if len(numbers) != 1 or next(iter(numbers)) not in PLUGIN_API:
        known = ", ".join(f"core:plugin-api@{number}" for number in sorted(PLUGIN_API))
        raise ValueError(f"{project.name} must declare exactly one known Core plugin API in requires ({known})")
    return numbers.pop()


def locked_versions(project: Project) -> dict[str, list[Version]]:
    """Every exact pin of the owning hash lock by canonical name."""
    try:
        return vendor.lock_pins((project.directory / "requirements.lock").read_text())
    except ValueError as error:
        raise ValueError(f"{project.name}: {error}. Run: make lock NAME={project.name}") from error


def check_contract(project: Project, pins: dict[str, list[Version]], core: dict | None) -> None:
    """Refuse a lock outside the declared plugin API, or one the selected Core's own requirements would break."""
    hint = f"make lock NAME={project.name} CORE=<compatible-core-wheel>"
    api = plugin_api(project)
    for library, major in PLUGIN_API[api].items():
        versions = pins.get(library, [])
        if not versions:
            raise ValueError(f"{project.name} lock has no {library}, which core:plugin-api@{api} provides. Run: {hint}")
        if outside := [version for version in versions if version.major != major]:
            raise ValueError(
                f"{project.name} lock pins {library} {outside[0]}, outside core:plugin-api@{api} ({library} {major}). "
                "A new major is a new plugin API: keep the lock inside it or declare the new API"
            )
    if core is None:
        return
    if not supports_core(project, core["version"]):
        raise ValueError(f"{project.name} does not allow core {core['version']}")
    targets = lock_targets(core["requires_python"])
    for value in core["dependencies"]:
        requirement = Requirement(value)
        if requirement.marker and not any(requirement.marker.evaluate(target) for target in targets):
            continue  # an extra, or no supported target: `uv pip check` stays the backstop after installation
        versions = pins.get(canonicalize_name(requirement.name), [])
        if not versions:
            raise ValueError(
                f"Core {core['version']} needs {requirement.name}, which the {project.name} lock lacks; "
                f"relock only this consumer. Run: {hint}"
            )
        if refused := [
            version for version in versions if not requirement.specifier.contains(version, prereleases=True)
        ]:
            raise ValueError(
                f"Core {core['version']} needs {requirement}, but the {project.name} lock pins {refused[0]}; "
                f"relock only this consumer. Run: {hint}"
            )


def validate_lock(project: Project, core: str | None) -> dict:
    """A lock is valid by contract (ADR 0003): unchanged inputs, the declared plugin API and the selected Core."""
    path = project.directory / "plugin-lock.json"
    hint = f"make lock NAME={project.name} CORE=<compatible-core-wheel>"
    if not path.is_file() or not (project.directory / "requirements.lock").is_file():
        raise ValueError(f"{project.name} needs its own dependency lock. Run: {hint}")
    record = json.loads(path.read_text())
    if record.get("format") not in LOCK_FORMATS or record.get("inputs") != dependency_inputs(project):
        raise ValueError(f"{project.name} dependencies changed. Run: {hint}")
    if not supports_core(project, record["core"]["version"]):
        raise ValueError(f"{project.name} does not allow core {record['core']['version']}")
    check_contract(project, locked_versions(project), core_metadata(core) if core else None)
    return record


def validate_installed_core(project: Project) -> None:
    """The Core installed next to the plugin satisfies the same contract as a selected candidate wheel."""
    validate_lock(project, None)
    installed = {
        "version": distributions.version("heinzel"),
        "dependencies": list(distributions.requires("heinzel") or []),
        "requires_python": distributions.metadata("heinzel")["Requires-Python"],
    }
    check_contract(project, locked_versions(project), installed)


def core_install_spec(core: str | None, version: str) -> str:
    """Keep a selected local wheel an absolute operand, even when its filename starts with an option."""
    if not core:
        return f"heinzel=={version}"
    if core.startswith("https://"):
        return core
    return str(Path(core).resolve())


def tested_core(project: Project, core: str | None) -> str:
    """The Core a plugin's own checks install: the selected candidate, else the newest released Core in range.

    Never the lock-time Core: a lock stays valid across Core releases (ADR 0003), so it must keep proving that against
    the Core users actually get. A lock the newest Core breaks fails here and is relocked, as tooling.
    """
    return core or released_core(project)


def ensure_python(environment: Path, floor: str) -> None:
    """An environment made earlier on a Python older than Core needs fails here, not in a resolver error."""
    config = environment / "pyvenv.cfg"
    if not config.is_file():
        return
    found = re.search(r"^version(?:_info)?\s*=\s*(\d+)\.(\d+)", config.read_text(), re.MULTILINE)
    if found and (int(found[1]), int(found[2])) < tuple(map(int, floor.split("."))):
        raise ValueError(
            f"{environment} uses Python {found[1]}.{found[2]}, but this Core needs Python {floor} or newer. "
            f"Delete it (rm -rf {environment}) and run the command again."
        )


def sync_locked(interpreter: Path, lock: Path) -> None:
    """Make the environment exactly the hash-pinned lock; every package installs from a hashed wheel."""
    run(["uv", "pip", "sync", "--python", str(interpreter), "--require-hashes", "--no-build", str(lock)])


def prepare_environment(project: Project, core: str | None) -> Path:
    """Authenticate the owning lock before installing core and this plugin without resolving new dependencies."""
    core = tested_core(project, core)
    record = validate_lock(project, core)
    environment = project.directory / ".venv"
    interpreter = environment / "bin/python"
    floor = python_floor(core_metadata(core)["requires_python"])
    ensure_python(environment, floor)
    if not interpreter.is_file():
        run(["uv", "venv", "--python", floor, str(environment)])
    sync_locked(interpreter, project.directory / "requirements.lock")
    selected = core_install_spec(core, record["core"]["version"])
    run(["uv", "pip", "install", "--python", str(interpreter), "--no-deps", "--no-build", selected])
    run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(interpreter),
            "--no-deps",
            "--no-build-isolation",
            "--editable",
            str(project.directory),
        ]
    )
    run(["uv", "pip", "check", "--python", str(interpreter)])
    return interpreter


def python_command(project: Project, _core: str | None, command: list[str]) -> list[str]:
    """Use only this project's authenticated isolated environment, never core test sources or sibling environments."""
    return [str(project.directory / ".venv/bin" / command[0]), *command[1:]]


def boundaries(project: Project) -> None:
    """Reject concrete plugin dependencies; implementation-free contract packages remain ordinary dependencies."""
    own = project.name.replace("-", "_")
    providers = {canonicalize_name(item.name) for item in projects() if item.name != project.name}
    roots = set()
    neutral = set()
    for distribution in distributions.distributions():
        points = [point for point in distribution.entry_points if point.group == "heinzel.modules"]
        name = canonicalize_name(distribution.metadata["Name"])
        if points and name != project.name:
            providers.add(name)
            roots.update(point.value.split(":")[0].split(".")[0] for point in points)
        elif not points:
            neutral.add(name)
    for requirement in project.metadata["project"].get("dependencies", []):
        name = canonicalize_name(Requirement(requirement).name)
        if name in providers or (name.startswith("heinzel-") and name not in neutral):
            raise ValueError(f"{project.name}: require a public contract, not a sibling plugin distribution")
    neutral_roots = {
        root
        for root, names in distributions.packages_distributions().items()
        if names and all(name in neutral for name in names)
    }
    for source in (project.directory / "src").rglob("*.py"):
        tree = ast.parse(source.read_text(), filename=str(source))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                imported = [f"{node.module}.{alias.name}" for alias in node.names]
            else:
                continue
            for name in imported:
                root = name.split(".")[0]
                private = name.startswith(("heinzel.modules", "heinzel.heads", "heinzel.kernel._"))
                sibling = root != own and (root in roots or (root.startswith("heinzel_") and root not in neutral_roots))
                if private or sibling:
                    raise ValueError(f"{source}:{node.lineno}: consume a public contract instead of {name}")


def ruff_configuration(project: Project) -> list[str]:
    """Use the owning policy or portable defaults that recognize this project's public package roots."""
    if "ruff" in project.metadata.get("tool", {}):
        return []
    own = sorted(
        {
            value.split(":")[0].split(".")[0]
            for value in project.metadata["project"]["entry-points"]["heinzel.modules"].values()
        }
    )
    return [
        "--config",
        str(TOOLING_SCRIPT.with_name("defaults") / "ruff.toml"),
        "--config",
        f"lint.isort.known-first-party={json.dumps(own)}",
    ]


def fix(project: Project, core: str | None) -> None:
    """Format and fix only the owning plugin, refreshing its lock when dependency inputs changed."""
    verified = vendor.project(project.directory)
    path = project.directory / "plugin-lock.json"
    if not path.is_file() or json.loads(path.read_text())["inputs"] != dependency_inputs(project):
        lock(project, core)
    prepare_environment(project, core)
    for command in (
        ["ruff", "format", "src", "tests"],
        ["ruff", "check", "--fix", "src", "tests"],
        ["ruff", "format", "src", "tests"],
    ):
        with vendor.quality_command(
            project.directory, [*command, *ruff_configuration(project)], verified
        ) as configured:
            run(python_command(project, core, configured), cwd=project.directory)


def build_view_assets(project: Project) -> None:
    """Build the owning frontend, when it has one, with its pinned package manager."""
    frontend = project.directory / "web/package.json"
    if frontend.is_file() and "build" in json.loads(frontend.read_text()).get("scripts", {}):
        run(["uv", "run", "--no-project", "--script", str(project.directory / "web/build.py"), "run", "build"])


def has_gallery(project: Project) -> bool:
    """Discover configured media, including legacy manifests and broken linked inputs."""
    from heinzel_plugin_tools.capture import MANIFEST, PLAN

    paths = (project.directory / PLAN, project.directory / MANIFEST)
    return any(path.exists() or path.is_symlink() for path in paths) or bool(
        project.metadata.get("tool", {}).get("heinzel", {}).get("catalog", {}).get("screenshots")
    )


def check_screenshots(project: Project) -> dict:
    """Verify gallery freshness offline: no build, browser, plugin run or agent (the digest covers UI sources only)."""
    from heinzel_plugin_tools.capture import check_capture

    return check_capture(project.directory)


def check(
    project: Project,
    core: str | None,
    *,
    tests_only: bool = False,
    fast: bool = False,
    test_targets: tuple[str, ...] = ("tests",),
    frontend: bool = True,
) -> None:
    """Run only the owning package's checks against an installed core/SDK artifact."""
    verified = vendor.project(project.directory)
    if has_gallery(project):
        check_screenshots(project)
    prepare_environment(project, core)
    if frontend:
        build_view_assets(project)  # Owning Python integration tests can inspect and serve the installed view.
    run(
        python_command(project, core, ["python", str(TOOLING_SCRIPT), "boundary", project.name]),
        cwd=project.directory,
    )
    steps = _static_steps(project, tests_only=tests_only, fast=fast)
    # A small plugin may contain only offline integration tests; filtering to unit would exit 5.
    # Fast skips strict types and coverage, while still checking every owning offline behavior.
    marker = "not e2e and not perf"
    test = ["pytest", "-c", "pyproject.toml", *test_targets, "-m", marker, "-q"]
    steps.append(test if tests_only or fast else ["coverage", "run", "-m", *test])
    if not tests_only and not fast:
        steps.append(["coverage", "report"])
    for command in steps:
        with vendor.quality_command(project.directory, command, verified) as configured:
            run(
                python_command(project, core, configured),
                cwd=project.directory,
                **({"env": {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}} if verified.files else {}),
            )
    if not tests_only and not fast:
        # Match exact verified relative exclusions against a relative scan rooted at the owning cwd.
        with vendor.quality_command(project.directory, ["typos", "."], verified) as configured:
            run(configured, cwd=project.directory)
    if frontend:
        _frontend_steps(project, tests_only=tests_only, fast=fast)


def _static_steps(project: Project, *, tests_only: bool, fast: bool) -> list[list[str]]:
    if tests_only:
        return []
    steps = [
        ["ruff", "check", "--no-fix", "src", "tests"],
        ["ruff", "format", "--check", "src", "tests"],
        ["mypy", "--strict", "src"],
        ["pyright", "--pythonpath", str(project.directory / ".venv/bin/python"), "src"],
    ]
    if fast:
        steps = steps[:2]
    for command in steps[:2]:
        command += ruff_configuration(project)
    return steps


def _frontend_steps(project: Project, *, tests_only: bool, fast: bool) -> None:
    package = project.directory / "web/package.json"
    if not package.is_file():
        return
    scripts = json.loads(package.read_text()).get("scripts", {})
    for step in ["test"] if fast else ["typecheck", "test"] if tests_only else ["lint", "typecheck", "test"]:
        if step in scripts:
            run(
                ["uv", "run", "--no-project", "--script", str(project.directory / "web/build.py"), "run", step],
                cwd=project.directory,
            )


def preview(project: Project, core: str | None) -> None:
    """Launch only this plugin with isolated application state and a compatible installed core."""
    interpreter = prepare_environment(project, core)
    build_view_assets(project)
    environment = {key: value for key, value in os.environ.items() if not key.startswith("HZ_")}
    environment.pop("VIRTUAL_ENV", None)
    for name in ("CONFIG_HOME", "DATA_DIR", "CACHE_DIR", "STATE_DIR", "LOG_DIR"):
        environment[f"HZ_{name}"] = str(project.directory / ".preview" / name.lower())
    environment["HZ_PLUGINS_ENABLED"] = "true"
    print("Preview uses isolated state. Restart after rebuilding view assets; Ctrl-C stops it.", flush=True)
    run(
        [str(interpreter), "-m", "heinzel", "ui", "--no-browser", "--port", "0"],
        cwd=project.directory,
        env=environment,
        timeout=None,
    )


def acceptance(project: Project, core: str | None, *, wheel: Path | None = None) -> None:
    """Install core and this plugin's wheel, then run only its mounted browser contract tests."""
    vendor.project(project.directory)
    core = tested_core(project, core)
    record = validate_lock(project, core)
    if wheel is None:
        build(project)
    selected = core_install_spec(core, record["core"]["version"])
    environment = project.directory / ".acceptance"
    interpreter = environment / "bin/python"
    floor = python_floor(core_metadata(core)["requires_python"])
    ensure_python(environment, floor)
    if not interpreter.is_file():
        run(["uv", "venv", "--python", floor, str(environment)])
    sync_locked(interpreter, project.directory / "requirements.lock")
    wheels = (
        [wheel.resolve()]
        if wheel
        else list((project.directory / "dist").glob(f"{project.name.replace('-', '_')}-{project.version}-*.whl"))
    )
    if len(wheels) != 1:
        raise ValueError("Build exactly one owning wheel before acceptance")
    expected = f"{project.name.replace('-', '_')}-{project.version}-"
    if not wheels[0].is_file() or not wheels[0].name.startswith(expected) or not wheels[0].name.endswith(".whl"):
        raise ValueError("Acceptance requires the selected plugin's exact built wheel")
    from heinzel_plugin_tools.publishing import artifact_identity

    if artifact_identity(wheels[0]) != (project.name, project.version):
        raise ValueError("Acceptance wheel metadata differs from the selected plugin")
    vendor.verify_wheel(project.directory, wheels[0])
    digest = hashlib.sha256(wheels[0].read_bytes()).hexdigest()
    run(["uv", "pip", "install", "--python", str(interpreter), "--no-deps", "--no-build", selected, str(wheels[0])])
    run(["uv", "pip", "check", "--python", str(interpreter)])
    suites = [
        f"tests/{name}" for name in ("acceptance", "browser", "e2e") if (project.directory / "tests" / name).is_dir()
    ]
    if not suites:
        raise ValueError("Declare installed-wheel tests under tests/acceptance or tests/browser")
    environment = dict(os.environ) | {
        "PLUGIN_TEST_CORE": selected,
        "HZ_SPEC": selected,
        "PLUGIN_TEST_WHEEL": str(wheels[0]),
    }
    from heinzel_plugin_tools import _failures

    report = interpreter.parents[1] / "report.xml"
    report.unlink(missing_ok=True)
    tests = [*suites, "-q", f"--junitxml={report}", *_failures.REPORT_OPTIONS]
    try:
        run([str(interpreter), "-m", "pytest", *tests], cwd=project.directory, env=environment)
    except SystemExit:
        _failures.announce(project.name, report)
        raise
    if hashlib.sha256(wheels[0].read_bytes()).hexdigest() != digest:
        raise ValueError("The tested wheel changed during acceptance; rebuild and test that exact artifact again")


def build(project: Project) -> None:
    """Build exactly one project's self-contained artifacts."""
    vendor.project(project.directory)
    validate_lock(project, None)
    run(
        [
            "uv",
            "build",
            "--project",
            str(project.directory),
            "--build-constraints",
            str(project.directory / "requirements.lock"),
            "--out-dir",
            str(project.directory / "dist"),
        ]
    )
    wheels = list((project.directory / "dist").glob(f"{project.name.replace('-', '_')}-{project.version}-*.whl"))
    if len(wheels) != 1:
        raise ValueError("Vendor build verification requires one exact owning wheel")
    vendor.verify_wheel(project.directory, wheels[0])


def profile(
    inventory: list[Project],
    core: Path,
    destination: Path,
    base_url: str | None,
    *,
    selected_wheels: dict[str, Path] | None = None,
) -> dict:
    """Draft locally enrolled metadata; CLI and publication require installed acceptance before exposing it."""
    wheels = [core]
    for project in inventory:
        if "standard" not in project.options.get("profiles", []):
            continue
        if selected_wheels is not None:
            matches = [selected_wheels[project.name]] if project.name in selected_wheels else []
        else:
            matches = list(
                (project.directory / "dist").glob(f"{project.name.replace('-', '_')}-{project.version}-*.whl")
            )
        if len(matches) != 1:
            raise ValueError(f"Build {project.name} {project.version} first")
        wheels.append(matches[0])
    artifacts = []
    core_version = None
    for wheel in wheels:
        with zipfile.ZipFile(wheel) as archive:
            from email.parser import Parser

            metadata = Parser().parsestr(
                archive.read(next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))).decode()
            )
            name, version = metadata["Name"], metadata["Version"]
        if name == "heinzel":
            core_version = version
        else:
            if core_version is None:
                raise ValueError("Read the core artifact before plugins")
            dependencies = [Requirement(value) for value in metadata.get_all("Requires-Dist", [])]
            core_dependencies = [item for item in dependencies if item.name == "heinzel"]
            if not core_dependencies or any(Version(core_version) not in item.specifier for item in core_dependencies):
                raise ValueError(f"{name} does not support core {core_version}")
        artifacts.append(
            {
                "name": name,
                "version": version,
                "filename": wheel.name,
                "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
                "url": f"{base_url.rstrip('/')}/{wheel.name}" if base_url else str(wheel.resolve()),
            }
        )
    if core_version is None:
        raise ValueError("The composition needs its core wheel")
    result = {"format": 2, "core_version": core_version, "sdk": 1, "artifacts": artifacts}
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n")
    return result


def write_accepted_profile(
    accepted: dict,
    candidate: Path,
    destination: Path,
    base_url: str | None,
    *,
    artifact_directory: Path | None = None,
) -> dict:
    """Expose the exact accepted selection; never select or digest a replacement after acceptance."""
    if json.loads(candidate.read_text()) != accepted:
        raise ValueError("The profile changed during installed acceptance")
    artifacts = []
    for artifact in accepted["artifacts"]:
        source = Path(artifact["url"])
        if hashlib.sha256(source.read_bytes()).hexdigest() != artifact["sha256"]:
            raise ValueError("An accepted artifact changed before profile publication")
        if artifact_directory is not None:
            copied = artifact_directory / artifact["filename"]
            if hashlib.sha256(copied.read_bytes()).hexdigest() != artifact["sha256"]:
                raise ValueError("A copied artifact differs from its accepted bytes")
        artifacts.append(
            artifact | {"url": f"{base_url.rstrip('/')}/{artifact['filename']}" if base_url else artifact["url"]}
        )
    result = accepted | {"artifacts": artifacts}
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n")
    return result


def repository_private() -> bool:
    """Prefer the workflow's repository identity and keep an unknown local project private."""
    if value := os.environ.get("PLUGIN_PRIVATE"):
        if value not in {"true", "false"}:
            raise ValueError("PLUGIN_PRIVATE must be true or false")
        return value == "true"
    try:
        value = json.loads(
            subprocess.check_output(
                ["gh", "repo", "view", "--json", "isPrivate", "--jq", ".isPrivate"],
                cwd=ROOT,
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return True
    return value if isinstance(value, bool) else True


def audit(project: Project, core: str | None) -> None:
    """Audit only the installed runtime closure of the owning plugin."""
    vendor.project(project.directory)
    interpreter = prepare_environment(project, core)
    custom = project.options.get("audit_command")
    if custom:
        if not isinstance(custom, list) or not all(isinstance(value, str) and value for value in custom):
            raise ValueError("audit_command must be an owning command argument list")
        run(python_command(project, core, custom), cwd=project.directory)
    if repository_private():
        print(
            "Private release: locks and installed compatibility checked locally; public advisory queries disabled.",
            flush=True,
        )
        return
    run(
        [
            "uv",
            "run",
            "--no-project",
            "--with",
            "pip-audit==2.10.1",
            "--with",
            "pip-licenses==5.5.5",
            "python",
            str(TOOLING_SCRIPT.with_name("audit.py")),
            str(interpreter),
            project.name,
        ],
        cwd=project.directory,
    )


def release_info(project: Project) -> dict:
    """Derive one independent release identity and its exact artifacts from owning metadata."""
    if str(Version(project.version)) != project.version:
        raise ValueError("Use a canonical plugin version")
    basename = f"{project.name.replace('-', '_')}-{project.version}"
    artifacts = sorted((project.directory / "dist").glob(f"{basename}-*.whl"))
    sdist = project.directory / "dist" / f"{basename}.tar.gz"
    if sdist.is_file():
        artifacts.append(sdist)
    return {
        "name": project.name,
        "version": project.version,
        "tag": f"{project.name}/v{project.version}",
        "path": str(project.directory.relative_to(ROOT)),
        "artifacts": [str(path) for path in artifacts],
    }


def setup(project: Project, core: str | None) -> None:
    """Create the owning lock and environment, and initialize only a standalone repository."""
    if project.options.get("layout") == "standalone" and not (project.directory / ".git").exists():
        if any((parent / ".git").exists() for parent in project.directory.parents):
            raise ValueError(
                "Use --layout collection inside an existing repository; no embedded Git repository was created."
            )
        run(["git", "init", "--quiet", "-b", "main"], cwd=project.directory)
    if not (project.directory / "plugin-lock.json").is_file():
        fix(project, core)
    else:
        prepare_environment(project, core)
    print("Ready. Run make check-fast, make preview or make build.", flush=True)


def capture_plugin(
    project: Project,
    core: str | None,
    *,
    json_output: bool = False,
    headed: bool = False,
    open_preview: bool = False,
    draft_only: bool = False,
    prepared_python: Path | None = None,
    inspect_prepared: bool = False,
    prepared_approval: str | None = None,
    verify: bool = False,
    strict_images: bool = False,
    render_check: bool = False,
) -> int:
    """Record the owning gallery with on-demand pinned browser tooling and clean machine output."""
    if not core and (verify or render_check):
        core = recorded_core(project)
        if core:
            print(f"Comparing against the recorded Core {core.rsplit('/', 1)[-1]}", file=sys.stderr, flush=True)
    command = [
        "uv",
        "run",
        "--quiet",
        "--no-project",
        "--no-cache",
        "--script",
        str(TOOLING_SCRIPT.with_name("capture.py")),
        "--project",
        str(project.directory),
    ]
    if core:
        command += ["--core", core]
    if prepared_python:
        command += ["--python", str(prepared_python.absolute())]
    if prepared_approval is not None:
        command += ["--prepared-approval", prepared_approval]
    for enabled, flag in (
        (inspect_prepared, "--inspect-prepared"),
        (json_output, "--json"),
        (headed, "--headed"),
        (open_preview, "--open"),
        (draft_only, "--draft"),
        (verify, "--verify"),
        (render_check, "--render-check"),
        (strict_images, "--strict-images"),
    ):
        if enabled:
            command.append(flag)
    if not json_output:
        return subprocess.call(command, cwd=project.directory)
    result = subprocess.run(command, cwd=project.directory, stdout=subprocess.PIPE, text=True, check=False)
    try:
        report = json.loads(result.stdout)
    except ValueError:
        report = {
            "ok": False,
            "error": "Capture tooling could not start; see stderr for the failing dependency step",
            "next": f"hz-plugin screenshots {project.name} --json",
        }
    print(json.dumps(report))
    return result.returncode or (0 if report.get("ok") else 1)


SCAFFOLD_PRESETS = {"minimal": "minimal", "contributions": "contributions"}
SCAFFOLD_VALUE = re.compile(r"[A-Za-z0-9_.~+@:/=<>,!*^%#?&\[\] -]{1,512}")


def scaffold_value(label: str, value: str | None) -> str | None:
    """A core, template or ref operand: one token that cannot be read as an option of uv or hz.

    Raises:
        ValueError: The value starts with '-' or holds characters outside a package, path, URL or ref spelling.
    """
    if value is None:
        return None
    if value.startswith("-") or not SCAFFOLD_VALUE.fullmatch(value):
        raise ValueError(f"--{label} must be a package spec, path, URL or ref, not an option: {value!r}")
    return value


def scaffold(
    name: str, core: str | None, template: str | None, ref: str | None, preset: str, *, screenshots: bool = True
) -> None:
    """Generate one collection project and its lock without changing any parent file."""
    short = name.removeprefix("heinzel-")
    if not re.fullmatch(r"[a-z][a-z0-9-]*", short):
        raise ValueError("Use a lowercase plugin name, for example NAME=harbor.")
    destination = ROOT / "plugins" / f"heinzel-{short}"
    if destination.exists():
        raise ValueError(f"{destination} already exists; choose a new plugin name.")
    if preset not in SCAFFOLD_PRESETS:
        raise ValueError(f"Choose a preset from {', '.join(SCAFFOLD_PRESETS)}.")
    preset = SCAFFOLD_PRESETS[preset]  # the reviewed literal, never the caller's string
    core, template, ref = (
        scaffold_value(label, value) for label, value in (("core", core), ("template", template), ("ref", ref))
    )
    command = [
        "uv",
        "tool",
        "run",
        "--from",
        core or "heinzel>=0.9.1,<0.10",
        "hz",
        "system",
        "plugin",
        "new",
        str(destination),
        "--defaults",
        "--layout",
        "collection",
        "--preset",
        preset,
        "--data",
        f"plugin_name={short}",
    ]
    if template:
        command += ["--template", template]
    if ref:
        command += ["--ref", ref]
    with tempfile.TemporaryDirectory(prefix="hz-plugin-scaffold-") as temporary:
        environment = {key: value for key, value in os.environ.items() if not key.startswith("HZ_")}
        environment.pop("VIRTUAL_ENV", None)
        environment["HZ_PLUGINS_ENABLED"] = "false"
        for key in ("CONFIG_HOME", "DATA_DIR", "CACHE_DIR", "STATE_DIR", "LOG_DIR"):
            environment[f"HZ_{key}"] = str(Path(temporary) / key.lower())
        run(command, env=environment)
    [project] = projects(destination)
    lock(project, core)
    fix(project, core)
    if screenshots:
        from heinzel_plugin_tools.capture import write_default_plan

        write_default_plan(project.directory, preset=preset)
        status = capture_plugin(project, core)
        if status:
            raise ValueError(f"Plugin created, but capture needs attention. Run hz-plugin screenshots {project.name}")
    print(f"Created {project.name}. Next:\n  cd {shlex.quote(str(destination))} && make check-fast", flush=True)


def require_clean_source() -> None:
    """Refuse source changes that would make provenance name a different payload."""
    status = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True, timeout=30)
    if status.strip():
        raise ValueError("Release verification requires clean committed sources; commit the owning change first")


def verify_release(project: Project, core: str | None, destination: Path) -> dict:
    """Check one release and stage the exact wheel that passed installed acceptance."""
    require_clean_source()
    check(project, core)
    build(project)
    record = release_info(project)
    wheels = [Path(path) for path in record["artifacts"] if path.endswith(".whl")]
    if len(wheels) != 1 or len(record["artifacts"]) != 2:
        raise ValueError("A release needs exactly one owning wheel and source distribution")
    from heinzel_plugin_tools.publishing import artifact_identity

    hashes = {}
    for filename in record["artifacts"]:
        path = Path(filename)
        if artifact_identity(path) != (project.name, project.version):
            raise ValueError("Built artifact metadata differs from the selected plugin")
        hashes[path] = hashlib.sha256(path.read_bytes()).digest()
    audit(project, core)
    if any((project.directory / "tests" / name).is_dir() for name in ("acceptance", "browser", "e2e")):
        acceptance(project, core, wheel=wheels[0])
    if any(hashlib.sha256(path.read_bytes()).digest() != digest for path, digest in hashes.items()):
        raise ValueError("A built artifact changed during release verification")
    require_clean_source()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=30).strip()
    if os.environ.get("GITHUB_SHA", revision) != revision:
        raise ValueError("The checked-out source does not match the workflow revision")
    destination.mkdir(parents=True, exist_ok=False)
    staged = []
    for path in record["artifacts"]:
        source = Path(path)
        target = destination / source.name
        shutil.copyfile(source, target)
        if hashlib.sha256(target.read_bytes()).digest() != hashes[source]:
            raise ValueError("The staged artifact differs from the checked release")
        staged.append(str(target))
    record |= {"revision": revision, "artifacts": staged}
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a") as stream:
            for key in ("tag", "name", "revision"):
                stream.write(f"{key}={record[key]}\n")
    return record


def promote_release(project: Project, tested: Path, destination: Path) -> dict:
    """Stage the exact bytes a pull request's CI tested, proven equal by sha256 to a build of this commit.

    The pull request's run checked, audited and accepted its wheel on the tree this commit holds; builds are
    reproducible, so a fresh build here must equal those bytes. Any difference refuses, and the caller falls back to
    verify-release (check, build and test again).
    """
    require_clean_source()
    build(project)
    record = release_info(project)
    if len(record["artifacts"]) != 2 or sum(path.endswith(".whl") for path in record["artifacts"]) != 1:  # noqa: PLR2004
        raise ValueError("A release needs exactly one owning wheel and source distribution")
    from heinzel_plugin_tools.publishing import artifact_identity

    pairs = []
    for filename in record["artifacts"]:
        built = Path(filename)
        candidate = tested / built.name
        if not candidate.is_file() or candidate.is_symlink():
            raise ValueError(f"The pull request's CI did not test {built.name}")
        digest = hashlib.sha256(built.read_bytes()).hexdigest()
        if hashlib.sha256(candidate.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{built.name} built here differs from the bytes the pull request's CI tested")
        if artifact_identity(candidate) != (project.name, project.version):
            raise ValueError("Tested artifact metadata differs from the selected plugin")
        pairs.append((candidate, digest))
    require_clean_source()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=30).strip()
    if os.environ.get("GITHUB_SHA", revision) != revision:
        raise ValueError("The checked-out source does not match the workflow revision")
    destination.mkdir(parents=True, exist_ok=False)
    staged = {}
    for candidate, digest in pairs:
        target = destination / candidate.name
        shutil.copyfile(candidate, target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError("The staged artifact differs from the tested one")
        staged[str(target)] = digest
    record |= {"revision": revision, "artifacts": list(staged), "sha256": staged}
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a") as stream:
            for key in ("tag", "name", "revision"):
                stream.write(f"{key}={record[key]}\n")
    return record


def publication_registry(private: bool, requested: str | None) -> str:
    """Keep private source releases on GitHub and select the public registry explicitly."""
    if requested not in {None, "github", "pypi"}:
        raise ValueError("Choose REGISTRY=github or REGISTRY=pypi")
    if private and requested == "pypi":
        raise ValueError("PyPI is public. Private plugins publish to their private GitHub repository")
    return requested or ("github" if private else "pypi")


def dispatch_publication(project: Project, tag: str | None, registry: str | None = None) -> None:
    """Dispatch the protected main workflow; an existing tag selects verified upload-only publication."""
    if tag:
        prefix = f"{project.name}/v"
        if not tag.startswith(prefix) or str(Version(tag.removeprefix(prefix))) != tag.removeprefix(prefix):
            raise ValueError("Use this plugin's canonical existing tag, for example NAME/v0.1.0")
    branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True, timeout=30).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True, timeout=30).strip()
    if branch != "main" or dirty:
        raise ValueError("Commit and merge the plugin, then run publish from clean, current main")
    run(["git", "fetch", "--quiet", "origin", "main"])
    local = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=30).strip()
    remote = subprocess.check_output(["git", "rev-parse", "origin/main"], cwd=ROOT, text=True, timeout=30).strip()
    if local != remote:
        raise ValueError("Update main with git pull --ff-only before publishing")
    private = repository_private()
    registry = publication_registry(private, registry)
    if private and tag:
        raise ValueError("Private GitHub releases are already published; TAG resumes public PyPI publication only")
    command = [
        "gh",
        "workflow",
        "run",
        "release.yml",
        "--ref",
        "main",
        "--field",
        f"plugin={project.name}",
        "--field",
        "publish=true",
    ]
    if tag:
        command += ["--field", f"resume_tag={tag}"]
    command += ["--field", f"registry={registry}"]
    run(command)
    print("Dispatched the protected release workflow. Follow its verified result in GitHub Actions.", flush=True)


def hook_changes() -> list[str]:
    """Read staged or pushed plugin paths, including deletions omitted by hook filename filtering."""
    before, after = os.environ.get("PRE_COMMIT_FROM_REF"), os.environ.get("PRE_COMMIT_TO_REF")
    if before and not after:
        raise ValueError("The pre-push hook must provide PRE_COMMIT_TO_REF")
    if after and not before:
        command = ["git", "ls-tree", "-rz", "--name-only", after, "--", "plugins/"]
    else:
        scope = [before, after] if before and after else ["--cached"]
        command = ["git", "diff", "--name-only", "--no-renames", "-z", *scope, "--", "plugins/"]
    changed = subprocess.check_output(
        command,
        cwd=ROOT,
        text=True,
        timeout=30,
    )
    return [path for path in changed.split("\0") if path]


def focused_hook_targets(manifest: Path, selected: list[Project], changed: list[str]) -> dict[str, tuple[str, ...]]:
    """Reject incomplete caller plans and retain the ordinary full owner test target."""

    def git(*arguments: str) -> str:
        return subprocess.check_output(["git", *arguments], cwd=ROOT, text=True, timeout=30)

    before, after = os.environ.get("PRE_COMMIT_FROM_REF"), os.environ.get("PRE_COMMIT_TO_REF")
    if not before or not after or any(not re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (before, after)):
        raise ValueError("A focused plugin push requires exact pre-push revisions")
    if after != git("rev-parse", "HEAD").strip() or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("A focused plugin push requires a clean checkout of the pushed revision")
    if set(git("diff", "--name-only", "--no-renames", "-z", before, after, "--").split("\0")) - {""} != set(changed):
        raise ValueError("A focused plugin push supports plugin-only changes")

    plan = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(plan, dict) or plan.keys() != {"base", "head", "tests"}:
        raise ValueError("A focused plugin manifest requires base, head and tests")
    if plan["base"] != before or plan["head"] != after:
        raise ValueError("The focused plugin manifest must match the pushed revisions")
    tests = plan["tests"]
    if not selected or not isinstance(tests, dict) or tests.keys() != {project.name for project in selected}:
        raise ValueError("Select tests for every owning plugin and contract consumer")

    result = {}
    for project in selected:
        paths = tests[project.name]
        if (
            not isinstance(paths, list)
            or not paths
            or any(
                not isinstance(path, str)
                or not re.fullmatch(r"tests/(?:[\w-]+/)*(?:test_[\w-]+|[\w-]+_test)\.py", path, re.ASCII)
                for path in paths
            )
        ):
            raise ValueError(f"{project.name}: use nonempty literal test file paths")
        prefix = project.directory.relative_to(ROOT).as_posix() + "/"
        tracked = {
            entry.split("\t", 1)[1].removeprefix(prefix)
            for entry in git("ls-tree", "-rz", after, "--", prefix + "tests/").split("\0")
            if entry.startswith(("100644 ", "100755 "))
        }
        required = {
            path
            for path in tracked
            if re.fullmatch(r"tests/(?:[\w-]+/)*(?:test_[\w-]+|[\w-]+_test)\.py", path, re.ASCII)
        }
        if set(paths) != required:
            raise ValueError(f"{project.name}: include every tracked test file; selective plans are not trusted")
        # File enumeration cannot prove pytest collection completeness, so retain the
        # default test directory, including nonstandard configured test modules.
        result[project.name] = ("tests",)
    return result


def check_all_screenshots(inventory: list[Project], *, json_output: bool) -> int:
    """Offline freshness of every gallery: stale plugins with the exact command that regenerates each."""
    from heinzel_plugin_tools.capture import safe_failure_message
    from heinzel_plugin_tools.privacy import StaleGallery

    fresh, stale, failed = [], [], []
    for project in inventory:
        if not has_gallery(project):
            continue
        try:
            check_screenshots(project)
            fresh.append(project.name)
        except StaleGallery as error:
            stale.append({"plugin": project.name, "command": error.command, "error": safe_failure_message(error)})
        except Exception as error:  # one broken gallery must not hide the others
            failed.append({"plugin": project.name, "error": safe_failure_message(error)})
    report = {"ok": not stale and not failed, "fresh": fresh, "stale": stale, "failed": failed}
    if json_output:
        print(json.dumps(report))
    else:
        for item in stale:
            print(f"STALE {item['plugin']}: run {item['command']}")
        for item in failed:
            print(f"FAIL  {item['plugin']}: {item['error']}")
        print(f"{len(fresh)} fresh, {len(stale)} stale, {len(failed)} failed")
    return 0 if report["ok"] else 1


def screenshot_main(arguments: list[str], *, check: bool = False) -> int:
    """Keep capture help focused and all agent results machine-readable."""
    from heinzel_plugin_tools.capture import PLAN, safe_failure_message, write_default_plan
    from heinzel_plugin_tools.privacy import CaptureError, StaleGallery

    parser = argparse.ArgumentParser(
        prog="hz-plugin screenshots",
        description="Capture real UI and CLI screenshots in an isolated demo profile. Review the local contact sheet.",
        epilog="Examples: hz-plugin screenshots clock --open; hz-plugin screenshots harbor --json; "
        "hz-plugin screenshots --check. Edit docs/screenshot-definition.json for richer scenes; no agent is involved.",
    )
    parser.add_argument(
        "name",
        nargs="?",
        default=os.environ.get("PLUGIN_NAME") or None,
        help="Plugin name; omit when running inside its directory",
    )
    parser.add_argument(
        "--core", default=os.environ.get("PLUGIN_CORE") or None, help="Candidate SDK wheel or artifact URL"
    )
    parser.add_argument("--json", action="store_true", help="JSON on stdout, progress on stderr")
    parser.add_argument(
        "--check", action="store_true", help="Check committed captures offline; no browser or plugin execution"
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="With --check: check every plugin that has a definition; JSON lists the stale ones and their commands",
    )
    parser.add_argument(
        "--init", action="store_true", help="Write a starter docs/screenshot-definition.json to edit by hand"
    )
    parser.add_argument(
        "--python",
        type=Path,
        dest="prepared_python",
        help="Use an explicitly prepared Python with the owning plugin and compatible SDK installed",
    )
    parser.add_argument(
        "--inspect-prepared",
        action="store_true",
        help="Print the prepared host approval inputs and digest without running them",
    )
    parser.add_argument("--prepared-approval", help="Reviewed SHA-256 from --inspect-prepared, required with --python")
    parser.add_argument("--open", action="store_true", help="Open the local contact sheet after a successful capture")
    parser.add_argument("--headed", action="store_true", help="Show the capture browser for debugging scenes")
    parser.add_argument("--draft", action="store_true", help="Capture privately into .preview without publishing")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="CI: capture privately again and fail when a scene's rendered text differs from the committed gallery",
    )
    parser.add_argument(
        "--render-check",
        action="store_true",
        help="Zero-secret rendering comparison only; does not approve private policy or publish",
    )
    parser.add_argument(
        "--strict-images", action="store_true", help="With --verify or --render-check: compare image bytes too"
    )
    args = parser.parse_args(arguments)
    try:
        if (
            sum(
                (
                    bool(check or args.check),
                    args.init,
                    args.draft,
                    args.verify,
                    args.render_check,
                    args.inspect_prepared,
                )
            )
            > 1
        ):
            raise CaptureError(
                "Choose one screenshot mode: --init, --check, --draft, --verify, --inspect-prepared or capture"
            )
        if (args.inspect_prepared or args.prepared_approval is not None) and (
            args.prepared_python is None or check or args.check or args.init or args.render_check
        ):
            raise CaptureError("Prepared host approval options require --python and local host capture")
        if args.strict_images and not (args.verify or args.render_check):
            raise CaptureError("--strict-images needs --verify")
        if args.all and (not (check or args.check) or args.name is not None):
            raise CaptureError("Use --all with --check and without a plugin name")
        inventory = projects()
        if args.all:
            return check_all_screenshots(inventory, json_output=args.json)
        selected = [
            p
            for p in inventory
            if p.name == args.name
            or p.name.removeprefix("heinzel-") == args.name
            or (args.name is None and p.directory == Path.cwd())
        ]
        if len(selected) != 1:
            raise CaptureError(
                "Choose a plugin name, or run inside its directory. Available: " + ", ".join(p.name for p in inventory)
            )
        project = selected[0]
        if args.init:
            write_default_plan(project.directory)
            result = {
                "ok": True,
                "plan": str(project.directory / PLAN),
                "next": f"hz-plugin screenshots {project.name}",
            }
        elif check or args.check:
            result = check_screenshots(project)
        else:
            return capture_plugin(
                project,
                args.core,
                json_output=args.json,
                headed=args.headed,
                open_preview=args.open,
                draft_only=args.draft,
                prepared_python=args.prepared_python,
                inspect_prepared=args.inspect_prepared,
                prepared_approval=args.prepared_approval,
                verify=args.verify,
                strict_images=args.strict_images,
                render_check=args.render_check,
            )
        print(json.dumps(result) if args.json else f"✓ {project.name}: {result.get('plan', 'screenshots are fresh')}")
        return 0
    except Exception as error:  # Workflow boundary: return safe JSON even for malformed untrusted plan data.
        if args.json:
            report = {"ok": False, "error": safe_failure_message(error), "next": "hz-plugin screenshots --help"}
            if isinstance(error, StaleGallery):
                report |= {"stale": True, "command": error.command, "next": error.command}
            print(json.dumps(report))
        else:
            print(f"Screenshot check failed: {safe_failure_message(error)}", file=sys.stderr)
        return 1


def main() -> int:
    if sys.argv[1:2] in (["screenshots"], ["screenshots-check"]):
        return screenshot_main(sys.argv[2:], check=sys.argv[1] == "screenshots-check")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "list",
            "new",
            "setup",
            "fix",
            "plan",
            "test",
            "check",
            "check-fast",
            "check-changed",
            "preflight",
            "build",
            "profile",
            "release",
            "verify-release",
            "promote-release",
            "publish",
            "boundary",
            "lock",
            "acceptance",
            "preview",
            "release-info",
            "screenshots",
            "screenshots-check",
            "audit",
        ],
    )
    parser.add_argument("name", nargs="?", default=os.environ.get("PLUGIN_NAME") or None)
    parser.add_argument(
        "--core",
        default=os.environ.get("PLUGIN_CORE") or None,
        help="Candidate core wheel or immutable artifact URL; otherwise use the declared released core",
    )
    parser.add_argument("--base", default=os.environ.get("PLUGIN_BASE") or None)
    parser.add_argument(
        "--contract",
        action="append",
        default=[os.environ["PLUGIN_CONTRACT"]] if os.environ.get("PLUGIN_CONTRACT") else [],
        help="Check consumers of a changed public contract",
    )
    parser.add_argument("--changed", action="extend", nargs="+", default=[])
    parser.add_argument("--git-hook", action="store_true", help="Include staged or pushed plugin deletions")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--tested", type=Path, help="The pull request CI's tested artifacts to promote by sha256")
    parser.add_argument("--wheel", type=Path, help="Test this exact prebuilt owning wheel without rebuilding it")
    parser.add_argument(
        "--tag",
        default=os.environ.get("PLUGIN_TAG") or None,
        help="Existing verified release to upload without rebuilding",
    )
    parser.add_argument("--template", default=os.environ.get("PLUGIN_TEMPLATE") or None)
    parser.add_argument("--ref", default=os.environ.get("PLUGIN_TEMPLATE_REF") or None)
    parser.add_argument(
        "--preset", choices=list(SCAFFOLD_PRESETS), default=os.environ.get("PLUGIN_PRESET") or "minimal"
    )
    parser.add_argument("--registry", choices=["github", "pypi"], default=os.environ.get("PLUGIN_REGISTRY") or None)
    parser.add_argument("--json", action="store_true", help="Screenshot result as JSON; progress goes to stderr")
    parser.add_argument("--headed", action="store_true", help="Show the browser while recording screenshots")
    parser.add_argument("--open", action="store_true", help="Open the local screenshot contact sheet after capturing")
    parser.add_argument("--init", action="store_true", help="Write a default screenshot scene plan without running it")
    parser.add_argument(
        "--no-screenshots", action="store_true", help="Defer initial screenshots when scaffolding a plugin"
    )
    parser.add_argument("--base-url")
    parser.add_argument("--publish", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.base and args.base.startswith("-"):
        parser.error("--base must be a revision, not a Git option")
    if args.publish:
        parser.error("Local release previews artifacts only. Publish through the protected release workflow.")
    inventory = projects()
    if args.command == "check-changed":
        changed = hook_changes() if args.git_hook else args.changed
        names = {entry["name"] for entry in plan(changed, inventory, ROOT)["include"]}
        selected = [project for project in inventory if project.name in names]
        if args.git_hook and (manifest := os.environ.get("HZ_FOCUSED_PLUGIN_PUSH_MANIFEST")):
            targets = focused_hook_targets(Path(manifest), selected, changed)
            for project in selected:
                check(project, args.core, fast=True, test_targets=targets[project.name])
        else:
            for project in selected:
                check(project, args.core, fast=True)
        return 0
    if args.command == "new":
        if not args.name:
            parser.error("Choose a plugin name, for example: new harbor")
        scaffold(args.name, args.core, args.template, args.ref, args.preset, screenshots=not args.no_screenshots)
        return 0
    if args.command == "list":
        print(
            json.dumps(
                [
                    {"name": item.name, "version": item.version, "path": str(item.directory.relative_to(ROOT))}
                    for item in inventory
                ]
            )
        )
        return 0
    if args.command == "plan":
        changed = args.changed
        if args.base:
            changed += subprocess.check_output(
                ["git", "diff", "--name-only", "--end-of-options", f"{args.base}...HEAD", "--"],
                cwd=ROOT,
                text=True,
                timeout=30,
            ).splitlines()
        print(json.dumps(plan(changed, inventory, ROOT, contracts=args.contract, core=args.core)))
        return 0
    if args.command == "profile":
        from heinzel_plugin_tools.installation import verify_profile

        if not args.core or not Path(args.core).is_file():
            parser.error("profile needs --core with a built wheel")
        with tempfile.TemporaryDirectory(prefix="hz-profile-draft-") as temporary:
            candidate = Path(temporary) / "standard.json"
            accepted = profile(inventory, Path(args.core), candidate, None)
            verify_profile(Path(args.core), candidate)
            result = write_accepted_profile(
                accepted, candidate, args.output or ROOT / "dist/standard.json", args.base_url
            )
        print(json.dumps(result, indent=2))
        return 0
    selected = [
        item
        for item in inventory
        if item.name == args.name
        or item.name.removeprefix("heinzel-") == args.name
        or (args.name is None and item.directory == Path.cwd())
    ]
    if len(selected) != 1:
        parser.error("Choose one plugin (for example: check resource), or run from its directory")
    project = selected[0]
    if args.command == "release-info":
        print(json.dumps(release_info(project)))
    elif args.command == "lock":
        lock(project, args.core)
    elif args.command == "setup":
        setup(project, args.core)
    elif args.command == "fix":
        fix(project, args.core)
    elif args.command == "publish":
        dispatch_publication(project, args.tag, args.registry)
    elif args.command == "verify-release":
        print(json.dumps(verify_release(project, args.core, args.output or ROOT / "release-dist")))
    elif args.command == "promote-release":
        if args.tested is None:
            parser.error("promote-release needs --tested DIRECTORY")
        print(json.dumps(promote_release(project, args.tested, args.output or ROOT / "release-dist")))
    elif args.command == "audit":
        audit(project, args.core)
    elif args.command == "preview":
        preview(project, args.core)
    elif args.command == "acceptance":
        acceptance(project, args.core, wheel=args.wheel)
    elif args.command == "boundary":
        boundaries(project)
        validate_installed_core(project)
    elif args.command in {"test", "check", "check-fast", "preflight"}:
        check(project, args.core, tests_only=args.command == "test", fast=args.command == "check-fast")
        if args.command == "preflight":
            build(project)
            audit(project, args.core)
            if any((project.directory / "tests" / name).is_dir() for name in ("acceptance", "browser", "e2e")):
                wheel = next(
                    (project.directory / "dist").glob(f"{project.name.replace('-', '_')}-{project.version}-*.whl")
                )
                acceptance(project, args.core, wheel=wheel)
    else:
        if args.command == "release":
            check(project, args.core)
        build(project)
        if args.command == "release":
            print(f"Release: {project.name}/v{project.version}; artifacts: {project.directory / 'dist'}")
    return 0


def entrypoint() -> int:
    """Report an actionable command failure without an implementation traceback."""
    try:
        return main()
    except KeyboardInterrupt:
        print("Stopped.", file=sys.stderr)
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        sys.stderr.write(f"Plugin command failed: {error}\n")
        return 1


if __name__ == "__main__":
    sys.exit(entrypoint())
