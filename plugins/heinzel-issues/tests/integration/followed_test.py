"""A suggestion arrives whole, under the id it keeps, and whoever sent it hears how it ends, whatever comes between."""

import json
import threading
from datetime import UTC, datetime, timedelta

import pytest
from heinzel import HeinzelError, Window

import heinzel_issues._copy as copy_module
from heinzel_issues import IssuesService, Suggestions, TrackerError

pytestmark = pytest.mark.integration

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
HOUR = timedelta(hours=1)


@pytest.fixture
def me(owner):
    return owner.owner().id


@pytest.fixture
def suggestions(service, monkeypatch):
    """As core uses it, and nobody waits long."""
    monkeypatch.setattr("heinzel_issues._adapter.PATIENCE", 0.3)
    monkeypatch.setattr("heinzel_issues._service.PATIENCE", 0.3)
    monkeypatch.setattr(IssuesService.carry, "__defaults__", (0.3,))
    return Suggestions(service)


def suggest(suggestions, me, title="A bigger clock"):
    return suggestions.create("heinzel", title, f"{title}, please.", me, ["from-hz", "wish"])


def on_board(service, key):
    return next(item for item in service.board().items if item.id == key)


def pictures(folder):
    kept = folder / ".beads" / "attachments"
    return sorted(path.name for path in kept.rglob("*") if path.is_file()) if kept.exists() else []


@pytest.fixture
def refused(service, made_up, suggestions, me, until):
    """A suggestion with a picture that the tracker refuses only after the person has gone on."""

    def make(how="refuses"):
        service.submit("Something, so the ids are known")
        made_up.switch("held")
        issue = suggest(suggestions, me)
        suggestions.attach(issue.key, "picture.png", PNG, "image/png", me)
        made_up.switch(how, says="no room")
        made_up.switch("held", is_on=False)
        until(lambda: not service.copy().outbox.waits)
        made_up.switch(how, is_on=False)
        return issue.key

    return make


@pytest.mark.parametrize("how", ["refuses", "dies"])
def test_a_refused_suggestion_goes_again_with_its_picture(service, refused, until, how):
    key = refused(how)
    board, shown = service.board(), on_board(service, key)
    assert (shown.refused.what, how == "dies" or "no room" in shown.refused.problem) == ("create", True)
    assert (board.refused, [picture.name for picture in shown.pictures]) == (1, ["picture.png"])  # one, and whole
    service.again(shown.refused.name, is_wanted=True)
    until(lambda: not service.copy().outbox.waits)
    shown = on_board(service, key)
    assert (shown.refused, len(shown.pictures), service.board().refused) == (None, 1, 0)


def test_a_refused_suggestion_is_put_away_with_its_picture(service, refused):
    shown = on_board(service, refused())
    assert not service.again(shown.refused.name, is_wanted=False).is_saved
    assert service.copy().outbox.left == []
    assert shown.id not in {item.id for item in service.board().items}


def test_what_was_refused_with_a_report_that_is_there_now_can_be_tried_by_itself(service, refused, made_up, until):
    """As when Heinzel ended right after it had put the report back in line."""
    key = refused()
    outbox = service.copy().outbox
    outbox.again(next(name for name, write in outbox.left if write.what == "create"))
    service.copy().carrier.settle(5)
    shown = on_board(service, key)
    assert (shown.refused.what, service.board().refused) == ("note", 1)
    assert service.again(shown.refused.name, is_wanted=True).is_saved
    assert len(on_board(service, key).pictures) == 1


def test_a_picture_that_is_refused_at_once_leaves_no_file_behind(service, made_up, suggestions, me):
    key = suggest(suggestions, me).key
    made_up.switch("refuses", says="no room")
    with pytest.raises(HeinzelError, match="no room"):
        suggestions.attach(key, "picture.png", PNG, "image/png", me)
    assert pictures(made_up.folder) == []


def test_what_is_on_its_way_cannot_be_put_away(service, made_up, suggestions, me):
    service.submit("Something, so the ids are known")
    made_up.switch("held")
    suggest(suggestions, me)
    ((name, _),) = service.copy().outbox.left
    with pytest.raises(TrackerError, match="no longer here"):
        service.again(name, is_wanted=False)
    assert [left for left, _ in service.copy().outbox.left] == [name]


class Follower:
    """As core follows what it sent: it asks for what changed since its last look, less one hour, and moves on."""

    def __init__(self, suggestions, issue, at):
        self.suggestions, self.key, self.state, self.at = suggestions, issue.key, issue.state, at
        self.heard = []

    def look(self, now):
        window = Window(since=self.at - HOUR, until=now + HOUR)
        found = {issue.key: issue.state for issue in self.suggestions.issues_updated("heinzel", window)}
        self.at = now
        if found.get(self.key, self.state) != self.state:
            self.state = found[self.key]
            self.heard.append(self.state)


