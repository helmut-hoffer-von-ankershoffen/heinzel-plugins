"""Lineage uses explicit identifiers, never inferred release families or branch names."""

from datetime import UTC, datetime, timedelta

import pytest

from heinzel_sm import _flow, _flow_wire
from heinzel_sm._facts import Reading
from heinzel_sm._models import SmSettings
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit

NOW = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
REPO = "example-org/heinzel"
BEAD = "ex-4m8"
WORK = {"open": 9, "building": [{"worktree": "chart", "bead": BEAD}]}
OTHER = "some-org/heinzel"
OPEN = {"repo": REPO, "number": 7}
TREE = {"worktree": "chart", "bead": BEAD, "repo": REPO, "branch": "fix/chart"}
JOB = {"repo": REPO, "pr": 7, "branch": "fix/chart"}
PUBLISHED = {"repo": REPO, "tag": "v1.0.0", "published_at": (NOW - timedelta(hours=1)).isoformat()}


def build(**reports):
    class Stub:
        def read(self, *args):
            return Answer(reports.get("work") if args == _flow_wire.WORK else None, None, NOW)

    def read(key):
        return Reading(key, "sm", Answer(reports.get(key), None, NOW), NOW, 15)

    return _flow.build(
        read("tickets"),
        read("releases"),
        read("why"),
        read("queue"),
        NOW,
        client=Stub(),
        settings=SmSettings(),
        goals=read("goals"),
        runners=read("runners"),
    )


def test_only_confirmed_queue_merges_belong_in_bead_history():
    merged = {"repo": REPO, "pr": "8", "status": "merged", "bead": BEAD}
    records = [
        merged,
        merged,
        {**merged, "repo": OTHER},
        {**merged, "pr": "7"},
        {**merged, "pr": "9", "status": "queued"},
        {**merged, "repo": "invalid"},
        {**merged, "pr": True},
        {**merged, "pr": "10"},
        {**merged, "pr": "10", "bead": "other"},
    ]
    flow = build(work=WORK, tickets={"prs": {"open_list": [OPEN]}}, queue={"entries": records})
    assert flow.beads.items[0].merged_prs == [f"{REPO}#8", f"{OTHER}#8"]
    assert flow.worktrees.items[0].pr is None
    assert flow.worktrees.items[0].merged_prs == []
    assert flow.prs.count == 1
    assert flow.prs.items[0].pr == 7


def test_branch_matches_require_a_unique_checkout_in_the_same_repository():
    def prs(jobs, trees):
        flow = build(
            work={"building": trees},
            tickets={"prs": {"open_list": [OPEN, {**OPEN, "repo": OTHER}]}},
            runners={"jobs_now": jobs},
        )
        return [(item.branch, item.bead) for item in flow.prs.items]

    assert prs([JOB, JOB], [TREE]) == [("fix/chart", BEAD), ("", "")]
    assert prs([JOB, {**JOB, "branch": "fix/other"}], [TREE])[0] == ("", "")
    assert prs([JOB, {**JOB, "pr": 9}], [TREE])[0] == ("fix/chart", "")
    assert prs([JOB], [TREE, {**TREE, "bead": "other"}])[0] == ("fix/chart", "")
    assert prs([JOB], [{**TREE, "repo": OTHER}])[0] == ("fix/chart", "")
    assert prs([JOB], [{**TREE, "pr": 9}])[0] == ("fix/chart", "")


def test_release_pr_only_marks_the_exact_repository_and_number():
    def flight(repo):
        return build(
            tickets={"releases": [PUBLISHED], "prs": {"open_list": [{**OPEN, "repo": repo}]}},
            why={"release": {"version": "1.1.0rc1", "pull_request": 7}},
            releases={"candidate": "1.1.0rc1"},
        )

    assert flight(REPO).prs.items[0].target == "1.1.0rc1"
    assert flight(OTHER).prs.items[0].target == ""


def test_publication_requires_a_unique_exact_metric_tag_not_a_shared_version_prefix():
    metric = {"pr": 13, "tag": "v1.0.0"}

    def publication(*metrics, publishers=None):
        flow = build(
            tickets={"releases": publishers or [PUBLISHED, {**PUBLISHED, "tag": "v1.0.0rc1"}]},
            releases={},
            goals={"releases": list(metrics)},
        )
        if flow.rcs.items:
            assert flow.rcs.items[0].pr is None
        return flow.releases.items[0]

    assert publication(metric).pr == 13
    assert publication(metric).repo == REPO
    assert publication({**metric, "pr": True}, {**metric, "tag": "1.0.0"}).pr is None
    assert publication(metric, {**metric, "pr": 14}).pr is None
    assert publication({**metric, "repo": OTHER}).pr is None
    assert publication(metric, publishers=[PUBLISHED, {**PUBLISHED, "repo": OTHER}]).pr is None
