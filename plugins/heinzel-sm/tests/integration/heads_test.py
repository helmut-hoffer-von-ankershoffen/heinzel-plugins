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
    (tmp_path / "hz.toml").write_text(
        f'[sm]\nexecutable = "{fake_sm}"\nread_from = "sm"\nsnapshot_dir = "{tmp_path / "kept"}"\n', encoding="utf-8"
    )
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


def test_the_web_app_serves_every_tab(kernel):
    ui = TestClient(web.build(kernel, port=8000, token=TOKEN, static=None), base_url="http://127.0.0.1:8000")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    for source in ("activity-page",):
        response = ui.get(f"/api/sm/{source}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["headline"]
    assert ui.get("/api/sm/beads", headers=headers).status_code == 404
    assert ui.post("/api/sm/bead-comment", headers=headers, json={"bead": "ex-1", "text": "x"}).status_code in {
        404,
        405,
    }
