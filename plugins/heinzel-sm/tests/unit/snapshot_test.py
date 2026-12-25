"""Snapshots: the producer writes sm's answers to files, every Mac reads its own."""

import json
import os
import plistlib
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from heinzel import CardWidget, GraphicWidget, ListEntry, ListWidget
from sm_fakes import FakeRun

import heinzel_sm
from heinzel_sm import _flow, _flow_wire, _sm, _snapshot, reads_snapshots, snapshot_round
from heinzel_sm._facts import Reading
from heinzel_sm._models import Page, Problem, SmSettings
from heinzel_sm._present import age_words, aged, aged_page
from heinzel_sm._read import queue, releases, runners
from heinzel_sm._sm import SmClient
from heinzel_sm._snapshot import Snapshots, file_name

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)


@pytest.fixture
def settings(tmp_path, fake_sm):
    return SmSettings(executable=str(fake_sm), snapshot_dir=str(tmp_path / "snapshots"))


def local(settings):
    return Snapshots(settings)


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
            "status-performance.json",
            "status-releases.json",
        "status-runners.json", "status-activity.json", "status-metrics.json",
            "work-stats-by-worktree.json", "work-agents-list.json", "flow.json",
            "flow-history-days-1.json", "flow-history-days-90.json", "flow-hours-168.json",
        ]
    )  # fmt: skip
    live = SmClient(settings, run=FakeRun(), background=False)
    reader_run = FakeRun()
    stored = SmClient(settings, run=reader_run, background=False, snapshots=local(settings))
    cached, direct = releases(stored), releases(live)
    assert cached.metrics_at == stored.read("status", "--metrics").read_at
    assert direct.metrics_at == live.read("status", "--metrics").read_at
    times = {"read_at", "metrics_at"}
    assert cached.model_dump(exclude=times) == direct.model_dump(exclude=times)
    assert queue(stored).items == queue(live).items
    assert runners(stored, "heinzel-mac").jobs_total == 41
    assert reader_run.sm_calls() == []  # no sm ran for any of them


def test_a_round_reads_the_stages_of_verified_stable_releases_once(settings):
    class Published(FakeRun):
        def __call__(self, command, **options):
            if command[-2:] == ["why", "1.3.0"]:
                stages = [
                    {"name": name, "result": result, "end": "2026-01-02T09:00:00Z"}
                    for name, result in (
                        ("tag and release", "published"), ("PyPI", "success"),
                        ("acceptance", "success"), ("Mini follow", "LIVE-OK"),
                    )
                ]  # fmt: skip
                return subprocess.CompletedProcess(command, 0, json.dumps({"version": "1.3.0", "stages": stages}), "")
            done = super().__call__(command, **options)
            if command[-2:] == ["status", "--activity"]:
                rows = [{"repo": "example-org/heinzel", "tag": "v1.3.0", "published_at": "2026-01-02T09:00:00Z"}]
                done.stdout = json.dumps({"releases": rows})
            return done

    run = Published()
    assert "why-1.3.0.json" in snapshot_round(settings, run=run)
    again = Published()
    assert "why-1.3.0.json" not in snapshot_round(settings, run=again)


def test_which_macs_read_snapshots(tmp_path, monkeypatch):
    monkeypatch.setattr(_snapshot, "agent_path", lambda home=None: tmp_path / "agent.plist")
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
    assert plist["ProgramArguments"][-3:] == ["sm", "snapshot", "--scheduled"]
    assert (plist["StartInterval"], plist["RunAtLoad"]) == (60, True)
    assert plist["WatchPaths"] == [str(tmp_path / "s" / "refresh")]


