"""The tabs' reads and the runner hosts of this Mac's own sm."""

import json
from datetime import datetime

import pytest
from heinzel import CardWidget, GraphicWidget, OperationLet, ViewLet
from sm_fakes import FIXTURES, FakeRun

from heinzel_sm import ROUTES, TABS, module
from heinzel_sm._models import Activity, SmSettings, ThisHost, Waiting
from heinzel_sm._present import (
    NONE,
    activity_page,
    activity_widget,
    queue_page,
    runners_page,
    this_host_line,
)
from heinzel_sm._read import activity, queue, runners
from heinzel_sm._routes import RENAMED, TITLES
from heinzel_sm._sm import (
    SmClient,
    allowed,
)

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 30).astimezone()


@pytest.fixture
def run():
    return FakeRun()


@pytest.fixture
def client(fake_sm, run):
    return SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False)


# The allowlist


@pytest.mark.parametrize(
    "args",
    [
        ("status", "--runners"),
        ("status", "--activity"),
        ("status", "--performance"),
    ],
)
def test_the_new_reads_are_allowed(args):
    assert allowed(args)


@pytest.mark.parametrize(
    "args",
    [
        ("status", "--runners", "--host", "a"),
        ("status", "--runners", "--md"),
        ("work", "list", "all"),
        ("work", "note", "--", "ex-1", "text"),
    ],
)
def test_other_reads_are_refused(args):
    assert not allowed(args)


def test_an_sm_without_the_heinzel_project_says_so(client, run):
    run.overrides[("why",)] = (2, '{"error": "No such command \'why\'.", "code": 2}', "")
    problem = client.read("why").problem
    assert problem is not None
    assert problem.kind == "unconfigured"


# Activity


def test_the_activity_card_and_tab(client):
    value = activity(client).model_copy(update={"waiting": Waiting(all=7, needs=2)})
    card = activity_widget(value)
    assert isinstance(card, GraphicWidget)
    assert (card.value, card.caption, card.detail) == ("7 waiting", "to get in, 2 need somebody", None)
    assert [(row.label, row.value) for row in card.rows] == [
        ("Merged today", "4"),
        ("Open bugs", "8"),
    ]
    assert card.rows[1].spark is not None
    assert card.rows[1].spark.values[-1] == 8
    assert card.rows[0].spark is not None
    assert len(card.rows[0].spark.values) == 14
    page = activity_page(value)
    assert page.chart is not None
    assert [series.name for series in page.chart.series] == ["Merged PRs", "Closed issues"]
    assert [section.title for section in page.sections] == ["Pull requests", "Issues", "Per repository"]
    plugins = next(row for row in page.sections[2].rows if row.label == "Plugins")
    assert "issues: 7 open, 1 opened since midnight, 1 closed since midnight" in (plugins.detail or "")
    waiting = page.sections[0].rows[-1]
    assert (waiting.value, waiting.href) == ("7 wait to get in, 2 of them need somebody", "/plugins/sm/pull-requests")
    assert page.sections[1].rows[-1].href is None


@pytest.mark.parametrize("unknown", [[], ["beads: the tracker refused (bd list, exit 1): database locked"]])
def test_an_unread_tracker_shows_unknown_tickets_never_zeros(client, run, unknown):
    data = json.loads((FIXTURES / "activity.json").read_text())
    data["beads"] = {**data["beads"], "read": bool(unknown), "opened_today": 0, "closed_today": 0}
    data["unknown"] = unknown
    run.overrides[("status", "--activity")] = (0, json.dumps(data), "")
    value = activity(client)
    assert value.tickets_unknown == (
        "sm could not read it" if not unknown else "the tracker refused (bd list, exit 1): database locked"
    )
    card = activity_widget(value)
    assert isinstance(card, GraphicWidget)
    assert (card.rows[1].label, card.rows[1].value, card.rows[1].spark) == ("Open bugs", "unknown", None)
    page = activity_page(value)
    assert [(row.label, row.value) for row in page.sections[1].rows] == [("Issues", "unknown")]
    assert page.chart is not None
    assert [series.name for series in page.chart.series] == ["Merged PRs"]
    assert "closed issues unknown" in page.chart.summary
    assert all("issues: unknown" in (row.detail or "") for row in page.sections[2].rows)
    assert "at once" not in page.headline


def test_activity_problems_and_odd_shapes(client, run):
    run.overrides[("status", "--activity")] = (2, '{"error": "No such option: --activity", "code": 2}', "")
    value = activity(client)
    assert value.problem is not None
    assert value.problem.message == "Needs sm ≥ the version with --activity."
    assert isinstance(activity_widget(value), CardWidget)
    assert activity_page(value).headline == value.problem.message
    bad = SmClient(client._settings, run=FakeRun({("status", "--activity"): (0, '{"prs": {"open_list": [{}]}}', "")}))
    assert activity(bad).problem.kind == "failed"
    empty = Activity(open_by_priority={"P0": 1})
    assert activity_widget(empty).tone == "neutral"
    assert activity_page(empty).chart is None


def test_activity_keeps_units_and_scope_even_with_a_large_backlog(client):
    value = activity(client).model_copy(
        update={
            "merged_today": 17,
            "merged_week": 204,
            "open_by_priority": {"P0": 24, "P1": 136},
            "open_by_kind": {"feature": 150, "bug": 78},
            "waiting": Waiting(all=136, needs=1),
        }
    )
    card = activity_widget(value)
    assert card.value == "136 waiting"
    assert card.tone == "neutral"
    assert card.caption == "to get in, 1 needs somebody"
    assert card.rows[0].value == "17"
    assert card.rows[1].value == "78"
    assert card.rows[1].spark is None  # The last historical sample reports a different count.
    assert "204" not in card.model_dump_json()
    assert "…" not in card.model_dump_json()
    assert "204 in 7 days" in activity_page(value).model_dump_json()


