"""Snapshots: the producer writes sm's answers to files, every Mac reads them, locally or over ssh."""

import json
import plistlib
import subprocess
from datetime import UTC, datetime, timedelta

import pytest
from heinzel import CardWidget, GraphicWidget, ListEntry, ListWidget
from sm_fakes import FakeRun

from heinzel_sm import _snapshot, reads_snapshots, snapshot_round
from heinzel_sm._models import Page, Problem, SmSettings
from heinzel_sm._present import age_words, aged, aged_page
from heinzel_sm._read import beads, queue, releases, runners
from heinzel_sm._sm import SmClient, bead_note, ssh_problem
from heinzel_sm._snapshot import Snapshots, file_name

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)


@pytest.fixture
def settings(tmp_path, fake_sm):
    return SmSettings(executable=str(fake_sm), snapshot_dir=str(tmp_path / "snapshots"))


def local(settings):
    return Snapshots(settings, ssh_problem=ssh_problem)


@pytest.mark.parametrize(
    ("args", "name"),
    [
        (("why",), "why.json"),
        (("why", "1.4.3"), "why-1.4.3.json"),
        (("status", "--runners", "--host", "build-mac"), "status-runners-host-build-mac.json"),
        (("queue", "list"), "queue-list.json"),
    ],
)
def test_each_command_has_its_file(args, name):
    assert file_name(args) == name


def test_a_saved_answer_reads_back_with_the_time_it_was_read(settings):
    folder = _snapshot.directory(settings)
    path = _snapshot.save(folder, ("why",), {"queue": None}, None, NOW)
    document = json.loads(path.read_text())
    assert document["command"] == "sm --format json why"
    assert (document["exit_code"], document["data"], document["format"]) == (0, {"queue": None}, 1)
    assert local(settings).load(("why",), NOW + timedelta(minutes=3)) == ({"queue": None}, None, NOW)
    assert [p.name for p in folder.iterdir()] == ["why.json"]  # no temporary file is left


def test_a_saved_problem_reads_back_as_that_problem(settings):
    problem = Problem(kind="signed-out", message="The GitHub CLI (gh) is signed out on this Mac.", fix="gh auth login")
    _snapshot.save(_snapshot.directory(settings), ("why", "main"), None, problem, NOW)
    assert local(settings).load(("why", "main"), NOW) == (None, problem, NOW)


def test_no_file_or_a_broken_one_is_a_readable_problem(settings):
    data, problem, _ = local(settings).load(("why",), NOW)
    assert data is None
    assert problem is not None
    assert (problem.kind, problem.fix) == ("no-snapshot", "Start the producer on this Mac: `hz sm producer-install`.")
    folder = _snapshot.directory(settings)
    folder.mkdir(parents=True)
    (folder / "why.json").write_text("{not json")
    assert local(settings).load(("why",), NOW)[1].kind == "failed"
    (folder / "why.json").write_text(json.dumps({"generated_at": NOW.isoformat(), "exit_code": 1, "error": "boom"}))
    assert local(settings).load(("why",), NOW)[1].message == "sm why failed: boom"


def test_a_round_writes_every_read_and_the_cards_read_the_same_from_files(settings):
    run = FakeRun()
    names = snapshot_round(settings, run=run)
    assert names == sorted(
        [
            "why.json", "release.json", "why-1.4.3.json", "why-1.4.2.json", "queue-list.json", "why-main.json",
            "status-runners.json", "status-activity.json",
        ]
    )  # fmt: skip
    live = SmClient(settings, run=FakeRun(), background=False)
    reader_run = FakeRun()
    stored = SmClient(settings, run=reader_run, background=False, snapshots=local(settings))
    assert releases(stored).model_dump(exclude={"read_at"}) == releases(live).model_dump(exclude={"read_at"})
    assert queue(stored).items == queue(live).items
    assert runners(stored, "heinzel-mac").jobs_total == 41
    assert reader_run.sm_calls() == []  # no sm ran for any of them
    beads(stored)
    assert reader_run.sm_calls() == [["work", "list", "all"]]  # beads stay live: bd needs no gh


def test_a_write_asks_the_producer_for_a_round(settings):
    run = FakeRun({tuple(bead_note("ex-1", "seen")): (0, '{"bead": "ex-1"}', "")})
    client = SmClient(settings, run=run, background=False, snapshots=local(settings))
    client.write(bead_note("ex-1", "seen"))
    assert (_snapshot.directory(settings) / _snapshot.REFRESH).exists()


# Over ssh


class Ssh:
    """Stands in for subprocess.run with ssh: `cat` answers from `files`, `touch` is recorded."""

    def __init__(self, files=None, code=0, stderr=""):
        self.files = files or {}
        self.code = code
        self.stderr = stderr
        self.calls = []

    def __call__(self, command, **options):
        self.calls.append(command)
        assert command[1:3] == ["-o", "BatchMode=yes"]
        words = command[-1].split()
        if self.code:
            return subprocess.CompletedProcess(command, self.code, "", self.stderr)
        if words[0] == "cat":
            if words[2] in self.files:
                return subprocess.CompletedProcess(command, 0, self.files[words[2]], "")
            return subprocess.CompletedProcess(command, 1, "", "No such file or directory")
        return subprocess.CompletedProcess(command, 0, "", "")


def remote_settings():
    return SmSettings(remote="mini")


def test_over_ssh_the_file_is_read_with_cat_from_the_home_folder():
    document = {"generated_at": NOW.isoformat(), "exit_code": 0, "data": {"rows": []}}
    run = Ssh({"Library/Caches/heinzel-sm/why.json": json.dumps(document)})
    snapshots = Snapshots(remote_settings(), run=run, ssh_problem=ssh_problem)
    assert snapshots.load(("why",), NOW) == ({"rows": []}, None, NOW)
    assert run.calls[0][-2:] == ["mini", "cat -- Library/Caches/heinzel-sm/why.json"]
    snapshots.refresh()
    assert run.calls[-1][-1] == "touch -- Library/Caches/heinzel-sm/refresh"


