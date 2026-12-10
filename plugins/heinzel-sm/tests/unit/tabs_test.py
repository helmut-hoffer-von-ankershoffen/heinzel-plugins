"""The tabs' reads, the four confirmed bead writes, VM hosts and sm on another Mac over ssh."""

import json
from datetime import datetime

import pytest
from heinzel import CardWidget, GraphicWidget, OperationLet, ViewLet
from sm_fakes import FIXTURES, FakeRun

from heinzel_sm import BEAD_ACTIONS, ROUTES, TABS, module, written
from heinzel_sm._models import Activity, Problem, SmSettings
from heinzel_sm._present import NONE, activity_page, activity_widget, chat_page, runners_page
from heinzel_sm._read import activity, beads, runners
from heinzel_sm._sm import (
    Answer,
    SmClient,
    allowed,
    bead_add,
    bead_close,
    bead_note,
    bead_priority,
    remote_command,
    runners_command,
    write_allowed,
)

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 30).astimezone()
HOSTS = ("build-mac", "spare-mac")


@pytest.fixture
def run():
    return FakeRun()


@pytest.fixture
def client(fake_sm, run):
    return SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False)


def add(**change):
    fields = {"title": "A fictional bead title", "kind": "feature", "priority": 2, "size": "s", "repo": "core",
              "area": "ui", "severity": None, "now": NOW} | change  # fmt: skip
    return bead_add(**fields)


# The allowlist


@pytest.mark.parametrize(
    "args",
    [
        runners_command(HOSTS),
        runners_command(["build-mac"]),
        ("status", "--activity"),
        ("work", "list", "all"),
    ],
)
def test_the_new_reads_are_allowed(args):
    assert allowed(args)


@pytest.mark.parametrize(
    "args",
    [
        ("status", "--runners", "--host"),
        ("status", "--runners", "--host", "Bad Host"),
        ("status", "--runners", "--host", "a", "--md", "b"),
        runners_command(["a", "b", "c", "d", "e"]),
        ("work", "list", "open"),
        ("work", "note", "--", "ex-1", "text"),
    ],
)
def test_other_reads_are_refused(args):
    assert not allowed(args)


@pytest.mark.parametrize(
    "args",
    [
        bead_note("ex-7q2", "seen  again\n today"),
        bead_close("ex-7q2", "live in 1.4.3"),
        bead_priority("ex-7q2", 0, "blocks the release"),
        add(),
        add(kind="bug", severity="minor", repo="core,sm", area="ui,widget"),
    ],
)
def test_exactly_the_four_writes_are_allowed(args):
    assert write_allowed(args)
    assert not allowed(args)


@pytest.mark.parametrize(
    "args",
    [
        ["work", "note", "ex-7q2", "text"],  # the text not behind --
        ["work", "note", "--", "EX 7", "text"],
        ["work", "note", "--", "ex-7q2", ""],
        ["work", "note", "--", "ex-7q2", "x" * 2001],
        ["work", "done", "--", "ex-7q2", " "],
        ["work", "set", "--by", "human", "--", "ex-7q2", "priority=4", "why"],
        ["work", "set", "--by", "human", "--", "ex-7q2", "status=closed", "why"],
        ["work", "set", "--", "ex-7q2", "priority=1", "why"],
        ["work", "delete", "--", "ex-7q2"],
        ["ship", "12"],
        add(kind="decision"),
        add(kind="bug"),  # a bug needs its severity
        add(kind="bug", severity="huge"),
        add(size="xl"),
        add(repo="elsewhere"),
        add(area="UI"),
        add(title="too short"),
        add(title="x" * 111),
        [*add()[:-1], "--dry-run"],
        [*add()[:-2], "--force", "--", "A fictional bead title"],
    ],
)
def test_any_other_write_is_refused(args):
    assert not write_allowed(args)


def test_the_builders_keep_the_persons_words_out_of_the_options():
    assert bead_note("ex-1", "--force  now") == ["work", "note", "--", "ex-1", "--force now"]
    assert bead_priority("ex-1", 1, "why") == ["work", "set", "--by", "human", "--", "ex-1", "priority=1", "why"]
    assert add(kind="bug", severity="major")[-14:] == [
        "--area", "ui", "--sev", "major", "--body-file", "-", "--via", "owner", "--source",
        f"owner {NOW:%Y-%m-%d %H:%M}", "--by", "human", "--", "A fictional bead title",
    ]  # fmt: skip
    assert "--sev" not in add(severity="major")


# Writes through the client


def test_a_write_runs_once_with_its_text_on_stdin_and_drops_the_bead_reads(client, run):
    client.read("work", "list", "all")
    client.read("status", "--activity")
    client.read("why")
    run.overrides[tuple(add())] = (0, '{"bead": "ex-9n", "message": "Created ex-9n."}', "")
    answer = client.write(add(), stdin="The words.")
    assert answer.data == {"bead": "ex-9n", "message": "Created ex-9n."}
    assert run.inputs[-1] == "The words."
    assert written(answer).model_dump() == {"ok": True, "message": "Created ex-9n.", "bead": "ex-9n"}
    client.read("work", "list", "all")
    client.read("status", "--activity")
    client.read("why")
    assert run.sm_calls().count(["work", "list", "all"]) == 2
    assert run.sm_calls().count(["status", "--activity"]) == 2
    assert run.sm_calls().count(["why"]) == 1


