"""What a project's `hz.toml`, which someone else may control, sets here. A new setting fails until it has its place."""

import pytest

from heinzel_example._models import ExampleSettings

pytestmark = pytest.mark.unit

ALLOWED: frozenset[str] = frozenset({"greeting"})
"""Harmless: never a program, path, address, identity, permission or limit."""
OWN: frozenset[str] = frozenset()
"""The person's own decision: neither a project nor a chat sets it, on any Heinzel."""
OTHER: frozenset[str] = frozenset()
"""Not for a project, but a chat may change it when the person asks."""


def test_every_setting_has_its_place():
    declared = getattr(ExampleSettings, "allowed_in_project", frozenset())  # older Heinzel has no such name
    assert (declared, ExampleSettings.ignored_in_project) == (ALLOWED, OWN)
    assert sorted(ExampleSettings.model_fields) == sorted([*ALLOWED, *OWN, *OTHER])
