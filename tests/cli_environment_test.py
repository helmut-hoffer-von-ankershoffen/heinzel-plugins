"""Locks, candidate core metadata and the isolated environment are authenticated before any plugin command runs."""

import hashlib
import io
import json
import zipfile
from pathlib import Path
from urllib.error import URLError

import pytest
from packaging.requirements import Requirement

from heinzel_plugin_tools import cli

pytestmark = pytest.mark.unit

CORE_REQUIRES = ["pydantic>=2.11", "typer>=0.15"]
LOCK = "pydantic==2.12.0 --hash=sha256:00\nrich==15.0.0 --hash=sha256:00\ntidal-tables==1.0 --hash=sha256:00\n"
LOCK += "typer==0.16.0 \\\n    --hash=sha256:00\n"


def core_wheel(path, *, name="heinzel", version="0.9.4", requires=CORE_REQUIRES, python=">=3.15"):
    text = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\nRequires-Python: {python}\n"
    text += "".join(f"Requires-Dist: {value}\n" for value in requires)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{name}-{version}.dist-info/METADATA", text)
    return path


@pytest.fixture(autouse=True)
def fresh_https_core_cache():
    cli._https_core.cache_clear()
    yield
    cli._https_core.cache_clear()


@pytest.fixture
def project(tmp_path):
    directory = tmp_path / "plugins/heinzel-harbor"
    directory.mkdir(parents=True)
    metadata = {
        "project": {
            "name": "heinzel-harbor",
            "version": "0.2.0",
            "dependencies": ["heinzel>=0.9.1,<0.10", "tidal-tables>=1"],
            "entry-points": {"heinzel.modules": {"harbor": "heinzel_harbor.module:Harbor"}},
        },
        "tool": {"heinzel": {"plugin": {"requires": ["core:plugin-api@1"]}}},
        "dependency-groups": {
            "test": ["pytest>=9", {"include-group": "extra"}],
            "extra": ["freezegun>=1"],
            "dev": [],
        },
        "build-system": {"requires": ["hatchling>=1.29"]},
    }
    return cli.Project(directory, "heinzel-harbor", "0.2.0", metadata)


@pytest.fixture
def commands(monkeypatch):
    recorded = []

    def run(command, **options):
        recorded.append((command, options))
        if "--output-file" in command:
            Path(command[command.index("--output-file") + 1]).write_text(LOCK)

    monkeypatch.setattr(cli, "run", run)
    return recorded


def write_lock(project, wheel, *, lock=LOCK, **changes):
    version = cli.core_metadata(str(wheel))["version"]
    record = {"format": 2, "sdk": 1, "inputs": cli.dependency_inputs(project), "core": {"version": version}}
    (project.directory / "plugin-lock.json").write_text(json.dumps(record | changes))
    (project.directory / "requirements.lock").write_text(lock)
    return record


def test_dependency_groups_follow_includes_and_tolerate_missing_groups(project):
    assert cli.requirements(project, "test") == ["pytest>=9", "freezegun>=1"]
    assert cli.requirements(project, "absent") == []


def test_every_declared_input_is_part_of_the_lock_inputs(project):
    assert cli.dependency_inputs(project) == sorted(
        ["heinzel>=0.9.1,<0.10", "tidal-tables>=1", "pytest>=9", "freezegun>=1", "hatchling>=1.29"]
    )


@pytest.mark.parametrize(
    ("version", "allowed"), [("0.9.1", True), ("0.9.9", True), ("0.10.0", False), ("0.8.0", False)]
)
def test_a_plugin_supports_exactly_the_core_range_it_declares(project, version, allowed):
    assert cli.supports_core(project, version) is allowed


def test_a_plugin_that_declares_no_core_supports_none(project):
    bare = cli.Project(project.directory, project.name, project.version, {"project": {"dependencies": ["x>=1"]}})
    assert cli.supports_core(bare, "0.9.4") is False


def test_core_metadata_is_read_from_a_wheel_without_installing_it(tmp_path):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    assert cli.core_metadata(str(wheel)) == {
        "version": "0.9.4",
        "dependencies": sorted(str(Requirement(v)) for v in CORE_REQUIRES),
        "requires_python": ">=3.15",
    }


def test_a_wheel_of_another_distribution_is_not_accepted_as_core(tmp_path):
    other = core_wheel(tmp_path / "other-1.0-py3-none-any.whl", name="not-core", version="1.0")
    with pytest.raises(ValueError, match="built Heinzel core wheel"):
        cli.core_metadata(str(other))


