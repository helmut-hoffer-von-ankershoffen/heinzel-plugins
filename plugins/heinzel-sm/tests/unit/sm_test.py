"""sm runs read only, once a minute at most, and every failure is a problem a person can act on."""

import subprocess
import time

import pytest
from sm_fakes import FakeRun

from heinzel_sm._models import SmSettings
from heinzel_sm._sm import TIMEOUT_SECONDS, SmClient, allowed, executable

pytestmark = pytest.mark.unit


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def settings(fake_sm):
    return SmSettings(executable=str(fake_sm))


@pytest.mark.parametrize(
    "args",
    [
        ("why",),
        ("release",),
        ("why", "main"),
        ("why", "1.4.3"),
        ("why", "0.9.99rc1"),
        ("why", "1.0.0rc2"),
        ("queue", "list"),
        ("status", "--runners"),
    ],
)
def test_read_only_commands_are_allowed(args):
    assert allowed(args)


@pytest.mark.parametrize(
    "args",
    [
        ("release", "1.4.3"),
        ("ship", "12"),
        ("queue", "add", "12"),
        ("queue", "drop", "12"),
        ("why", "12", "--fix"),
        ("why", "fix/topic"),
        ("why", "0.9.99rc0"),
        ("why", "0.9.99rc"),
        ("status", "--write"),
        ("alarm", "ack", "x"),
        (),
    ],
)
def test_anything_else_is_refused_before_it_runs(args, settings):
    run = FakeRun()
    with pytest.raises(ValueError, match="not a read-only command"):
        SmClient(settings, run=run).read(*args)
    assert run.calls == []
    assert not allowed(args)


def test_every_command_asks_for_json_and_reads_nothing_from_stdin(settings, fake_sm):
    run = FakeRun()
    answer = SmClient(settings, run=run, background=False).read("why", "main")
    assert answer.problem is None
    assert answer.data["runs"][0]["run"] == 9100000201
    assert run.calls == [[str(fake_sm), "--format", "json", "why", "main"]]


def test_an_answer_is_reused_within_the_cache_time_and_asked_again_after(settings):
    run, clock = FakeRun(), Clock()
    client = SmClient(settings, run=run, clock=clock, background=False)
    client.read("release")
    clock.now += 299
    client.read("release")
    assert run.sm_calls() == [["release"]]
    clock.now += 2
    client.read("release")
    assert run.sm_calls() == [["release"], ["release"]]


def test_a_cold_glance_returns_while_one_release_read_runs(settings):
    from threading import Event

    started, finish = Event(), Event()
    fake = FakeRun()

    def delayed(*args, **kwargs):
        started.set()
        assert finish.wait(2)
        return fake(*args, **kwargs)

    client = SmClient(settings, run=delayed)
    try:
        assert client.read("release", wait=False).data is None
        assert started.wait(2)
        assert client.read("release", wait=False).data is None
    finally:
        finish.set()
    assert client.read("release").data["candidate"] == "1.4.3"
    assert fake.sm_calls() == [["release"]]


def test_a_stale_answer_is_served_at_once_while_one_refresh_runs(settings):
    run, clock = FakeRun(), Clock()
    client = SmClient(settings, run=run, clock=clock, background=True)
    first = client.read("release")
    clock.now += 360
    assert client.read("release") is first  # served stale, without waiting for sm
    gate = client._running[("release",)]
    for _ in range(500):  # the refresh holds its gate until the new answer is stored
        if len(run.sm_calls()) == 2 and not gate.locked():
            break
        time.sleep(0.01)
    assert run.sm_calls() == [["release"], ["release"]]
    assert client.read("release") is not first


def test_the_setting_wins_then_sm_on_path_then_uvx(tmp_path, monkeypatch, fake_sm):
    assert executable(SmSettings(executable=str(fake_sm))) == [str(fake_sm)]
    assert executable(SmSettings(executable=str(tmp_path / "nowhere"))) is None
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    uvx = bin_dir / "uvx"
    uvx.write_text("#!/bin/sh\n")
    uvx.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setattr("heinzel_sm._sm.EXTRA_PATH", ())
    assert executable(SmSettings()) == [str(uvx), "--from", "steuermaschine", "--with", "steuermaschine-heinzel", "sm"]
    (bin_dir / "sm").write_text("#!/bin/sh\n")
    (bin_dir / "sm").chmod(0o755)
    assert executable(SmSettings()) == [str(bin_dir / "sm")]


