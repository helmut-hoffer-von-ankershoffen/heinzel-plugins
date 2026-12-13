"""A version bump that ships nothing broke app-v0.9.9's composition, and a shipped change without a bump never
reached a release; both must fail at merge time instead."""

import importlib.util
import io
import os
import subprocess
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("plugin_versions", ROOT / "scripts/plugin_versions.py")
versions = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(versions)
PROJECT = '[project]\nname = "heinzel-a"\nversion = "{version}"\n{extra}'


def git(*arguments, cwd):
    # A pre-push hook exports GIT_DIR and friends, and global hooks would scan these throwaway commits.
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return subprocess.run(  # noqa: S603 - fixed git in a temporary test repository
        ["git", "-c", "core.hooksPath=/dev/null", *arguments],  # noqa: S607
        cwd=cwd,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout


def changelog(*versions):
    return "# Changelog\n\n" + "".join(f"## {version}\n\n- Change {version}.\n\n" for version in versions)


def bump(plugin, version="0.1.1", extra="", notes=True):
    (plugin / "pyproject.toml").write_text(PROJECT.format(version=version, extra=extra))
    if notes:
        (plugin / "CHANGELOG.md").write_text(changelog(version, "0.1.0"))


def repository(tmp_path, monkeypatch):
    for key in [key for key in os.environ if key.startswith("GIT_")]:
        monkeypatch.delenv(key)
    plugin = tmp_path / "plugins/heinzel-a"
    (plugin / "src").mkdir(parents=True)
    (plugin / "docs").mkdir()
    (plugin / "pyproject.toml").write_text(PROJECT.format(version="0.1.0", extra=""))
    (plugin / "src/a.py").write_text("a = 1\n")
    (plugin / "docs/a.md").write_text("one\n")
    (plugin / "CHANGELOG.md").write_text(changelog("0.1.0"))
    git("init", "-q", "-b", "main", cwd=tmp_path)
    git("add", ".", cwd=tmp_path)
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base", cwd=tmp_path)
    git("tag", "base", cwd=tmp_path)
    monkeypatch.chdir(tmp_path)
    return plugin


def commit(tmp_path):
    git("add", ".", cwd=tmp_path)
    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "change", cwd=tmp_path)


def test_a_docs_change_cannot_bump_a_version(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "docs/a.md").write_text("two\n")
    bump(plugin)
    commit(tmp_path)
    assert versions.unjustified_bumps("base") == ["heinzel-a"]
    assert versions.main(["check", "base"]) == 1


def test_a_source_change_may_bump_a_version(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "src/a.py").write_text("a = 2\n")
    bump(plugin)
    commit(tmp_path)
    assert versions.main(["check", "base"]) == 0


def test_a_metadata_change_may_bump_a_version(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    bump(plugin, extra='description = "new"\n')
    commit(tmp_path)
    assert versions.unjustified_bumps("base") == []


def test_docs_without_a_bump_pass(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "docs/a.md").write_text("two\n")
    commit(tmp_path)
    assert versions.unjustified_bumps("base") == []


def test_unreleased_lists_versions_without_a_tag(tmp_path, monkeypatch):
    repository(tmp_path, monkeypatch)
    assert versions.unreleased(tmp_path, set()) == ["heinzel-a"]
    assert versions.unreleased(tmp_path, {"heinzel-a/v0.1.0"}) == []


def test_unreleased_skips_a_version_pypi_serves_already(tmp_path, monkeypatch):
    repository(tmp_path, monkeypatch)
    seen = []
    assert versions.unreleased(tmp_path, set(), lambda name, version: seen.append((name, version)) or True) == []
    tag = "heinzel-a/v0.1.0"
    assert versions.unreleased(tmp_path, {tag}, lambda *_: False, with_tags=True) == [tag]
    assert versions.unreleased(tmp_path, {tag}, lambda *_: True, with_tags=True) == []
    assert seen == [("heinzel-a", "0.1.0")]
    assert versions.unreleased(tmp_path, set(), with_tags=True) == ["heinzel-a/v0.1.0"]
    assert versions.unreleased(tmp_path, set(), lambda name, version: False) == ["heinzel-a"]


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (
            {
                "info": {"version": "0.1.0"},
                "urls": [
                    {"packagetype": "bdist_wheel", "filename": "heinzel_a-0.1.0-py3-none-any.whl"},
                    {"packagetype": "sdist", "filename": "heinzel_a-0.1.0.tar.gz"},
                ],
            },
            True,
        ),
        (
            {
                "info": {"version": "0.1.0"},
                "urls": [{"packagetype": "bdist_wheel", "filename": "heinzel_a-0.1.0-py3-none-any.whl"}],
            },
            False,
        ),
        (
            {"info": {"version": "0.1.0"}, "urls": [{"packagetype": "sdist", "filename": "heinzel_a-0.1.0.tar.gz"}]},
            False,
        ),
        ({"info": {"version": "0.0.9"}}, False),
        (OSError("offline"), False),  # unreadable is not published: the release refuses a duplicate upload itself
    ],
)
def test_on_pypi_reads_the_exact_version(monkeypatch, reply, expected):
    import io
    import json

    def urlopen(url, timeout):
        assert url == "https://pypi.org/pypi/heinzel-a/0.1.0/json" and timeout == 20
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(versions.urllib.request, "urlopen", urlopen)
    assert versions.on_pypi("heinzel-a", "0.1.0") is expected


