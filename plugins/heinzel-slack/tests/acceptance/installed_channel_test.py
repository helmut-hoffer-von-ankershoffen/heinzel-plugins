"""Real installed source capture and the Slack channel use only a fictional loopback Slack transport."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[2]


def sync_locked_environment(uv, interpreter, environment):
    """Install the hash-pinned lock."""
    lock = ROOT / "requirements.lock"
    sync = [uv, "pip", "sync", "--offline", "--python", str(interpreter), "--require-hashes", "--no-build", str(lock)]
    subprocess.run(sync, env=environment, check=True, capture_output=True, text=True, timeout=30)  # noqa: S603


def test_installed_channel_requires_exact_reviewed_target_and_owner_reply(tmp_path):
    environment = {key: value for key, value in os.environ.items() if not key.startswith("HZ_")}
    environment.pop("PYTHONPATH", None)
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        environment.pop(key, None)
    environment.update(PYTHONDONTWRITEBYTECODE="1", SLACK_PROOF="0")
    core = environment["PLUGIN_TEST_CORE"]
    wheel = environment["PLUGIN_TEST_WHEEL"]
    interpreter = tmp_path / "environment/bin/python"
    uv = shutil.which("uv")
    assert uv is not None
    subprocess.run(  # noqa: S603 - fixed executable and interpreter path, never a shell
        [uv, "venv", "--python", sys.executable, str(interpreter.parent.parent)],
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    sync_locked_environment(uv, interpreter, environment)
    subprocess.run(  # noqa: S603 - the selected local test artifacts are passed as argv operands
        [uv, "pip", "install", "--offline", "--python", str(interpreter), "--no-deps", "--no-build", core, wheel],
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    result = subprocess.run(  # noqa: S603 - fresh fixture interpreter and checked-in probe, never a shell
        [str(interpreter), "-I", str(ROOT / "tests/fixtures/installed_channel_probe.py"), str(tmp_path / "private")],
        cwd=tmp_path,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    proof = json.loads(result.stdout)
    assert proof["captured_packages"] == ["heinzel_slack"]
    assert proof["notice_posts"] == proof["approval_posts"] == 1
    assert proof["wrong_scope_refused"]
    assert proof["changed_account_refused"]
    assert proof["nonowner_click_refused"]
    assert proof["repeat_click_refused"]
    assert proof["vendor_source_tamper_refused"]
    assert proof["late_client_verified"]
