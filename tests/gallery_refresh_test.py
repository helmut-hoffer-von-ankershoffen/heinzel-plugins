"""A Core release opens recapture PRs for the galleries it changes; PR gates stay on the recorded Core."""

import json
import runpy
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[1]
REFRESH = runpy.run_path(str(ROOT / "scripts/gallery_refresh.py"))


def plugin(root, name, recorded, requires="heinzel>=0.9.1,<0.10"):
    directory = root / "plugins" / name
    (directory / "docs/assets/screenshots").mkdir(parents=True)
    (directory / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "1.0.0"\ndependencies = ["{requires}"]\n'
        f'[project.entry-points."heinzel.modules"]\nx = "{name.replace("-", "_")}"\n'
    )
    if recorded:
        (directory / "docs/assets/screenshots/capture.json").write_text(json.dumps({"core_version": recorded}))


@pytest.fixture
def collection(tmp_path):
    plugin(tmp_path, "heinzel-clock", "0.9.58")
    plugin(tmp_path, "heinzel-weather", "0.9.59")  # already current
    plugin(tmp_path, "heinzel-zoom", "0.9.58", requires="heinzel>=0.9.1,<0.9.59")  # does not allow the new Core
    plugin(tmp_path, "heinzel-slack", None)  # no gallery
    plugin(tmp_path, "heinzel-issues", "0.9.56")
    return tmp_path


def run_plan(root, **environ):
    return REFRESH["plan"](root, {"CORE_VERSION": "0.9.59", "GITHUB_EVENT_NAME": "repository_dispatch"} | environ)


def test_a_core_release_selects_every_plugin_whose_recorded_core_differs(collection):
    result = run_plan(collection)
    assert json.loads(result["matrix"]) == {"name": ["heinzel-clock", "heinzel-issues"]}
    assert result["core_wheel"] == (
        "https://github.com/helmut-hoffer-von-ankershoffen/heinzel/releases/download/v0.9.59/heinzel-0.9.59-py3-none-any.whl"
    )
    assert (result["publish"], result["automerge"]) == ("true", "false")  # default pr: open, never merge


@pytest.mark.parametrize(
    ("environ", "publish", "automerge", "names"),
    [
        ({"GALLERY_REFRESH": "off"}, "false", "false", []),
        ({"GALLERY_REFRESH": "merge"}, "true", "true", ["heinzel-clock", "heinzel-issues"]),
        ({"GITHUB_EVENT_NAME": "schedule"}, "false", "false", ["heinzel-clock", "heinzel-issues"]),
        ({"REQUESTED_MODE": "check"}, "false", "false", ["heinzel-clock", "heinzel-issues"]),
        ({"PLUGINS": "clock, heinzel-weather"}, "true", "false", ["heinzel-clock"]),
    ],
)
def test_the_variable_and_inputs_decide_what_is_opened_and_merged(collection, environ, publish, automerge, names):
    result = run_plan(collection, **environ)
    assert (result["publish"], result["automerge"]) == (publish, automerge)
    assert json.loads(result["matrix"])["name"] == names


def test_nothing_to_recapture_opens_nothing(collection):
    result = run_plan(collection, PLUGINS="weather", GALLERY_REFRESH="merge")
    assert (result["publish"], result["automerge"], json.loads(result["matrix"])) == ("false", "false", {"name": []})


@pytest.mark.parametrize(
    ("environ", "match"),
    [
        ({"GALLERY_REFRESH": "yes"}, "off, pr, merge"),
        ({"REQUESTED_MODE": "merge"}, "check or pr"),
        ({"CORE_VERSION": "0.9.59rc1"}, "canonical final"),
        ({"CORE_VERSION": "0.9.059"}, "canonical final"),
    ],
)
def test_invalid_controls_are_refused(collection, environ, match):
    with pytest.raises(ValueError, match=match):
        run_plan(collection, **environ)


def test_without_a_version_the_newest_final_core_release_is_used(collection, monkeypatch):
    monkeypatch.setitem(REFRESH["plan"].__globals__, "newest_final_core", lambda: "0.9.59")
    assert json.loads(run_plan(collection, CORE_VERSION="")["matrix"])["name"] == ["heinzel-clock", "heinzel-issues"]
    monkeypatch.setitem(REFRESH["plan"].__globals__, "newest_final_core", lambda: None)
    assert run_plan(collection, CORE_VERSION="")["publish"] == "false"


