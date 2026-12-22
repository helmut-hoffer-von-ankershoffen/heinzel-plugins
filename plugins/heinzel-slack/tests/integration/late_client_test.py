"""The bundled SDK loads on the first Slack operation, from the files the plugin started with, or that use fails."""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

TESTS = Path(__file__).resolve().parents[1]
SOURCE = TESTS.parent / "src/heinzel_slack"
PRELUDE = """
import json, sys
from pathlib import Path
root, tests, state = sys.argv[1:4]
sys.path[:0] = [root, tests]
import heinzel_slack as plugin
from heinzel import ChannelNotice, Credentials, HeinzelError, Settings

LATE = ("heinzel_slack._client", "heinzel_slack._sdk", "heinzel_slack._vendor")
late = lambda: sorted(name for name in sys.modules if name.startswith(LATE))

class Memory:
    name = "memory"
    def get(self, service, name):
        return "xoxb-fictional"
    def set(self, service, name, value): ...
    def delete(self, service, name):
        return True

settings = plugin.SlackSettings(owner="U0OWNER01", team="T0TEAM001", bot_enabled=True)
declared = [("slack", plugin.BOT_TOKEN), ("slack", plugin.APP_TOKEN)]
transport = plugin.Transport(settings, Credentials(Memory(), declared))
service = plugin.SlackService(settings, transport, Settings(state_dir=Path(state)))
channel = plugin.SlackChannel(service)
client_file = Path(plugin.__file__).parent / "_client.py"
notice = ChannelNotice(key="k", helper="Lotte", title="Ready", body="Fixture.", route="")
"""


def run(tmp_path: Path, body: str) -> dict:
    """Run `body` in a fresh process on a private copy of the plugin, which it may change."""
    root = tmp_path / "site"
    if not root.exists():  # a second run is the restart: the same files, a new process
        root.mkdir()
        subprocess.run(["/bin/cp", "-R", str(SOURCE), str(root)], check=True, timeout=30)  # noqa: S603
    script = tmp_path / "script.py"
    script.write_text(PRELUDE + textwrap.dedent(body))
    done = subprocess.run(  # noqa: S603 - this interpreter and a fixed script
        [sys.executable, "-I", "-B", str(script), str(root), str(TESTS), str(tmp_path / "state")],
        capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout)


def test_start_and_offline_reads_load_no_sdk_module_and_the_first_call_loads_it(tmp_path):
    seen = run(
        tmp_path,
        """
        service.checks(); service.about(); channel.available(); plugin.listen_job(service)
        idle = late()
        transport.web()
        print(json.dumps({"idle": idle, "used": len(late()), "file": sys.modules["heinzel_slack"].__file__}))
        """,
    )
    assert seen["file"].startswith(str(tmp_path))
    assert seen["idle"] == []
    assert seen["used"] > 30


@pytest.mark.parametrize("damage", ["raise SystemError('newer')", "def half(:"])
def test_changed_files_refuse_the_first_use_before_any_mark_and_the_next_try_works(tmp_path, damage):
    seen = run(
        tmp_path,
        f"""
        import os
        before, stat = client_file.read_bytes(), client_file.stat()
        client_file.write_bytes(before + {damage!r}.encode())
        receipt = channel.deliver(notice)
        marked, loaded = service.store.delivery("k"), late()
        client_file.write_bytes(before)
        os.utime(client_file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        transport.web()
        print(json.dumps({{"status": receipt.status, "detail": receipt.detail, "marked": marked, "loaded": loaded,
                          "used": len(late())}}))
        """,
    )
    assert seen["status"] == "refused"
    assert "Restart Heinzel" in seen["detail"]
    assert (seen["marked"], seen["loaded"]) == (None, [])
    assert seen["used"] > 30


def test_an_update_during_the_import_is_refused_and_leaves_nothing_loaded(tmp_path):
    seen = run(
        tmp_path,
        """
        from importlib.abc import MetaPathFinder
        class UpdateNow(MetaPathFinder):
            def find_spec(self, name, path=None, target=None):
                if name == "heinzel_slack._vendor.slack_sdk.web":
                    client_file.write_bytes(client_file.read_bytes() + b"# newer")
        sys.meta_path.insert(0, UpdateNow())
        try:
            transport.web()
        except HeinzelError as error:
            print(json.dumps({"error": str(error), "loaded": late()}))
        """,
    )
    assert "Restart Heinzel" in seen["error"]
    assert seen["loaded"] == []


def test_an_import_that_fails_once_names_the_error_type_only_and_the_next_try_works(tmp_path):
    seen = run(
        tmp_path,
        """
        from importlib.abc import MetaPathFinder
        class Once(MetaPathFinder):
            left = 1
            def find_spec(self, name, path=None, target=None):
                if name == "heinzel_slack._vendor.slack_sdk.socket_mode" and self.left:
                    self.left = 0
                    raise OSError("/private/place too many open files")
        sys.meta_path.insert(0, Once())
        errors = []
        for _ in range(2):
            try:
                transport.web()
            except HeinzelError as error:
                errors.append(str(error))
        print(json.dumps({"errors": errors, "used": len(late())}))
        """,
    )
    assert len(seen["errors"]) == 1
    assert "(OSError)" in seen["errors"][0]
    assert "/private/place" not in seen["errors"][0]
    assert seen["used"] > 30


HEALTH = """
import logging
logged = []
class Keep(logging.Handler):
    def emit(self, record):
        logged.append([record.levelname, record.getMessage()])
logging.getLogger("heinzel_slack").addHandler(Keep())
def health():
    return [[c.status.value, c.detail, c.fix] for c in service.checks() if c.status.value != "up"]
"""


