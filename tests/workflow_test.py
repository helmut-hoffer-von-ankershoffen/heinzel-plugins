"""Local release scripts must exist on fresh runners, and uploads precede immutable publication."""

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[1]


def missing_checkout(workflow):
    problems = []
    for name, job in workflow["jobs"].items():
        checked_out = False
        for step in job.get("steps", []):
            if step.get("uses", "").startswith("actions/checkout@"):
                checked_out = True
            if "scripts/" in step.get("run", "") and not checked_out:
                problems.append(name)
    return problems


def test_local_script_execution_requires_checkout_on_its_own_job():
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        assert missing_checkout(yaml.safe_load(path.read_text())) == [], path


def test_guard_reproduces_a_publish_runner_with_no_source_checkout():
    assert missing_checkout({"jobs": {"publish": {"steps": [{"run": "uv run scripts/publish.py"}]}}}) == ["publish"]


def latest_policy_violations(name, workflow):
    expected = "true" if name == "compose" else "false"
    return [
        job_name
        for job_name, job in workflow["jobs"].items()
        for step in job.get("steps", [])
        if ("publishing --tag" in step.get("run", "") or "scripts/publish.py --tag" in step.get("run", ""))
        and f"--make-latest {expected}" not in step["run"]
    ]


def test_only_the_serialized_standard_app_writer_can_designate_latest():
    for name in ("compose", "release", "tools-release"):
        workflow = yaml.safe_load((ROOT / ".github/workflows" / f"{name}.yml").read_text())
        assert latest_policy_violations(name, workflow) == []
        if name == "compose":
            assert workflow["concurrency"] == {
                "group": "standard-app-${{ github.repository }}",
                "cancel-in-progress": False,
            }


def test_latest_policy_check_rejects_a_plugin_writer_without_explicit_policy():
    workflow = {"jobs": {"publish": {"steps": [{"run": "python -m heinzel_plugin_tools.publishing --tag example"}]}}}
    assert latest_policy_violations("release", workflow) == ["publish"]


def test_auto_release_runs_only_trusted_code_for_main_and_proves_each_plugin():
    workflow = yaml.safe_load((ROOT / ".github/workflows/auto-release.yml").read_text())
    assert workflow[True]["push"] == {"branches": ["main"]}  # PyYAML reads the key `on` as True
    assert workflow[True]["workflow_run"]["branches"] == ["main"]
    job = workflow["jobs"]["release"]
    condition = " ".join(job["if"].split())
    for guard in (
        "github.event_name == 'push'",
        'contains(fromJSON(\'["success", "failure"]\'), github.event.workflow_run.conclusion)',
        "workflow_run.event == 'push'",
        "workflow_run.head_repository.full_name == github.repository",
        "workflow_run.head_sha == github.sha",
    ):
        assert guard in condition
    checkout = job["steps"][0]
    assert "actions/checkout" in checkout["uses"]
    assert "ref" not in checkout["with"]
    assert job["permissions"] == {"contents": "read", "pull-requests": "read", "actions": "write"}
    run = job["steps"][-1]["run"]
    assert 'test "$GREEN_SHA" = "$(git rev-parse HEAD)"' in run
    # a plugin that is not proven waits for main's CI; it is never released unproven
    assert 'proof=(pr "$GREEN_SHA" "$plugin")' in run and 'proof=(main "$CI_RUN" "$plugin")' in run
    assert run.index("release_proof.py") < run.index("gh workflow run")
    assert "continue" in run.split("release_proof.py")[1].split("gh workflow run")[0]


def test_a_proven_release_promotes_the_tested_bytes_and_otherwise_tests_again():
    auto = yaml.safe_load((ROOT / ".github/workflows/auto-release.yml").read_text())["jobs"]["release"]["steps"][-1]
    assert "tested=(-f tested_run=" in auto["run"] and '"${tested[@]}"' in auto["run"]
    workflow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    assert workflow[True]["workflow_dispatch"]["inputs"]["tested_run"]["type"] == "string"
    build = workflow["jobs"]["build"]
    assert build["permissions"]["pull-requests"] == "read" and build["permissions"]["actions"] == "read"
    steps = {step.get("id"): step for step in build["steps"]}
    promote = steps["promote"]
    assert promote["if"] == "inputs.tested_run != '' && inputs.resume_tag == ''"
    assert "CONFIDENTIAL_TERMS" not in promote["env"]
    run = promote["run"]
    # the run is proven again here, its artifact is compared by sha256 with a build of this commit, else fall back
    assert run.index("release_proof.py pr") < run.index("gh run download") < run.index("hz-plugin promote-release")
    assert 'test "$REF" = refs/heads/main' in run and '[[ "$TESTED_RUN" =~ ^[0-9]+$ ]]' in run
    assert '!= "proven run=$TESTED_RUN"' in run and 'echo "promoted=true"' in run and "rm -rf release-dist" in run
    for fallback in ("core", "verify"):
        assert steps[fallback]["if"] == "inputs.resume_tag == '' && steps.promote.outputs.promoted != 'true'"
    assert "steps.promote.outputs.tag" in build["outputs"]["tag"]
    ids = [step.get("id") for step in build["steps"]]
    attest = next(i for i, step in enumerate(build["steps"]) if "attest-build-provenance" in step.get("uses", ""))
    assert ids.index("promote") < ids.index("verify") < attest  # provenance covers the promoted bytes too
    assert workflow["jobs"]["publish"]["environment"] == "pypi"  # trusted publishing unchanged


