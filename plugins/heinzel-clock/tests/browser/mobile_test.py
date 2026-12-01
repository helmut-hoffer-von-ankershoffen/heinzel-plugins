"""Clock's installed view scrolls on a phone against a built core artifact."""

import os
import re
import select
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.timeout(600)
@pytest.mark.parametrize("script", ["mobile.mjs", "globe.mjs", "contrast.mjs"])
def test_installed_clock_browser_contract(tmp_path, script):
    kept = {"PATH", "LANG", "LC_ALL", "TMPDIR"}
    environment = {key: value for key, value in os.environ.items() if key in kept}
    # An isolated profile of its own, never the runner's: HOME, XDG and every HZ directory live under tmp_path.
    environment["HOME"] = str(tmp_path)
    for key in ("XDG_CONFIG_HOME", "HZ_CONFIG_HOME", "HZ_DATA_DIR", "HZ_CACHE_DIR", "HZ_STATE_DIR", "HZ_LOG_DIR"):
        environment[key] = str(tmp_path / key.lower())
    environment["HZ_SYSTEM_DAEMON__UNIT_DIR"] = str(tmp_path / "units")
    environment["HZ_SYSTEM_CREDENTIAL__BACKEND"] = "environment"
    environment["HZ_PLUGINS_ENABLED"] = "true"
    # A known person: Core 0.9.59 lets setup close only once the profile's required step is answered.
    environment["HZ_ORG__HANDLE"] = "mira"
    environment["HZ_ORG__ROLE"] = "engineer"
    environment["HZ_ORG__TIMEZONE"] = "Europe/Berlin"
    environment["HZ_CLOCK__ZONES"] = (
        '[{"name":"Europe/Berlin","hours":[9,18]},{"name":"America/New_York","hours":[9,18]},{"name":"America/Los_Angeles","hours":[9,18]}]'
    )
    backend = subprocess.Popen(
        [sys.executable, "-m", "heinzel", "ui", "--no-browser", "--port", "0"],
        env=environment,
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    transcript = []
    try:
        deadline = time.monotonic() + 60
        url = ""
        assert backend.stdout is not None
        while time.monotonic() < deadline and backend.poll() is None:
            if select.select([backend.stdout], [], [], 1)[0]:
                line = backend.stdout.readline()
                transcript.append(line)
                found = re.search(r"http://127\.0\.0\.1:\d+/[^\s]*#token=[A-Za-z0-9_-]+", line)
                if found:
                    url = found.group()
                    break
        assert url, "".join(transcript)
        result = subprocess.run(
            [
                "uv",
                "run",
                "--no-project",
                "--script",
                str(ROOT / "web/build.py"),
                "exec",
                "node",
                str(ROOT / "tests/browser" / script),
                url,
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
        )
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        backend.terminate()
        try:
            backend.wait(timeout=30)
        except subprocess.TimeoutExpired:
            backend.kill()
            backend.wait(timeout=30)
        backend.stdout.close()