def test_a_remote_candidate_is_fetched_over_https_with_a_size_bound(tmp_path, monkeypatch):
    wheel = core_wheel(tmp_path / "core.whl")
    requested = []

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def opened(url, timeout):
        requested.append((url, timeout))
        return Response(wheel.read_bytes())

    monkeypatch.setattr(cli.urllib.request, "urlopen", opened)
    assert cli.core_metadata("https://example.org/core.whl")["version"] == "0.9.4"
    assert requested == [("https://example.org/core.whl", 60)]


def test_an_oversized_core_artifact_is_refused(tmp_path, monkeypatch):
    class Huge(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, size=-1):
            return b"0" * size

    monkeypatch.setattr(cli.urllib.request, "urlopen", lambda *a, **k: Huge())
    with pytest.raises(ValueError, match="size limit"):
        cli.core_metadata("https://example.org/core.whl")


class _Answer(io.BytesIO):
    def __init__(self, url, body):
        super().__init__(body)
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _registry(monkeypatch, answer, failures=()):
    """PyPI's JSON endpoint: raise each of `failures` once, then answer `answer(url)`."""
    pending = list(failures)

    def urlopen(url, timeout):
        if pending:
            raise pending.pop(0)
        return _Answer(url, json.dumps(answer(url)).encode())

    monkeypatch.setattr(cli.publishing, "urlopen", urlopen)


def _offline_registry(monkeypatch):
    asked = []

    def offline(url, timeout):
        asked.append(url)
        raise URLError("no network")

    monkeypatch.setattr(cli.publishing, "urlopen", offline)
    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    return asked


def test_the_newest_compatible_stable_non_yanked_wheel_is_selected(project, monkeypatch):
    def release(version, *, yanked=False, kind="py3-none-any.whl"):
        return [{"filename": f"heinzel-{version}-{kind}", "url": f"https://files.example/{version}", "yanked": yanked}]

    payload = {
        "releases": {
            "0.10.0": release("0.10.0"),  # outside the declared range
            "0.9.6rc1": release("0.9.6rc1"),  # prerelease
            "0.9.5": release("0.9.5", yanked=True),
            "0.9.4": release("0.9.4", kind="cp312-linux.whl") + release("0.9.4"),
            "0.9.3": release("0.9.3"),
        }
    }

    _registry(monkeypatch, lambda url: payload)
    assert cli.released_core(project) == "https://files.example/0.9.4"


def test_an_offline_lookup_of_the_newest_core_asks_for_an_explicit_candidate(project, monkeypatch):
    asked = _offline_registry(monkeypatch)
    with pytest.raises(ValueError, match=r"Offline, pass CORE=<compatible-core-wheel>"):
        cli.released_core(project)
    assert len(asked) == cli.publishing.FETCH_ATTEMPTS


@pytest.mark.parametrize(("jitter", "expected"), [(0, [0.5, 1.0]), (1000, [1.5, 3.0])])
def test_a_tls_handshake_timeout_is_retried_and_the_newest_core_is_still_resolved(
    project, monkeypatch, jitter, expected
):
    payload = {
        "releases": {"0.9.4": [{"filename": "heinzel-0.9.4-py3-none-any.whl", "url": "https://files.example/0.9.4"}]}
    }
    failures = [URLError("_ssl.c:1129: The handshake operation timed out"), TimeoutError()]
    waits = []
    _registry(monkeypatch, lambda url: payload, failures)
    monkeypatch.setattr(cli.time, "sleep", waits.append)
    # The jitter is random and its ranges for the two waits overlap; pin it to each end to compare them.
    monkeypatch.setattr(cli.publishing.secrets, "randbelow", lambda _: jitter)

    assert cli.released_core(project) == "https://files.example/0.9.4"
    assert waits == expected


def test_no_compatible_release_asks_for_an_explicit_candidate(project, monkeypatch):
    _registry(monkeypatch, lambda url: {"releases": {"0.10.0": []}})
    with pytest.raises(ValueError, match="CORE=<candidate-core-wheel>"):
        cli.released_core(project)