def test_pull_request_ci_records_the_tree_that_release_on_merge_compares():
    plan = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]["plan"]["steps"]
    record = next(step for step in plan if step.get("name") == "Record the tested tree")
    assert record["run"] == "git rev-parse 'HEAD^{tree}' > tested-tree.txt"
    upload = next(step for step in plan if step.get("uses", "").startswith("actions/upload-artifact"))
    assert upload["with"]["name"] == "work-plan" and "tested-tree.txt" in upload["with"]["path"]
    assert "actions/checkout" in plan[0]["uses"] and "ref" not in plan[0]["with"]  # the merge commit CI tests


def test_auto_release_publishes_every_merged_bump_and_never_twice():
    """Owner 2026-11-22: CI publishes a plugin when its bump merges; no channel switch keeps it dark."""
    text = (ROOT / ".github/workflows/auto-release.yml").read_text()
    run = yaml.safe_load(text)["jobs"]["release"]["steps"][-1]["run"]
    assert "RELEASE_CHANNELS" not in text
    assert "plugin_versions.py unreleased --skip-published" in run
    assert "gh workflow run release.yml --ref main" in run and '-f expected_sha="$GREEN_SHA"' in run
    assert "release run is under way or done for this commit" in run  # the two triggers never dispatch twice
    release = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    assert release["run-name"] == "Release ${{ inputs.plugin }}"


def test_every_release_body_comes_from_the_changelog_notes():
    for name in ("compose", "release"):
        workflow = yaml.safe_load((ROOT / ".github/workflows" / f"{name}.yml").read_text())
        steps = [
            step["run"]
            for job in workflow["jobs"].values()
            for step in job.get("steps", [])
            if "publishing --tag" in step.get("run", "") or "scripts/publish.py --tag" in step.get("run", "")
        ]
        assert steps, name
        for run in steps:
            publications = [line for line in run.splitlines() if "--tag" in line]
            assert all('--notes-file "$RUNNER_TEMP/release-notes.md"' in line for line in publications), name
            notes = run.index("scripts/release_notes.py")
            assert notes < run.index("--tag") and '> "$RUNNER_TEMP/release-notes.md"' in run, name


def test_confidential_terms_are_scoped_to_real_gallery_and_policy_steps():
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    jobs = workflow["jobs"]
    real_steps = {
        ("policy", "make policies"),
        ("plugin", 'make check NAME="$PLUGIN" CORE="$CORE"'),
    }
    keys = {"CONFIDENTIAL_TERMS", "CONFIDENTIALITY_REQUIRED"}
    scoped = {}
    assert not keys.intersection(workflow.get("env", {}))
    for name, job in jobs.items():
        assert not keys.intersection(job.get("env", {}))
        for step in job.get("steps", []):
            env = step.get("env", {})
            if keys.intersection(env):
                scoped[name, step["run"]] = {key: env[key] for key in keys}
    assert set(scoped) == real_steps
    policy = scoped["policy", "make policies"]
    assert policy["CONFIDENTIAL_TERMS"] == "${{ secrets.CONFIDENTIAL_TERMS }}"
    assert "github.event.pull_request.head.repo.full_name == github.repository" in policy["CONFIDENTIALITY_REQUIRED"]
    assert "github.actor != 'dependabot[bot]'" in policy["CONFIDENTIALITY_REQUIRED"]
    assert all(env == policy for env in scoped.values())
    gallery = jobs["gallery"]
    assert all(not keys.intersection(step.get("env", {})) for step in gallery["steps"])
    assert any(step.get("run") == 'make screenshots-render-check NAME="$PLUGIN"' for step in gallery["steps"])
    assert "coverage-floor" in jobs["ok"]["needs"]
    assert "gate-guard" in jobs["ok"]["needs"]
    assert "sonar-ratings" in jobs["ok"]["needs"]


