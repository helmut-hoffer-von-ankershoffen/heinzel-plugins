"""What a project's `hz.toml`, which someone else may control, sets here. A new setting fails until it has its place."""

import pytest

from heinzel_slack._settings import SlackSettings

pytestmark = pytest.mark.unit

ALLOWED: frozenset[str] = frozenset()
"""Harmless: never a program, path, address, identity, permission or limit."""
OWN: frozenset[str] = frozenset(
    {
        "approval_minutes",
        "bot_enabled",
        "cli_path",
        "cli_profile",
        "client_id",
        "owner",
        "poll_seconds",
        "redirect_port",
        "team",
        "timeout",
    }
)
"""The person's own decision: neither a project nor a chat sets it, on any Heinzel."""
OTHER: frozenset[str] = frozenset()
"""Not for a project, but a chat may change it when the person asks."""


def test_every_setting_has_its_place():
    declared = getattr(SlackSettings, "allowed_in_project", frozenset())  # older Heinzel has no such name
    assert (declared, SlackSettings.ignored_in_project) == (ALLOWED, OWN)
    assert sorted(SlackSettings.model_fields) == sorted([*ALLOWED, *OWN, *OTHER])