def test_locking_resolves_inputs_against_the_candidate_and_records_the_core(project, tmp_path, commands):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    cli.lock(project, str(wheel))
    ((command, _),) = commands
    assert command[:4] == ["uv", "pip", "compile", command[3]]
    assert "--universal" in command and "--generate-hashes" in command
    assert command[command.index("--output-file") + 1] == str(project.directory / "requirements.lock")
    record = json.loads((project.directory / "plugin-lock.json").read_text())
    assert record == {"format": 2, "sdk": 1, "inputs": cli.dependency_inputs(project), "core": {"version": "0.9.4"}}


def test_locking_refuses_a_resolution_outside_the_declared_plugin_api(project, tmp_path, monkeypatch):
    def run(command, **options):
        Path(command[command.index("--output-file") + 1]).write_text(LOCK.replace("rich==15.0.0", "rich==16.0.0"))

    monkeypatch.setattr(cli, "run", run)
    with pytest.raises(ValueError, match=r"rich 16.0.0, outside core:plugin-api@1 \(rich 15\)"):
        cli.lock(project, str(core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")))
    assert not (project.directory / "plugin-lock.json").exists()


def test_locking_refuses_a_core_the_plugin_does_not_allow(project, tmp_path, commands):
    wheel = core_wheel(tmp_path / "heinzel-0.10.0-py3-none-any.whl", version="0.10.0")
    with pytest.raises(ValueError, match="does not allow core 0.10.0"):
        cli.lock(project, str(wheel))
    assert commands == [] and not (project.directory / "plugin-lock.json").exists()


def test_locking_without_a_candidate_uses_the_released_core(project, tmp_path, commands, monkeypatch):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    monkeypatch.setattr(cli, "released_core", lambda _: str(wheel))
    cli.lock(project)
    assert json.loads((project.directory / "plugin-lock.json").read_text())["core"]["version"] == "0.9.4"


def test_a_missing_lock_tells_the_author_how_to_create_it(project):
    with pytest.raises(ValueError, match="needs its own dependency lock.*make lock NAME=heinzel-harbor"):
        cli.validate_lock(project, None)


def test_a_lock_with_changed_inputs_must_be_refreshed(project, tmp_path):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel, inputs=["something-else"])
    with pytest.raises(ValueError, match="dependencies changed"):
        cli.validate_lock(project, None)


def test_a_valid_lock_returns_its_record_and_checks_a_selected_core_against_it(project, tmp_path):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel)
    assert cli.validate_lock(project, None)["core"]["version"] == "0.9.4"
    assert cli.validate_lock(project, str(wheel))["core"]["version"] == "0.9.4"
    newer = core_wheel(tmp_path / "newer.whl", version="0.10.0")
    with pytest.raises(ValueError, match="does not allow core 0.10.0"):
        cli.validate_lock(project, str(newer))