def test_partial_pr_data_does_not_count_an_unread_repo_as_zero(client, run):
    data = json.loads((FIXTURES / "activity.json").read_text())
    data["unknown"] = ["prs: repo unreachable"]
    run.overrides[("status", "--activity")] = (0, json.dumps(data), "")
    card = activity_widget(activity(client))
    assert card.value == "PRs unknown"
    assert card.rows[0].value == "unknown"
    assert card.rows[0].spark is None
    assert card.rows[1].value == "8"


# Runners with hosts


def test_the_runners_tab_shows_each_mac_its_availability_waits_and_the_speed_gain(client, run):
    value = runners(client, "heinzel-mac")
    assert [host.name for host in value.hosts] == ["mini", "pro", "air"]
    assert value.this_host is not None
    assert value.this_host.name == "air"
    page = runners_page(value)
    assert page.commands == ["sm status --runners"]
    assert page.summary == "This host: Air \u00b7 CI runner \u00b7 controller: Mini \u00b7 3 of 41 jobs failed in 24 h"
    hosts = page.sections[0]
    assert (hosts.title, hosts.preview) == ("Host details", 0)
    assert [(r.label, r.value, r.tone) for r in hosts.rows] == [
        ("mini", "gated", "warn"), ("pro", "busy 2/2", "neutral"), ("air", "status unknown", "warn")]  # fmt: skip
    assert (
        hosts.rows[0].detail
        == "CI runner, release runner \u00b7 0 of 2 VMs up \u00b7 212 GB free \u00b7 memory: 6 GB free, needs 12"
    )
    assert hosts.rows[2].detail == "Host probe failed; capacity unknown"
    assert any(section.title == "Active GitHub jobs" for section in page.sections)
    assert [job.label for job in value.jobs_now].count("heinzel-mac-ci") == 1
    speed = next(section for section in page.sections if section.title.startswith("Speed")).rows
    assert speed[0].value == "21.7x faster (18 s vs 6 min)"
    waits = next(section for section in page.sections if section.title == "Waiting for a runner").rows
    assert [row.label for row in waits] == [
        "Hosted macOS",
        "All hosted jobs, 7 days",
        "All self-hosted jobs, 7 days",
    ]
    assert "waited 12 s" in " ".join(row.detail or "" for row in page.sections[-1].rows)


def test_slower_runs_read_plainly(client, run):
    data = json.loads((FIXTURES / "runners.json").read_text())
    data["speed_7d"] = {"hosted": {"wait_median_minutes": 1, "run_median_minutes": 5},
                        "self_hosted": {"wait_median_minutes": 2}}  # fmt: skip
    run.overrides[("status", "--runners")] = (0, json.dumps(data), "")
    rows = next(s for s in runners_page(runners(client, "heinzel-mac")).sections if s.title.startswith("Speed")).rows
    assert (rows[0].value, rows[1].value) == ("2 min vs 1 min hosted", NONE)


def test_the_queue_keeps_this_mac_in_data_only_and_reports_estimate_inputs(client):
    value = queue(client)
    assert value.eta is not None
    assert value.eta.total_minutes == 75
    assert value.stats.merged_7d == 31
    page = queue_page(value)
    assert this_host_line(value.this_host) == "This host: Air · CI runner · controller: Mini"
    assert page.summary is None
    rows = next(s for s in page.sections if s.title == "Queue history and estimates").rows
    assert not any(row.label == "Queue estimate" for row in rows)
    assert (
        rows[0].value
        == "5 changes in 24 h, 31 pull requests in 7 days \u00b7 48 min as a rule once its tests are green"
    )
    queued = next(s for s in page.sections if s.title == "Pull requests").rows
    assert queued[0].value == "Auto-merge off"
    assert queued[0].href == "https://github.com/example-org/heinzel/pull/2041"


def test_an_unlisted_mac_says_it_is_read_only():
    assert (
        this_host_line(ThisHost(name="Stranger")) == "This host: Stranger \u00b7 not in config/hosts.toml (read-only)"
    )
    assert this_host_line(None) is None


# Declarations


def test_every_tab_has_a_page_and_the_plugin_declares_no_write():
    views = {let.route: let for let in module.lets if isinstance(let, ViewLet)}
    assert set(views) == {ROUTES[tab] for tab in (*TABS, *RENAMED)}
    assert "beads" not in TABS
    assert TABS == ("flow", "issues", "pull-requests", "releases", "machines")  # five at most
    assert [TITLES[tab] for tab in TABS] == ["Flow", "Issues", "Pull requests", "Releases", "Machines"]
    assert not [view.name for view in views.values() if view.actions]
    writing = {let.name for let in module.lets if isinstance(let, OperationLet) and not let.read_only}
    assert writing <= {"snapshot", "producer-install", "producer-remove"}  # the producer agent, never a bead


def test_an_old_route_is_a_view_of_its_new_tab_with_the_new_title():
    views = {let.route: let for let in module.lets if isinstance(let, ViewLet)}
    machines = ("deployments", "runners", "fleet", "performance", "events", "control")
    assert {old for old, new in RENAMED.items() if new == "machines"} == set(machines)
    assert (RENAMED["overview"], RENAMED["queue"], RENAMED["activity"]) == ("flow", "pull-requests", "issues")
    for old, new in RENAMED.items():
        assert old not in TABS
        stub, tab = views[f"/plugins/sm/{old}"], views[ROUTES[new]]
        assert (stub.source, stub.title) == (tab.source, tab.title) == (tab.source, TITLES[new])
