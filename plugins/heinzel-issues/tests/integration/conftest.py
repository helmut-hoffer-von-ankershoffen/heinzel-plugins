"""A made-up tracker behind Issues, for the tests of this folder."""

import json
import time
from datetime import UTC, datetime, timedelta

import pytest
from heinzel import CurrentUser

import heinzel_issues._copy as copy_module
from heinzel_issues import IssuesService
from heinzel_issues._identity import authenticated


@pytest.fixture
def board(tmp_path):
    folder = tmp_path / "board"
    (folder / ".beads").mkdir(parents=True)
    return folder


@pytest.fixture
def kernel(issues_kernel, board, fake_bd, monkeypatch):
    monkeypatch.setattr("heinzel_issues._outbox.PAUSES", (0.05,))
    monkeypatch.setattr(copy_module, "ASKED_AGAIN", timedelta())
    return issues_kernel(board, fake_bd)


@pytest.fixture
def service(kernel):
    return kernel.resolve(IssuesService)


@pytest.fixture
def owner(kernel):
    current = kernel.resolve(CurrentUser)
    with current.local("cli"), authenticated(current):
        yield current


class MadeUp:
    """The tracker itself: what it holds, and how it behaves."""

    def __init__(self, folder, sm):
        self.folder, self.sm = folder, sm / "steuermaschine" / "harbor"

    @property
    def rows(self):
        file = self.folder / ".beads" / "fake.json"
        return {row["id"]: row for row in json.loads(file.read_text())} if file.exists() else {}

    def add(self, *items):
        """Put items into it that others wrote."""
        now = datetime.now(UTC).isoformat()
        begun = {"status": "open", "labels": [], "created_at": now, "updated_at": now}
        rows = [*self.rows.values(), *({"title": item["id"], **begun, **item} for item in items)]
        (self.folder / ".beads" / "fake.json").write_text(json.dumps(rows))

    def switch(self, name, is_on=True, says=""):
        """`held`, `hangs`, `dies`, `refuses` or `killed`: see `fake_bd.py`."""
        file = self.folder / ".beads" / name
        file.write_text(says) if is_on else file.unlink(missing_ok=True)

    def export(self, taken_at, flow=None):
        """What sm would have written at `taken_at`, of what is in the tracker now."""
        self.sm.mkdir(parents=True, exist_ok=True)
        table = {"format": 1, "taken_at": taken_at.isoformat(), "tracker": str(self.folder), "ready": None}
        (self.sm / "tracker.json").write_text(json.dumps({**table, "beads": list(self.rows.values())}))
        if flow:
            (self.sm / "flow.json").write_text(json.dumps({"format": 1, "workers": [], **flow}))


@pytest.fixture
def made_up(board, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "sm"))
    tracker = MadeUp(board, tmp_path / "sm")
    yield tracker
    tracker.switch("hangs", is_on=False)


@pytest.fixture
def until():
    def wait(check, seconds=15):
        end = time.monotonic() + seconds
        while not check():
            assert time.monotonic() < end, "it never happened"
            time.sleep(0.02)

    return wait
