"""Setup, health, the Today widget, the app view and the watch job, through the kernel and the installed plugin."""

import json
import tomllib

import anyio
import pytest
from fastapi.testclient import TestClient
from heinzel import Config, CurrentUser, ListWidget
from heinzel.heads import mcp, web
from heinzel.heads.cli import build as build_cli
from heinzel.kernel import user_config_dir
from mcp import Client
from typer.testing import CliRunner

import heinzel_issues
from heinzel_issues import IssuesService, today, watch
from heinzel_issues._identity import authenticated

pytestmark = pytest.mark.integration


def config() -> dict:
    return tomllib.loads((user_config_dir() / "config.toml").read_text(encoding="utf-8"))


def test_setup_asks_for_a_beads_folder_and_a_release_clone(hz, hz_prompter, tmp_path):
    board = tmp_path / "board"
    (board / ".beads").mkdir(parents=True)
    hz_prompter.answers += ["beads", str(tmp_path / "nowhere"), str(board), str(tmp_path / "harbor"), "y"]
    result = hz("setup", "issues", json=False)
    assert result.exit_code == 0, result.output
    assert "has no .beads database" in "\n".join(hz_prompter.transcript)
    saved = config()["issues"]
    assert saved["tracker"] == "beads"
    assert saved["beads"]["path"] == str(board)
    assert saved["releases"] == [{"path": str(tmp_path / "harbor")}]


def test_setup_can_turn_it_off(hz, hz_prompter):
    hz_prompter.answers += ["none"]
    assert hz("setup", "issues", json=False).exit_code == 0
    assert config()["issues"] == {"tracker": "none"}


def test_setup_saves_nothing_when_declined(hz, hz_prompter, tmp_path):
    (tmp_path / ".beads").mkdir()
    hz_prompter.answers += ["beads", str(tmp_path), "", "n"]
    assert hz("setup", "issues", json=False).exit_code == 0
    assert "Nothing was saved." in hz_prompter.transcript
    assert not (user_config_dir() / "config.toml").exists()


@pytest.fixture
def board(tmp_path):
    folder = tmp_path / "board"
    (folder / ".beads").mkdir(parents=True)
    return folder