def test_a_revision_cannot_be_read_as_a_git_option():
    with pytest.raises(ValueError, match="plain commit"):
        versions.unjustified_bumps("--output=/tmp/x")


def test_a_source_change_without_a_bump_fails(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "src/a.py").write_text("a = 2\n")
    commit(tmp_path)
    assert versions.unbumped_changes("base") == ["heinzel-a"]
    assert versions.main(["check", "base"]) == 1


def test_a_shipped_metadata_change_without_a_bump_fails(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "pyproject.toml").write_text(PROJECT.format(version="0.1.0", extra='description = "new"\n'))
    commit(tmp_path)
    assert versions.unbumped_changes("base") == ["heinzel-a"]


def test_a_source_change_with_a_bump_passes(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "src/a.py").write_text("a = 2\n")
    bump(plugin)
    commit(tmp_path)
    assert versions.unbumped_changes("base") == []
    assert versions.main(["check", "base"]) == 0


def test_docs_and_tests_never_need_a_bump(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "docs/a.md").write_text("two\n")
    (plugin / "tests").mkdir()
    (plugin / "tests/a_test.py").write_text("pass\n")
    commit(tmp_path)
    assert versions.unbumped_changes("base") == []


@pytest.mark.parametrize(
    "text",
    [
        None,  # no changelog line at all
        "# Changelog\n\n## 0.1.0\n\n- Old.\n",  # the old version still on top
        "# Changelog\n\n## 0.1.1\n\n## 0.1.0\n\n- Old.\n",  # an empty section
        "# Changelog\n\n## Unreleased\n\n- New.\n\n## 0.1.1\n\n- New.\n",  # not the top section
    ],
)
def test_a_bump_without_its_changelog_section_fails(tmp_path, monkeypatch, text):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "src/a.py").write_text("a = 2\n")
    bump(plugin, notes=False)
    if text is not None:
        (plugin / "CHANGELOG.md").write_text(text)
    commit(tmp_path)
    assert versions.missing_changelogs("base") == ["heinzel-a"]
    assert versions.main(["check", "base"]) == 1


def test_a_bump_with_its_changelog_section_passes(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "src/a.py").write_text("a = 2\n")
    bump(plugin)
    commit(tmp_path)
    assert versions.missing_changelogs("base") == []


def test_a_new_plugin_needs_its_first_changelog_section(tmp_path, monkeypatch):
    repository(tmp_path, monkeypatch)
    other = tmp_path / "plugins/heinzel-b"
    (other / "src").mkdir(parents=True)
    (other / "pyproject.toml").write_text(PROJECT.format(version="0.1.0", extra="").replace("heinzel-a", "heinzel-b"))
    (other / "src/b.py").write_text("b = 1\n")
    commit(tmp_path)
    assert versions.missing_changelogs("base") == ["heinzel-b"]
    (other / "CHANGELOG.md").write_text(changelog("0.1.0"))
    commit(tmp_path)
    assert versions.missing_changelogs("base") == []


def test_unbumped_plugins_need_no_new_section(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "docs/a.md").write_text("two\n")
    commit(tmp_path)
    assert versions.missing_changelogs("base") == []


def test_changelog_sections_keep_their_text_and_order():
    text = "# Changelog\n\n## Unreleased\n\n## 0.2.0\n\n- Two.\n  More.\n\n## 0.1.0\n\n- One.\n"
    assert versions.changelog_sections(text) == [("Unreleased", ""), ("0.2.0", "- Two.\n  More."), ("0.1.0", "- One.")]
    assert versions.changelog_section(text, "0.1.0") == "- One."
    assert versions.changelog_section(text, "0.3.0") == ""