@pytest.mark.parametrize(
    "requires",
    [
        [*CORE_REQUIRES, 'pyjwt[crypto]>=2.15; extra == "openai"'],  # a new extra no plugin installs
        ["typer>=0.15,<1", "pydantic<3,>=2.12"],  # other text, still satisfied by the locked pins
        [*CORE_REQUIRES, 'pywin32>=300; sys_platform == "win32"'],  # no supported target needs it
    ],
)
def test_a_core_dependency_change_the_lock_satisfies_needs_no_relock(project, tmp_path, requires):
    write_lock(project, core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl"))
    changed = core_wheel(tmp_path / "heinzel-0.9.5-py3-none-any.whl", version="0.9.5", requires=requires)
    assert cli.validate_lock(project, str(changed))["core"]["version"] == "0.9.4"


@pytest.mark.parametrize(
    ("requires", "message"),
    [
        (["pydantic>=2.11", "typer>=0.17"], r"needs typer>=0.17, but the heinzel-harbor lock pins 0.16.0"),
        ([*CORE_REQUIRES, "opentelemetry-api>=1.45.2"], "needs opentelemetry-api, which the heinzel-harbor lock lacks"),
        ([*CORE_REQUIRES, 'uvloop>=0.21; sys_platform == "linux"'], "needs uvloop, which the heinzel-harbor lock"),
        (["pydantic>=3", "typer>=0.15"], r"needs pydantic>=3, but the heinzel-harbor lock pins 2.12.0"),
    ],
)
def test_a_core_the_lock_actually_breaks_still_fails(project, tmp_path, requires, message):
    write_lock(project, core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl"))
    changed = core_wheel(tmp_path / "heinzel-0.9.5-py3-none-any.whl", version="0.9.5", requires=requires)
    with pytest.raises(ValueError, match=f"{message}.*relock only this consumer"):
        cli.validate_lock(project, str(changed))


@pytest.mark.parametrize(
    ("lock", "message"),
    [
        (LOCK.replace("rich==15.0.0", "rich==14.2.0"), r"rich 14.2.0, outside core:plugin-api@1 \(rich 15\)"),
        (LOCK.replace("pydantic==2.12.0", "pydantic==3.0.0"), r"pydantic 3.0.0, outside core:plugin-api@1"),
        (LOCK.replace("rich==15.0.0 --hash=sha256:00\n", ""), "lock has no rich, which core:plugin-api@1 provides"),
        (LOCK.replace("tidal-tables==1.0", "tidal-tables>=1.0"), "must pin tidal-tables exactly"),
    ],
)
def test_a_lock_outside_the_declared_plugin_api_fails_without_any_core(project, tmp_path, lock, message):
    write_lock(project, core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl"), lock=lock)
    with pytest.raises(ValueError, match=message):
        cli.validate_lock(project, None)


@pytest.mark.parametrize("requires", [[], ["core:plugin-api@9"], ["core:plugin-api@1", "core:plugin-api@2"]])
def test_a_plugin_must_declare_exactly_one_known_plugin_api(project, tmp_path, requires):
    write_lock(project, core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl"))
    project.metadata["tool"]["heinzel"]["plugin"]["requires"] = requires
    with pytest.raises(ValueError, match=r"exactly one known Core plugin API in requires \(core:plugin-api@1\)"):
        cli.validate_lock(project, None)


def test_a_format_1_record_stays_valid_and_its_dependency_list_is_ignored(project, tmp_path):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel, format=1, core={"version": "0.9.4", "dependencies": ["stale>=1"]})
    changed = core_wheel(tmp_path / "heinzel-0.9.5-py3-none-any.whl", version="0.9.5", requires=["typer>=0.16"])
    assert cli.validate_lock(project, str(changed))["format"] == 1
    write_lock(project, wheel, format=3)
    with pytest.raises(ValueError, match="dependencies changed"):
        cli.validate_lock(project, None)


def test_the_installed_core_must_satisfy_the_same_contract(project, tmp_path, monkeypatch):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel)
    monkeypatch.setattr(cli.distributions, "version", lambda name: "0.9.7")
    monkeypatch.setattr(cli.distributions, "requires", lambda name: [*CORE_REQUIRES, 'extra-only>=1; extra == "x"'])
    monkeypatch.setattr(cli.distributions, "metadata", lambda name: {"Requires-Python": ">=3.15"})
    cli.validate_installed_core(project)
    monkeypatch.setattr(cli.distributions, "requires", lambda name: ["pydantic>=2.13"])
    with pytest.raises(ValueError, match="Core 0.9.7 needs pydantic>=2.13"):
        cli.validate_installed_core(project)
    monkeypatch.setattr(cli.distributions, "version", lambda name: "0.10.0")
    with pytest.raises(ValueError, match="does not allow core 0.10.0"):
        cli.validate_installed_core(project)


def test_a_local_core_stays_an_absolute_operand_and_a_released_core_is_pinned(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.core_install_spec(None, "0.9.4") == "heinzel==0.9.4"
    assert cli.core_install_spec("https://example.org/core.whl", "0.9.4") == "https://example.org/core.whl"
    assert cli.core_install_spec("-sneaky.whl", "0.9.4") == str(tmp_path.resolve() / "-sneaky.whl")


def test_the_environment_is_built_from_hashes_then_core_then_the_plugin_without_resolution(project, tmp_path, commands):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel)
    interpreter = cli.prepare_environment(project, str(wheel))
    assert interpreter == project.directory / ".venv/bin/python"
    steps = [command[:3] for command, _ in commands]
    assert steps == [
        ["uv", "venv", "--python"],
        ["uv", "pip", "sync"],
        ["uv", "pip", "install"],
        ["uv", "pip", "install"],
        ["uv", "pip", "check"],
    ]
    sync = commands[1][0]
    assert "--require-hashes" in sync and "--no-build" in sync
    assert all("--no-deps" in command for command, _ in commands[2:4])
    assert "--editable" in commands[3][0]
    assert str(wheel.resolve()) in commands[2][0]


def test_an_existing_environment_is_reused_and_tests_the_newest_released_core_not_the_lock_time_one(
    project, tmp_path, commands, monkeypatch
):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel)
    (project.directory / ".venv/bin").mkdir(parents=True)
    (project.directory / ".venv/bin/python").write_text("")
    newest = core_wheel(tmp_path / "heinzel-0.9.9-py3-none-any.whl", version="0.9.9")
    monkeypatch.setattr(cli, "released_core", lambda _: str(newest))
    cli.prepare_environment(project, None)
    assert ["uv", "venv"] not in [command[:2] for command, _ in commands]
    assert any(str(newest.resolve()) in command for command, _ in commands)
    assert not any("heinzel==0.9.4" in command for command, _ in commands)


def test_commands_run_only_from_the_plugins_own_environment(project):
    assert cli.python_command(project, None, ["ruff", "check"]) == [
        str(project.directory / ".venv/bin/ruff"),
        "check",
    ]


def test_a_plugin_with_its_own_ruff_policy_gets_no_default_configuration(project):
    assert [argument for argument in cli.ruff_configuration(project) if argument.startswith("lint.")] == [
        'lint.isort.known-first-party=["heinzel_harbor"]'
    ]
    owned = cli.Project(project.directory, project.name, project.version, project.metadata | {"tool": {"ruff": {}}})
    assert cli.ruff_configuration(owned) == []


def test_fixing_formats_checks_and_formats_again_after_refreshing_a_stale_lock(project, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "lock", lambda p, core: calls.append(("lock", core)))
    monkeypatch.setattr(cli, "prepare_environment", lambda p, core: calls.append(("prepare", core)))
    monkeypatch.setattr(cli, "run", lambda command, **options: calls.append((Path(command[0]).name, command[1:3])))
    (project.directory / "plugin-lock.json").write_text(json.dumps({"inputs": ["stale"]}))
    cli.fix(project, "candidate.whl")
    assert calls == [
        ("lock", "candidate.whl"),
        ("prepare", "candidate.whl"),
        ("ruff", ["format", "src"]),
        ("ruff", ["check", "--fix"]),
        ("ruff", ["format", "src"]),
    ]


def test_fixing_keeps_a_fresh_lock(project, tmp_path, monkeypatch):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel)
    monkeypatch.setattr(cli, "lock", lambda *a: pytest.fail("A fresh lock must not be rewritten"))
    monkeypatch.setattr(cli, "prepare_environment", lambda *a: None)
    monkeypatch.setattr(cli, "run", lambda *a, **k: None)
    cli.fix(project, None)


