"""What a project's `hz.toml`, which someone else may control, sets here. A new setting fails until it has its place."""

import pytest

from heinzel_google import GoogleSettings

pytestmark = pytest.mark.unit

ALLOWED: frozenset[str] = frozenset()
"""Harmless: never a program, path, address, identity, permission or limit."""
OWN: frozenset[str] = frozenset({"gws_path", "timeout"})
"""The person's own decision: neither a project nor a chat sets it, on any Heinzel."""
OTHER: frozenset[str] = frozenset()
"""Not for a project, but a chat may change it when the person asks."""


def test_every_setting_has_its_place():
    declared = getattr(GoogleSettings, "allowed_in_project", frozenset())  # older Heinzel has no such name
    assert (declared, GoogleSettings.ignored_in_project) == (ALLOWED, OWN)
    assert sorted(GoogleSettings.model_fields) == sorted([*ALLOWED, *OWN, *OTHER])