def test_an_empty_unreleased_placeholder_above_the_new_section_passes(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "src/a.py").write_text("a = 2\n")
    bump(plugin, notes=False)
    (plugin / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n## 0.1.1\n\n- New.\n\n## 0.1.0\n\n- Old.\n")
    commit(tmp_path)
    assert versions.missing_changelogs("base") == []


def relock(plugin, pin="1.0.1"):
    (plugin / "requirements.lock").write_text(f"tidal-tables=={pin} --hash=sha256:00\n")
    (plugin / "plugin-lock.json").write_text('{"format": 2}\n')


def test_a_relock_alone_is_tooling_and_needs_no_bump(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    relock(plugin)
    commit(tmp_path)
    assert versions.unbumped_changes("base") == []
    assert versions.main(["check", "base"]) == 0


def test_a_relock_alone_cannot_justify_a_release(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    relock(plugin)
    bump(plugin)
    commit(tmp_path)
    assert versions.unjustified_bumps("base") == ["heinzel-a"]


def test_a_security_floor_ships_as_a_bumped_metadata_change(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    floor = 'dependencies = ["tidal-tables>=1.0.1"]\n'
    relock(plugin)
    (plugin / "pyproject.toml").write_text(PROJECT.format(version="0.1.0", extra=floor))
    commit(tmp_path)
    assert versions.unbumped_changes("base") == ["heinzel-a"]
    bump(plugin, extra=floor)
    commit(tmp_path)
    assert versions.unbumped_changes("base") == versions.unjustified_bumps("base") == []
    assert versions.main(["check", "base"]) == 0


@pytest.mark.parametrize(
    ("requirement", "floor"),
    [
        ("heinzel>=0.9.59,<0.10", "0.9.59"),
        ("heinzel<0.10,>=0.9.1", "0.9.1"),
        ("heinzel[web] >= 1.2.3rc1", "1.2.3rc1"),
        ("heinzel ~= 0.9.2", "0.9.2"),
        ("heinzel-slack<2,>=1", None),
        ("heinzel", None),
        ("Heinzel>=0.9.99", "0.9.99"),
        ("heinzel (>=0.9.99)", "0.9.99"),
        ("heinzel===0.9.99", "0.9.99"),
        ("heinzel>0.9.99", "0.9.99"),
        ("heinzel>=v0.9.99", "0.9.99"),
        ("heinzel>=0.9.1,>=0.9.99", "0.9.99"),
    ],
)
def test_the_core_floor_is_read_from_the_dependencies(requirement, floor):
    text = PROJECT.format(version="0.1.0", extra=f'dependencies = ["{requirement}"]\n')
    assert versions.core_floor(text) == floor


@pytest.mark.parametrize(
    ("floor", "released", "refused"),
    [
        ("0.9.88rc1", {"0.9.88rc1"}, True),  # a release candidate, even one PyPI serves
        ("0.9.99", set(), True),  # not released yet
        ("0.9.87", {"0.9.87"}, False),
    ],
)
def test_a_core_floor_must_be_a_final_release(tmp_path, monkeypatch, floor, released, refused):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "src/a.py").write_text("a = 2\n")
    bump(plugin, extra=f'dependencies = ["heinzel>={floor},<0.10"]\n')
    commit(tmp_path)
    asked = []

    def published(name, version):
        asked.append((name, version))
        return version in released

    assert versions.unreleased_core_floors("base", published=published) == ([("heinzel-a", floor)] if refused else [])
    if not refused:
        assert asked == [("heinzel", floor)]


def test_an_unchanged_core_floor_asks_nothing(tmp_path, monkeypatch):
    plugin = repository(tmp_path, monkeypatch)
    floor = 'dependencies = ["heinzel>=0.9.1,<0.10"]\n'
    (plugin / "pyproject.toml").write_text(PROJECT.format(version="0.1.0", extra=floor))
    commit(tmp_path)
    git("tag", "-f", "floor", cwd=tmp_path)
    (plugin / "src/a.py").write_text("a = 2\n")
    bump(plugin, extra=floor)
    commit(tmp_path)

    def published(_name, _version):
        raise AssertionError

    assert versions.unreleased_core_floors("floor", published=published) == []


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (urllib.error.URLError("no route"), "PyPI unreachable, floor not checked"),
        (urllib.error.HTTPError("u", 503, "busy", None, None), "PyPI unreachable, floor not checked"),
        (TimeoutError("timed out"), "PyPI unreachable, floor not checked"),
        (urllib.error.HTTPError("u", 404, "missing", None, None), "no final release on PyPI"),
        ('{"info": {"version": "0.9.99"}, "urls": []}', "no final release on PyPI"),  # no wheel, no sdist
    ],
)
def test_an_outage_is_not_reported_as_an_unreleased_core(tmp_path, monkeypatch, capsys, answer, message):
    plugin = repository(tmp_path, monkeypatch)
    (plugin / "src/a.py").write_text("a = 2\n")
    bump(plugin, extra='dependencies = ["heinzel>=0.9.99,<0.10"]\n')
    commit(tmp_path)

    def urlopen(_url, timeout):
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer.encode())

    monkeypatch.setattr(versions.urllib.request, "urlopen", urlopen)
    assert versions.main(["check", "base"]) == 1
    reported = capsys.readouterr().err
    assert message in reported
    assert ("no final release" in reported) != ("unreachable" in reported)