def test_building_the_frontend_is_skipped_unless_it_declares_a_build_script(project, commands):
    cli.build_view_assets(project)
    (project.directory / "web").mkdir()
    (project.directory / "web/package.json").write_text(json.dumps({"scripts": {"test": "vitest"}}))
    cli.build_view_assets(project)
    assert commands == []
    (project.directory / "web/package.json").write_text(json.dumps({"scripts": {"build": "vite build"}}))
    cli.build_view_assets(project)
    assert commands[0][0][-2:] == ["run", "build"]


def test_a_full_check_runs_strict_types_coverage_typos_and_the_frontend_gates(project, monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "prepare_environment", lambda *a: None)
    monkeypatch.setattr(cli, "run", lambda command, **options: calls.append(command))
    (project.directory / "web").mkdir()
    (project.directory / "web/package.json").write_text(
        json.dumps({"scripts": {"build": "vite build", "lint": "x", "test": "y"}})
    )
    cli.check(project, None)
    names = [Path(command[0]).name for command in calls]
    assert names[:3] == ["uv", "python", "ruff"]
    assert {"mypy", "pyright", "coverage", "typos"} <= set(names)
    assert [c[-1] for c in calls if c[0] == "uv"] == ["build", "lint", "test"]


def test_the_test_only_loop_skips_lint_and_types_and_reports_nothing_but_tests(project, monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "prepare_environment", lambda *a: None)
    monkeypatch.setattr(cli, "run", lambda command, **options: calls.append(command))
    cli.check(project, None, tests_only=True)
    names = {Path(command[0]).name for command in calls}
    assert "pytest" in names and not names & {"ruff", "mypy", "pyright", "coverage", "typos"}