@pytest.mark.parametrize(("reason", "state"), [("Fixed in #7", "closed"), ("Not needed any more", "not planned")])
def test_a_suggestion_closed_long_ago_elsewhere_is_told_once(service, made_up, suggestions, me, reason, state):
    start = datetime.now(UTC)
    follower = Follower(suggestions, suggest(suggestions, me), start)

    def at(hours):
        service.clock = lambda: start + hours * HOUR
        service.watch(None)
        follower.look(start + hours * HOUR)

    at(0)
    at(3)
    closed = (start + HOUR).isoformat()  # on another Mac; it comes here two hours later
    row = {**made_up.rows[follower.key], "status": "closed", "closed_at": closed, "close_reason": reason}
    (made_up.folder / ".beads" / "fake.json").write_text(json.dumps([{**row, "updated_at": closed}]))
    follower.look(start + 3.1 * HOUR)  # core is faster than Issues' own look
    assert follower.heard == []
    for hours in (3.2, 3.3, 6, 9):
        at(hours)
    assert follower.heard == [state]
    # Opened again there, and that comes here late as well.
    (made_up.folder / ".beads" / "fake.json").write_text(
        json.dumps([{**row, "status": "open", "closed_at": None, "close_reason": "", "updated_at": closed}])
    )
    at(12)
    at(12.2)
    assert follower.heard == [state, "open"]


def test_a_suggestion_gets_the_id_it_keeps_while_the_tracker_is_slow(service, made_up, suggestions, me, until):
    made_up.switch("hangs")  # as during a push; nothing here says yet how the ids begin
    threading.Timer(1.5, made_up.switch, ("hangs", False)).start()
    issue = suggest(suggestions, me)
    file = suggestions.attach(issue.key, "picture.png", PNG, "image/png", me)
    until(lambda: not service.copy().outbox.waits)
    assert issue.key.startswith("demo-")
    assert file.ref in made_up.rows[issue.key]["notes"]
    assert (made_up.folder / file.ref).read_bytes() == PNG


def test_a_suggestion_whose_id_nobody_can_say_is_not_taken(service, made_up, suggestions, me, monkeypatch):
    monkeypatch.setattr("heinzel_issues._adapter.NAMING", 0.3)
    made_up.switch("hangs")
    with pytest.raises(HeinzelError, match="Nothing was sent; send it again in a moment"):
        suggest(suggestions, me)
    assert service.copy().outbox.all() == []


def test_the_background_check_learns_how_the_ids_begin(service, made_up, suggestions, me, monkeypatch):
    monkeypatch.setattr("heinzel_issues._adapter.NAMING", 0.3)
    service.watch(None)
    made_up.switch("hangs")
    assert suggest(suggestions, me).key.startswith("demo-")


def test_another_tracker_at_the_same_place_is_known_at_once(service, made_up, suggestions, me, monkeypatch, tmp_path):
    (made_up.folder / ".beads" / "metadata.json").write_text('{"project_id": "p-1"}')
    old = suggest(suggestions, me).key
    monkeypatch.setattr(copy_module, "ASKED_AGAIN", timedelta(minutes=1))
    assert on_board(service, old)
    made_up.folder.rename(tmp_path / "elsewhere")
    (made_up.folder / ".beads").mkdir(parents=True)
    (made_up.folder / ".beads" / "metadata.json").write_text('{"project_id": "p-2"}')
    made_up.switch("begins", says="other")
    made_up.add({"id": "other-1"})
    assert [item.id for item in service.board().items] == ["other-1"]
    for text in ("A clock", "A second clock"):  # nobody has asked it yet how its ids begin
        assert service.submit(text).details.id.startswith("other-")
    assert suggest(suggestions, me).key.startswith("other-")
    settings = service.settings
    service.use(settings.model_copy(update={"tracker": "none"}))
    service.use(settings)  # as after a restart
    assert service.submit("Another clock").details.id.startswith("other-")
    assert {key.partition("-")[0] for key in made_up.rows} == {"other"}


def test_how_ids_begin_elsewhere_is_not_written_down_among_what_waits(service, made_up, suggestions, me, tmp_path):
    before, away = made_up.folder, tmp_path / "away"
    (before / ".beads" / "metadata.json").write_text('{"project_id": "p-1"}')
    service.submit("A clock")
    made_up.switch("held")
    suggest(suggestions, me)
    before.rename(away)
    (before / ".beads").mkdir(parents=True)
    (before / ".beads" / "metadata.json").write_text('{"project_id": "p-2"}')
    made_up.switch("begins", says="other")
    service.copy().prepare()
    before.rename(tmp_path / "other")
    away.rename(before)  # the first one is back
    settings = service.settings
    service.use(settings.model_copy(update={"tracker": "none"}))
    service.use(settings)
    assert suggest(suggestions, me, "A second clock").key.startswith("demo-")
