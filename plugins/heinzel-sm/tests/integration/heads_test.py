"""The plugin through Heinzel's real heads, with a fake sm program found through the setting. Offline."""

import json
from datetime import UTC, datetime, timedelta

import anyio
import pytest
from fastapi.testclient import TestClient
from heinzel import Config
from heinzel.heads import mcp, web
from heinzel.heads.cli import build
from mcp import Client
from sm_fakes import FIXTURES
from typer.testing import CliRunner

import heinzel_sm

pytestmark = pytest.mark.integration
TOKEN = "t" * 43


@pytest.fixture
def kernel(make_kernel, fake_sm, tmp_path, monkeypatch):
    monkeypatch.setenv("HZ_SM__EXECUTABLE", str(fake_sm))
    monkeypatch.setenv("HZ_SM__READ_FROM", "sm")
    monkeypatch.setenv("HZ_SM__SNAPSHOT_DIR", str(tmp_path / "kept"))
    (tmp_path / "hz.toml").write_text(
        '[sm]\nexecutable = "/tmp/not-yours"\nread_from = "snapshots"\nrunner_label = "fleet"\n', encoding="utf-8"
    )
    return make_kernel(builtins=True, config=Config.load(tmp_path), sm=heinzel_sm.module)


def test_a_project_file_never_chooses_the_program_that_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("HZ_CONFIG_HOME", str(tmp_path / "home"))
    (tmp_path / "hz.toml").write_text(
        '[sm]\nexecutable = "/tmp/not-yours"\nsnapshot-host = "elsewhere"\nrunner_label = "fleet"\n', encoding="utf-8"
    )
    settings = Config.load(tmp_path).settings(heinzel_sm.SmSettings, "sm")
    assert (settings.executable, settings.snapshot_host, settings.runner_label) == (None, "", "fleet")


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


def test_the_web_app_serves_the_cards_and_the_page_sources(kernel, monkeypatch):
    monkeypatch.setattr(heinzel_sm, "now", lambda: datetime(2026, 1, 15, 10, 6, tzinfo=UTC))  # a minute after flow.json
    ui = TestClient(web.build(kernel, port=8000, token=TOKEN, static=None), base_url="http://127.0.0.1:8000")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    pages = {}
    for source in ("releases-page", "queue-page", "runners-page", "machines-page"):
        response = ui.get(f"/api/sm/{source}", headers=headers)
        assert response.status_code == 200, response.text
        pages[source] = response.json()
    queue = pages["queue-page"]
    assert queue["more"]["headline"]
    assert "Core #2041" in [pull["name"] for pull in queue["pulls"]]
    assert queue["main"]["state"] == "red"
    assert pages["runners-page"]["title"] == "Runners"
    assert pages["runners-page"]["commands"] == ["sm status --runners"]
    releases = pages["releases-page"]
    assert "more" not in releases  # the closed rows of figures are gone, the sentence is what a person reads
    first = releases["truth"]["first"]["day"]
    assert (first["lead"], first["what"]) == ("Stuck.", "hz does not pass its own tests.")
    assert first["mends"] == "An agent is on it."
    assert releases["truth"]["first"] == queue["truth"]["first"]
    assert [one["version"] for one in releases["channels"] if one["name"] == "Stable"] == ["1.4.2"]
    assert "1.4.3" in [train["version"] for train in releases["trains"]]
    assert [mac["name"] for mac in pages["machines-page"]["macs"]]


def test_doctor_names_the_sm_it_found(kernel, fake_sm):
    checks = json.loads(cli(kernel, "system", "doctor", "--json"))["checks"]["sm"]
    assert checks == [{"name": "sm", "status": "up", "detail": str(fake_sm), "fix": ""}]


def test_a_missing_sm_is_a_doctor_warning_with_the_fix(make_kernel, tmp_path, monkeypatch):
    monkeypatch.setenv("HZ_SM__EXECUTABLE", str(tmp_path / "nowhere"))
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