def test_health_today_and_the_view_follow_the_tracker(issues_kernel, board, fake_bd, bd_run):
    kernel = issues_kernel(board, fake_bd)
    service = kernel.resolve(IssuesService)
    current = kernel.resolve(CurrentUser)
    with current.local("cli"), authenticated(current):
        assert today(service.overview()) is None  # nothing sent yet
        service.submit("The footer clock jumps")
        widget = today(service.overview())
    assert isinstance(widget, ListWidget)
    assert widget.items[0].text == "The footer clock jumps"
    assert widget.items[0].detail == "Not started yet"
    with current.local("cli"), authenticated(current):
        begun = service.submit("The week view starts on Sunday").details.id
        service.submit("A darker line")
    bd_run([fake_bd, "update", begun, "--status", "in_progress"], board)
    with current.local("cli"), authenticated(current):
        said = [(entry.text, entry.detail) for entry in today(service.overview()).items]
    assert said == [  # what is being worked on first
        ("The week view starts on Sunday", "Being worked on"),
        ("A darker line", "Not started yet"),
        ("The footer clock jumps", "Not started yet"),
    ]
    for row in json.loads((board / ".beads" / "fake.json").read_text()):
        bd_run([fake_bd, "close", row["id"], "--reason", "Fixed in #7"], board)
    with current.local("cli"), authenticated(current):
        assert today(service.overview()) is None  # all done

    with current.local("cli"):
        checks = heinzel_issues.tracking(service, current)
    assert checks[0].status == "up"
    assert checks[0].detail == "beads: 3 reports and requests"
    doctor = CliRunner().invoke(build_cli(kernel), ["system", "doctor", "--json"])
    assert doctor.exit_code == 0, doctor.output
    assert json.loads(doctor.stdout)["checks"]["issues"][0]["status"] == "up"

    token = "t" * 43
    ui = TestClient(web.build(kernel, port=8000, token=token, static=None), base_url="http://127.0.0.1:8000")
    views = ui.get("/api/system/ui/views", headers={"Authorization": f"Bearer {token}"}).json()
    view = next(entry for entry in views if entry["id"] == "issues:requests")
    assert view["problem"] is None
    page = next(entry for entry in views if entry["id"] == "issues:board")
    assert (page["slot"], page["route"], page["problem"]) == ("page", "/plugins/issues/board", None)
    assert view["source"]["path"] == page["source"]["path"] == "/issues/board"
    changes = {"note", "first", "reopen", "drop", "retry", "dismiss"}
    assert set(view["actions"]) == {"connect", "send", *changes}  # nothing opens a terminal
    assert all(view["actions"][name]["call"] is not None for name in changes)
    assert not [effect for effect in view["actions"].values() if effect["kind"] == "command"]
    assert "hz " not in view["fallback"]
    send = view["actions"]["send"]
    assert (send["kind"], send["operation"]) == ("operation", "submit")
    assert send["inputs"] == ["text", "file_name", "file_data", "kind", "usable"]
    assert send["call"] is not None  # system.ui accepted the typed input of a private mutation
    connect = view["actions"]["connect"]
    assert (connect["operation"], connect["inputs"]) == ("connect", ["path", "labels", "releases"])
    assert connect["call"] is not None
    assert any(style.endswith("style.css") for style in view["styles"])
    sent = ui.post(
        "/api/issues/submit",
        headers={"Authorization": f"Bearer {token}"},
        json={"text": "Dark mode loses the focus ring"},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "Not started yet"


def test_paired_settings_can_connect_a_saved_folder_without_revealing_it(make_kernel, tmp_path, board, fake_bd):
    file = user_config_dir() / "config.toml"
    file.parent.mkdir(parents=True, exist_ok=True)
    saved_settings = (
        f'[issues.beads]\npath = {json.dumps(str(board))}\nbd = {json.dumps(fake_bd)}\nextra_labels = ["intake"]\n'
    )
    file.write_text(saved_settings, encoding="utf-8")
    kernel = make_kernel(builtins=True, config=Config.load(), issues=heinzel_issues.module)
    token = "t" * 43
    ui = TestClient(web.build(kernel, port=8000, token=token, static=None), base_url="http://127.0.0.1:8000")
    owner = {"Authorization": f"Bearer {token}"}
    paired = ui.post("/api/_web/device", headers=owner, json={"name": "Tablet"}).json()
    auth = {"Authorization": f"Bearer {paired['token']}"}

    views = ui.get("/api/system/ui/views", headers=auth).json()
    settings = next(entry for entry in views if entry["id"] == "issues:setup")
    assert (settings["slot"], settings["section"], settings["problem"]) == ("settings", "issues", None)
    assert settings["actions"]["connect-tracker"]["call"] is not None
    assert settings["source"]["path"] == "/issues/connection"
    assert ui.get("/api/issues/connection").status_code != 200
    before = ui.get("/api/issues/connection", headers=auth).json()
    revision = before.pop("revision")
    assert revision and before == {"connection": "needed", "can_set_up": True, "saved_folder": True}

    def connect(**values):
        return ui.post("/api/issues/connect-tracker", headers=auth, json={"revision": revision, **values})

    moved = board / ".away"
    (board / ".beads").rename(moved)
    lost = connect()
    assert lost.status_code != 200
    assert "Choose a tracker folder" in lost.text
    assert str(board) not in lost.text
    moved.rename(board / ".beads")

    file.unlink()
    stale = connect()
    assert stale.status_code != 200
    assert "settings changed" in stale.text
    assert not file.exists()

    file.write_text(saved_settings, encoding="utf-8")
    revision = ui.get("/api/issues/connection", headers=auth).json()["revision"]
    new_folder = tmp_path / "another-board"
    (new_folder / ".beads").mkdir(parents=True)
    different_tracker = '[issues]\ntracker = "other"\n' + saved_settings.replace(str(board), str(new_folder))
    file.write_text(different_tracker, encoding="utf-8")
    stale = connect()
    assert stale.status_code != 200
    assert "settings changed" in stale.text
    assert file.read_text(encoding="utf-8") == different_tracker
    file.write_text(saved_settings, encoding="utf-8")
    revision = ui.get("/api/issues/connection", headers=auth).json()["revision"]

    refused = connect(path=str(tmp_path / "missing"))
    assert refused.status_code != 200
    assert "tracker" not in config()["issues"]
    connected = connect()
    assert connected.status_code == 200, connected.text
    assert connected.json() == {"connection": "beads", "can_set_up": True, "saved_folder": False, "revision": None}
    assert config()["issues"]["beads"]["extra_labels"] == ["intake"]
    assert not (board / ".beads" / "fake.json").exists()


def test_the_app_sets_it_up_sends_a_file_and_shows_the_history_without_a_terminal(
    make_kernel, tmp_path, fake_bd, bd_run
):
    board = tmp_path / "board"
    (board / ".beads").mkdir(parents=True)
    file = user_config_dir() / "config.toml"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f"[issues.beads]\nbd = {json.dumps(fake_bd)}\n", encoding="utf-8")
    kernel = make_kernel(builtins=True, config=Config.load(), issues=heinzel_issues.module)
    token = "t" * 43
    ui = TestClient(web.build(kernel, port=8000, token=token, static=None), base_url="http://127.0.0.1:8000")
    auth = {"Authorization": f"Bearer {token}"}
    before = ui.get("/api/issues/list", headers=auth).json()
    assert (before["ready"], before["problem"]) == (False, "Issue tracking is not set up.")

    refused = ui.post("/api/issues/connect", headers=auth, json={"path": str(tmp_path / "nowhere")})
    assert refused.status_code != 200
    assert "has no Beads database" in refused.text
    assert "tracker" not in config()["issues"]  # nothing was saved

    connected = ui.post("/api/issues/connect", headers=auth, json={"path": str(board), "labels": "owner-ask"})
    assert connected.status_code == 200, connected.text
    assert connected.json()["ready"] is True
    saved = config()["issues"]
    assert saved["tracker"] == "beads"
    assert saved["beads"]["path"] == str(board)
    assert saved["beads"]["extra_labels"] == ["owner-ask"]
    assert ui.get("/api/issues/list", headers=auth).json()["ready"] is True  # at once, without a restart

    text = "The footer clock jumps\nIt moves by a pixel."
    sent = ui.post(
        "/api/issues/submit",
        headers=auth,
        json={"text": text, "file_name": "shot.png", "file_data": "iVBORw0KGgpmYWtl", "kind": "bug", "usable": "looks"},
    )
    assert sent.status_code == 200, sent.text
    task_id = sent.json()["details"]["id"]
    row = json.loads((board / ".beads" / "fake.json").read_text())[0]
    # The team's intake queue sees it; the schema labels follow: a bug, sent from the web app, about hz itself.
    assert row["labels"] == ["heinzel-issues", "owner-ask", "bug", "phase:idea", "core", "web", "sev:trivial"]
    assert (row["issue_type"], row["priority"]) == ("bug", 3)  # it only looks wrong: the severity suggests P3
    assert (board / ".beads" / "attachments" / task_id / "shot.png").read_bytes().startswith(b"\x89PNG")

    bd_run([fake_bd, "update", task_id, "--status", "in_progress"], board)
    report = ui.get("/api/issues/list", headers=auth).json()["reports"][0]
    assert report["body"] == text
    assert report["attachments"] == ["shot.png"]
    assert [step["label"] for step in report["history"]] == ["Sent", "Being worked on"]
    assert report["can_close"] is True
    assert ui.post("/api/issues/close", json={"id": task_id}).status_code != 200
    closed = ui.post("/api/issues/close", headers=auth, json={"id": task_id})
    assert closed.status_code == 200, closed.text
    report = ui.get("/api/issues/list", headers=auth).json()["reports"][0]
    assert report["can_close"] is False
    assert [step["label"] for step in report["history"]] == ["Sent", "Being worked on", "Done"]
    assert report["history"][-1]["at"] is not None

    broken = ui.post("/api/issues/submit", headers=auth, json={"text": "x", "file_name": "a.png", "file_data": "%%"})
    assert "did not arrive whole" in broken.text


