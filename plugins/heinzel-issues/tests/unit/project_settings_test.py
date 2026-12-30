"""What a project's `hz.toml`, which someone else may control, sets here. A new setting fails until it has its place."""

import sys

import pytest

from heinzel_issues._service import IssuesSettings

pytestmark = pytest.mark.unit

ALLOWED: frozenset[str] = frozenset()
"""Harmless: never a program, path, address, identity, permission or limit."""
OWN: frozenset[str] = frozenset({"beads", "connectors", "releases", "tracker"})
"""The person's own decision: neither a project nor a chat sets it, on any Heinzel."""
OTHER: frozenset[str] = frozenset()
"""Not for a project, but a chat may change it when the person asks."""


def test_every_setting_has_its_place():
    declared = getattr(IssuesSettings, "allowed_in_project", frozenset())  # older Heinzel has no such name
    assert (declared, IssuesSettings.ignored_in_project) == (ALLOWED, OWN)
    assert sorted(IssuesSettings.model_fields) == sorted([*ALLOWED, *OWN, *OTHER])


def test_issues_adapter_needs_a_tracker_selected(tmp_path):
    settings = IssuesSettings()
    assert not settings.adapter_configured("tracker", "issues")
    assert settings.adapter_configured("tracker", "other")
    assert settings.adapter_configured("other", "issues")
    assert not IssuesSettings(tracker="other").adapter_configured("tracker", "issues")
    assert not IssuesSettings(tracker="beads").adapter_configured("tracker", "issues")
    beads = IssuesSettings.model_validate({"tracker": "beads", "beads": {"path": tmp_path, "bd": sys.executable}})
    assert not beads.adapter_configured("tracker", "issues")
    (tmp_path / ".beads").mkdir()
    assert beads.adapter_configured("tracker", "issues")
