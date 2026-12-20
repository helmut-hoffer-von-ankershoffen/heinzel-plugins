"""Factory facts stay bounded, scoped to their sources and honest about missing observations."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sm_fakes import FakeRun

from heinzel_sm import _flow, _flow_wire, snapshot_round
from heinzel_sm._facts import Reading
from heinzel_sm._models import SmSettings
from heinzel_sm._sm import Answer, SmClient, allowed
from heinzel_sm._snapshot import Snapshots

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
REPO = "example-org/heinzel"
BEAD = "ex-4m8"
WORK = {"open": 9, "building": [{"worktree": "machine:/private/demo/chart", "bead": BEAD, "phase": "building"}]}
AGENT = {"agent": "Aster", "state": "running", "bead": BEAD, "activity": "Test charts", "seen": NOW.isoformat()}


def build(  # noqa: PLR0913 - independent report fixtures
    *, work=None, agents=None, tickets=None, releases=None, why=None, queue=None, goals=None, runners=None, age=0
):
    class Stub:
        def read(self, *args):
            data = {_flow_wire.WORK: work, _flow_wire.AGENTS: agents}[args]
            return Answer(data, None, NOW - timedelta(minutes=age))

    def read(data):
        return Reading("Report", "sm", Answer(data, None, NOW), NOW, 15)

    return _flow.build(
        read(tickets),
        read(releases),
        read(why),
        read(queue),
        NOW,
        client=Stub(),
        settings=SmSettings(),
        goals=read(goals),
        runners=read(runners),
    )


def test_a_report_joins_only_explicit_repository_and_pr_matches():
    rows = [{"repo": repo, "number": 14, "state": "pending"} for repo in [REPO, "example-org/tides"]]
    result = build(
        work=WORK,
        tickets={"prs": {"open_list": rows, "open": {"draft": 1, "pending": 2}}, "releases": []},
        queue={"entries": [{"repo": REPO, "pr": "14", "bead": BEAD, "branch": "fix/chart"}]},
        why={"release": {"version": "1.0.0rc2", "pull_request": 14, "candidate_ci": "running"}},
        releases={"candidate": "1.0.0rc2"},
    )
    assert result.beads.count == 9
    (tree,) = result.worktrees.items
    assert (tree.id, tree.bead, tree.state) == ("chart", BEAD, "building")
    assert result.prs.count == 3
    assert [row.bead for row in result.prs.items] == [BEAD, ""]
    (rc,) = result.rcs.items
    assert (rc.id, rc.repo, rc.pr, rc.bead, rc.branch) == ("1.0.0rc2", REPO, 14, BEAD, "fix/chart")
    assert result.releases.count == 0
    assert "private" not in result.model_dump_json()


def test_publications_use_24_hours_and_count_an_active_cut_only_once():
    rows = [
        {"repo": REPO, "published_at": (NOW - timedelta(hours=h)).isoformat(), "tag": tag}
        for tag, h in [
            ("v1.0.0rc1", 24),
            ("v1.0.0rc2", 2),
            ("v1.0.0rc2", 2),
            ("v1.0.0rc3", 1),
            ("v0.9.9", 3),
            ("app-v0.9.9", 5),
            ("v4.0.0", -1),
        ]
    ]
    result = build(
        tickets={"releases": rows},
        releases={"candidate": "1.0.0rc4"},
        why={"release": {"version": "2.0.0", "pull_request": 12}},
        goals={"rc": {"newest": {"version": "1.0.0rc3", "published": True, "accepted": False, "rejected": False}}},
    )
    assert result.rcs.count == 3
    assert [r.id for r in result.rcs.items] == ["1.0.0rc4", "1.0.0rc3", "1.0.0rc2"]
    assert result.rcs.items[0].pr is None
    assert result.rcs.items[1].state == "published, awaiting acceptance"
    assert [r.id for r in result.releases.items] == ["0.9.9"]


def test_stale_malformed_or_partial_sources_do_not_claim_zero():
    flow = build(
        work=WORK,
        agents={"agents": [AGENT]},
        age=20,
        tickets={
            "beads": {"read": False, "open_by_kind": {"bug": 0}},
            "prs": {"open_list": []},
            "releases": [],
            "unknown": ["PRs unavailable", "releases of Core: failed"],
        },
    )
    assert all(stage["count"] is None for stage in flow.model_dump().values())
    flow = build(
        tickets={
            "beads": {"open_by_kind": {"bug": 3, "feature": 10}},
            "prs": {"open_list": [{"number": True}]},
            "releases": [{"repo": REPO, "tag": "v1.2.3", "published_at": "bad"}],
        },
        releases={},
    )
    assert flow.beads.count == 13
    assert flow.prs.count is None
    assert flow.releases.count is None


def test_agent_parentage_is_reported_only_when_explicit_and_current():
    child = {**AGENT, "agent": "Beryl", "parent": "Aster", "state": "waiting"}
    agents = {
        "agents": [AGENT, child, {**AGENT, "agent": "Expired", "seen": (NOW - timedelta(minutes=11)).isoformat()}]
    }
    result = build(agents=agents)
    assert [row.agent for row in result.agents.items] == ["Aster"]
    assert result.agents.items[0].title == "Test charts"
    (sub,) = result.subagents.items
    assert (sub.parent, sub.agent, sub.state) == ("Aster", "Beryl", "waiting")
    assert build(agents={"agents": []}).subagents.count is None


def test_legacy_routes_are_filtered_to_current_work_and_do_not_claim_running_agents():
    routes = {
        "rows": ["| ex-4m8 | PR #14 reviewer | /root/worker | model |", "| abc12 | - | Old | model |", "malformed"]
    }
    result = build(work=WORK, agents=routes)
    assert result.agents.count == 1
    assert result.subagents.count is None
    (agent,) = result.agents.items
    assert (agent.pr, agent.agent, agent.state, agent.parent) == (14, "/root/worker", "registered", "")
    assert "unverified" in result.agents.note
    assert build(agents=routes).agents.count is None


def test_new_reports_are_projected_before_persistence_and_never_run_writers(fake_sm, tmp_path):
    settings = SmSettings(snapshot_dir=str(tmp_path / "data"), executable=str(fake_sm))
    run = FakeRun(
        {
            _flow_wire.WORK: (0, json.dumps(WORK), ""),
            _flow_wire.AGENTS: (
                0,
                json.dumps({"file": "/private/table", "agents": [{**AGENT, "activity": "read /private/thing"}]}),
                "",
            ),
        }
    )
    snapshot_round(settings, run=run)
    reader = SmClient(settings, snapshots=Snapshots(settings))
    for report in _flow_wire.REPORTS:
        assert allowed(report)
        data = reader.read(*report).data
        assert data
        assert "private" not in str(data)
    assert reader.read(*_flow_wire.WORK).data["building"][0]["worktree"] == "chart"
    assert reader.read(*_flow_wire.AGENTS).data["agents"][0]["title"] == ""
    assert not allowed(("work", "agents", "add"))
    assert not allowed((*_flow_wire.WORK, "--apply"))
    failed = SmClient(settings, run=FakeRun({_flow_wire.AGENTS: (1, "", "/private/table")}))
    assert "private" not in failed.read(*_flow_wire.AGENTS).problem.message


@pytest.mark.parametrize(
    ("verdict", "expected"),
    [
        ({"accepted": True}, "accepted"),
        ({"accepted": False, "rejected": True}, "rejected"),
        ({"accepted": None}, "published"),
        ({"accepted": False}, "published"),
    ],
)
def test_the_newest_verdict_only_applies_to_published_versions_in_the_window(verdict, expected):
    latest = {"version": "1.0.0rc1", "published": True, **verdict}
    tickets = {"releases": [{"repo": REPO, "tag": "v1.0.0rc1", "published_at": NOW.isoformat()}]}
    result = build(tickets=tickets, releases={"candidate": ""}, goals={"rc": {"newest": latest}})
    assert result.rcs.items[0].state == expected
    old = build(tickets={"releases": []}, releases={"candidate": ""}, goals={"rc": {"newest": latest}})
    assert old.rcs.count == 0
    assert old.rcs.items == []


def test_bad_work_reports_and_expired_agents_are_unknown():
    for change in (
        {"seen": "invalid"},
        {"seen": "2026-01-15T10:00:00"},
        {"seen": (NOW - timedelta(minutes=11)).isoformat()},
        {"parent": "Aster"},
        {"parent": "/private/path"},
    ):
        result = build(work={"building": [None, {}]}, agents={"agents": [{**AGENT, **change}]})
        assert result.agents.count is None
        assert result.worktrees.count is None
    assert build(agents={"agents": [AGENT]}).agents.items[0].seen == NOW.isoformat()


def test_partial_history_older_than_the_last_day_can_still_prove_the_last_day():
    data = {"releases_cut": [REPO], "releases": [{"repo": REPO, "tag": "v1.2.3", "published_at": NOW.isoformat()}]}
    assert build(tickets=data, releases={}).releases.count is None
    data["releases"].append({"repo": REPO, "tag": "v1.2.2", "published_at": (NOW - timedelta(days=2)).isoformat()})
    assert build(tickets=data, releases={}).releases.count == 1


def test_an_assignment_without_a_tree_and_invalid_routes_are_not_invented():
    work = {"building": [{"bead": BEAD, "phase": "review", "assignee": "a-person"}]}
    flow = build(work=work, agents={"rows": ["| too | short |"]})
    assert flow.beads.items[0].agent == ""
    assert flow.worktrees.count == 0
    assert flow.agents.items == []
    partial = build(work={"open": 4}, agents={"agents": [{"agent": "Aster", "state": "waiting"}]})
    assert partial.beads.count == 4
    assert partial.worktrees.count is None
    assert partial.agents.items[0].seen == ""


def test_preprojected_routes_still_require_a_matching_bead():
    data = _flow_wire.project(_flow_wire.AGENTS, {"rows": ["| ex-4m8 | - builder | /root/build | model |"]})
    assert build(work=WORK, agents=data).agents.count == 1


@pytest.mark.parametrize(
    "label", ["Bearer", "myPassword", "GHP_sample", "github_pat_sample", "xoxb-demo", "sk-demo", "A" * 40]
)
def test_sensitive_labels_are_rejected_even_when_they_fit_the_name_format(label):
    from heinzel_sm._flow_wire import safe

    assert safe(label) == ""
    assert safe("A" * 39) == "A" * 39


def test_release_job_links_a_candidate_before_why_knows_the_version():
    candidate = "1.2.3rc4"
    branch = f"release/v{candidate}"
    tickets = {"releases": [{"repo": REPO}], "prs": {"open_list": [{"repo": REPO, "number": 44}]}}
    job = {"repo": REPO, "pr": 44, "branch": branch, "job": "macOS tests", "elapsed_minutes": 9.5}

    def flight(*jobs, **fields):
        flow = build(tickets=tickets, releases={"candidate": candidate}, runners={"jobs_now": list(jobs)}, **fields)
        return flow.rcs.items[0]

    item = flight(job, {**job, "job": "Build"})
    assert (item.repo, item.pr, item.branch, item.state) == (REPO, 44, branch, "release PR CI")
    assert [(j.name, j.minutes) for j in item.jobs] == [("macOS tests", 9.5), ("Build", 9.5)]
    for diff in [{"repo": "other/heinzel"}, {"branch": branch + "0"}, {"pr": True}, {"pr": 45}]:
        assert flight({**job, **diff}).pr is None
    assert flight(job, {**job, "pr": 45}).jobs == []
    assert flight(job, why={"release": {"version": candidate, "pull_request": 45}}).jobs == []
    assert flight({**job, "job": "secret/token=unsafe", "elapsed_minutes": True}).jobs[0].name == "CI job"
    tickets["releases"].append({"repo": "someone/heinzel"})
    assert flight(job).pr is None


def test_factory_commands_are_specific_and_never_derived_from_untrusted_text():
    why = ["CI red: token=private", "merge state DIRTY", "merge state BEHIND", "checks still run"]
    rows = [{"repo": REPO, "number": i + 1, "why": reason} for i, reason in enumerate(why)]
    rows.append({"repo": "-R/other", "number": 5, "why": why[0]})
    flow = build(tickets={"prs": {"open_list": rows}, "beads": {"open_by_kind": {"feature": 50, "bug": 3}}})
    assert [r.action for r in flow.prs.items] == ["Fix failing checks", "Resolve conflicts", "Update branch", "", ""]
    assert flow.prs.items[0].inspect_command == f"gh pr checks 1 -R {REPO}"
    assert flow.prs.items[1].inspect_command == f"gh pr view 2 -R {REPO}"
    assert "private" not in flow.model_dump_json()
    assert flow.beads.features == 50
    assert flow.beads.ready_command == "sm work list ready --format json"
    assert build(tickets={"beads": {"read": False, "open_by_kind": {"feature": 0}}}).beads.features is None