def test_install_loads_the_agent_into_the_session_and_remove_unloads_it(tmp_path):
    settings = SmSettings(snapshot_dir=str(tmp_path / "s"))
    calls = []

    def run(command, **options):
        calls.append(command[:2])
        return subprocess.CompletedProcess(command, 0, "", "")

    path = _snapshot.install(settings, run=run, home=tmp_path)
    plist = plistlib.loads(path.read_bytes())
    assert plist["Label"] == _snapshot.LABEL
    assert plist["ProgramArguments"] == [sys.executable, "-B", "-m", "heinzel", "sm", "snapshot", "--scheduled"]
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
    ("minutes", "words"), [(0, "under 1 min ago"), (4, "4 min ago"), (89, "89 min ago"), (200, "3 h ago")]
)
def test_age_in_words(minutes, words):
    assert age_words(NOW - timedelta(minutes=minutes), NOW) == words


def test_cards_show_their_age_and_turn_stale_after_the_limit():
    card = GraphicWidget(label="Heinzel releases", value="1.4.3", caption="candidate CI", tone="ok")
    fresh = aged(card, NOW - timedelta(minutes=2), NOW, 5)
    assert (fresh.label, fresh.caption, fresh.tone) == ("Heinzel releases · 2m ago", "candidate CI", "ok")
    assert aged(card, NOW, NOW, 5).label == card.label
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


@pytest.mark.parametrize("kind", ["timeout", "busy"])
def test_a_transient_problem_keeps_the_last_good_answer_and_records_the_problem(settings, kind):
    folder = _snapshot.directory(settings)
    _snapshot.save(folder, ("why", "1.4.3"), {"stages": []}, None, NOW)
    later = NOW + timedelta(minutes=4)
    problem = Problem(kind=kind, message="sm why 1.4.3 gave no answer within 180 s.")
    path = _snapshot.save(folder, ("why", "1.4.3"), None, problem, later)
    document = json.loads(path.read_text())
    assert document["last_error"] == {"at": later.isoformat(), "problem": problem.model_dump()}
    assert local(settings).load(("why", "1.4.3"), later) == ({"stages": []}, None, NOW)  # true facts, honestly aged


def test_a_lasting_problem_or_no_earlier_answer_is_written_as_the_problem(settings):
    folder = _snapshot.directory(settings)
    timeout = Problem(kind="timeout", message="slow")
    _snapshot.save(folder, ("why", "main"), None, timeout, NOW)
    assert local(settings).load(("why", "main"), NOW) == (None, timeout, NOW)
    _snapshot.save(folder, ("why",), {"queue": None}, None, NOW)
    signed_out = Problem(kind="signed-out", message="The GitHub CLI (gh) is signed out on this Mac.")
    _snapshot.save(folder, ("why",), None, signed_out, NOW)
    assert local(settings).load(("why",), NOW) == (None, signed_out, NOW)


def test_a_view_in_snapshot_mode_reads_the_newest_file_every_time(settings):
    folder = _snapshot.directory(settings)
    reader = SmClient(settings, run=FakeRun(), snapshots=local(settings))  # background, as in the app
    _snapshot.save(folder, ("why",), {"n": 1}, None, NOW)
    assert reader.read("why").data == {"n": 1}
    _snapshot.save(folder, ("why",), {"n": 2}, None, NOW + timedelta(seconds=5))
    assert reader.read("why").data == {"n": 2}


def test_the_producer_runs_the_slow_statistics_only_when_their_file_is_older_than_their_cadence(settings):
    snapshot_round(settings, run=FakeRun())
    run = FakeRun()
    snapshot_round(settings, run=run)
    assert ["status", "--activity"] not in run.sm_calls()
    assert ["status", "--runners"] in run.sm_calls()  # every other read runs in every round
    path = _snapshot.directory(settings) / "status-activity.json"
    document = json.loads(path.read_text())
    old = datetime.now(UTC) - timedelta(seconds=settings.stats_cache_seconds + 1)
    path.write_text(json.dumps(document | {"generated_at": old.isoformat()}))
    run = FakeRun()
    snapshot_round(settings, run=run)
    assert ["status", "--activity"] in run.sm_calls()


@pytest.fixture
def producer_time(monkeypatch):
    stamp = NOW

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return stamp.astimezone(tz)

    def advance(seconds):
        nonlocal stamp
        stamp = NOW + timedelta(seconds=seconds)
        return stamp

    monkeypatch.setattr(heinzel_sm, "now", lambda: stamp)
    monkeypatch.setattr(_sm, "datetime", FrozenDateTime)
    return advance