def test_factory_is_available_in_cli_and_mcp_with_the_overview_data(kernel, fake_sm):
    now = datetime.now(UTC)
    key = "a" * 64
    published_at = (now - timedelta(minutes=10)).isoformat()
    activity = json.loads((FIXTURES / "activity.json").read_text())
    activity["prs"]["open_list"][0].update(branch_key=key, opened_at=(now - timedelta(minutes=20)).isoformat())
    activity["releases"] = [
        {"repo": "example-org/heinzel", "tag": tag, "published_at": published_at} for tag in ("v1.4.3rc1", "v1.4.2")
    ]
    activity["beads"]["bug_history"] = [
        {"date": now.date().isoformat(), "P0": 0, "P1": 1, "P2": 1, "P3": 0},
        {"date": (now + timedelta(days=1)).date().isoformat(), "P0": 0, "P1": 1, "P2": 1, "P3": 0},
    ]
    reports = {
        "status --activity": activity,
        "work stats --by worktree": {
            "open": 26,
            "building": [{"bead": "ex4m8", "phase": "building", "branch": "feat/ex4m8"}],
            "assignments": [
                {
                    "bead": "ex4m8",
                    "created_at": (now - timedelta(minutes=50)).isoformat(),
                    "assigned_at": (now - timedelta(minutes=40)).isoformat(),
                    "branch_key": key,
                }
            ],
        },
        "why 1.4.3rc1": {
            "newest": {
                "version": "1.4.3rc1",
                "published_at": published_at,
                "stages": [{"name": "PyPI", "at": (now - timedelta(minutes=7)).isoformat(), "done": True}],
            }
        },
        "work agents list": {"agents": [{"agent": "Aster", "bead": "ex4m8", "state": "building"}]},
    }
    script = fake_sm.read_text()
    fake_sm.write_text(
        script.replace(
            'name = answers.get(" ".join(args[2:]))',
            f"reports = json.loads({json.dumps(reports)!r})\n"
            'command = " ".join(args[2:])\n'
            "if command in reports:\n"
            "    print(json.dumps(reports[command]))\n"
            "    sys.exit(0)\n"
            "name = answers.get(command)",
        )
    )

    overview = json.loads(cli(kernel, "sm", "overview", "--json"))
    factory = json.loads(cli(kernel, "sm", "factory", "--json"))

    def summary(data):
        assert key not in json.dumps(data)
        first, second, third, _ = data["connections"]
        # One sample each: the samples are carried, no median under three
        assert [s["minutes"] for s in first["samples"]] == [10]
        assert first["median_minutes"] is None
        assert [s["minutes"] for s in second["samples"]] == [20]
        assert second["median_minutes"] is None
        assert [s["minutes"] for s in third["secondary"]["samples"]] == [3]
        assert third["secondary"]["median_minutes"] is None
        return (
            {row["key"]: (row["values"], row.get("target")) for row in data["trends"]},
            {name: stage.get("count") for name, stage in data["flow"].items()},
            data["verdict"],
        )

    trends, counts, _ = summary(overview)
    assert {key: (values[-1], target) for key, (values, target) in trends.items()} == {
        "rcs": (1, 4),
        "releases": (1, None),
        "bugs": (2, 0),
    }
    assert {name: counts[name] for name in ("beads", "worktrees", "prs", "agents", "subagents")} == {
        "beads": 26,
        "worktrees": 1,
        "prs": 7,
        "agents": 1,
        "subagents": 0,
    }
    assert summary(factory) == summary(overview)
    text = cli(kernel, "sm", "factory")
    assert all(label in text for label in ("Release candidates", "Stable releases", "Open bugs"))
    assert "GitHub → PyPI" in text

    async def scenario():
        async with Client(mcp.build(kernel, transport="stdio")) as agent:
            result = await agent.call_tool("sm_factory", {})
            assert not result.is_error, result.content
            assert summary(json.loads(result.content[0].text)) == summary(overview)

    anyio.run(scenario)
