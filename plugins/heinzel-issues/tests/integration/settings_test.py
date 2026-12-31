"""What Settings gets to show for Issues: the trackers there are, by name, and their settings as fields."""

import json

import pytest
from heinzel import Config
from heinzel.heads.cli import build
from typer.testing import CliRunner

import heinzel_issues
from heinzel_issues import IssuesSettings

pytestmark = pytest.mark.integration

NONE = {"none": "None · Issues is off"}
BEADS = {"beads": "Beads · a database on this computer"}
LINEAR = """
from pydantic import BaseModel, Field

class Server(BaseModel):
    address: str = Field(default="", title="Address")

class Settings(BaseModel):
    server: Server = Field(default_factory=Server, title="Server")
    team: str = Field(default="", title="Team")
    is_quiet: bool = Field(default=False, title="Quiet")

def connect(table):
    raise AssertionError("a list asks no tracker")
"""


@pytest.fixture
def hz(make_kernel, tmp_path, monkeypatch):
    """`hz ...` of a Heinzel whose settings are in a file, as a person has them; returns what it says as JSON."""
    monkeypatch.setenv("HZ_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("HZ_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.chdir(tmp_path)

    def run(*args):
        kernel = make_kernel(builtins=True, config=Config.load(), issues=heinzel_issues.module)
        result = CliRunner().invoke(build(kernel), [*args, "--json"])
        assert result.exit_code == 0, result.output
        return json.loads(result.stdout)

    return run


@pytest.fixture
def install(tmp_path, monkeypatch):
    """Installs a package with connectors: a module, and what its entry points and its one line say."""
    monkeypatch.syspath_prepend(tmp_path / "packages")

    def add(name, code=LINEAR, summary="", **groups):
        folder = tmp_path / "packages"
        info = folder / f"{name}-1.0.0.dist-info"
        info.mkdir(parents=True)
        (folder / f"{name}.py").write_text(code)
        line = f"Summary: {summary}\n" if summary else ""
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0.0\n{line}")
        points = [f"[heinzel_issues.{group}]\n{point}\n" for group, point in groups.items()]
        (info / "entry_points.txt").write_text("\n".join(points))

    return add


def shown(hz, key="tracker"):
    (setting,) = [s for s in hz("system", "config", "show")["settings"] if (s["section"], s["key"]) == ("issues", key)]
    return setting


def offered(hz):
    options = shown(hz)["json_schema"]["x-options"]
    assert (options["source"], options["free"]) == ("values", True)  # a list, and Other for a name not in it
    assert options["values"] == list(options["labels"])
    return options["labels"]


def test_none_and_beads_are_always_there(hz):
    assert offered(hz) == NONE | BEADS
    assert list(offered(hz)) == ["none", "beads"]
    assert shown(hz)["value"] == "none"


def test_an_installed_connector_is_there_by_its_name_and_with_its_line(hz, install):
    install("acme_linear", summary="Your team's issues in Linear.", connectors="linear = acme_linear:connect")
    install("acme_github", summary="Issues " * 20, connectors="github = acme_github:connect")
    install("acme_board", connectors="team-board = acme_board:connect")
    labels = offered(hz)
    assert list(labels) == ["none", "beads", "github", "linear", "team-board"]
    assert labels["linear"] == "Linear · Your team's issues in Linear"
    assert labels["github"].startswith("GitHub · Issues Issues ")
    assert labels["github"].endswith("…")
    assert len(labels["github"]) < 60
    assert labels["team-board"] == "Team board"


def test_a_connector_that_cannot_be_used_is_not_offered(hz, install):
    install("acme_broken", code="raise RuntimeError", connectors="linear = acme_broken:connect")
    install("acme_taken", connectors="none = acme_taken:connect\nbeads = acme_taken:connect")
    assert offered(hz) == NONE | BEADS


@pytest.mark.parametrize("name", ["linear", "my_own"])
def test_what_is_set_stays_when_it_is_not_installed(hz, name):
    hz("system", "config", "set", "issues.tracker", name)
    assert offered(hz) == NONE | BEADS  # so the app shows the name itself, under Other
    assert shown(hz)["value"] == name
    hz("system", "config", "set", "issues.beads", '{ label = "wishes" }')
    assert shown(hz)["value"] == name
    assert "not installed" in hz("issues", "list")["problem"]


def test_a_heinzel_that_looks_nothing_up_shows_the_text_field(hz, monkeypatch):
    # `config get` looks nothing up, as an older Heinzel: a source it does not know is a text field for the app
    schema = hz("system", "config", "get", "issues.tracker")["json_schema"]
    assert (schema["type"], schema["x-options"]) == ("string", {"source": "provider", "free": True})
    assert "enum" not in schema

    def broken(*_):
        raise RuntimeError

    monkeypatch.setattr("heinzel_issues.choices", broken)
    assert shown(hz)["json_schema"] == schema


def test_beads_is_an_expert_group_that_depends_on_the_tracker(hz):
    hz("system", "config", "set", "issues.tracker", "my_own")
    tracker = shown(hz)
    assert tracker["value"] == "my_own" and tracker["json_schema"]["type"] == "string"
    assert "x-when" not in tracker["json_schema"]

    group = shown(hz, "beads")
    assert group["source"] == "default"
    schema = group["json_schema"]
    assert schema["x-expert"] is True
    assert schema["x-when"] == {"key": "tracker", "values": ["beads"]}
    assert schema["additionalProperties"] is False  # with open keys the app would show raw text
    titles = [field["title"] for field in schema["properties"].values()]
    assert titles == ["Tracker folder", "Label", "More labels", "bd command", "Copy kept by sm"]


def fields(key):
    """The schema of one setting with its definitions in place, as Heinzel reads it once per start."""
    schema = IssuesSettings.model_json_schema()

    def inline(node):
        if not isinstance(node, dict):
            return node
        given = {name: inline(value) for name, value in node.items() if name != "$ref"}
        if "$ref" not in node:
            return given
        return {**inline(schema["$defs"][node["$ref"].removeprefix("#/$defs/")]), **given}

    return inline(schema["properties"][key])


def test_other_trackers_are_out_of_the_way_until_one_has_fields(install):
    assert fields("connectors")["x-expert"] is True
    assert "properties" not in fields("connectors")
    install("acme_plain", connectors="linear = acme_plain:connect")
    install("acme_odd", connectors="odd = acme_odd:connect", settings="odd = acme_odd:connect")  # no model
    install("acme_empty", "from pydantic import BaseModel as Settings", settings="empty = acme_empty:Settings")
    install("acme_broken", "raise RuntimeError", settings="broken = acme_broken:Settings")
    install("acme_taken", settings="beads = acme_taken:Settings")
    assert fields("connectors")["x-expert"] is True


def test_an_installed_connector_brings_its_own_fields(install):
    install("acme_linear", connectors="linear = acme_linear:connect", settings="linear = acme_linear:Settings")
    schema = fields("connectors")
    assert schema["title"] == "Other trackers"
    assert not schema.keys() & {"x-expert", "additionalProperties"}  # either would hide the fields
    (name, group), *others = schema["properties"].items()
    assert (name, group["title"], group["additionalProperties"], others) == ("linear", "Linear", False, [])
    server, *plain = group["properties"].values()
    assert [(field["title"], field["type"]) for field in plain] == [("Team", "string"), ("Quiet", "boolean")]
    assert (server["title"], list(server["properties"])) == ("Server", ["address"])


def test_settings_written_before_are_read_as_they_were(hz, tmp_path):
    before = {
        "tracker": "linear",
        "beads": {
            "path": "~/board",
            "label": "wishes",
            "extra_labels": ["intake"],
            "bd": "/opt/bd",
            "export": "/t.json",
        },
        "releases": [{"path": "/harbor", "names": ["core"], "ref": "main", "tags": "v*"}],
        "connectors": {"linear": {"team": "HAR", "depth": 3, "more": {"a": [1, 2]}}},
    }
    folder = tmp_path / "config"
    folder.mkdir()
    (folder / "config.toml").write_text(
        """
        [issues]
        tracker = "linear"
        [issues.beads]
        path = "~/board"
        label = "wishes"
        extra_labels = ["intake"]
        bd = "/opt/bd"
        export = "/t.json"
        [[issues.releases]]
        path = "/harbor"
        names = ["core"]
        ref = "main"
        [issues.connectors.linear]
        team = "HAR"
        depth = 3
        more = { a = [1, 2] }
        """
    )
    assert {key: shown(hz, key)["value"] for key in before} == before
    for tracker in ("none", "beads", "linear"):
        hz("system", "config", "set", "issues.tracker", tracker)
        assert shown(hz)["value"] == tracker
        saved = shown(hz, "beads")
        assert saved["source"] == "user"
        assert saved["value"] == before["beads"]


def test_a_field_that_is_emptied_is_not_set():
    beads = IssuesSettings.model_validate({"beads": {"path": "", "export": ""}}).beads
    assert (beads.path, beads.export) == (None, None)
