"""sm's two files: found by themselves, only their known format, and only of the tracker that is set up."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from heinzel_issues._export import read_export, read_flow

pytestmark = pytest.mark.unit

TAKEN = datetime(2026, 12, 24, 13, 5, tzinfo=UTC)


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    folder = tmp_path / "state" / "steuermaschine" / "harbor"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def board(tmp_path):
    folder = tmp_path / "board"
    folder.mkdir()
    return folder


def write(folder, board, **more):
    table = {
        "format": 1,
        "taken_at": TAKEN.isoformat(),
        "tracker": str(board),
        "beads": [{"id": "demo-a"}, 3],
        "ready": ["demo-a", 4],
    }
    (folder / "tracker.json").write_text(json.dumps({**table, **more}))


def test_the_export_beside_sms_state_is_found_by_itself(state, board, tmp_path):
    other = state.parent / "another"
    other.mkdir()
    write(other, tmp_path / "elsewhere")
    write(state, board)
    found = read_export(board)
    assert (found.path, found.taken_at, found.rows, found.ready) == (
        state / "tracker.json",
        TAKEN,
        [{"id": "demo-a"}],
        ["demo-a"],
    )
    assert found.age(TAKEN + timedelta(minutes=20)) == timedelta(minutes=20)
    assert found.age(TAKEN - timedelta(minutes=1)) == timedelta()  # a clock that is behind makes nothing older


def test_a_named_export_wins_and_the_database_folder_itself_is_the_same_tracker(state, board, tmp_path):
    write(tmp_path, board / ".beads", ready=None)
    found = read_export(board, tmp_path / "tracker.json")
    assert found.path == tmp_path / "tracker.json"
    assert found.ready is None


@pytest.mark.parametrize(
    "change", [{"format": 2}, {"taken_at": "soon"}, {"beads": {}}, {"tracker": None}, {"tracker": "/other"}]
)
def test_anything_else_is_no_export(state, board, change):
    write(state, board, **change)
    assert read_export(board) is None


def test_no_state_a_broken_file_and_a_list_are_no_export(state, board, monkeypatch, tmp_path):
    assert read_export(board) is None
    for text in ("{", "[]"):
        (state / "tracker.json").write_text(text)
        assert read_export(board) is None
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "nowhere"))
    assert read_export(board) is None


def test_the_flow_stands_beside_the_export(state, board):
    write(state, board)
    export = read_export(board)
    assert read_flow(export) is None
    assert read_flow(None) is None
    flow = {
        "format": 1,
        "as_of": TAKEN.isoformat(),
        "items": [{"bead": "a", "station": "review"}, {"bead": None}],
        "workers": [{"key": "w"}, 1],
    }
    (state / "flow.json").write_text(json.dumps(flow))
    found = read_flow(export)
    assert (found.as_of, list(found.items), list(found.workers)) == (TAKEN, ["a"], ["w"])
    (state / "flow.json").write_text(json.dumps({**flow, "as_of": None}))
    assert read_flow(export) is None
    (state / "flow.json").write_text(json.dumps({"format": 1, "as_of": TAKEN.isoformat()}))
    assert read_flow(export).items == {}
