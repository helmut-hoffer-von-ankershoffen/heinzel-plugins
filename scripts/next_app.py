"""Select a published SDK whose independently verified standard composition is still missing.

With `--public-core VERSION` and the app's profile on standard input it instead proves, before a release candidate's app
is published, that PyPI serves the core wheel inside it.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
from http import HTTPStatus
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

from packaging.utils import parse_wheel_filename
from packaging.version import Version

from heinzel_plugin_tools.publishing import api, fetch_bytes, find_release, tag_revision

CORE_REPOSITORY = "helmut-hoffer-von-ankershoffen/heinzel"
MAX_METADATA = 2 * 1024 * 1024
EXPLICIT_METADATA_ATTEMPTS = 4
EXPLICIT_METADATA_WAIT = 10
RELEASES_PER_PAGE = 30
RELEASE_PAGES = 20
PUBLIC_CORE_ATTEMPTS = 31  # five minutes: the core uploads a release candidate while its app is composed
PLUGINS_REPOSITORY = f"{CORE_REPOSITORY}-plugins"
MARKER = "acceptance.json"
STABLE_VERSION = re.compile(r"\d+\.\d+\.\d+", re.ASCII)
RC_VERSION = re.compile(r"\d+\.\d+\.\d+rc[1-9][0-9]*", re.ASCII)


def is_rc(version):
    """True for exactly `X.Y.ZrcN` (N without leading zero); an rc is only ever an explicit, pre-release app."""
    return bool(RC_VERSION.fullmatch(version))


def download(url, limit=MAX_METADATA):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"pypi.org", "github.com"}
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ValueError("Release metadata must come from the official HTTPS endpoints")
    _, content = fetch_bytes(url, hosts={"pypi.org", "github.com"}, timeout=30, limit=limit)
    if len(content) > limit:
        raise ValueError("Public SDK metadata exceeds the release-selection limit")
    return content


def package(version, *, attempts=EXPLICIT_METADATA_ATTEMPTS):
    """PyPI metadata of exactly this release: the version-specific endpoint, never the cached project-level JSON."""
    url = f"https://pypi.org/pypi/heinzel/{version}/json"
    explicit = bool(STABLE_VERSION.fullmatch(version) or is_rc(version)) and str(Version(version)) == version
    attempt = 0
    while True:
        attempt += 1
        try:
            return json.loads(download(url))
        except HTTPError as error:
            if not explicit or error.code != HTTPStatus.NOT_FOUND or error.url != url or attempt >= attempts:
                raise
            error.close()
            print(
                f"Explicit SDK metadata returned HTTP 404 (attempt {attempt}/{attempts}); "
                f"waiting {EXPLICIT_METADATA_WAIT}s before checking the same version again",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(EXPLICIT_METADATA_WAIT)


def published(version):
    """PyPI metadata of a final Core release, or None while PyPI does not have it yet (the next tick retries)."""
    try:
        return package(version, attempts=1)
    except HTTPError as error:
        if error.code != HTTPStatus.NOT_FOUND:
            raise
        error.close()
        return None


def newest_final_core():
    """The newest final Core release: published with its artifact manifest and wheel, and not rejected.

    GitHub releases are the source (the tail writes the manifest at publication and the acceptance marker at the
    verdict); an absent marker means acceptance is still running, a marker that does not accept skips the release.
    Any number of candidates can stand before the last final, so the listing is read page by page until one is found.
    """
    for page in range(1, RELEASE_PAGES + 1):
        listed = api(f"repos/{CORE_REPOSITORY}/releases?per_page={RELEASES_PER_PAGE}&page={page}")
        if version := _newest_accepted(listed):
            return version
        if len(listed) < RELEASES_PER_PAGE:
            break
    return None


def _newest_accepted(releases):
    candidates = []
    for release in releases:
        tag = release.get("tag_name", "")
        version = tag.removeprefix("v")
        if (
            release.get("draft")
            or release.get("prerelease")
            or not tag.startswith("v")
            or not STABLE_VERSION.fullmatch(version)
            or str(Version(version)) != version
        ):
            continue
        names = {asset.get("name") for asset in release.get("assets", [])}
        if {"artifact-manifest.json", f"heinzel-{version}-py3-none-any.whl"} <= names:
            candidates.append((Version(version), version, MARKER in names))
    for _, version, marked in sorted(candidates, reverse=True):
        if marked:
            verdict = json.loads(
                download(f"https://github.com/{CORE_REPOSITORY}/releases/download/v{version}/{MARKER}")
            )
            if verdict.get("version") != version or verdict.get("accepted") is not True:
                continue
        return version
    return None


def is_public_core(artifact, version, metadata):
    """Whether PyPI serves, not yanked, exactly the core wheel that an app profile names."""
    public = next((item for item in metadata["urls"] if item["filename"] == artifact["filename"]), None)
    return bool(
        artifact["version"] == version
        and public
        and not public.get("yanked")
        and public["digests"]["sha256"] == artifact["sha256"]
    )


def require_public_core(version, profile):
    """A release candidate's app is composed beside the core's upload, so its publication waits for the same bytes."""
    if not is_rc(version):
        raise ValueError("Only a release candidate is composed before PyPI serves its SDK")
    cores = [artifact for artifact in json.loads(profile)["artifacts"] if artifact["name"] == "heinzel"]
    metadata = package(version, attempts=PUBLIC_CORE_ATTEMPTS)
    if metadata["info"]["version"] != version or len(cores) != 1 or not is_public_core(cores[0], version, metadata):
        raise ValueError("The composed app does not contain the SDK that PyPI serves; refusing to publish it")


def complete_app(repository, version, release, metadata):
    """Verify the profile and every declared asset before classifying a published app as a no-op."""
    assets = {item["name"]: item for item in release.get("assets", [])}
    if len(assets) != len(release.get("assets", [])) or "standard.json" not in assets:
        raise ValueError("Published app assets are incomplete; operator review is required")
    manifest = assets["standard.json"]
    if not 0 < manifest.get("size", 0) <= 1024 * 1024:
        raise ValueError("Published app profile has an invalid size; operator review is required")
    base = f"https://github.com/{repository}/releases/download/app-v{version}"
    content = download(f"{base}/standard.json", 1024 * 1024)
    if manifest.get("digest") != "sha256:" + hashlib.sha256(content).hexdigest():
        raise ValueError("Published app profile digest differs; operator review is required")
    profile = json.loads(content)
    if (
        set(profile) != {"format", "sdk", "core_version", "artifacts"}
        or type(profile["format"]) is not int
        or profile["format"] not in {1, 2}
        or profile["sdk"] != 1
        or profile["core_version"] != version
        or not isinstance(profile["artifacts"], list)
        or not 1 <= len(profile["artifacts"]) <= 64
    ):
        raise ValueError("Published app profile is invalid; operator review is required")
    names = set()
    for artifact in profile["artifacts"]:
        if set(artifact) != {"name", "version", "filename", "sha256", "url"}:
            raise ValueError("Published app artifact is invalid; operator review is required")
        if (
            not all(isinstance(value, str) for value in artifact.values())
            or len(artifact["version"]) > 80
            or len(artifact["filename"]) > 240
            or not re.fullmatch(r"[A-Za-z0-9_.+-]+\.whl", artifact["filename"])
            or len(artifact["url"]) > 4096
        ):
            raise ValueError("Published app artifact exceeds the installer contract; operator review is required")
        name, wheel_version, _, _ = parse_wheel_filename(artifact["filename"])
        if (
            name != artifact["name"]
            or str(wheel_version) != artifact["version"]
            or name in names
            or not re.fullmatch(r"heinzel(?:-[a-z0-9]+(?:-[a-z0-9]+)*)?", name)
            or not re.fullmatch(r"[a-f0-9]{64}", artifact["sha256"])
            or artifact["url"] != f"{base}/{artifact['filename']}"
        ):
            raise ValueError("Published app artifact identity is invalid; operator review is required")
        names.add(name)
        asset = assets.get(artifact["filename"])
        if not asset or asset.get("digest") != "sha256:" + artifact["sha256"]:
            raise ValueError("Published app is missing a matching provider asset; operator review is required")
        if name == "heinzel" and not is_public_core(artifact, version, metadata):
            raise ValueError("Published app does not match its public SDK; operator review is required")
    if "heinzel" not in names:
        raise ValueError("Published app contains no SDK; operator review is required")


def select(repository, *, version="", core_wheel=""):
    """Return a fully published SDK, or None when its composition already exists.

    A release candidate is composed while the core uploads it to PyPI; `require_public_core` proves the same wheel there
    before its app is published. Every other SDK must be on PyPI already.
    """
    if bool(version) != bool(core_wheel):
        raise ValueError("An explicit composition needs both its SDK version and official wheel")
    if version:
        if not (STABLE_VERSION.fullmatch(version) or is_rc(version)) or str(Version(version)) != version:
            raise ValueError("Only canonical stable or release-candidate SDK releases can become the app")
        metadata = None if is_rc(version) else package(version)
    else:
        version = newest_final_core()
        if version is None:
            return None
        metadata = published(version)
        if metadata is None:
            return None
    rc = is_rc(version)
    parsed = Version(version)
    if str(parsed) != version or parsed.is_devrelease or parsed.local or not (rc or STABLE_VERSION.fullmatch(version)):
        raise ValueError("Only canonical stable or release-candidate SDK releases can become the standard app")
    if metadata is not None and metadata["info"]["version"] != version:
        raise ValueError("Explicit SDK metadata does not match the requested release")
    filename = f"heinzel-{version}-py3-none-any.whl"
    expected = f"https://github.com/{CORE_REPOSITORY}/releases/download/v{version}/{filename}"
    if core_wheel and core_wheel != expected:
        raise ValueError("The composition must use the official immutable SDK wheel")
    existing = find_release(repository, f"app-v{version}")
    if existing:
        if existing.get("draft") or bool(existing.get("prerelease")) != rc:
            raise ValueError(
                "An unpublished or prerelease app already owns this identity; resume it with operator review"
            )
        complete_app(repository, version, existing, package(version) if metadata is None else metadata)
        return None
    if api(f"repos/{repository}/git/ref/tags/app-v{version}", missing=True):
        raise ValueError("An existing app tag has no release; operator review is required before recomposing")
    released = api(f"repos/{CORE_REPOSITORY}/releases/tags/v{version}", missing=True)
    if not released or released.get("draft"):
        return None
    if rc and released.get("prerelease") is not True:
        raise ValueError("A release-candidate SDK release must be a pre-release; refusing before any app is created")
    if released.get("prerelease") and not rc:
        return None
    wheel = next((asset for asset in released.get("assets", []) if asset["name"] == filename), None)
    if metadata is None:
        return {"version": version, "core_wheel": expected} if wheel else None
    public = next((item for item in metadata["urls"] if item["filename"] == filename and not item["yanked"]), None)
    if wheel is None or public is None:
        return None
    if wheel.get("digest") != f"sha256:{public['digests']['sha256']}":
        raise ValueError("The official GitHub SDK wheel does not match its PyPI publication")
    return {"version": version, "core_wheel": expected}


def select_held(repository):
    """A final core release held for acceptance without its app, to compose as a pre-release (ADR 0114 in the core).

    The acceptance run then proves the same core and plugin bytes the public will get: `held_to_finalize` makes this
    very app the latest once the core is on PyPI.
    """
    for release in api(f"repos/{CORE_REPOSITORY}/releases?per_page=10"):
        tag = release["tag_name"]
        if not (
            release.get("prerelease")
            and not release.get("draft")
            and tag.startswith("v")
            and STABLE_VERSION.fullmatch(tag[1:])
        ):
            continue
        version = tag[1:]
        filename = f"heinzel-{version}-py3-none-any.whl"
        if any(asset["name"] == filename for asset in release.get("assets", [])) and not find_release(
            repository, f"app-v{version}"
        ):
            return {
                "version": version,
                "core_wheel": f"https://github.com/{CORE_REPOSITORY}/releases/download/{tag}/{filename}",
            }
    return None


def held_to_finalize(repository):
    """The held app whose core has since reached PyPI with the same bytes; only then can it become latest."""
    version = newest_final_core()
    if version is None or is_rc(version) or not STABLE_VERSION.fullmatch(version):
        return None  # an rc app stays a pre-release for good: never Latest
    existing = find_release(repository, f"app-v{version}")
    if not existing or not existing.get("prerelease"):
        return None
    metadata = published(version)
    if metadata is None:
        return None
    complete_app(repository, version, existing, metadata)
    return version


def selected(repository, version, core_wheel):
    """An explicit release, else a missing stable composition, or a held one."""
    if not version and (ready := held_to_finalize(repository)):
        return {"finalize": ready}
    chosen = select(repository, version=version, core_wheel=core_wheel)
    if chosen or version:
        return chosen
    return select_held(repository)


def recovery_selection(repository, version, core_wheel, environ):
    """Select the exact stated Core release, including one held before PyPI publication."""
    marker = environ.get("RECOVERY_MARKER", "")
    plugins_sha = environ.get("EXPECTED_PLUGINS_SHA", "")
    core_version = environ.get("EXPECTED_CORE_VERSION", "")
    core_sha = environ.get("EXPECTED_CORE_SHA", "")
    wheel_sha256 = environ.get("EXPECTED_CORE_WHEEL_SHA256", "")
    pins = environ.get("DEPENDENCY_PINS", "").encode()
    if not any((marker, plugins_sha, core_version, core_sha, wheel_sha256, pins)):
        return None
    if (
        repository != PLUGINS_REPOSITORY
        or environ.get("GITHUB_REF") != "refs/heads/main"
        or environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or environ.get("GITHUB_RUN_ATTEMPT") != "1"
        or not re.fullmatch(r"[a-f0-9]{40}", plugins_sha)
        or plugins_sha != environ.get("GITHUB_SHA")
        or not 0 < len(pins) <= 16 * 1024
        or not re.fullmatch(r"dep-[1-9][0-9]*-" + hashlib.sha256(pins).hexdigest(), marker)
        or not re.fullmatch(r"[a-f0-9]{40}", core_sha)
        or not re.fullmatch(r"[a-f0-9]{64}", wheel_sha256)
        or not STABLE_VERSION.fullmatch(core_version)
        or core_version != str(Version(core_version))
        or (version and version != core_version)
    ):
        raise ValueError("Recovery requires all exact source inputs on the first protected main dispatch")
    tag = f"v{core_version}"
    filename = f"heinzel-{core_version}-py3-none-any.whl"
    url = f"https://github.com/{CORE_REPOSITORY}/releases/download/{tag}/{filename}"
    if core_wheel and core_wheel != url:
        raise ValueError("Recovery SDK URL must match the exact official wheel")
    release = find_release(CORE_REPOSITORY, tag)
    wheels = [asset for asset in (release or {}).get("assets", []) if asset.get("name") == filename]
    if (
        not release
        or release.get("draft") is not False
        or len(wheels) != 1
        or wheels[0].get("digest") != f"sha256:{wheel_sha256}"
        or tag_revision(CORE_REPOSITORY, tag) != core_sha
    ):
        raise ValueError("Recovery SDK release, source or wheel digest differs from the requested identity")
    app_tag = f"app-v{core_version}"
    if find_release(repository, app_tag) or api(f"repos/{repository}/git/ref/tags/{app_tag}", missing=True):
        raise ValueError("The standard app identity already exists; recovery will not replace it")
    return {"version": core_version, "core_wheel": url}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-core", metavar="VERSION")
    if version := parser.parse_args().public_core:
        require_public_core(version, sys.stdin.buffer.read())
        print(f"PyPI serves the SDK {version} that the composed app contains")
        return
    repository = os.environ["GH_REPO"]
    version, core_wheel = os.environ.get("VERSION", ""), os.environ.get("CORE_URL", "")
    chosen = recovery_selection(repository, version, core_wheel, os.environ) or selected(
        repository, version, core_wheel
    )
    if chosen:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
            for key, value in chosen.items():
                output.write(f"{key}={value}\n")
        print(f"Standard app step: {chosen}")
    else:
        print("No missing published standard app composition")


if __name__ == "__main__":
    main()
