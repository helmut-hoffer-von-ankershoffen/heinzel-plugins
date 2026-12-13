"""Prove a plugin may be released from a main commit without waiting for a second full CI run on the same tree.

`pr SHA PLUGIN` (a push to main): the commit is the squash of a merged pull request of this repository, and the pull
request's own CI run, on its exact final head, tested the very tree the commit holds (the run's `work-plan` artifact
records the tree it checked out) and its policy, plan, plugin and gallery jobs for PLUGIN passed. It prints
`proven run=ID`; Release one plugin proves that run again and promotes its tested artifacts when a build of the commit
equals them by sha256, else it checks, builds and tests the tree again.

`main RUN PLUGIN` (a finished main run): the run is green, or its jobs for PLUGIN are, so a shared-tooling failure
cannot block a plugin whose own jobs passed. Release one plugin then checks, builds and tests the exact tree.

Anything else is "not proven" and the caller waits for main's CI as before.
"""

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

CI_PATH = ".github/workflows/ci.yml"
ARTIFACT = "work-plan"
TREE_FILE = "tested-tree.txt"
BASE_JOBS = ("policy", "plan")
# gh api GET: a callable so tests can answer without a network
Api = Callable[[str], object]


def _api(path: str) -> object:
    reply = subprocess.run(  # noqa: S603 - fixed gh command, the path is built from validated ids
        ["gh", "api", path],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    ).stdout
    return json.loads(reply)


def own_jobs_passed(jobs: list[dict], plugin: str) -> str | None:
    """None when the shared jobs and PLUGIN's check and gallery jobs all succeeded, else why not."""
    by_name = {job["name"]: job.get("conclusion") for job in jobs}
    for name in BASE_JOBS:
        if by_name.get(name) != "success":
            return f"job {name} ended with {by_name.get(name) or 'no result'}"
    for prefix in ("plugin", "Screenshot gallery rendering"):
        found = {name: result for name, result in by_name.items() if name.startswith(f"{prefix} ({plugin},")}
        if not found:
            return f"{prefix} has no job for {plugin}"
        if set(found.values()) != {"success"}:
            return f"{prefix} for {plugin} ended with {sorted(set(found.values()))}"
    journey = by_name.get("Screenshot author journey")
    if journey not in (None, "success", "skipped"):
        return f"Screenshot author journey ended with {journey}"
    return None


def tested_tree(download: Callable[[int, Path], None], run_id: int) -> str | None:
    with tempfile.TemporaryDirectory() as directory:
        try:
            download(run_id, Path(directory))
            return (Path(directory) / TREE_FILE).read_text(encoding="utf-8").strip()
        except (OSError, subprocess.CalledProcessError):
            return None


def prove_pull_request(
    repository: str, sha: str, plugin: str, tree: str, api: Api, download: Callable[[int, Path], None]
) -> tuple[str | None, int | None]:
    """(None, the pull request's CI run) when proven; otherwise (the reason it is not, None)."""
    pulls = [
        pull
        for pull in api(f"repos/{repository}/commits/{sha}/pulls")  # type: ignore[union-attr]
        if pull.get("merged_at") and pull.get("merge_commit_sha") == sha and pull["base"]["ref"] == "main"
    ]
    if len(pulls) != 1:
        return "the commit is not the merge of exactly one pull request", None
    head = pulls[0]["head"]
    if head["repo"] is None or head["repo"]["full_name"] != repository:
        return "the pull request comes from a fork", None
    # A run is bound by head sha; another pull request with the same head (for example from the same branch into
    # another base) could supply a run that did not test main's tree. Refuse to choose between them.
    owner = repository.split("/")[0]
    siblings = api(f"repos/{repository}/pulls?state=all&head={owner}:{head['ref']}&per_page=100")
    if any(
        other["number"] != pulls[0]["number"] and other["head"]["sha"] == head["sha"]
        for other in siblings  # type: ignore[union-attr]
    ):
        return "another pull request has the same head; its CI run could stand in for this one", None
    runs = api(
        f"repos/{repository}/actions/workflows/ci.yml/runs?event=pull_request&head_sha={head['sha']}&per_page=100"
    )["workflow_runs"]  # type: ignore[index]
    runs = [
        run
        for run in runs
        if run["path"] == CI_PATH
        and run["event"] == "pull_request"
        and run["head_branch"] == head["ref"]
        and run["status"] == "completed"
        and run["head_sha"] == head["sha"]
        and run["head_repository"]["full_name"] == repository
    ]
    if not runs:
        return "the pull request has no finished CI run on its final head", None
    run = max(runs, key=lambda item: (item["created_at"], item["run_attempt"]))
    if tested_tree(download, run["id"]) != tree:
        return f"CI run {run['id']} tested a different tree (the branch was not up to date) or recorded none", None
    jobs = api(f"repos/{repository}/actions/runs/{run['id']}/jobs?filter=latest&per_page=100")["jobs"]  # type: ignore[index]
    reason = own_jobs_passed(jobs, plugin)
    return reason, None if reason else int(run["id"])


def prove_main_run(repository: str, run_id: str, sha: str, plugin: str, api: Api) -> str | None:
    run = api(f"repos/{repository}/actions/runs/{run_id}")
    if run["head_sha"] != sha or run["event"] != "push" or run["path"] != CI_PATH:  # type: ignore[index]
        return "the run is not main's CI run of this commit"
    if run["conclusion"] == "success":  # type: ignore[index]
        return None
    if run["conclusion"] != "failure":  # type: ignore[index]
        return f"the run ended with {run['conclusion']}"  # type: ignore[index]
    jobs = api(f"repos/{repository}/actions/runs/{run_id}/jobs?filter=latest&per_page=100")["jobs"]  # type: ignore[index]
    return own_jobs_passed(jobs, plugin)


def _download(run_id: int, directory: Path) -> None:
    subprocess.run(  # noqa: S603 - fixed gh command
        ["gh", "run", "download", str(run_id), "--name", ARTIFACT, "--dir", str(directory)],  # noqa: S607
        check=True,
        capture_output=True,
        timeout=120,
    )


def main(arguments: list[str], api: Api = _api, download: Callable[[int, Path], None] = _download) -> int:
    repository = os.environ["GH_REPO"]
    sha = os.environ["PROOF_SHA"]
    if len(arguments) == 3 and arguments[0] == "pr":  # noqa: PLR2004
        tree = subprocess.run(  # noqa: S603
            ["git", "rev-parse", f"{sha}^{{tree}}"],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        ).stdout.strip()
        reason, run_id = prove_pull_request(repository, sha, arguments[2], tree, api, download)
        if reason is None:
            # the run whose tested plugin artifact Release one plugin may promote (it checks this again)
            print(f"proven run={run_id}")
            return 0
    elif len(arguments) == 3 and arguments[0] == "main" and arguments[1].isdigit():  # noqa: PLR2004
        reason = prove_main_run(repository, arguments[1], sha, arguments[2], api)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    print("proven" if reason is None else f"not proven: {reason}")
    return 0 if reason is None else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
