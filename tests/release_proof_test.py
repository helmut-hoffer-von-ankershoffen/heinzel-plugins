"""A plugin releases on merge only with the pull request's own proof, and a shared-tooling failure cannot block it."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("release_proof", ROOT / "scripts/release_proof.py")
proof = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(proof)

REPO = "owner/plugins"
SHA = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40


def jobs(**results):
    names = {
        "policy": "policy",
        "plan": "plan",
        "plugin": "plugin (heinzel-sm, plugins/heinzel-sm)",
        "gallery": "Screenshot gallery rendering (heinzel-sm, plugins/heinzel-sm)",
        "coverage": "Tooling coverage",
    }
    base = dict.fromkeys(names, "success") | results
    return [{"name": names[key], "conclusion": value} for key, value in base.items()]


def pull(**changes):
    row = {
        "merged_at": "2026-12-12T00:00:00Z",
        "merge_commit_sha": SHA,
        "base": {"ref": "main"},
        "number": 5,
        "head": {"sha": HEAD, "ref": "feature", "repo": {"full_name": REPO}},
    }
    return row | changes


def run(**changes):
    row = {
        "id": 7,
        "path": proof.CI_PATH,
        "event": "pull_request",
        "head_branch": "feature",
        "status": "completed",
        "head_sha": HEAD,
        "head_repository": {"full_name": REPO},
        "created_at": "2026-12-12T00:00:00Z",
        "run_attempt": 1,
    }
    return row | changes


def answers(pulls=None, runs=None, job_rows=None, siblings=None):
    def api(path):
        if path.endswith("/pulls"):
            return [pull()] if pulls is None else pulls
        if "/pulls?" in path:
            assert "head=owner:feature" in path
            return [pull()] if siblings is None else siblings
        if "/runs?" in path:
            return {"workflow_runs": [run()] if runs is None else runs}
        return {"jobs": jobs() if job_rows is None else job_rows}

    return api


def tree_download(tree):
    def download(run_id, directory):
        if tree is None:
            raise subprocess.CalledProcessError(1, "gh")
        (directory / proof.TREE_FILE).write_text(tree + "\n")

    return download


def prove(api, tree=TREE, plugin="heinzel-sm"):
    reason, run_id = proof.prove_pull_request(REPO, SHA, plugin, TREE, api, tree_download(tree))
    assert (reason is None) == (run_id is not None)  # a run is named only when it proves the commit
    return reason


def test_the_squash_of_a_green_up_to_date_pull_request_is_proven_and_names_its_run():
    assert proof.prove_pull_request(REPO, SHA, "heinzel-sm", TREE, answers(), tree_download(TREE)) == (None, 7)


@pytest.mark.parametrize(
    ("api", "tree", "reason"),
    [
        (answers(pulls=[]), TREE, "exactly one pull request"),
        (answers(pulls=[pull(merge_commit_sha="d" * 40)]), TREE, "exactly one pull request"),
        (answers(pulls=[pull(base={"ref": "other"})]), TREE, "exactly one pull request"),
        (
            answers(pulls=[pull(head={"sha": HEAD, "ref": "feature", "repo": {"full_name": "fork/plugins"}})]),
            TREE,
            "fork",
        ),
        (answers(pulls=[pull(head={"sha": HEAD, "ref": "feature", "repo": None})]), TREE, "fork"),
        (answers(siblings=[pull(), pull(number=6, base={"ref": "other"})]), TREE, "another pull request"),
        (answers(runs=[run(head_branch="other")]), TREE, "no finished CI run"),
        (answers(runs=[run(event="push")]), TREE, "no finished CI run"),
        (answers(runs=[]), TREE, "no finished CI run"),
        (answers(runs=[run(path=".github/workflows/other.yml")]), TREE, "no finished CI run"),
        (answers(runs=[run(status="in_progress")]), TREE, "no finished CI run"),
        (answers(runs=[run(head_repository={"full_name": "fork/plugins"})]), TREE, "no finished CI run"),
        (answers(), "d" * 40, "different tree"),
        (answers(), None, "different tree"),
        (answers(job_rows=jobs(plugin="failure")), TREE, "plugin for heinzel-sm ended with ['failure']"),
        (answers(job_rows=jobs(gallery="skipped")), TREE, "Screenshot gallery rendering"),
        (answers(job_rows=jobs(policy="failure")), TREE, "job policy ended with failure"),
    ],
)
def test_anything_else_is_not_proven(api, tree, reason):
    assert reason in prove(api, tree)


def test_the_newest_attempt_of_the_head_decides():
    older = run(id=1, created_at="2026-12-11T00:00:00Z")
    newer = run(id=2, created_at="2026-12-12T00:00:00Z")
    seen = []

    def download(run_id, directory):
        seen.append(run_id)
        (directory / proof.TREE_FILE).write_text(TREE)

    assert proof.prove_pull_request(REPO, SHA, "heinzel-sm", TREE, answers(runs=[older, newer]), download) == (None, 2)
    assert seen == [2]


def test_a_failed_newest_run_is_not_rescued_by_an_older_green_one():
    older = run(id=1, created_at="2026-12-11T00:00:00Z")
    newer = run(id=2, created_at="2026-12-12T00:00:00Z")

    def api(path):
        if path.endswith("/runs/1/jobs?filter=latest&per_page=100"):
            return {"jobs": jobs()}
        if "/jobs" in path:
            return {"jobs": jobs(plugin="failure")}
        return answers(runs=[older, newer])(path)

    reason, run_id = proof.prove_pull_request(REPO, SHA, "heinzel-sm", TREE, api, tree_download(TREE))
    assert "ended with ['failure']" in reason and run_id is None


def test_a_sibling_pull_request_with_another_head_does_not_block():
    other = pull(number=6, head={"sha": "e" * 40, "ref": "feature", "repo": {"full_name": REPO}})
    assert prove(answers(siblings=[pull(), other])) is None


def test_coverage_and_other_plugins_do_not_gate_a_plugin():
    rows = jobs(coverage="failure")
    rows.append({"name": "plugin (heinzel-other, plugins/heinzel-other)", "conclusion": "failure"})
    assert proof.own_jobs_passed(rows, "heinzel-sm") is None
    assert "no job for heinzel-s" in proof.own_jobs_passed(rows, "heinzel-s")  # a prefix is not the plugin
    assert "author journey" in proof.own_jobs_passed(
        [*rows, {"name": "Screenshot author journey", "conclusion": "failure"}], "heinzel-sm"
    )


def main_run(conclusion, **changes):
    return {"head_sha": SHA, "event": "push", "path": proof.CI_PATH, "conclusion": conclusion} | changes


def prove_main(row, job_rows=None):
    def api(path):
        return {"jobs": jobs() if job_rows is None else job_rows} if "/jobs" in path else row

    return proof.prove_main_run(REPO, "9", SHA, "heinzel-sm", api)


def test_a_main_run_that_failed_only_in_shared_tooling_still_proves_the_plugin():
    assert prove_main(main_run("success")) is None
    assert prove_main(main_run("failure"), jobs(coverage="failure")) is None
    assert "ended with ['failure']" in prove_main(main_run("failure"), jobs(plugin="failure"))
    assert "ended with cancelled" in prove_main(main_run("cancelled"))
    assert "not main's CI run" in prove_main(main_run("success", head_sha="d" * 40))
    assert "not main's CI run" in prove_main(main_run("success", event="pull_request"))


def test_the_command_reports_and_exits(monkeypatch, capsys):
    monkeypatch.setenv("GH_REPO", REPO)
    monkeypatch.setenv("PROOF_SHA", SHA)
    api = answers(pulls=[])
    monkeypatch.setattr(
        proof.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=TREE + "\n", stderr="")
    )
    assert proof.main(["pr", SHA, "heinzel-sm"], api=api) == 1
    assert "not proven" in capsys.readouterr().out
    assert proof.main(["pr", SHA, "heinzel-sm"], api=answers(), download=tree_download(TREE)) == 0
    assert capsys.readouterr().out == "proven run=7\n"
    assert proof.main(["main", "9", "heinzel-sm"], api=lambda path: main_run("success")) == 0
    assert capsys.readouterr().out == "proven\n"
    assert proof.main(["nonsense"]) == 2
