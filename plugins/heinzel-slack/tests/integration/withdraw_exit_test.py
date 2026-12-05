"""A process that forgets a posted request (as `hz heinzel delete` does) waits, bounded, for the Withdrawn edit."""

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

TESTS = Path(__file__).resolve().parents[1]
SCRIPT = textwrap.dedent(
    """
    import sys, threading, time
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    from conftest import TEAM, OWNER, T0, FakeSlack, FakeTransport
    from heinzel import Settings
    from heinzel_slack import SlackChannel, SlackService, SlackSettings, _service
    from heinzel_slack._digest import draft_digest
    from heinzel import ChannelApprovalRequest
    from datetime import timedelta

    out, delay = Path(sys.argv[2]), float(sys.argv[3])
    _service.WITHDRAW_GRACE = float(sys.argv[4])

    class Slow(FakeSlack):
        def update(self, channel, ts, text, blocks):
            if text != "Withdrawn":
                return super().update(channel, ts, text, blocks)
            time.sleep(delay)
            out.write_text(text)

    service = SlackService(
        SlackSettings(owner=OWNER, team=TEAM, approval_minutes=60), FakeTransport(Slow()),
        Settings(state_dir=out.parent / "state"),
    )
    service.clock = lambda: T0
    preview = "Weekly report\\n"
    receipt = SlackChannel(service).post(ChannelApprovalRequest(
        request_id="req-1", helper="Lotte", action="Post", preview=preview,
        arguments_sha256=draft_digest(preview), expires_at=T0 + timedelta(minutes=60),
    ))
    SlackChannel(service).forget("req-1", receipt.reference)
    """
)


def _run(tmp_path: Path, delay: float, grace: float) -> tuple[Path, float]:
    folder = tmp_path / f"run-{delay}-{grace}"
    folder.mkdir()
    out = folder / "withdrawn.txt"
    script = folder / "forget.py"
    script.write_text(SCRIPT)
    started = time.monotonic()
    subprocess.run(  # noqa: S603 - this interpreter, a fixed script and fixed arguments
        [sys.executable, str(script), str(TESTS), str(out), str(delay), str(grace)], check=True, timeout=60
    )
    return out, time.monotonic() - started


def test_the_withdrawn_edit_still_reaches_slack_when_the_process_exits_right_after_forget(tmp_path):
    out, _ = _run(tmp_path, delay=0.5, grace=10)
    assert out.read_text() == "Withdrawn"


def test_a_hanging_withdrawal_delays_the_exit_only_up_to_the_grace(tmp_path):
    baseline = _run(tmp_path, delay=0, grace=10)[1]
    out, took = _run(tmp_path, delay=30, grace=0.5)
    assert not out.exists()
    assert took < baseline + 10  # far below the 30 s the hung edit would take