def test_a_recorded_gallery_is_checked_before_the_environment_is_prepared(project, monkeypatch):
    order = []
    monkeypatch.setattr(cli, "check_screenshots", lambda p: order.append("screenshots"))
    monkeypatch.setattr(cli, "prepare_environment", lambda *a: order.append("environment"))
    monkeypatch.setattr(cli, "run", lambda *a, **k: None)
    (project.directory / "docs").mkdir()
    (project.directory / "docs/screenshot-definition.json").write_text("{}")
    cli.check(project, None, fast=True)
    assert order == ["screenshots", "environment"]


def test_building_uses_the_lock_as_the_only_build_constraint(project, tmp_path, commands):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel)
    (project.directory / "dist").mkdir()
    core_wheel(
        project.directory / "dist/heinzel_harbor-0.2.0-py3-none-any.whl", name=project.name, version=project.version
    )
    cli.build(project)
    ((command, _),) = commands
    assert command[:2] == ["uv", "build"]
    assert command[command.index("--build-constraints") + 1] == str(project.directory / "requirements.lock")


def test_release_info_names_the_independent_tag_and_exact_artifacts(project, monkeypatch):
    monkeypatch.setattr(cli, "ROOT", project.directory.parents[1])
    dist = project.directory / "dist"
    dist.mkdir()
    (dist / "heinzel_harbor-0.2.0-py3-none-any.whl").write_bytes(b"w")
    (dist / "heinzel_harbor-0.2.0.tar.gz").write_bytes(b"s")
    (dist / "heinzel_harbor-0.1.0-py3-none-any.whl").write_bytes(b"old")
    info = cli.release_info(project)
    assert info["tag"] == "heinzel-harbor/v0.2.0"
    assert info["path"] == "plugins/heinzel-harbor"
    assert [Path(path).name for path in info["artifacts"]] == [
        "heinzel_harbor-0.2.0-py3-none-any.whl",
        "heinzel_harbor-0.2.0.tar.gz",
    ]


def test_release_info_refuses_a_non_canonical_version(project):
    odd = cli.Project(project.directory, project.name, "0.02.0", project.metadata)
    with pytest.raises(ValueError, match="canonical plugin version"):
        cli.release_info(odd)


def wheel_for(project, directory, *, requires="Requires-Dist: heinzel>=0.9.1,<0.10\n", version=None):
    version = version or project.version
    path = directory / f"{project.name.replace('-', '_')}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"{project.name.replace('-', '_')}-{version}.dist-info/METADATA",
            f"Name: {project.name}\nVersion: {version}\n{requires}",
        )
    return path


def standard(project):
    options = {"tool": {"heinzel": {"plugin": {"profiles": ["standard"]}}}}
    return cli.Project(project.directory, project.name, project.version, project.metadata | options)


def test_a_profile_pins_core_and_each_standard_plugin_wheel_by_digest(project, tmp_path):
    member = standard(project)
    (member.directory / "dist").mkdir()
    plugin = wheel_for(member, member.directory / "dist")
    core = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    destination = tmp_path / "out/standard.json"
    result = cli.profile([member, project], core, destination, "https://example.org/files/")
    assert json.loads(destination.read_text()) == result
    assert result["core_version"] == "0.9.4"
    by_name = {item["name"]: item for item in result["artifacts"]}
    assert set(by_name) == {"heinzel", "heinzel-harbor"}
    assert by_name["heinzel-harbor"]["sha256"] == hashlib.sha256(plugin.read_bytes()).hexdigest()
    assert by_name["heinzel-harbor"]["url"] == f"https://example.org/files/{plugin.name}"


def test_a_standard_plugin_must_be_built_before_a_profile_is_drafted(project, tmp_path):
    core = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    with pytest.raises(ValueError, match="Build heinzel-harbor 0.2.0 first"):
        cli.profile([standard(project)], core, tmp_path / "standard.json", None)


def test_a_plugin_outside_the_core_range_cannot_join_the_profile(project, tmp_path):
    member = standard(project)
    (member.directory / "dist").mkdir()
    wheel_for(member, member.directory / "dist", requires="Requires-Dist: heinzel>=0.8,<0.9\n")
    core = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    with pytest.raises(ValueError, match="does not support core 0.9.4"):
        cli.profile([member], core, tmp_path / "standard.json", None)