def test_health_says_restart_before_any_send_and_clears_after_the_restart(tmp_path):
    body = """
    before = health()
    updated = Path(state).parent / "updated"
    if not updated.exists():
        client_file.write_bytes(client_file.read_bytes() + b"# newer")
        updated.touch()
    after = [health(), health()]
    unloaded = late()
    receipt = channel.deliver(notice).status if after[0] else "not tried"
    print(json.dumps({"before": before, "after": after, "unloaded": unloaded, "receipt": receipt, "logged": logged}))
    """
    stale = run(tmp_path, HEALTH + textwrap.dedent(body))
    assert stale["before"] == []
    assert stale["after"][0] == stale["after"][1]
    [[status, detail, fix]] = stale["after"][0]
    assert (status, fix) == ("degraded", "Restart Heinzel")
    assert "notices, approvals" in detail
    assert "Restart Heinzel" in detail
    assert (stale["unloaded"], stale["receipt"]) == ([], "refused")
    assert [level for level, _ in stale["logged"]] == ["WARNING"]  # once, over two checks and a refused send
    restarted = run(tmp_path, HEALTH + textwrap.dedent(body))
    assert (restarted["after"], restarted["logged"]) == ([[], []], [])


def test_health_ignores_changes_after_the_client_is_loaded_and_keeps_a_failed_load_until_one_works(tmp_path):
    seen = run(
        tmp_path,
        HEALTH
        + textwrap.dedent("""
        from importlib.abc import MetaPathFinder
        class Once(MetaPathFinder):
            left = 1
            def find_spec(self, name, path=None, target=None):
                if name == "heinzel_slack._sdk" and self.left:
                    self.left = 0
                    raise OSError("too many open files")
        sys.meta_path.insert(0, Once())
        try:
            transport.web()
        except HeinzelError:
            pass
        failed = health()
        transport.web()
        client_file.write_bytes(client_file.read_bytes() + b"# newer")
        transport.web()
        print(json.dumps({"failed": failed, "loaded": health()}))
        """),
    )
    assert "(OSError)" in seen["failed"][0][1]
    assert seen["loaded"] == []


@pytest.mark.parametrize("failures", [0, 1])
def test_many_threads_share_one_first_load_and_one_failure_hits_one_caller(tmp_path, failures):
    seen = run(
        tmp_path,
        f"""
        import threading
        from importlib.abc import MetaPathFinder
        class Count(MetaPathFinder):
            seen, left = 0, {failures}
            def find_spec(self, name, path=None, target=None):
                if name == "heinzel_slack._client":
                    self.seen += 1
                if name == "heinzel_slack._vendor.slack_sdk.web" and self.left:
                    self.left -= 1
                    raise OSError("once")
        count = Count()
        sys.meta_path.insert(0, count)
        gate, results = threading.Barrier(16), []
        def use():
            gate.wait()
            try:
                results.append(type(transport.web()).__name__)
            except HeinzelError as error:
                results.append(str(error))
        threads = [threading.Thread(target=use) for _ in range(16)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        print(json.dumps({{"results": results, "loads": count.seen}}))
        """,
    )
    assert seen["loads"] == 1 + failures
    assert len(seen["results"]) == 16
    assert seen["results"].count("SdkWeb") == 16 - failures
    assert sum("(OSError)" in result for result in seen["results"]) == failures


def test_live_health_names_the_restart_when_the_client_cannot_load(rig, monkeypatch):
    from heinzel_slack._late import ClientUnavailable

    def refuse():
        raise ClientUnavailable("Restart Heinzel, then try again")

    monkeypatch.setattr(rig.transport, "api", refuse)
    [check] = rig.service.live()
    assert (check.status.value, check.fix) == ("down", "Restart Heinzel")


@pytest.fixture
def unavailable(monkeypatch):
    """The client cannot be loaded, wherever the plugin asks for it."""
    from heinzel_slack import _late, _service, _sign_in

    def refuse() -> None:
        raise _late.ClientUnavailable("Restart Heinzel, then try again")

    monkeypatch.setattr(_service, "ensure_client", refuse)
    monkeypatch.setattr(_sign_in, "ensure_client", refuse)


def test_forget_deletes_nothing_while_the_posted_message_cannot_be_withdrawn(rig, unavailable, monkeypatch):
    from heinzel import HeinzelError

    from heinzel_slack import _service

    receipt = rig.post()
    with pytest.raises(HeinzelError, match="Restart Heinzel"):
        rig.channel.forget("req-1", receipt.reference)
    assert rig.service.store.get(receipt.reference) is not None
    assert rig.service.withdrawing == []
    monkeypatch.setattr(_service, "ensure_client", lambda: None)
    rig.channel.forget("req-1", receipt.reference)
    rig.service.drain()
    assert rig.service.store.get(receipt.reference) is None
    assert rig.slack.updates[-1]["text"] == "Withdrawn"


def test_an_expiry_that_cannot_reach_slack_is_on_record_as_a_message_not_updated(rig, monkeypatch):
    from heinzel import HeinzelError

    reference = rig.post().reference

    def refuse():
        raise HeinzelError("Restart Heinzel, then try again")

    denied = []
    deny = rig.service.store.deny
    monkeypatch.setattr(rig.transport, "api", refuse)
    monkeypatch.setattr(rig.service.store, "deny", lambda *a: denied.append(a[:2]) or deny(*a))
    rig.advance(minutes=61)
    assert rig.service.outcome("req-1").state == "expired"
    assert denied == [(reference, "message_not_updated")]