def test_a_recapture_may_change_only_its_own_gallery():
    outside = REFRESH["outside"]
    gallery = "plugins/heinzel-clock/docs/assets/screenshots/"
    assert outside("heinzel-clock", [gallery + "capture.json", gallery + "a.png"]) == []
    assert outside("heinzel-clock", [gallery + "a.png", "plugins/heinzel-clock/pyproject.toml"]) == [
        "plugins/heinzel-clock/pyproject.toml"
    ]
    assert outside("heinzel-clock", ["plugins/heinzel-zoom/docs/assets/screenshots/a.png"])


def test_the_workflow_opens_one_pr_per_plugin_with_only_the_scan_terms_in_the_capture():
    workflow = yaml.safe_load((ROOT / ".github/workflows/gallery-refresh.yml").read_text())
    triggers = workflow[True]
    assert triggers["repository_dispatch"]["types"] == ["core-released"]
    assert {"core_version", "plugins", "mode"} <= set(triggers["workflow_dispatch"]["inputs"])
    assert "schedule" in triggers and workflow["permissions"] == {}
    jobs = workflow["jobs"]
    plan_env = next(step["env"] for step in jobs["plan"]["steps"] if "gallery_refresh.py plan" in step.get("run", ""))
    assert plan_env["GALLERY_REFRESH"] == "${{ vars.GALLERY_REFRESH || 'pr' }}"
    capture = jobs["recapture"]
    assert capture["permissions"] == {"contents": "read"}
    # The private scan needs the confidential terms; no other secret, and no other step, gets one.
    assert json.dumps(capture).count("secrets.") == 1
    [scan] = [step for step in capture["steps"] if "secrets." in json.dumps(step)]
    assert scan["env"]["CONFIDENTIAL_TERMS"] == "${{ secrets.CONFIDENTIAL_TERMS }}"
    assert "CONFIDENTIALITY_REQUIRED" not in scan["env"]  # the scan stays required
    assert 'make screenshots NAME="$PLUGIN"' in scan["run"]
    run = "\n".join(step.get("run", "") for step in capture["steps"])
    assert 'make screenshots NAME="$PLUGIN" CORE="$CORE_WHEEL"' in run
    propose = jobs["propose"]
    assert propose["if"] == "needs.plan.outputs.publish == 'true'"
    assert propose["permissions"] == {"contents": "write", "pull-requests": "write"}
    script = "\n".join(step.get("run", "") for step in propose["steps"])
    assert "gallery_refresh.py paths" in script and "gh pr create" in script
    assert 'if [ "$AUTOMERGE" = true ]' in script and "gh pr merge" in script
    assert "--force" not in script
    expression = "${{ secrets.GALLERY_REFRESH_TOKEN || github.token }}"
    assert propose["steps"][0]["with"] == {"persist-credentials": False}  # no token left in .git for artifacts
    assert 'git push "$remote"' in script and "x-access-token:$GH_TOKEN" in script
    assert (
        next(step for step in propose["steps"] if "gh pr create" in step.get("run", ""))["env"]["GH_TOKEN"]
        == expression
    )


def test_the_pr_gallery_job_no_longer_claims_the_newest_core():
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "Core recorded in its capture.json" in ci


def test_the_script_runs_as_a_file(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["gallery_refresh.py"])
    assert REFRESH["main"]([]) == 2


def unfinished(collection, **environ):
    (collection / ".github").mkdir()
    (collection / REFRESH["CHANGE"]).write_text("diff")
    inputs = {"GITHUB_EVENT_NAME": "workflow_dispatch", "REQUESTED_MODE": "check", "PLUGINS": "heinzel-weather"}
    return run_plan(collection, **(inputs | environ))


def test_an_unfinished_change_captures_its_plugin_although_the_core_is_current_and_opens_nothing(collection):
    result = unfinished(collection)
    assert json.loads(result["matrix"]) == {"name": ["heinzel-weather"]}
    assert (result["publish"], result["automerge"]) == ("false", "false")
    assert result["core_wheel"] == ""  # the Core of the plugin's lock, as at the author's desk


@pytest.mark.parametrize(
    "environ",
    [
        {"REQUESTED_MODE": "pr"},
        {"PLUGINS": "all"},
        {"PLUGINS": "heinzel-weather, heinzel-clock"},
        {"PLUGINS": "heinzel-unknown"},
        {"GITHUB_EVENT_NAME": "schedule"},
        {"GITHUB_EVENT_NAME": "repository_dispatch"},
    ],
)
def test_an_unfinished_change_is_captured_only_alone_and_never_proposed(collection, environ):
    with pytest.raises(ValueError, match="belongs to one plugin's capture"):
        unfinished(collection, **environ)