@pytest.mark.parametrize(
    ("code", "stderr", "kind"),
    [
        (255, "Permission denied (publickey).", "ssh-key"),
        (255, "ssh: connect to host mini port 22: Operation timed out", "unreachable"),
        (0, "", "no-snapshot"),
    ],
)
def test_ssh_and_missing_files_are_readable_states(code, stderr, kind):
    snapshots = Snapshots(remote_settings(), run=Ssh(code=code, stderr=stderr), ssh_problem=ssh_problem)
    problem = snapshots.load(("why",), NOW)[1]
    assert problem is not None
    assert problem.kind == kind
    assert "mini" in problem.message


def test_an_ssh_that_hangs_or_cannot_start_is_a_problem_not_a_crash():
    def hang(command, **options):
        raise subprocess.TimeoutExpired(command, 20)

    def absent(command, **options):
        raise FileNotFoundError(2, "No such file or directory")

    assert Snapshots(remote_settings(), run=hang, ssh_problem=ssh_problem).load(("why",), NOW)[1].kind == "unreachable"
    assert Snapshots(remote_settings(), run=absent, ssh_problem=ssh_problem).load(("why",), NOW)[1].kind == "failed"
    Snapshots(remote_settings(), run=hang, ssh_problem=ssh_problem).refresh()  # best effort, no error


def test_which_macs_read_snapshots(tmp_path, monkeypatch):
    monkeypatch.setattr(_snapshot, "agent_path", lambda home=None: tmp_path / "agent.plist")
    assert reads_snapshots(SmSettings(remote="mini"))
    assert reads_snapshots(SmSettings(read_from="snapshots"))
    assert not reads_snapshots(SmSettings(read_from="sm"))
    assert not reads_snapshots(SmSettings())
    (tmp_path / "agent.plist").write_text("x")
    assert reads_snapshots(SmSettings())


# The agent


def test_the_agent_runs_a_round_every_minute_and_on_refresh(tmp_path):
    settings = SmSettings(snapshot_dir=str(tmp_path / "s"))
    plist = _snapshot.agent(settings, ["/opt/hz/python", "-m", "heinzel", "sm", "snapshot"])
    assert plist["Label"] == "app.heinzel.sm.snapshots"
    assert plist["ProgramArguments"][-2:] == ["sm", "snapshot"]
    assert (plist["StartInterval"], plist["RunAtLoad"]) == (60, True)
    assert plist["WatchPaths"] == [str(tmp_path / "s" / "refresh")]


def test_install_loads_the_agent_into_the_session_and_remove_unloads_it(tmp_path):
    settings = SmSettings(snapshot_dir=str(tmp_path / "s"))
    calls = []

    def run(command, **options):
        calls.append(command[:2])
        return subprocess.CompletedProcess(command, 0, "", "")

    path = _snapshot.install(settings, run=run, home=tmp_path)
    assert plistlib.loads(path.read_bytes())["Label"] == _snapshot.LABEL
    assert calls == [["/bin/launchctl", "bootout"], ["/bin/launchctl", "bootstrap"]]
    assert _snapshot.remove(run=run, home=tmp_path)
    assert not path.exists()
    assert not _snapshot.remove(run=run, home=tmp_path)


def test_a_refused_agent_is_an_error(tmp_path):
    def run(command, **options):
        return subprocess.CompletedProcess(command, 5, "", "Bootstrap failed: 5: Input/output error")

    with pytest.raises(RuntimeError, match="Bootstrap failed"):
        _snapshot.install(SmSettings(snapshot_dir=str(tmp_path / "s")), run=run, home=tmp_path)


# How old


@pytest.mark.parametrize(
    ("minutes", "words"), [(0, "just now"), (4, "4 min ago"), (89, "89 min ago"), (200, "3 h ago")]
)
def test_age_in_words(minutes, words):
    assert age_words(NOW - timedelta(minutes=minutes), NOW) == words


def test_cards_show_their_age_and_turn_stale_after_the_limit():
    card = GraphicWidget(label="Heinzel releases", value="1.4.3", caption="candidate CI", tone="ok")
    fresh = aged(card, NOW - timedelta(minutes=2), NOW, 5)
    assert (fresh.caption, fresh.tone) == ("candidate CI · 2 min ago", "ok")
    stale = aged(card, NOW - timedelta(minutes=12), NOW, 5)
    assert (stale.caption, stale.tone) == ("Stale, from 12 min ago · candidate CI", "warn")
    listed = ListWidget(title="Merge queue · 2 in it", items=[ListEntry(text="2041")])
    assert aged(listed, NOW - timedelta(minutes=1), NOW, 5).title == "Merge queue · 2 in it · 1 min ago"
    assert aged(listed, NOW - timedelta(minutes=9), NOW, 5).title == "Stale, 9 min ago · Merge queue · 2 in it"
    problem = CardWidget(title="Heinzel releases", body="sm is busy.")
    assert aged(problem, NOW - timedelta(minutes=30), NOW, 5) is problem
    assert aged(card, None, NOW, 5) is card


def test_a_stale_page_says_so_first():
    page = Page(title="Queue", headline="2 in the queue", tone="ok", summary="Main is green.", commands=[],
                read_at=NOW - timedelta(minutes=7))  # fmt: skip
    old = aged_page(page, NOW, 5)
    assert old.tone == "warn"
    assert old.summary == (
        "Stale: these facts are from 7 min ago; the snapshot producer may have stopped. Main is green."
    )
    assert aged_page(page, NOW, 10) is page
