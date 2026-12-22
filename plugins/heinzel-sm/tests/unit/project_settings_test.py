"""What a project's `hz.toml`, which someone else may control, sets here. A new setting fails until it has its place."""

import pytest

from heinzel_sm._models import SmSettings

pytestmark = pytest.mark.unit

ALLOWED: frozenset[str] = frozenset({"runner_label"})
"""Harmless: never a program, path, address, identity, permission or limit."""
OWN: frozenset[str] = frozenset({"executable", "read_from", "snapshot_dir", "snapshot_host"})
"""The person's own decision: neither a project nor a chat sets it, on any Heinzel."""
OTHER: frozenset[str] = frozenset({"cache_seconds", "release_notices", "stale_minutes", "stats_cache_seconds"})
"""Not for a project, but a chat may change it when the person asks."""


def test_every_setting_has_its_place():
    declared = getattr(SmSettings, "allowed_in_project", frozenset())  # older Heinzel has no such name
    assert (declared, SmSettings.ignored_in_project) == (ALLOWED, OWN)
    assert sorted(SmSettings.model_fields) == sorted([*ALLOWED, *OWN, *OTHER])
