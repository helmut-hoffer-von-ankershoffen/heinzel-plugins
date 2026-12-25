"""What a project's `hz.toml`, which someone else may control, sets here. A new setting fails until it has its place."""

import pytest

from heinzel_anthropic import AnthropicSettings

pytestmark = pytest.mark.unit

OWN = frozenset({"profile", "base_url"})
"""The person's own decision: who is billed and where a key goes."""


def test_every_setting_has_its_place():
    assert getattr(AnthropicSettings, "allowed_in_project", frozenset()) == frozenset()
    assert AnthropicSettings.ignored_in_project == OWN
    assert set(AnthropicSettings.model_fields) == OWN