def test_scheduled_rounds_refresh_only_workers_and_the_flow_between_regular_rounds(settings, producer_time):
    regular, statistics = [], []
    for second in range(0, 661, 60):
        producer_time(second)
        run = FakeRun()
        snapshot_round(settings, scheduled=True, run=run)
        calls = run.sm_calls()
        assert calls.count(list(_flow_wire.AGENTS)) == calls.count(["flow"]) == 1
        assert snapshot_round(settings, scheduled=True, run=FakeRun()) == []
        if ["status", "--runners"] in calls:
            regular.append(second)
        if ["status", "--activity"] in calls:
            assert ["status", "--metrics"] in calls
            statistics.append(second)
        if second % 300:
            assert calls == [["flow"], list(_flow_wire.AGENTS)]
            assert len(run.calls) == 2
    assert regular == [0, 300, 600]
    assert statistics == [0, 600]


def test_manual_round_stays_explicit_and_refresh_file_wakes_a_full_round(settings, producer_time):
    snapshot_round(settings, scheduled=True, run=FakeRun())
    producer_time(30)
    manual = FakeRun()
    snapshot_round(settings.model_copy(update={"read_from": "sm"}), run=manual)
    assert ["why", "main"] in manual.sm_calls()
    assert snapshot_round(settings, scheduled=True, run=FakeRun()) == []

    folder = _snapshot.directory(settings)
    request = folder / _snapshot.REFRESH
    request.touch()
    stamp = producer_time(91).timestamp()
    os.utime(request, (stamp, stamp))
    run = FakeRun()
    snapshot_round(settings, scheduled=True, run=run)
    assert ["why", "main"] in run.sm_calls()
    assert snapshot_round(settings, scheduled=True, run=FakeRun()) == []
    stamp = producer_time(100).timestamp()
    os.utime(request, (stamp, stamp))
    throttled = FakeRun()
    assert snapshot_round(settings, scheduled=True, run=throttled) == []
    assert throttled.calls == []
    producer_time(151)
    delayed = FakeRun()
    snapshot_round(settings, scheduled=True, run=delayed)
    assert ["why", "main"] in delayed.sm_calls()


def test_a_scheduled_wake_does_not_overlap_a_live_producer(settings):
    with _snapshot.producer_lock(_snapshot.directory(settings), wait=True) as acquired:
        assert acquired
        run = FakeRun()
        assert snapshot_round(settings, scheduled=True, run=run) == []
        assert run.calls == []


@pytest.mark.parametrize("failure", [(75, "", ""), subprocess.TimeoutExpired("sm", 15)])
def test_worker_failures_keep_observation_times_and_retry_on_the_next_minute(settings, producer_time, failure):
    args = _flow_wire.AGENTS
    first = {"agent": "Aster", "state": "running", "seen": NOW.isoformat()}
    snapshot_round(settings, scheduled=True, run=FakeRun({args: (0, json.dumps({"agents": [first]}), "")}))

    class OfflineWorker(FakeRun):
        def __call__(self, command, **options):
            assert options["env"]["UV_OFFLINE"] == "1"
            assert options["cwd"] == Path.home()
            assert options["stdin"] == subprocess.DEVNULL
            assert options["timeout"] == 15
            return super().__call__(command, **options)

    later = producer_time(60)
    missed = OfflineWorker({args: failure})
    assert snapshot_round(settings, scheduled=True, run=missed) == ["flow.json", file_name(args)]
    data, problem, observed = local(settings).load(args, later)
    assert observed == NOW
    assert data["agents"][0]["seen"] == NOW.isoformat()
    assert problem is None
    assert missed.sm_calls() == [["flow"], list(args)]
    assert len(missed.calls) == 2

    producer_time(119)
    assert snapshot_round(settings, scheduled=True, run=OfflineWorker()) == []
    at = producer_time(120)
    refreshed = first | {"seen": at.isoformat()}
    snapshot_round(settings, scheduled=True, run=OfflineWorker({args: (0, json.dumps({"agents": [refreshed]}), "")}))
    reader = SmClient(settings, snapshots=local(settings))
    answer = reader.read(*args)
    assert answer.read_at == at
    assert answer.data["agents"][0]["seen"] == at.isoformat()

    for elapsed, expected in [(599, 1), (600, None)]:
        current = at + timedelta(seconds=elapsed)
        report = Reading("Agents", "sm work agents list", answer, current, 15)
        agents, _ = _flow._agents(report, set(), current, tracked=True)
        assert agents.count == expected