def test_selected_wheels_replace_the_dist_directory_lookup(project, tmp_path):
    member = standard(project)
    plugin = wheel_for(member, tmp_path)
    core = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    result = cli.profile([member], core, tmp_path / "p.json", None, selected_wheels={member.name: plugin})
    assert [item["name"] for item in result["artifacts"]] == ["heinzel", "heinzel-harbor"]
    with pytest.raises(ValueError, match="Build heinzel-harbor"):
        cli.profile([member], core, tmp_path / "p.json", None, selected_wheels={})


def test_the_accepted_profile_is_published_unchanged_with_only_urls_rewritten(project, tmp_path):
    core = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    candidate = tmp_path / "candidate.json"
    accepted = cli.profile([], core, candidate, None)
    result = cli.write_accepted_profile(accepted, candidate, tmp_path / "pub/standard.json", "https://example.org/dl")
    assert result["artifacts"][0]["url"] == "https://example.org/dl/" + core.name
    assert result["artifacts"][0]["sha256"] == accepted["artifacts"][0]["sha256"]
    assert json.loads((tmp_path / "pub/standard.json").read_text()) == result


def test_a_profile_changed_after_acceptance_is_refused(project, tmp_path):
    core = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    candidate = tmp_path / "candidate.json"
    accepted = cli.profile([], core, candidate, None)
    candidate.write_text(json.dumps(accepted | {"core_version": "9.9.9"}))
    with pytest.raises(ValueError, match="changed during installed acceptance"):
        cli.write_accepted_profile(accepted, candidate, tmp_path / "out.json", None)


def test_an_artifact_swapped_after_acceptance_is_refused(tmp_path):
    core = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    candidate = tmp_path / "candidate.json"
    accepted = cli.profile([], core, candidate, None)
    core.write_bytes(b"swapped")
    with pytest.raises(ValueError, match="accepted artifact changed"):
        cli.write_accepted_profile(accepted, candidate, tmp_path / "out.json", None)


def test_a_copied_artifact_that_differs_from_the_accepted_bytes_is_refused(tmp_path):
    core = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    candidate = tmp_path / "candidate.json"
    accepted = cli.profile([], core, candidate, None)
    copies = tmp_path / "copies"
    copies.mkdir()
    (copies / core.name).write_bytes(b"corrupted copy")
    with pytest.raises(ValueError, match="copied artifact differs"):
        cli.write_accepted_profile(accepted, candidate, tmp_path / "out.json", None, artifact_directory=copies)
    (copies / core.name).write_bytes(core.read_bytes())
    cli.write_accepted_profile(accepted, candidate, tmp_path / "out.json", None, artifact_directory=copies)


def test_a_composition_without_core_is_refused(tmp_path, project):
    member = standard(project)
    plugin = wheel_for(member, tmp_path)
    with pytest.raises(ValueError, match="Read the core artifact before plugins"):
        cli.profile([member], plugin, tmp_path / "p.json", None, selected_wheels={member.name: plugin})


@pytest.mark.parametrize(
    ("requires", "floor"), [(">=3.15", "3.15"), (">=3.14,<4", "3.14"), (">=3.12", "3.12"), (">=3.13,>=3.15", "3.15")]
)
def test_the_python_floor_is_the_one_core_declares(requires, floor):
    assert cli.python_floor(requires) == floor


@pytest.mark.parametrize("requires", [None, "", "<4", "!=3.12"])
def test_a_core_without_a_minimum_python_is_refused(requires):
    with pytest.raises(ValueError, match="no minimum Python"):
        cli.python_floor(requires)


def test_environments_and_locks_use_the_python_core_requires_not_a_fixed_one(project, tmp_path, commands):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl", python=">=3.16")
    write_lock(project, wheel)
    cli.prepare_environment(project, str(wheel))
    venv = commands[0][0]
    assert venv[venv.index("--python") + 1] == "3.16"
    assert not any("3.12" in part for command, _ in commands for part in command)
    targets = cli.lock_targets(">=3.16")
    assert {target["python_version"] for target in targets} == {"3.16"}
    assert {target["python_full_version"] for target in targets} == {"3.16.0"}


def test_locking_targets_the_python_core_requires(project, tmp_path, commands):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl", python=">=3.16")
    cli.lock(project, str(wheel))
    compile_command = commands[0][0]
    assert compile_command[compile_command.index("--python-version") + 1] == "3.16"