def test_fresh_plugin_publication_requires_an_isolated_private_gallery_job_at_its_exact_sha():
    workflow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    jobs = workflow["jobs"]
    keys = {"CONFIDENTIAL_TERMS", "CONFIDENTIAL_TERMS_FILE"}
    assert not keys.intersection(workflow.get("env", {}))
    scoped = []
    for name, job in jobs.items():
        assert not keys.intersection(job.get("env", {}))
        for step in job.get("steps", []):
            if keys.intersection(step.get("env", {})):
                scoped.append((name, step))
    [(name, scan)] = scoped
    assert (name, scan["id"]) == ("private-gallery", "scan")
    assert scan["env"]["CONFIDENTIAL_TERMS"] == "${{ secrets.CONFIDENTIAL_TERMS }}"
    assert scan["env"]["CONFIDENTIALITY_REQUIRED"] == "true"
    assert jobs[name]["if"] == "inputs.publish && inputs.resume_tag == '' && github.ref == 'refs/heads/main'"
    assert jobs[name]["permissions"] == {"contents": "read"}
    assert jobs[name]["outputs"] == {"source": "${{ steps.scan.outputs.source }}"}
    assert jobs[name]["steps"][-2]["run"] == "uv sync --frozen --no-build --no-install-project --group tooling"
    assert jobs[name]["steps"][-1] == scan
    assert ".venv/bin/python - <<" in scan["run"]
    for job in ("private-gallery", "build"):
        checkout = jobs[job]["steps"][0]
        assert checkout["uses"].startswith("actions/checkout@")
        assert checkout["with"] == {"ref": "${{ github.sha }}", "persist-credentials": False}
    assert jobs["build"]["needs"] == "private-gallery"
    assert " ".join(jobs["build"]["if"].split()) == (
        "${{ !cancelled() && (!inputs.publish || github.ref == 'refs/heads/main') && ( "
        "(inputs.publish && inputs.resume_tag == '' && needs.private-gallery.result == 'success' && "
        "needs.private-gallery.outputs.source == github.sha) || "
        "((!inputs.publish || inputs.resume_tag != '') && needs.private-gallery.result == 'skipped') ) }}"
    )
    verify = next(step for step in jobs["build"]["steps"] if step.get("id") == "verify")
    assert verify["env"]["CONFIDENTIALITY_REQUIRED"] == "false"
    assert 'hz-plugin verify-release "$PLUGIN" --core "$CORE" --output release-dist' in verify["run"]
    assert jobs["publish"]["needs"] == jobs["github-publish"]["needs"] == "build"


@pytest.mark.parametrize("drift", ["none", "sha", "tag"])
def test_automatic_release_guards_execute_against_checkout_and_build(drift):
    import os
    import subprocess

    workflow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    steps = workflow["jobs"]["build"]["steps"]
    guards = [step["run"] for step in steps if "automatic" in step.get("name", "").lower()]
    sha = subprocess.check_output(["/usr/bin/git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    selected = "heinzel-clock/v1.0"
    env = dict(
        os.environ,
        EXPECTED=sha,
        GITHUB_SHA=sha,
        GITHUB_REF="refs/heads/main",
        PLUGIN="heinzel-clock",
        RESUME="",
        TAG=selected,
    )
    if drift == "sha":
        env["EXPECTED"] = "0" * 40
    source = subprocess.run(["/bin/bash", "-ec", guards[0]], cwd=ROOT, env=env)  # noqa: S603 - exercise the repository workflow with synthetic inputs
    env.update(REVISION=sha, SELECTED=selected)
    if drift == "tag":
        env["TAG"] = "heinzel-clock/v1.1"
    version = subprocess.run(["/bin/bash", "-ec", guards[1]], cwd=ROOT, env=env)  # noqa: S603 - exercise the repository workflow with synthetic inputs
    assert (source.returncode == 0) == (drift != "sha")
    assert (version.returncode == 0) == (drift == "none")
    for job in ("publish", "github-publish"):
        assert workflow["jobs"][job]["concurrency"]["group"] == "plugin-publication-${{ needs.build.outputs.tag }}"


@pytest.mark.parametrize(
    ("selected", "result", "passes"),
    [
        ("True", "success", True),
        ("True", "skipped", False),
        ("True", "failure", False),
        ("True", "cancelled", False),
        ("False", "skipped", True),
        ("False", "success", True),
        ("False", "failure", False),
        ("", "success", False),
        ("true", "success", False),
    ],
)
def test_ci_ok_requires_executed_rendering_for_selected_plugins(selected, result, passes):
    import os
    import subprocess

    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    assert "gallery" in jobs["ok"]["needs"]
    assert jobs["gallery"]["if"] == "needs.plan.outputs.selected == 'True'"
    step = next(step for step in jobs["gallery"]["steps"] if "render-check" in step.get("run", ""))
    assert "if" not in step  # A selected project with no plan must fail, not skip its execution.
    assert step["env"] == {"PLUGIN": "${{ matrix.name }}"}
    assert jobs["gallery"]["permissions"] == {"contents": "read"}
    assert not any("upload-artifact" in step.get("uses", "") for step in jobs["gallery"]["steps"])
    env = dict(
        os.environ,
        EVENT="pull_request",
        POLICY="success",
        PLAN="success",
        PLUGIN="success",
        COVERAGE="success",
        FLOOR="success",
        SCREENSHOTS="success",
        SONAR="success",
        GUARD="success",
        GALLERY=result,
        GALLERY_SELECTED=selected,
    )
    completed = subprocess.run(  # noqa: S603 -- execute the actual aggregate with synthetic statuses only
        ["/bin/bash", "-e", "-c", jobs["ok"]["steps"][0]["run"]],
        env=env,
        capture_output=True,
    )
    assert (completed.returncode == 0) is passes
