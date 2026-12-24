"""Plan and check the gallery recapture that follows a Core release (gallery-refresh.yml).

    gallery_refresh.py plan             write version, core_wheel, matrix, publish and automerge to GITHUB_OUTPUT
    gallery_refresh.py paths PLUGIN     refuse a staged recapture that changes anything outside its gallery

For authors without Docker, `make screenshots-remote NAME=<plugin>` (scripts/gallery_remote.py) pushes a scratch branch
that carries the unfinished change as the file CHANGE. A plan on such a branch selects exactly the plugin it names,
opens nothing, and the job applies the change before it captures.

PR galleries are compared against the Core recorded in each plugin's capture.json (`recorded_core`), so a Core
release never turns an unrelated plugin PR red. This workflow carries the drift instead: one recapture PR per plugin
whose recorded Core differs from the released one. Variable GALLERY_REFRESH: off (nothing), pr (open, never merge;
the default), merge (also arm auto-merge for a gallery-only change).
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from packaging.version import Version

from heinzel_plugin_tools.cli import projects, supports_core

sys.path.insert(0, str(Path(__file__).parent))
from next_app import CORE_REPOSITORY, STABLE_VERSION, newest_final_core  # noqa: E402

MODES = {"off", "pr", "merge"}
GALLERY = "docs/assets/screenshots"
CHANGE = ".github/gallery-change.patch"
NOTHING = {
    "version": "",
    "core_wheel": "",
    "matrix": json.dumps({"name": []}),
    "publish": "false",
    "automerge": "false",
}


def wheel_url(version: str) -> str:
    """The immutable GitHub release asset; the same bytes PyPI serves for this version."""
    return f"https://github.com/{CORE_REPOSITORY}/releases/download/v{version}/heinzel-{version}-py3-none-any.whl"


def stale(root: Path, version: str, wanted: set[str] | None = None) -> list[str]:
    """Plugins whose committed gallery was captured with another Core that they still support."""
    names = []
    for project in projects(root):
        if wanted is not None and project.name not in wanted and project.name.removeprefix("heinzel-") not in wanted:
            continue
        manifest = project.directory / GALLERY / "capture.json"
        if not manifest.is_file() or not supports_core(project, version):
            continue
        if json.loads(manifest.read_text()).get("core_version") != version:
            names.append(project.name)
    return names


def unfinished(root: Path, event: str, requested: str, wanted: set[str]) -> dict[str, str]:
    """The plan on a scratch branch: capture the one named plugin, open nothing."""
    known = {project.name for project in projects(root)}
    if event != "workflow_dispatch" or requested != "check" or len(wanted) != 1 or not wanted <= known:
        raise ValueError(f"{CHANGE} belongs to one plugin's capture: dispatch with its full name and mode check")
    # No Core named: the one in the plugin's lock, as with `make screenshots` at the author's desk.
    return NOTHING | {"matrix": json.dumps({"name": sorted(wanted)})}


def plan(root: Path, environ: dict[str, str]) -> dict[str, str]:
    mode = (environ.get("GALLERY_REFRESH") or "pr").strip()
    if mode not in MODES:
        raise ValueError(f"GALLERY_REFRESH must be one of off, pr, merge, not {mode!r}")
    event = environ.get("GITHUB_EVENT_NAME", "")
    requested = (environ.get("REQUESTED_MODE") or "pr").strip()
    if requested not in {"check", "pr"}:
        raise ValueError(f"mode must be check or pr, not {requested!r}")
    wanted = {item.strip() for item in (environ.get("PLUGINS") or "all").split(",") if item.strip()}
    if (root / CHANGE).is_file():
        return unfinished(root, event, requested, wanted)
    version = (environ.get("CORE_VERSION") or "").strip() or newest_final_core()
    if version is None:
        return NOTHING
    if not STABLE_VERSION.fullmatch(version) or str(Version(version)) != version:
        raise ValueError(f"Core version must be a canonical final release, not {version!r}")
    names = [] if mode == "off" else stale(root, version, None if wanted in ({"all"}, set()) else wanted)
    publish = mode != "off" and event != "schedule" and requested == "pr" and bool(names)
    return {
        "version": version,
        "core_wheel": wheel_url(version),
        "matrix": json.dumps({"name": names}),
        "publish": str(publish).lower(),
        "automerge": str(publish and mode == "merge").lower(),
    }


def outside(plugin: str, changed: list[str]) -> list[str]:
    """Changed paths a gallery recapture may not touch; auto-merge and the PR itself need this to be empty."""
    prefix = f"plugins/{plugin}/{GALLERY}/"
    return [path for path in changed if not path.startswith(prefix)]


def main(argv: list[str]) -> int:
    if argv[:1] == ["plan"]:
        result = plan(Path.cwd(), dict(os.environ))
        with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
            output.writelines(f"{key}={value}\n" for key, value in result.items())
        print(f"Gallery refresh: {result}")
        return 0
    if len(argv) == 2 and argv[0] == "paths":
        changed = subprocess.run(
            ["git", "diff", "--cached", "--name-only"], check=True, capture_output=True, text=True
        ).stdout.split()
        if bad := outside(argv[1], changed):
            print("A gallery recapture changed files outside its gallery: " + ", ".join(bad), file=sys.stderr)
            return 1
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