def test_a_core_requirement_only_for_older_pythons_does_not_count_against_the_lock(project, tmp_path):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl", requires=["old-only>=1; python_version < '3.15'"])
    write_lock(project, wheel)
    assert cli.validate_lock(project, str(wheel))["core"]["version"] == "0.9.4"


@pytest.mark.parametrize("recorded", ["3.12.4", "3.14.8"])
def test_an_existing_environment_on_a_too_old_python_fails_up_front_with_a_clear_message(project, tmp_path, recorded):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel)
    (project.directory / ".venv/bin").mkdir(parents=True)
    (project.directory / ".venv/bin/python").write_text("")
    (project.directory / ".venv/pyvenv.cfg").write_text(f"home = /x\nversion_info = {recorded}\n")
    with pytest.raises(ValueError, match=r"Python 3\.1\d, but this Core needs Python 3\.15 or newer.*rm -rf"):
        cli.prepare_environment(project, str(wheel))


def test_an_existing_environment_on_the_required_python_is_kept(project, tmp_path, commands):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    write_lock(project, wheel)
    (project.directory / ".venv/bin").mkdir(parents=True)
    (project.directory / ".venv/bin/python").write_text("")
    (project.directory / ".venv/pyvenv.cfg").write_text("version = 3.15.1\n")
    cli.prepare_environment(project, str(wheel))
    assert not any(command[:2] == ["uv", "venv"] for command, _ in commands)


def test_an_https_core_is_downloaded_once_however_many_times_it_is_read(tmp_path, monkeypatch):
    wheel = core_wheel(tmp_path / "heinzel-0.9.4-py3-none-any.whl")
    requested = []

    class Response:
        def __init__(self, body):
            self.body = body

        def read(self, _limit):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    monkeypatch.setattr(
        cli.urllib.request, "urlopen", lambda url, timeout: requested.append(url) or Response(wheel.read_bytes())
    )
    cli.core_metadata("https://example.org/core.whl")
    with cli.core_archive("https://example.org/core.whl"):
        pass
    assert requested == ["https://example.org/core.whl"]


@pytest.mark.parametrize("name", ["core.txt", "core"])
def test_a_local_core_must_be_a_wheel_file(tmp_path, name):
    other = tmp_path / name
    other.write_text("not a wheel")
    with pytest.raises(ValueError, match="built Heinzel core wheel"):
        cli.core_archive(str(other))


def _recorded(project, version):
    manifest = project.directory / "docs/assets/screenshots/capture.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"format": 2, "plugin": project.name, "core_version": version}))


def _version_endpoint(monkeypatch, files, seen=None):
    def answer(url):
        if seen is not None:
            seen.append(url)
        return {"urls": files}

    _registry(monkeypatch, answer)


def test_the_gallery_gate_installs_the_core_its_capture_recorded(project, monkeypatch):
    _recorded(project, "0.9.3")
    seen = []
    files = [
        {"filename": "heinzel-0.9.3.tar.gz", "url": "https://files.example/sdist", "yanked": False},
        {"filename": "heinzel-0.9.3-py3-none-any.whl", "url": "https://files.example/0.9.3", "yanked": False},
    ]
    _version_endpoint(monkeypatch, files, seen)
    assert cli.recorded_core(project) == "https://files.example/0.9.3"
    assert seen == ["https://pypi.org/pypi/heinzel/0.9.3/json"]


@pytest.mark.parametrize(
    ("recorded", "files"),
    [
        (None, []),  # no capture yet
        ("0.10.0", [{"filename": "heinzel-0.10.0-py3-none-any.whl", "url": "https://x/1", "yanked": False}]),
        ("0.9.3rc1", [{"filename": "heinzel-0.9.3rc1-py3-none-any.whl", "url": "https://x/2", "yanked": False}]),
        ("0.9.3", [{"filename": "heinzel-0.9.3-py3-none-any.whl", "url": "https://x/3", "yanked": True}]),
        ("0.9.3", []),
        ("not a version", []),
    ],
)
def test_an_unavailable_or_incompatible_recorded_core_falls_back_to_the_newest(project, monkeypatch, recorded, files):
    if recorded is not None:
        _recorded(project, recorded)
    _version_endpoint(monkeypatch, files)
    assert cli.recorded_core(project) is None


def test_an_offline_recorded_core_lookup_falls_back_to_the_newest(project, monkeypatch):
    _recorded(project, "0.9.3")

    _offline_registry(monkeypatch)
    assert cli.recorded_core(project) is None
