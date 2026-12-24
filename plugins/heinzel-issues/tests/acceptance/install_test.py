"""Exercise the installed wheel through the public CLI, outside the source directory."""

import json
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.e2e


def test_installed_operation(tmp_path):
    environment = {key: value for key, value in os.environ.items() if not key.startswith("HZ_")}
    environment["HZ_PLUGINS_ENABLED"] = "true"
    environment.pop("PYTHONPATH", None)
    environment["LOGNAME"] = "mira"  # the login name a report would be stored under, shown before sending
    for key in ("CONFIG_HOME", "DATA_DIR", "CACHE_DIR", "STATE_DIR", "LOG_DIR"):
        environment[f"HZ_{key}"] = str(tmp_path / key.lower())
    result = subprocess.run(
        [sys.executable, "-m", "heinzel", "issues", "list", "--json"],
        cwd=tmp_path,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "ready": False,
        "problem": "Issue tracking is not set up.",
        "fix": "hz setup issues",
        "folder": None,
        "sender": "mira",
        "labels": ["heinzel-issues"],
        "extra_labels": [],
        "reports": [],
        "as_of": None,
        "is_old": False,
    }