TOOLS = {"issues_submit", "issues_list", "issues_show", "issues_connect"}


def test_every_operation_is_a_command_and_a_tool_of_your_own_agent_only(issues_kernel, board, fake_bd):
    kernel = issues_kernel(board, fake_bd)
    cli = build_cli(kernel)
    listed = CliRunner().invoke(cli, ["issues", "--help"])
    assert listed.exit_code == 0, listed.output
    for command in ("submit", "list"):
        assert command in listed.output  # the everyday commands; show and connect are listed for experts
    for command in ("submit", "list", "show", "connect"):
        assert CliRunner().invoke(cli, ["issues", command, "--help"]).exit_code == 0

    async def scenario():
        # Over stdio your own agent started the server as you: it sends, lists, shows and sets up.
        async with Client(mcp.build(kernel, transport="stdio")) as agent:
            assert {tool.name for tool in (await agent.list_tools()).tools} >= TOOLS
            sent = await agent.call_tool("issues_submit", {"text": "The footer clock jumps"})
            assert not sent.is_error, sent.content
            task_id = json.loads(sent.content[0].text)["details"]["id"]
            reports = json.loads((await agent.call_tool("issues_list", {})).content[0].text)["reports"]
            assert [report["title"] for report in reports] == ["The footer clock jumps"]
            shown = await agent.call_tool("issues_show", {"id": task_id})
            assert json.loads(shown.content[0].text)["status"] == "Not started yet"
            again = await agent.call_tool("issues_connect", {"path": str(board), "labels": "intake"})
            assert not again.is_error, again.content
            assert json.loads(again.content[0].text)["extra_labels"] == ["intake"]
        # Over HTTP without a token nothing of Issues is a tool: reports are private.
        async with Client(mcp.build(kernel, transport="http")) as anonymous:
            assert not {tool.name for tool in (await anonymous.list_tools()).tools} & TOOLS

    anyio.run(scenario)


