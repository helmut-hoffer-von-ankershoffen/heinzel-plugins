"""The shipped manifest asks for as little as the plugin uses, and for no address on the internet."""

import json
from importlib.resources import files

import pytest

pytestmark = pytest.mark.integration


def test_manifest_is_minimal_and_needs_no_public_address():
    manifest = json.loads((files("heinzel_slack") / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["oauth_config"]["scopes"] == {
        "bot": [
            "channels:history",
            "channels:read",
            "chat:write",
            "im:history",
            "im:write",
            "users:read",
            "users:read.email",
        ],
        # The person's own token: read what they see, search, and send only what they pressed (README, Scopes).
        "user": [
            "channels:history",
            "channels:read",
            "chat:write",
            "groups:history",
            "groups:read",
            "im:history",
            "im:read",
            "mpim:history",
            "mpim:read",
            "search:read",
            "users:read",
        ],
    }
    assert manifest["settings"]["socket_mode_enabled"] is True
    assert "request_url" not in json.dumps(manifest)
    assert "event_subscriptions" not in manifest["settings"]  # nothing is pushed but button clicks
    # The owner may type in the DM: a typed reply answers a self-channel question (read by polling, ADR 0160) and is
    # never an approval, which only a button click on the exact draft gives.
    assert manifest["features"]["app_home"]["messages_tab_read_only_enabled"] is False


def test_no_operation_can_approve():
    from heinzel_slack import module

    names = {let.name for let in module.lets if hasattr(let, "name")}
    assert not {n for n in names if "approve" in n.lower() or "decide" in n.lower()}