def test_a_refused_write_never_runs(client, run):
    with pytest.raises(ValueError, match="not a write"):
        client.write(["work", "delete", "--", "ex-1"])
    with pytest.raises(ValueError, match="not a write"):
        client.write(bead_note("ex-1", "text"), stdin="only an add takes stdin")
    assert run.sm_calls() == []


def test_a_failed_write_says_why_without_the_persons_text(client, run):
    args = tuple(bead_close("ex-1", "secret words"))
    run.overrides[args] = (2, '{"error": "no bead ex-1", "code": 2}', "")
    result = written(client.write(args))
    assert not result.ok
    assert result.message == "sm work done failed: no bead ex-1"
    assert "secret" not in result.message


# sm on another Mac


def test_without_remote_sm_runs_here(fake_sm):
    assert remote_command(SmSettings(executable=str(fake_sm)), ["why"]) is None


def test_with_remote_sm_runs_over_ssh_in_batch_mode_with_every_word_quoted():
    line = remote_command(SmSettings(remote="mini"), bead_note("ex-1", "it's; rm -rf ~"))
    assert line is not None
    assert line[1:8] == ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-T", "--", "mini"]
    script = line[8]
    assert "exec sm --format json work note -- ex-1 'it'\"'\"'s; rm -rf ~'" in script
    assert "uvx --from steuermaschine --with steuermaschine-heinzel sm" in script


def remote_client(run):
    return SmClient(SmSettings(remote="mini"), run=run, background=False)


def test_a_remote_read_goes_through_ssh_and_answers(run):
    answer = remote_client(run).read("why")
    assert answer.problem is None
    assert "mini" in run.calls[0]


@pytest.mark.parametrize(
    ("stderr", "kind"),
    [
        ("hhva@mini: Permission denied (publickey).", "ssh-key"),
        ("Host key verification failed.", "ssh-key"),
        ("ssh: Could not resolve hostname mini: nodename nor servname provided", "unreachable"),
        ("ssh: connect to host mini port 22: Operation timed out", "unreachable"),
    ],
)
def test_ssh_failures_are_readable_states(run, stderr, kind):
    run.overrides[("why",)] = (255, "", stderr)
    problem = remote_client(run).read("why").problem
    assert problem is not None
    assert problem.kind == kind
    assert "mini" in problem.message
    assert "ssh -o BatchMode=yes mini true" in (problem.fix or "")


def test_on_another_mac_gh_is_judged_by_sms_words_only(run):
    run.overrides[("why",)] = (1, '{"error": "boom", "code": 1}', "")
    run.gh_signed_in = False
    problem = remote_client(run).read("why").problem
    assert problem is not None
    assert (problem.kind, problem.message) == ("failed", "sm why failed: boom")
    assert not any(call[1:3] == ["auth", "status"] for call in run.calls)
    run.overrides[("why",)] = (1, '{"error": "To get started with GitHub CLI, run: gh auth login", "code": 1}', "")
    assert remote_client(run).read("why").problem.message == "The GitHub CLI (gh) is signed out on mini."


def test_an_sm_without_the_heinzel_project_says_so(client, run):
    run.overrides[("why",)] = (2, '{"error": "No such command \'why\'.", "code": 2}', "")
    problem = client.read("why").problem
    assert problem is not None
    assert problem.kind == "unconfigured"


# Activity


def test_the_activity_card_and_tab(client):
    value = activity(client)
    card = activity_widget(value)
    assert isinstance(card, GraphicWidget)
    assert (card.value, card.detail) == ("4 merged", "Oldest P1: Widgets flicker after waking from sleep · 6 d")
    assert [(row.label, row.value) for row in card.rows] == [
        ("Merged/day", "21 week"),
        ("Open PRs", "3 ready"),
        ("Beads today", "+5 -4"),
        ("Open beads", "P0 0 · P1 3"),
    ]
    assert card.rows[0].spark is not None
    assert len(card.rows[0].spark.values) == 14
    page = activity_page(value)
    assert page.chart is not None
    assert [series.name for series in page.chart.series] == ["Merged PRs", "Closed beads"]
    assert [section.title for section in page.sections] == [
        "Pull requests", "Beads", "Per repository", "Open pull requests",
    ]  # fmt: skip
    plugins = next(row for row in page.sections[2].rows if row.label == "example-org/heinzel-plugins")
    assert "beads: 7 open, +1 -1 today" in (plugins.detail or "")
    assert page.sections[3].rows[0].href == "https://github.com/example-org/heinzel/pull/412"
    assert page.sections[1].rows[-1].href == "/plugins/sm/beads?bead=ex-7q2"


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
    assert activity_widget(empty).tone == "bad"
    assert activity_page(empty).chart is None


