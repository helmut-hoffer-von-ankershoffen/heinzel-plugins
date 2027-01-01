"""What a project's `hz.toml`, which someone else may control, sets here. A new setting fails until it has its place."""

import pytest

from heinzel_weather._models import WeatherSettings

pytestmark = pytest.mark.unit

ALLOWED: frozenset[str] = frozenset({"units"})
"""Harmless: never a program, path, address, identity, permission or limit."""
OWN: frozenset[str] = frozenset({"base_url"})
"""The person's own decision: neither a project nor a chat sets it, on any Heinzel."""
OTHER: frozenset[str] = frozenset(
    {"compact_today", "locations", "provider", "rain_chance", "refresh_minutes", "temperature_swing"}
)
"""Not for a project, but a chat may change it when the person asks."""


def test_every_setting_has_its_place():
    declared = getattr(WeatherSettings, "allowed_in_project", frozenset())  # older Heinzel has no such name
    assert (declared, WeatherSettings.ignored_in_project) == (ALLOWED, OWN)
    assert sorted(WeatherSettings.model_fields) == sorted([*ALLOWED, *OWN, *OTHER])