def test_a_broken_tracker_is_down_in_health(issues_kernel, board, tmp_path):
    kernel = issues_kernel(board, str(tmp_path / "no-bd"))
    service = kernel.resolve(IssuesService)
    current = kernel.resolve(CurrentUser)
    with current.local("cli"):
        check = heinzel_issues.tracking(service, current)[0]
    assert check.status == "down"
    assert check.fix == "hz setup issues"


class Notices:
    def __init__(self):
        self.sent = []

    def emit(self, kind, title, body="", **fields):
        self.sent.append(title)
        return object()


def test_the_watch_job_notices_state_changes(issues_kernel, board, fake_bd, bd_run, monkeypatch):
    kernel = issues_kernel(board, fake_bd)
    service = kernel.resolve(IssuesService)
    current = kernel.resolve(CurrentUser)
    with current.local("cli"), authenticated(current):
        report = service.submit("The footer clock jumps")
    notices = Notices()
    monkeypatch.setattr(kernel, "provides", lambda _type: True)
    monkeypatch.setattr(kernel, "resolve", lambda _type: notices)
    with current.local("daemon"):
        assert watch(service, kernel, current)["checked"] is True
    bd_run([fake_bd, "update", report.details.id, "--status", "in_progress"], board)
    with current.local("daemon"):
        result = watch(service, kernel, current)
    assert result["noticed"] == 1
    assert notices.sent == ["Work began: The footer clock jumps"]
    assert json.loads(json.dumps(result))["changes"][0]["status"] == "Work began"