def test_a_missing_sm_is_a_problem_with_the_install_command(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr("heinzel_sm._sm.EXTRA_PATH", ())
    run = FakeRun()
    answer = SmClient(SmSettings(), run=run).read("why")
    assert answer.data is None
    assert answer.problem.kind == "missing"
    assert "uv tool install steuermaschine" in answer.problem.fix
    assert run.calls == []


def test_an_sm_without_runners_asks_for_a_newer_sm(settings):
    missing = (2, '{"error": "No such option: --runners (Possible options: --owner)", "code": 2}', "")
    answer = SmClient(settings, run=FakeRun({("status", "--runners"): missing})).read("status", "--runners")
    assert answer.problem.kind == "outdated"
    assert answer.problem.message == "Needs sm ≥ the version with --runners."


def test_a_signed_out_gh_is_named(settings, monkeypatch):
    monkeypatch.setattr("heinzel_sm._sm.shutil.which", lambda name, path=None: f"/fake/{name}")
    failed = (1, "", "error: GitHub API request failed")
    answer = SmClient(settings, run=FakeRun({("why",): failed}, gh_signed_in=False)).read("why")
    assert answer.problem.kind == "signed-out"
    assert answer.problem.fix == "Sign in on this Mac with `gh auth login`."


def test_sm_saying_gh_is_signed_out_is_enough(settings, monkeypatch):
    monkeypatch.setattr("heinzel_sm._sm.shutil.which", lambda name, path=None: f"/fake/{name}")
    failed = (1, '{"error": "To get started with GitHub CLI, please run:  gh auth login", "code": 1}', "")
    run = FakeRun({("why",): failed})
    assert SmClient(settings, run=run).read("why").problem.kind == "signed-out"
    assert all(call[1:3] != ["auth", "status"] for call in run.calls)


def test_a_missing_gh_is_named(settings, monkeypatch):
    monkeypatch.setattr("heinzel_sm._sm.shutil.which", lambda name, path=None: None if name == "gh" else f"/x/{name}")
    answer = SmClient(settings, run=FakeRun({("why",): (1, "", "gh: command not found")})).read("why")
    assert answer.problem.kind == "gh-missing"
    assert "gh auth login" in answer.problem.fix


def test_busy_timeout_and_other_failures_are_readable(settings, monkeypatch):
    monkeypatch.setattr("heinzel_sm._sm.shutil.which", lambda name, path=None: f"/fake/{name}")
    run = FakeRun(
        {
            ("why",): (75, "", "busy"),
            ("release",): subprocess.TimeoutExpired("sm", TIMEOUT_SECONDS),
            ("why", "main"): (0, "not json", ""),
            ("queue", "list"): (3, "", "the queue state file is unreadable\n"),
            ("why", "1.4.3"): OSError(8, "Exec format error"),
        }
    )
    client = SmClient(settings, run=run, background=False)
    assert client.read("why").problem.kind == "busy"
    assert client.read("release").problem.kind == "timeout"
    assert client.read("why", "main").problem.message == "sm why main failed: not json"
    assert client.read("queue", "list").problem.message == "sm queue list failed: the queue state file is unreadable"
    assert client.read("why", "1.4.3").problem.message == "sm could not start: Exec format error."


def test_a_gh_that_cannot_answer_leaves_sms_own_error(settings, monkeypatch):
    monkeypatch.setattr("heinzel_sm._sm.shutil.which", lambda name, path=None: f"/fake/{name}")

    class Hanging(FakeRun):
        def __call__(self, command, **options):
            if command[1:3] == ["auth", "status"]:
                raise subprocess.TimeoutExpired(command, 30)
            return super().__call__(command, **options)

    answer = SmClient(settings, run=Hanging({("why",): (1, "", "boom")})).read("why")
    assert answer.problem.kind == "failed"
    assert answer.problem.message == "sm why failed: boom"
