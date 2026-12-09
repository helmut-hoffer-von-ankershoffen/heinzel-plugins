"""The plugin through Heinzel's real heads, with a fake sm program found through the setting. Offline."""

import json

import pytest
from fastapi.testclient import TestClient
from heinzel import Config
from heinzel.heads import web
from heinzel.heads.cli import build
from typer.testing import CliRunner

import heinzel_sm

pytestmark = pytest.mark.integration
TOKEN = "t" * 43


@pytest.fixture
def kernel(make_kernel, fake_sm, tmp_path):
    (tmp_path / "hz.toml").write_text(f'[sm]\nexecutable = "{fake_sm}"\n', encoding="utf-8")
    return make_kernel(builtins=True, config=Config.load(tmp_path), sm=heinzel_sm.module)


def cli(kernel, *args):
    result = CliRunner().invoke(build(kernel), list(args))
    assert result.exit_code == 0, result.output
    return result.stdout


def test_the_cli_reads_each_subject_as_json_and_as_text(kernel):
    assert json.loads(cli(kernel, "sm", "releases", "--json"))["published"] == "1.4.2"
    assert [item["key"] for item in json.loads(cli(kernel, "sm", "queue", "--json"))["items"]] == [
        "2041",
        "plugins #87",
        "sm #12",
    ]
    assert json.loads(cli(kernel, "sm", "runners", "--json"))["jobs_total"] == 41
    assert "Main-red advice" in cli(kernel, "sm", "queue")


def test_the_web_app_serves_the_cards_and_the_page_sources(kernel):
    ui = TestClient(web.build(kernel, port=8000, token=TOKEN, static=None), base_url="http://127.0.0.1:8000")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    for source in ("releases-page", "queue-page", "runners-page"):
        response = ui.get(f"/api/sm/{source}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["headline"]
    page = ui.get("/api/sm/runners-page", headers=headers).json()
    assert page["title"] == "Runners"
    assert page["commands"] == ["sm status --runners"]


def test_doctor_names_the_sm_it_found(kernel, fake_sm):
    checks = json.loads(cli(kernel, "system", "doctor", "--json"))["checks"]["sm"]
    assert checks == [{"name": "sm", "status": "up", "detail": str(fake_sm), "fix": ""}]


def test_a_missing_sm_is_a_doctor_warning_with_the_fix(make_kernel, tmp_path):
    (tmp_path / "hz.toml").write_text(f'[sm]\nexecutable = "{tmp_path / "nowhere"}"\n', encoding="utf-8")
    kernel = make_kernel(builtins=True, config=Config.load(tmp_path), sm=heinzel_sm.module)
    [check] = json.loads(cli(kernel, "system", "doctor", "--json"))["checks"]["sm"]
    assert check["status"] == "degraded"
    assert "uv tool install steuermaschine" in check["fix"]


def test_the_web_app_serves_every_tab_and_takes_a_bead_write_in_its_body(kernel):
    ui = TestClient(web.build(kernel, port=8000, token=TOKEN, static=None), base_url="http://127.0.0.1:8000")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    for source in ("activity-page", "chat-page"):
        response = ui.get(f"/api/sm/{source}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["headline"]
    assert ui.get("/api/sm/beads", headers=headers).json()["complete"] is True
    body = {"bead": "ex-7q2", "text": "Seen again."}
    response = ui.post("/api/sm/bead-comment", headers=headers, json=body)
    assert response.status_code == 200, response.text
    # The fake sm answers reads only, so the write comes back as sm's refusal, never as the words typed.
    assert response.json() == {"ok": False, "message": "sm work note failed: unexpected command", "bead": None}
    assert ui.post("/api/sm/bead-comment", json=body).status_code in {401, 403}
    assert ui.post("/api/sm/bead-comment", headers=headers, json={**body, "bead": "NOT AN ID"}).status_code == 422
    assert ui.get("/api/sm/bead-comment", headers=headers, params=body).status_code in {404, 405}


@pytest.mark.parametrize(
    ("operation", "body"),
    [
        (
            "bead-create",
            {"title": "A fictional bug title", "kind": "bug", "priority": 1, "size": "s", "repo": "core",
             "area": "ui", "description": "Words.\n\n## Steps to Reproduce\n\n1. a", "severity": "minor"},
        ),
        ("bead-reprioritize", {"bead": "ex-7q2", "priority": 0, "reason": "blocks the release"}),
        ("bead-close-with", {"bead": "ex-7q2", "reason": "live in 1.4.3"}),
    ],
)  # fmt: skip
def test_every_bead_write_reaches_sm_through_the_web_app(kernel, operation, body):
    ui = TestClient(web.build(kernel, port=8000, token=TOKEN, static=None), base_url="http://127.0.0.1:8000")
    response = ui.post(f"/api/sm/{operation}", headers={"Authorization": f"Bearer {TOKEN}"}, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["message"].endswith("failed: unexpected command")


def test_doctor_with_a_remote_names_the_mac(make_kernel, tmp_path):
    (tmp_path / "hz.toml").write_text('[sm]\nremote = "mini"\n', encoding="utf-8")
    kernel = make_kernel(builtins=True, config=Config.load(tmp_path), sm=heinzel_sm.module)
    [check] = json.loads(cli(kernel, "system", "doctor", "--json"))["checks"]["sm"]
    assert (check["status"], check["detail"]) == ("up", "sm on mini over ssh")
