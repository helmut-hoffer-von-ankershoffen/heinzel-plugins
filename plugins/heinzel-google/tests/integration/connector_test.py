"""The Google connector's sign-in, tools and live test through the CLI, with the fake `gws`. Offline."""

import json

import heinzel
import pytest
from heinzel import Config, Kernel
from heinzel.heads.cli import build
from heinzel.kernel import CAPABILITIES
from typer.testing import CliRunner

from heinzel_google import Process

pytestmark = pytest.mark.integration

BOUND = Config(files=(), data={"capabilities": {"documents": "google", "calendar": "google", "mail": "google"}})


def hz(kernel: Kernel, *args: str) -> tuple[int, dict]:
    result = CliRunner().invoke(build(kernel), [*args, "--json"])
    return result.exit_code, json.loads(result.output) if result.output.startswith("{") else {"output": result.output}


def google(report: dict) -> dict:
    return next(c for c in report["connectors"] if c["name"] == "google")


def test_signed_in_and_bound_it_is_connected_and_lists_its_tools(google_kernel, fake_gws):
    code, report = hz(google_kernel(BOUND), "system", "connector", "list")
    assert code == 0, report
    connector = google(report)
    assert connector["state"] == "connected"
    assert connector["login"]["signed_in"] is True
    assert connector["connect"] == ["hz system connector connect google", "hz setup google"]  # its own sign-in first
    searching = {("documents", "search")} if hasattr(heinzel, "DocumentHit") else set()  # Core 0.9.43 and later
    expected = {
        ("documents", "read"),
        ("calendar", "events"),
        ("calendar", "free_busy"),
        ("calendar", "create_event"),
        ("calendar", "update_event"),
        ("calendar", "cancel_event"),
        ("calendar", "respond"),
        ("mail", "messages"),
        ("mail", "read"),
        ("mail", "thread"),
        ("mail", "draft"),
        ("mail", "create_draft"),
        ("mail", "send_draft"),
        ("mail", "relabel"),
    }
    if "calendars" in CAPABILITIES["calendar"].methods:
        expected.update({("calendar", "calendars"), ("calendar", "events_for")})
    if "set_working_location" in CAPABILITIES["calendar"].methods:  # Core 0.9.77 and later
        expected.add(("calendar", "set_working_location"))
    if "files" in CAPABILITIES:  # Core ADR 0248
        expected.add(("calendar", "restore_event"))
        expected.update(("files", each) for each in CAPABILITIES["files"].methods)
    assert {(t["capability"], t["method"]) for t in connector["tools"]} - searching == expected
    assert fake_gws.api_runs == []


def test_signed_out_it_is_not_signed_in(google_kernel, fake_gws):
    fake_gws.sign_out()
    connector = google(hz(google_kernel(BOUND), "system", "connector", "list")[1])
    assert connector["state"] == "not-signed-in"
    assert connector["connect"] == ["hz system connector connect google", "hz setup google"]  # its own sign-in first


def test_the_live_test_names_the_signed_in_account(google_kernel, fake_gws):
    fake_gws.json(("drive", "about", "get"), {"user": {"emailAddress": "ada@example.com"}})
    code, result = hz(google_kernel(BOUND), "system", "connector", "test", "google")
    assert code == 0, result
    assert result["passed"] is True
    assert result["login"]["account"] == "ada@example.com"
    assert [run.command for run in fake_gws.api_runs] == [("drive", "about", "get")]


def test_an_expired_sign_in_fails_the_live_test_with_the_setup(google_kernel, fake_gws):
    fake_gws.on(
        ("drive", "about", "get"), Process(1, json.dumps({"error": {"code": 401, "message": "expired"}}).encode())
    )
    result = hz(google_kernel(BOUND), "system", "connector", "test", "google")[1]
    assert result["passed"] is False
    assert result["login"]["signed_in"] is False
    assert result["checks"][0]["fix"] == "hz setup google"
