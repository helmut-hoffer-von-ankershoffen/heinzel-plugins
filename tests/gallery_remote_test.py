"""An author without Docker captures on GitHub: the change travels as a file, the pictures come back into the index."""

import json
import os
import re
import runpy
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.integration

ROOT = Path(__file__).parents[1]
REMOTE = runpy.run_path(str(ROOT / "scripts/gallery_remote.py"))
PLUGIN = "heinzel-clock"
PICTURE = f"plugins/{PLUGIN}/docs/assets/screenshots/today.txt"


def git(cwd, *arguments):
    return subprocess.run(  # noqa: S603  # fixed git arguments in a temporary repository
        ("git", *arguments),  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


@pytest.fixture
def clone(tmp_path, monkeypatch):
    """A clone of a small collection, and a `gh` that captures like the workflow does."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    (tmp_path / "gitconfig").write_text("[user]\nname = Ada\nemail = ada@example.com\n[init]\ndefaultBranch = main\n")
    work, server = tmp_path / "work", tmp_path / "server.git"
    git(tmp_path, "init", "-q", "--bare", str(server))
    git(tmp_path, "init", "-q", str(work))
    for path, text in {
        ".github/workflows/ci.yml": "",
        f"plugins/{PLUGIN}/view.js": "old\n",
        f"plugins/{PLUGIN}/docs/screenshot-definition.json": "{}",
        PICTURE: "picture of old\n",
        f"plugins/{PLUGIN}/README.md": "about\n\n\n\n\ngallery of old\n",
        "plugins/heinzel-other/view.js": "other\n",
    }.items():
        (work / path).parent.mkdir(parents=True, exist_ok=True)
        (work / path).write_text(text)
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "first")
    git(work, "remote", "add", "origin", str(server))
    git(work, "push", "-q", "origin", "main")
    git(work, "fetch", "-q", "origin")
    binary = tmp_path / "bin"
    binary.mkdir()
    (binary / "gh").write_text(
        f"""#!/bin/bash
set -e
echo "$*" >> {tmp_path}/calls
case "$2" in
  run) rm -rf {tmp_path}/runner; git clone -q --branch "$5" {server} {tmp_path}/runner; cd {tmp_path}/runner
       git apply --index "--include=plugins/{PLUGIN}/*" {REMOTE["CHANGE"]}; before=$(git write-tree)
       echo "picture of $(cat plugins/{PLUGIN}/view.js)" > {PICTURE}
       sed -i.bak 's/of old/of new/' plugins/{PLUGIN}/README.md
       rm plugins/{PLUGIN}/README.md.bak; git add -A plugins/{PLUGIN}
       git diff --cached --binary "$before" > {tmp_path}/pictures.patch ;;
  list) echo '[{{"databaseId": 7, "url": "https://example.com/7"}}]' ;;
  watch) exit "${{WATCH:-0}}" ;;
  download) cp {tmp_path}/pictures.patch "$7/{PLUGIN}.patch" ;;
esac
"""
    )
    (binary / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{binary}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.chdir(work)
    return work


def test_the_pictures_of_an_uncommitted_change_come_back_and_the_branch_goes(clone, tmp_path):
    (clone / f"plugins/{PLUGIN}/view.js").write_text("new\n")
    (clone / f"plugins/{PLUGIN}/extra.js").write_text("untracked\n")
    (clone / f"plugins/{PLUGIN}/README.md").write_text("about it\n\n\n\n\ngallery of old\n")
    (clone / "plugins/heinzel-other/view.js").write_text("not part of it\n")
    assert REMOTE["main"]([PLUGIN]) == 0
    assert (clone / PICTURE).read_text() == "picture of new\n"
    assert (clone / f"plugins/{PLUGIN}/README.md").read_text() == "about it\n\n\n\n\ngallery of new\n"
    assert (tmp_path / "runner" / f"plugins/{PLUGIN}/extra.js").read_text() == "untracked\n"
    assert (tmp_path / "runner" / "plugins/heinzel-other/view.js").read_text() == "other\n"
    assert git(clone, "ls-remote", "--heads", "origin").split()[1::2] == ["refs/heads/main"]
    assert len(git(clone, "worktree", "list").splitlines()) == 1
    assert git(clone, "log", "--oneline").count("\n") == 1  # nothing was committed on the author's branch


def test_a_second_capture_replaces_the_pictures_of_the_first(clone):
    for view in ("new", "newer"):
        (clone / f"plugins/{PLUGIN}/view.js").write_text(f"{view}\n")
        assert REMOTE["main"]([PLUGIN]) == 0
        assert (clone / PICTURE).read_text() == f"picture of {view}\n"
    assert git(clone, "diff", "--name-only", "--diff-filter=U") == ""


def test_the_scratch_branch_can_start_at_a_change_of_the_capture_itself(clone, tmp_path, monkeypatch):
    git(clone, "switch", "-q", "-c", "tooling")
    (clone / "tool.txt").write_text("new capture\n")
    git(clone, "add", "tool.txt")
    git(clone, "commit", "-q", "-m", "tooling")
    (clone / f"plugins/{PLUGIN}/view.js").write_text("new\n")
    monkeypatch.setenv("PLUGIN_BASE", "tooling")
    assert REMOTE["main"]([PLUGIN]) == 0
    assert (tmp_path / "runner/tool.txt").read_text() == "new capture\n"


def test_a_failed_capture_leaves_no_branch_and_no_picture(clone, monkeypatch):
    monkeypatch.setenv("WATCH", "1")
    (clone / f"plugins/{PLUGIN}/view.js").write_text("new\n")
    with pytest.raises(SystemExit, match="gh run watch"):
        REMOTE["main"]([PLUGIN])
    assert (clone / PICTURE).read_text() == "picture of old\n"
    assert git(clone, "ls-remote", "--heads", "origin").split()[1::2] == ["refs/heads/main"]


def test_nothing_changed_starts_nothing(clone, tmp_path, capsys):
    assert REMOTE["main"](["clock"]) == 0
    assert "nothing to capture" in capsys.readouterr().out
    assert not (tmp_path / "calls").exists()


@pytest.mark.parametrize("arguments", [[], ["../x"], ["heinzel-other"], ["a", "b"]])
def test_a_wrong_name_is_refused(clone, arguments):
    assert REMOTE["main"](arguments) == 2


def test_only_the_whitespace_hooks_leave_the_patch_alone():
    hooks = [
        hook
        for repo in yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text())["repos"]
        for hook in repo["hooks"]
        if re.search(hook.get("exclude", "$^"), REMOTE["CHANGE"])
    ]
    assert [hook["id"] for hook in hooks] == ["end-of-file-fixer", "trailing-whitespace"]
    assert all(hook["exclude"] == f"^{re.escape(REMOTE['CHANGE'])}$".replace("\\-", "-") for hook in hooks)


def test_the_workflow_reads_the_same_file(clone):
    workflow = (ROOT / ".github/workflows/gallery-refresh.yml").read_text()
    plan = runpy.run_path(str(ROOT / "scripts/gallery_refresh.py"))
    assert REMOTE["CHANGE"] == plan["CHANGE"]
    assert f"change={REMOTE['CHANGE']} " in workflow
    assert json.dumps(REMOTE["WORKFLOW"]) == '"gallery-refresh.yml"'
