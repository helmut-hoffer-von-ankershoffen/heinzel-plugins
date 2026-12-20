"""Exercise the gallery HTTP handler offline, without booting Core or binding a socket."""

import ast
import secrets
from email.message import Message
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit


def test_slack_gallery_transport_permits_only_a_read_only_workspace_probe():
    source = ast.parse((Path(__file__).resolve().parents[2] / "docs/screenshot_fixture.py").read_text())
    ui = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == "run_gallery_ui")
    stand_in = next(n for n in ui.body if isinstance(n, ast.ClassDef) and n.name == "StandIn")
    require = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == "require")
    token = secrets.token_urlsafe(16)
    env = {
        "BaseHTTPRequestHandler": BaseHTTPRequestHandler,
        "Any": Any,
        "token": token,
        "TEAM": "team",
        "BOT": "bot",
    }
    handler_module = ast.Module(body=[require, stand_in], type_ignores=[])
    exec(compile(handler_module, "<gallery handler>", "exec"), env)  # noqa: S102
    handler = object.__new__(env["StandIn"])
    handler.headers = Message()
    handler.headers["Content-Type"] = "application/json"
    handler.path = "/auth.test"
    with pytest.raises(RuntimeError, match="credential"):
        handler.slack_reply()
    handler.headers["Authorization"] = f"Bearer {token}"
    assert handler.slack_reply()["team_id"] == "team"
    for path in ("/chat.postMessage", "/conversations.open"):
        handler.path = path
        with pytest.raises(RuntimeError, match="Unexpected fixture Slack endpoint"):
            handler.slack_reply()