@pytest.mark.parametrize("overrides", [{"snapshot_host": "build-mac"}, {"read_from": "sm"}])
def test_scheduled_wakes_skip_remote_and_explicit_direct_reads(settings, overrides):
    target = settings.model_copy(update=overrides)
    run = FakeRun()
    assert snapshot_round(target, scheduled=True, run=run) == []
    assert run.calls == []
    assert not _snapshot.directory(target).exists()


def over_ssh(settings, *answers):
    calls, ticks = [], [0.0]
    pending = list(answers)

    def run(line, **_):
        calls.append(line)
        code, text = pending.pop(0)
        return subprocess.CompletedProcess(line, code, text, "")

    remote = settings.model_copy(update={"snapshot_host": "build-mac", "snapshot_dir": "~/Library/Caches/heinzel-sm"})
    return Snapshots(remote, run=run, clock=lambda: ticks[0]), calls, ticks


def test_a_mac_reads_another_macs_snapshot_over_ssh_and_keeps_it_while_that_mac_is_away(settings):
    text = _snapshot.save(_snapshot.directory(settings), ("why",), {"queue": None}, None, NOW).read_text()
    snapshots, calls, ticks = over_ssh(settings, (0, text), (255, ""))
    assert snapshots.load(("why",), NOW) == ({"queue": None}, None, NOW)
    assert calls[0][-2:] == ["build-mac", "cat -- Library/Caches/heinzel-sm/why.json"]
    snapshots.load(("why",), NOW)  # within a minute: no second connection
    assert len(calls) == 1
    ticks[0] = 61.0
    assert snapshots.load(("why",), NOW) == ({"queue": None}, None, NOW)  # its old time: it ages into stale
    assert len(calls) == 2


@pytest.mark.parametrize(("code", "kind"), [(255, "failed"), (1, "no-snapshot")])
def test_without_a_snapshot_from_the_other_mac_the_card_says_why(settings, code, kind):
    data, problem, _ = over_ssh(settings, (code, ""))[0].load(("why",), NOW)
    assert data is None
    assert (problem.kind, "build-mac" in problem.message) == (kind, True)


def test_a_mac_that_reads_another_mac_runs_no_round(settings):
    remote = settings.model_copy(update={"snapshot_host": "build-mac"})
    assert reads_snapshots(remote)
    assert snapshot_round(remote, run=FakeRun()) == []


def test_a_host_that_ssh_would_read_as_an_option_is_refused():
    with pytest.raises(ValueError, match="snapshot_host"):
        SmSettings(snapshot_host="-oProxyCommand=x")


def test_failed_runner_refresh_keeps_the_sample_time_but_marks_the_counts_unknown(settings):
    folder = _snapshot.directory(settings)
    args = ("status", "--runners")
    data = {"runners": [], "jobs_now": [], "hosts": [{"name": "mini", "slots": 2}], "this_host": {"driver": "mini"}}
    _snapshot.save(folder, args, data, None, NOW)
    _snapshot.save(folder, args, None, Problem(kind="busy", message="private"), NOW + timedelta(minutes=1))
    value = runners(SmClient(settings, run=FakeRun(), background=False, snapshots=local(settings)), "heinzel-mac")
    assert value.read_at == NOW
    assert not value.registrations_complete
    assert not value.jobs_complete
    assert "private" not in value.model_dump_json()
