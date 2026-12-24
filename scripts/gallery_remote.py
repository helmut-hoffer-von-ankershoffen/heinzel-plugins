"""Capture a plugin's gallery on GitHub's Linux, for a Mac on which Docker does not run.

    make screenshots-remote NAME=heinzel-sm

The change of that plugin (committed or not) travels as a patch file on a scratch branch `capture/...`, so nothing with
an outdated gallery is ever committed. gallery-refresh.yml applies it, captures in the same pinned container as always,
and returns the pictures as a patch, which lands in the index here. The scratch branch is deleted afterwards. It needs
`gh` with write access to the repository. `BASE=<ref>` starts the scratch branch elsewhere than at main, for a change of
the capture itself. The patch becomes visible to everybody who can read the repository: the confidentiality hooks check
it like any commit.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CHANGE = ".github/gallery-change.patch"
WORKFLOW = "gallery-refresh.yml"
FIND_SECONDS = 120


def run(*command: str, cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    done = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, check=False)
    if done.returncode:
        raise SystemExit(f"{' '.join(command[:4])} failed ({done.returncode}):\n{(done.stderr or done.stdout)[-1500:]}")
    return done.stdout


def named(root: Path, wanted: str) -> str | None:
    """The plugin with a gallery that `wanted` names, as its folder is called; the argument itself is never a path."""
    galleries = (path.parents[1].name for path in root.glob("plugins/*/docs/screenshot-definition.json"))
    return next((name for name in galleries if wanted in {name, name.removeprefix("heinzel-")}), None)


def start(root: Path) -> str:
    return run("git", "merge-base", "HEAD", os.environ.get("PLUGIN_BASE") or "origin/main", cwd=root).strip()


def change_of(root: Path, plugin: str) -> str:
    """Everything that differs from main in the plugin's folder, untracked files included, without its old pictures."""
    with tempfile.TemporaryDirectory() as scratch:
        env = os.environ | {"GIT_INDEX_FILE": str(Path(scratch) / "index")}
        run("git", "read-tree", "HEAD", cwd=root, env=env)
        run("git", "add", "-A", f"plugins/{plugin}", cwd=root, env=env)
        base = start(root)
        pictures = f":(exclude)plugins/{plugin}/docs/assets/screenshots"
        return run("git", "diff", "--cached", "--binary", base, "--", f"plugins/{plugin}", pictures, cwd=root, env=env)


def push_change(root: Path, plugin: str, patch: str, branch: str) -> None:
    """One commit on the merge base that holds only the patch file; the usual hooks look at it."""
    base = start(root)
    with tempfile.TemporaryDirectory() as scratch:
        tree = Path(scratch) / "tree"
        run("git", "worktree", "add", "-q", "--detach", str(tree), base, cwd=root)
        try:
            (tree / CHANGE).write_text(patch)
            run("git", "add", CHANGE, cwd=tree)
            run("git", "commit", "-q", "-m", f"chore(gallery): capture an unfinished change of {plugin}", cwd=tree)
            run("git", "push", "-q", "origin", f"HEAD:refs/heads/{branch}", cwd=tree)
        finally:
            run("git", "worktree", "remove", "--force", str(tree), cwd=root)


def capture(root: Path, plugin: str, branch: str) -> str:
    """Start the workflow on the scratch branch, wait for it, and return the patch with the pictures."""
    run("gh", "workflow", "run", WORKFLOW, "--ref", branch, "-f", f"plugins={plugin}", "-f", "mode=check", cwd=root)
    deadline = time.monotonic() + FIND_SECONDS
    listing = ("gh", "run", "list", "--workflow", WORKFLOW, "--branch", branch, "--json", "databaseId,url")
    while not (runs := json.loads(run(*listing, cwd=root))):
        if time.monotonic() > deadline:
            raise SystemExit(f"GitHub started no run for {branch}")
        time.sleep(3)
    number = str(runs[0]["databaseId"])
    print(f"Capturing: {runs[0]['url']}", flush=True)
    run("gh", "run", "watch", number, "--exit-status", "--interval", "15", cwd=root)
    with tempfile.TemporaryDirectory() as scratch:
        run("gh", "run", "download", number, "--name", f"recapture-{plugin}", "--dir", scratch, cwd=root)
        return (Path(scratch) / f"{plugin}.patch").read_text()


def old_pictures(root: Path, plugin: str) -> None:
    """Main's pictures again: the answer was made on top of them, not on top of those of an earlier capture here."""
    folder = f"plugins/{plugin}/docs/assets/screenshots"
    run("git", "rm", "-r", "-q", "-f", "--ignore-unmatch", "--", folder, cwd=root)
    base = start(root)
    if run("git", "ls-tree", base, "--", folder, cwd=root):
        run("git", "checkout", "-q", base, "--", folder, cwd=root)


def main(argv: list[str]) -> int:
    root = Path.cwd()
    plugin = named(root, argv[0]) if len(argv) == 1 else None
    if plugin is None:
        print(__doc__, file=sys.stderr)
        return 2
    patch = change_of(root, plugin)
    if not patch:
        print(f"{plugin}: nothing differs from main, nothing to capture")
        return 0
    branch = f"capture/{plugin}-{int(time.time())}"
    push_change(root, plugin, patch, branch)
    try:
        pictures = capture(root, plugin, branch)
    finally:
        run("git", "push", "-q", "origin", "--delete", branch, cwd=root)
    with tempfile.NamedTemporaryFile("w", suffix=".patch") as file:
        file.write(pictures)
        file.flush()
        # The pictures come with the README block and catalog data, in files the author may have changed and not staged.
        run("git", "add", "-A", f"plugins/{plugin}", cwd=root)
        old_pictures(root, plugin)
        run("git", "apply", "--index", "--3way", file.name, cwd=root)
    print(run("git", "diff", "--cached", "--stat", "--", f"plugins/{plugin}/docs", cwd=root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