# Beads


def test_the_bead_list_carries_what_the_filters_need(client):
    value = beads(client)
    assert value.complete
    assert value.note is None
    assert [bead.bead for bead in value.beads][:2] == ["ex-7q2", "ex-3k9"]
    assert value.beads[0].notes[0].text == "Seen on two Macs."
    assert [choice.value for choice in value.kinds] == ["bug", "feature", "documentation", "test", "refactor", "chore"]


def test_an_older_bead_list_still_lists_and_says_what_is_missing(client, run):
    run.overrides[("work", "list", "all")] = (0, (FIXTURES / "work-list-old.json").read_text(), "")
    value = beads(client)
    assert not value.complete
    assert len(value.beads) == 4
    assert "kind, status, repo and description" in (value.note or "")
    one_row = {"rows": [{"bead": "ex-1", "title": "t", "repo": "core,sm", "notes": ["plain"]}]}
    run.overrides[("work", "list", "all")] = (0, json.dumps(one_row), "")
    client._answers.clear()
    one = beads(client).beads[0]
    assert (one.repo, one.notes[0].text) == (["core", "sm"], "plain")
    run.overrides[("work", "list", "all")] = (0, '{"rows": [{"title": "no id"}]}', "")
    client._answers.clear()
    assert beads(client).problem.kind == "failed"
    run.overrides[("work", "list", "all")] = (75, "", "busy")
    client._answers.clear()
    assert beads(client).problem.kind == "busy"


# Runners with hosts


def test_the_runners_tab_shows_hosts_waits_and_the_speed_gain(client, run):
    value = runners(client, "heinzel-mac", HOSTS)
    assert [host.name for host in value.hosts] == ["build-mac", "spare-mac"]
    page = runners_page(value)
    assert page.commands == ["sm status --runners --host build-mac --host spare-mac"]
    titles = [section.title for section in page.sections]
    assert titles[:4] == ["Speed gain, last 7 days", "Self-hosted runners", "build-mac · VMs", "spare-mac · VMs"]
    speed = page.sections[0].rows
    assert speed[0].value == "21.7x faster (18 s vs 6 min)"
    assert speed[1].value == "2.2x faster (11 min vs 24 min)"
    spare = page.sections[3].rows
    assert next(row for row in spare if row.label == "Not read").value == "ssh: spare-mac did not answer"
    waits = next(section for section in page.sections if section.title == "Waiting for a runner").rows
    assert [row.label for row in waits] == ["Hosted macOS now", "Hosted, 7 days", "Self-hosted, 7 days"]
    history = page.sections[-1].rows
    assert any("waited 12 s" in (row.detail or "") for row in history)


def test_an_sm_before_host_falls_back_to_the_runners_alone(client, run):
    run.overrides[runners_command(HOSTS)] = (2, '{"error": "No such option: --host", "code": 2}', "")
    value = runners(client, "heinzel-mac", HOSTS)
    assert value.problem is None
    assert value.hosts == []
    assert ["status", "--runners"] in run.sm_calls()


def test_a_single_host_object_and_slower_runs_read_plainly(client, run):
    data = json.loads((FIXTURES / "runners.json").read_text())
    data["host"] = {"name": "build-mac", "vms": []}
    data["speed_7d"] = {"hosted": {"wait_median_minutes": 1, "run_median_minutes": 5},
                        "self_hosted": {"wait_median_minutes": 2}}  # fmt: skip
    run.overrides[runners_command(["build-mac"])] = (0, json.dumps(data), "")
    value = runners(client, "heinzel-mac", ["build-mac"])
    assert [host.name for host in value.hosts] == ["build-mac"]
    rows = runners_page(value).sections[0].rows
    assert (rows[0].value, rows[1].value) == ("2 min vs 1 min hosted", NONE)


# Chat and declarations


def test_the_chat_tab_is_a_placeholder():
    page = chat_page()
    assert page.commands == []
    assert "coming" in page.headline


def test_every_tab_has_a_page_and_only_beads_declares_writes():
    views = {let.route: let for let in module.lets if isinstance(let, ViewLet)}
    assert set(views) == {ROUTES[tab] for tab in TABS}
    assert {view.name for view in views.values() if view.actions} == {"beads"}
    assert set(BEAD_ACTIONS) == {"create", "comment", "priority", "close"}
    operations = {let.name: let for let in module.lets if isinstance(let, OperationLet)}
    for name in ("bead-create", "bead-comment", "bead-reprioritize", "bead-close-with"):
        assert operations[name].private
        assert not operations[name].read_only


def test_written_reports_a_problem_or_a_plain_done():
    assert written(Answer(None, Problem(kind="busy", message="sm is busy."), NOW)).message == "sm is busy."
    assert written(Answer({}, None, NOW)).model_dump() == {"ok": True, "message": "Done.", "bead": None}
