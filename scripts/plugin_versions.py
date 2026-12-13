"""A plugin version bump must ship something, carry its changelog section, and get released (ADR 0114)."""

import http.client
import json
import re
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path, PurePosixPath

PLUGINS = "plugins"
PYPI = "https://pypi.org/pypi/{name}/{version}/json"
REVISION = re.compile(r"[0-9A-Za-z][0-9A-Za-z_./~^-]*")
NOT_SHIPPED = ("tests", "docs", "media", "screenshots")
# The hash lock and its record make the plugin's own CI reproducible; no wheel carries them (ADR 0003).
TOOLING = ("requirements.lock", "plugin-lock.json")
CORE = "heinzel"
# The operators that put a lower bound on Core.
LOWER_BOUNDS = (">=", ">", "==", "===", "~=")


class PyPIUnreachable(Exception):
    """PyPI could not be read, so whether it serves a version is unknown."""


def _git(*arguments: str) -> str:
    return subprocess.run(  # noqa: S603 - fixed git commands
        ["git", *arguments],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout


def _shipped(path: str, plugin: str) -> bool:
    relative = PurePosixPath(path).relative_to(f"{PLUGINS}/{plugin}")
    return (
        relative.parts[0] not in NOT_SHIPPED
        and relative.suffix != ".md"
        and str(relative) != "pyproject.toml"
        and str(relative) not in TOOLING
    )


def _pyproject(revision: str, plugin: str) -> str:
    try:
        return _git("show", f"{revision}:{PLUGINS}/{plugin}/pyproject.toml")
    except subprocess.CalledProcessError:
        return ""


def _changelog(revision: str, plugin: str) -> str:
    try:
        return _git("show", f"{revision}:{PLUGINS}/{plugin}/CHANGELOG.md")
    except subprocess.CalledProcessError:
        return ""


def changelog_sections(text: str) -> list[tuple[str, str]]:
    """Each `## <heading>` of a changelog with its stripped text, top first."""
    sections: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
    return [(heading, "\n".join(lines).strip()) for heading, lines in sections]


def changelog_section(text: str, version: str) -> str:
    """The non-empty text of the `## <version>` section, or "" when it is missing or empty."""
    return next((body for heading, body in changelog_sections(text) if heading == version), "")


def _version(text: str) -> str | None:
    return tomllib.loads(text).get("project", {}).get("version") if text else None


def _shipped_metadata(text: str) -> dict[str, object]:
    """The project file without its version and the catalog's screenshots, which never reach a wheel."""
    data = tomllib.loads(text)
    data.get("project", {}).pop("version", None)
    data.get("tool", {}).get("heinzel", {}).pop("catalog", None)
    return data


def unjustified_bumps(base: str, head: str = "HEAD") -> list[str]:
    """Plugins whose version changed in `base..head` although nothing they ship did.

    Raises:
        ValueError: If a revision could be read as a git option.
    """
    if not (REVISION.fullmatch(base) and REVISION.fullmatch(head)):
        msg = "A revision must be a plain commit or ref name."
        raise ValueError(msg)
    changed: dict[str, list[str]] = {}
    for path in _git("diff", "--name-only", f"{base}...{head}").splitlines():
        parts = PurePosixPath(path).parts
        if len(parts) > 2 and parts[0] == PLUGINS:  # noqa: PLR2004 - plugins/<name>/<path>
            changed.setdefault(parts[1], []).append(path)
    bumps = []
    for plugin, paths in sorted(changed.items()):
        before, after = _pyproject(base, plugin), _pyproject(head, plugin)
        if not before or not after or _version(before) == _version(after):
            continue
        metadata_changed = _shipped_metadata(before) != _shipped_metadata(after)
        if not metadata_changed and not any(_shipped(path, plugin) for path in paths):
            bumps.append(plugin)
    return bumps


def unbumped_changes(base: str, head: str = "HEAD") -> list[str]:
    """Plugins whose shipped files or metadata changed in `base..head` although their version did not.

    Without a bump the change never becomes a release, so users of the published plugin never get it.

    Raises:
        ValueError: If a revision could be read as a git option.
    """
    if not (REVISION.fullmatch(base) and REVISION.fullmatch(head)):
        msg = "A revision must be a plain commit or ref name."
        raise ValueError(msg)
    changed: dict[str, list[str]] = {}
    for path in _git("diff", "--name-only", f"{base}...{head}").splitlines():
        parts = PurePosixPath(path).parts
        if len(parts) > 2 and parts[0] == PLUGINS:  # noqa: PLR2004 - plugins/<name>/<path>
            changed.setdefault(parts[1], []).append(path)
    stale = []
    for plugin, paths in sorted(changed.items()):
        before, after = _pyproject(base, plugin), _pyproject(head, plugin)
        if not before or not after or _version(before) != _version(after):
            continue  # a new or removed plugin, or a bump: `unjustified_bumps` judges those
        if _shipped_metadata(before) != _shipped_metadata(after) or any(_shipped(path, plugin) for path in paths):
            stale.append(plugin)
    return stale


def core_floor(text: str) -> str | None:
    """The highest lower bound a plugin's project file puts on Core, or None when it names none."""
    # `unreleased` runs on a bare python3 in auto-release.yml, so only the floor check may need `packaging`.
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    from packaging.version import InvalidVersion, Version

    def normalized(version: str) -> tuple[Version, str]:
        try:
            return Version(version), str(Version(version))
        except InvalidVersion:  # `==1.*` or an arbitrary `===` string: kept as written, so PyPI refuses it
            try:
                return Version(version.removesuffix(".*")), version
            except InvalidVersion:
                return Version("0"), version

    if not text:
        return None
    floors = []
    for line in tomllib.loads(text).get("project", {}).get("dependencies", []):
        requirement = Requirement(line)
        if canonicalize_name(requirement.name) == CORE:
            floors += [normalized(s.version) for s in requirement.specifier if s.operator in LOWER_BOUNDS]
    return max(floors)[1] if floors else None


def _final(version: str) -> bool:
    from packaging.version import InvalidVersion, Version

    try:
        return not Version(version).is_prerelease
    except InvalidVersion:
        return False


def unreleased_core_floors(
    base: str, head: str = "HEAD", published: Callable[[str, str], bool] | None = None
) -> list[tuple[str, str]]:
    """Plugins whose Core floor changed in `base..head` to a version that is no final release on PyPI (ADR 0114).

    A floor on a release candidate, or on a Core not yet released, would make a resolver pull a candidate into a
    stable installation, or make the plugin uninstallable. Only a changed floor is asked, so a PR that leaves every
    floor alone needs no network. A final release has an sdist; a release candidate is a wheel only.

    Raises:
        ValueError: If a revision could be read as a git option.
        PyPIUnreachable: If PyPI could not be read for a changed floor.
    """
    if not (REVISION.fullmatch(base) and REVISION.fullmatch(head)):
        msg = "A revision must be a plain commit or ref name."
        raise ValueError(msg)
    published = published or served
    plugins = {
        PurePosixPath(path).parts[1]
        for path in _git("diff", "--name-only", f"{base}...{head}").splitlines()
        if len(PurePosixPath(path).parts) > 2 and PurePosixPath(path).parts[0] == PLUGINS  # noqa: PLR2004
    }
    refused = []
    for plugin in sorted(plugins):
        floor = core_floor(_pyproject(head, plugin))
        if floor is None or floor == core_floor(_pyproject(base, plugin)):
            continue
        if not _final(floor) or not published(CORE, floor):
            refused.append((plugin, floor))
    return refused


def missing_changelogs(base: str, head: str = "HEAD") -> list[str]:
    """Plugins bumped in `base..head` whose changelog does not open with a non-empty `## <new version>` section.

    The section becomes the plugin's release notes and the app's notes, so a bump without one would drop the change
    from what users read.

    Raises:
        ValueError: If a revision could be read as a git option.
    """
    if not (REVISION.fullmatch(base) and REVISION.fullmatch(head)):
        msg = "A revision must be a plain commit or ref name."
        raise ValueError(msg)
    plugins = set()
    for path in _git("diff", "--name-only", f"{base}...{head}").splitlines():
        parts = PurePosixPath(path).parts
        if len(parts) > 2 and parts[0] == PLUGINS:  # noqa: PLR2004 - plugins/<name>/<path>
            plugins.add(parts[1])
    missing = []
    for plugin in sorted(plugins):
        after = _pyproject(head, plugin)
        version = _version(after)
        if not after or version == _version(_pyproject(base, plugin)):
            continue
        sections = changelog_sections(_changelog(head, plugin))
        while sections and not sections[0][1] and not sections[0][0][:1].isdigit():
            sections = sections[1:]  # an empty placeholder such as `## Unreleased` holds nothing to drop
        if not sections or sections[0][0] != version or not sections[0][1]:
            missing.append(plugin)
    return missing


def served(name: str, version: str) -> bool:
    """Whether PyPI serves `name` at exactly `version`, wheel and sdist. A 404 is a plain no.

    Raises:
        PyPIUnreachable: If PyPI gave no readable answer.
    """
    url = PYPI.format(name=name, version=version)
    try:
        with urllib.request.urlopen(url, timeout=20) as reply:  # noqa: S310 - a fixed https URL
            data = json.load(reply)
    except urllib.error.HTTPError as error:  # a subclass of OSError, so it comes first
        if error.code == 404:  # noqa: PLR2004
            return False
        raise PyPIUnreachable(f"HTTP {error.code}") from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise PyPIUnreachable(str(error)) from error
    prefix = f"{name.replace('-', '_')}-{version}"
    files = data.get("urls", [])
    return (
        data.get("info", {}).get("version") == version
        and any(
            row.get("packagetype") == "bdist_wheel"
            and row.get("filename", "").startswith(prefix + "-")
            and row["filename"].endswith(".whl")
            for row in files
        )
        and any(row.get("packagetype") == "sdist" and row.get("filename") == prefix + ".tar.gz" for row in files)
    )


def on_pypi(name: str, version: str) -> bool:
    """`served`, with unreadable counted as not published: the release then refuses a duplicate upload itself, so a
    PyPI outage never hides a release."""
    try:
        return served(name, version)
    except PyPIUnreachable:
        return False


def unreleased(
    root: Path, tags: set[str], published: Callable[[str, str], bool] | None = None, *, with_tags: bool = False
) -> list[str]:
    """Plugins in `root` whose current version has no release tag yet (and, with `published`, is not on PyPI yet)."""
    names = []
    for path in sorted((root / PLUGINS).glob("*/pyproject.toml")):
        project = tomllib.loads(path.read_text(encoding="utf-8"))["project"]
        if not with_tags and f"{project['name']}/v{project['version']}" in tags:
            continue
        if published is not None and published(project["name"], project["version"]):
            continue
        names.append(f"{project['name']}/v{project['version']}" if with_tags else project["name"])
    return names


def main(arguments: list[str]) -> int:
    """`check <base>` refuses a bump that ships nothing or lacks its changelog section, a shipped change without a
    bump, or a Core floor that is no final release; `unreleased [--skip-published]` lists the rest (without the
    versions PyPI serves already)."""
    if arguments[:1] == ["check"] and len(arguments) == 2:  # noqa: PLR2004
        bumps = unjustified_bumps(arguments[1])
        stale = unbumped_changes(arguments[1])
        undocumented = missing_changelogs(arguments[1])
        unreachable = None
        floors = []
        try:
            floors = unreleased_core_floors(arguments[1])
        except PyPIUnreachable as error:
            unreachable = error
            print(f"PyPI unreachable, floor not checked ({error}); run again.", file=sys.stderr)
        for plugin, floor in floors:
            print(
                f"{plugin}: it requires heinzel {floor}, which is no final release on PyPI; require a released stable "
                "Core, or a stable install would pull a release candidate (ADR 0114).",
                file=sys.stderr,
            )
        for plugin in undocumented:
            print(
                f"{plugin}: the version changed but CHANGELOG.md does not open with a non-empty `## <new version>` "
                "section; add it, because it becomes the release notes of the plugin and of the app.",
                file=sys.stderr,
            )
        for plugin in stale:
            print(
                f"{plugin}: what it ships changed but its version did not; bump `project.version` and add a changelog "
                "line, or the change never reaches a release.",
                file=sys.stderr,
            )
        for plugin in bumps:
            print(
                f"{plugin}: the version changed but nothing it ships did; revert the bump, because every new version "
                "must become a release.",
                file=sys.stderr,
            )
        return 1 if bumps or stale or undocumented or floors or unreachable else 0
    if arguments in (["unreleased"], ["unreleased", "--skip-published"], ["unreleased", "--skip-published", "--tags"]):
        published = on_pypi if "--skip-published" in arguments else None
        print(
            "\n".join(
                unreleased(Path(), set(_git("tag", "--list").splitlines()), published, with_tags="--tags" in arguments)
            )
        )
        return 0
    print(main.__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
