"""A plugin-local Makefile pins released developer tools that can still read the plugin's own files."""

import re
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
PIN = re.compile(
    r"^TOOLING \?= heinzel-plugin-tools @ https://github\.com/[\w-]+/heinzel-plugins/releases/download/"
    r"tools-v(?P<tag>[\d.]+)/heinzel_plugin_tools-(?P<wheel>[\d.]+)-py3-none-any\.whl\\#sha256=[0-9a-f]{64}$",
    re.MULTILINE,
)
PINNED = sorted(path for path in (ROOT / "plugins").glob("*/Makefile") if "TOOLING ?=" in path.read_text())


def _minor(version: str) -> tuple[int, int]:
    major, minor = version.split(".")[:2]
    return int(major), int(minor)


def test_some_plugin_makefile_pins_the_tools():
    assert PINNED  # positive control: the parametrized check below is not vacuous


@pytest.mark.parametrize("makefile", PINNED, ids=lambda path: path.parent.name)
def test_a_plugin_makefile_pins_tools_of_the_current_minor_release(makefile):
    # Tools 0.3.x cannot read the Slack vendor manifest's security transform: plugin-local make check-fast failed.
    found = PIN.search(makefile.read_text())
    assert found, "TOOLING must pin a released wheel by URL and sha256"
    assert found["tag"] == found["wheel"]
    current = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert _minor(found["wheel"]) == _minor(current)
