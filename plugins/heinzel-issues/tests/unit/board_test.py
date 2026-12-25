"""The board: three groups in their order, where something can be had, and a size it never exceeds."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from heinzel_issues._board import (
    MOST,
    PICTURES,
    Facts,
    Files,
    Picture,
    begins_in,
    board,
    fitted,
    has,
    version_key,
)
from heinzel_issues._export import Flow
from heinzel_issues._outbox import Laid

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 24, 15, 0, tzinfo=UTC)
ALL = frozenset({"note", "first", "drop", "reopen"})


def ago(**span) -> str:
    return (NOW - timedelta(**span)).isoformat()


def row(key, status="open", **more):
    return {
        "id": f"demo-{key}",
        "title": f"Title {key}",
        "description": f"Title {key}\nMore about {key}.",
        "status": status,
        "priority": 2,
        "issue_type": "feature",
        "created_at": ago(days=2),
        "updated_at": ago(days=1),
        **more,
    }


def step(key, station, *walked, **more):
    trail = [{"station": name, "at": ago(hours=hours)} for name, hours in walked]
    return {"bead": key, "station": station, "since": ago(minutes=30), "trail": trail, "repo": "core", **more}


def show(rows, *steps, workers=None, **facts):
    flow = Flow(NOW, {item["bead"]: item for item in steps}, workers or {}) if steps else None
    return {item.id.removeprefix("demo-"): item for item in board(Facts(rows=rows, now=NOW, flow=flow, **facts))}


def test_every_open_report_is_now_or_next_and_what_got_done_lately_is_done():
    rows = [
        row("a", "in_progress", started_at=ago(hours=3)),
        row("b"),
        row("c", "closed", closed_at=ago(days=13)),
        row("d", "closed", closed_at=ago(days=15)),
        row("e"),
        {"id": "demo-broken", "title": "No time"},
    ]
    found = show(rows, step("e", "review"))
    assert {key: item.group for key, item in found.items()} == {"a": "now", "b": "next", "c": "done", "e": "now"}
    assert found["a"].since == NOW - timedelta(hours=3)
    assert found["e"].since == NOW - timedelta(minutes=30)  # sm says how long it is in review


def test_next_stands_in_the_order_in_which_it_is_taken():
    rows = [
        row(
            "slow",
            created_at=ago(days=1),
            dependencies=[{"issue_id": "demo-slow", "depends_on_id": "demo-b", "type": "blocks"}],
        ),
        row("b"),
        row("c"),
        row("moved", labels=["next"], metadata={"next_at": ago(hours=2)}),
        row("last", labels=["next"], metadata={"next_at": ago(hours=1)}),
        row("old", metadata={"next_at": ago(minutes=1)}),
    ]
    found = show(rows, ready=["demo-c", "demo-b", "demo-moved", "demo-last"])
    assert list(found) == ["last", "moved", "c", "b", "old", "slow"]
    assert [item.place for item in found.values()] == [1, 2, 3, 4, 5, 6]
    assert found["slow"].waits_for == ["Title b"]


def test_without_an_order_the_priority_and_then_the_age_decide():
    rows = [row("low", priority=3), row("new", created_at=ago(hours=1)), row("old"), row("none", priority=None)]
    assert list(show(rows)) == ["old", "new", "low", "none"]


def test_what_the_export_does_not_list_yet_stands_where_its_priority_and_its_age_put_it():
    rows = [
        row("first", priority=1),
        row("old", created_at=ago(days=5)),
        row("again", created_at=ago(days=3)),  # it was done a moment ago, and somebody opened it again
        row("young", created_at=ago(days=1)),
        row("low", priority=3, created_at=ago(days=9)),
        row("new", created_at=ago(minutes=1)),
        row("waits", priority=0),
    ]
    laid = {"demo-again": [Laid("1", "reopen", "done")], "demo-new": [Laid("2", "create", "waiting")]}
    known = [f"demo-{key}" for key in ("first", "old", "young", "low")]
    assert list(show(rows, ready=known, laid=laid)) == ["first", "old", "again", "young", "new", "low", "waits"]


def test_a_report_the_export_does_not_know_yet_can_begin():
    rows = [row("known"), row("fresh", created_at=ago(minutes=1)), row("waits")]
    laid = {"demo-fresh": [Laid("1", "create", "done")]}
    assert list(show(rows, ready=["demo-known"], laid=laid)) == ["known", "fresh", "waits"]


def test_who_and_where_only_as_far_as_the_flow_says():
    rows = [row("a", "in_progress", started_at=ago(hours=3)), row("b", "in_progress")]
    workers = {"w": {"title": "Builder", "place": "Pro"}}
    found = show(
        rows, step("a", "checks", ("asked", 48), ("checks", 1), worker="w", stuck="a test failed"), workers=workers
    )
    assert (found["a"].worker.title, found["a"].worker.place, found["a"].station) == ("Builder", "Pro", "checks")
    assert found["a"].stuck == "a test failed"
    assert [entry.station for entry in found["a"].trail] == ["asked", "checks"]
    assert (found["b"].worker, found["b"].station, found["b"].stuck) == (None, None, None)
    assert show(rows)["a"].worker is None


@pytest.mark.parametrize(
    ("item", "extra", "where"),
    [
        (step("a", "released", version="0.9.98"), {}, ("released", "0.9.98", "yes")),
        (step("a", "candidate", version="v0.9.99rc54"), {}, ("candidate", "0.9.99rc54", "no")),
        (step("a", "candidate", version="0.9.99rc3"), {}, ("candidate", "0.9.99rc3", "yes")),
        (step("a", "released", version="1.2.0", repo="plugins"), {}, ("released", "1.2.0", None)),
        (step("a", "main"), {}, ("main", None, None)),
        (step("a", "asked"), {}, (None, None, None)),
        (step("a", "asked"), {"metadata": {"fixed_in": "0.9.90"}}, ("released", "0.9.90", "yes")),
        (step("a", "asked"), {"metadata": {"fixed_in": "soon"}}, (None, None, None)),
        (step("a", "main"), {"close_reason": "Not needed any more"}, ("not_planned", None, None)),
        (step("a", "asked"), {"close_reason": "duplicate of demo-b"}, ("not_planned", None, None)),
        (step("a", "asked"), {"close_reason": "Closed by requester"}, ("not_planned", None, None)),
    ],
)
def test_where_something_that_got_done_can_be_had(item, extra, where):
    found = show([row("a", "closed", closed_at=ago(days=1), **extra)], item, running="0.9.99rc12")["a"]
    assert (found.where, found.version, found.is_here) == where


def test_a_clone_is_only_asked_for_a_release_that_nobody_else_names():
    asked = []

    def release(item):
        asked.append(item["id"])
        return "0.9.27"

    closed = {"closed_at": ago(days=1)}
    rows = [
        row("a", "closed", **closed),
        row("b", "closed", **closed),
        row("c", "closed", close_reason="Not needed any more", **closed),
        row("d"),
    ]
    found = show(rows, step("b", "released", version="0.9.98"), release=release)
    assert {key: item.version for key, item in found.items()} == {"a": "0.9.27", "b": "0.9.98", "c": None, "d": None}
    assert (found["a"].where, asked) == ("released", ["demo-a"])


def test_versions_compare_as_numbers_and_a_candidate_comes_before_its_release():
    assert has("0.9.100", "0.9.99") == "yes"
    assert has("0.9.99rc9", "0.9.99rc10") == "no"
    assert has("0.9.99", "0.9.99rc10") == "yes"
    assert has("0.0.0+local", "0.9.1") is None
    assert version_key("nightly") is None


def test_what_core_wrote_below_a_suggestion_stands_apart_from_the_words_of_the_person():
    said = "Show the week number.\n\n- Bug: none"
    along = "\n\n- Page: Today\n- Element: Today: 3 checks: ai, login\n- Version: 0.9.99\n- Look: dark"
    found = show(
        [
            row("a", labels=["from-hz"], description=said + along),
            row("b", description=said + along),  # nobody suggested this one in Heinzel: these are its own words
            row("c", labels=["from-hz"], description=said),
            row("d", labels=["from-hz"], description=along),
        ]
    )
    where = {"Page": "Today", "Element": "Today: 3 checks: ai, login", "Version": "0.9.99", "Look": "dark"}
    assert (found["a"].body, found["a"].along) == (said, where)
    assert (found["b"].body, found["b"].along) == (said + along, {})
    assert (found["c"].body, found["c"].along) == (said, {})
    assert (found["d"].body, found["d"].along) == ("", where)


@pytest.mark.parametrize(
    ("along", "where"),
    [
        ("- Version: 0.9.99", {"Version": "0.9.99"}),  # sent from a terminal, where nobody points at anything
        ("- Element: Save\n- Version: 1\n- Look: dark", {"Element": "Save", "Version": "1", "Look": "dark"}),
        ("- Part: Save\n- Version: 1", {"Part": "Save", "Version": "1"}),
        ("- Look: a darker one", {}),
        ("- Tea: green\n- Version: 2", {}),
    ],
)
def test_only_what_core_writes_is_taken_for_it(along, where):
    said = "Two things, please."
    found = show([row("a", labels=["from-hz"], description=f"{said}\n\n{along}")])["a"]
    assert (found.body, found.along) == (said if where else f"{said}\n\n{along}", where)


def test_one_the_tracker_calls_blocked_is_stuck_also_when_nobody_says_why():
    found = show([row("a", "blocked"), row("b", "blocked")], step("b", "building", stuck="a test failed"))
    assert [found[key].stuck for key in "ab"] == ["it is marked as blocked", "a test failed"]


def test_what_one_may_do_follows_the_group_and_the_rights():
    rows = [
        row("now", "in_progress"),
        row("next"),
        row("waits", dependencies=[{"depends_on_id": "demo-next", "type": "blocks"}]),
        row("done", "closed", closed_at=ago(days=1)),
    ]
    found = show(rows, acts=lambda _row: ALL)
    assert {key: item.acts for key, item in found.items()} == {
        "now": ["note", "drop"],
        "next": ["note", "first", "drop"],
        "waits": ["note", "drop"],  # it cannot begin, wherever it stands
        "done": ["note", "reopen"],
    }
    assert show(rows)["next"].acts == []


def test_what_was_refused_is_shown_however_old_the_item_is():
    laid = {"demo-old": [Laid("0017-ab", "note", "failed", "no room")]}
    found = show([row(key, "closed", closed_at=ago(days=40)) for key in ("old", "older")], laid=laid)
    assert {key: item.refused.problem for key, item in found.items()} == {"old": "no room"}


def test_an_item_that_cannot_be_read_costs_only_itself(caplog):
    def files(item, _yours):
        if item["id"] == "demo-odd":
            raise ValueError("embedded null character in path")
        return Files()

    assert set(show([row("a"), row("odd"), row("b")], files=files)) == {"a", "b"}
    assert [(record.event, record.id) for record in caplog.records] == [("issues.board.item", "demo-odd")]


def test_a_change_on_its_way_and_a_refused_one_are_told_apart():
    rows = [row("a"), row("b"), row("c"), row("d")]
    laid = {
        "demo-a": [Laid("1", "first", "trying")],
        "demo-b": [Laid("2", "note", "failed", "it is locked"), Laid("3", "first", "done")],
        "demo-c": [Laid("4", "create", "waiting")],
        "demo-d": [Laid("5", "create", "failed", "no room")],
    }
    found = show(rows, laid=laid, acts=lambda _row: ALL)
    assert (found["a"].saving, found["a"].refused) == ("first", None)
    assert found["b"].saving is None
    assert (found["b"].refused.name, found["b"].refused.what, found["b"].refused.problem) == (
        "2",
        "note",
        "it is locked",
    )
    assert found["c"].saving == "create"
    assert found["c"].acts == found["d"].acts == []  # the tracker does not have them, so nothing else can be asked


def test_notes_come_one_by_one_with_their_day_and_without_the_names_of_files():
    notes = "Attachment: .beads/attachments/demo-a/x.png\nfirst\n15:20 2026-12-23 second\nstill second\n16:00 third"
    comments = [{"text": "by hand", "author": "ada", "created_at": ago(hours=1)}, {"author": "ada"}, "?"]
    found = show([row("a", notes=notes, comments=comments)])["a"].notes
    assert [note.text for note in found] == ["first", "second\nstill second", "third", "by hand"]
    assert [note.at is None for note in found] == [True, False, True, False]
    assert found[1].at.astimezone().strftime("%d %H:%M") == "23 15:20"
    assert found[3].by == "ada"


def test_empty_fields_do_not_travel():
    sent = show([row("a")])["a"].model_dump(mode="json")
    assert set(sent) == {"id", "title", "kind", "group", "asked_at", "place", "body", "status", "priority"}
    assert sent["body"] == "More about a."  # the title is not said twice


def many(count, yours=lambda _number: False):
    text = "A long story about a small thing. " * 60
    rows = [
        row(f"n{number}", description=f"Title\n{text}", notes=text, labels=["core", "phase:idea"], mine=yours(number))
        for number in range(count)
    ]
    return rows


def size(items):
    return len(json.dumps([item.model_dump(mode="json") for item in items.values()], ensure_ascii=False).encode())


def test_five_hundred_long_reports_stay_below_the_limit_and_ones_own_are_whole():
    pixel = "data:image/jpeg;base64," + "A" * 79_000

    def files(item, yours):
        return Files([Picture(name="shot.png", data=pixel if yours else "")]) if item["mine"] else Files()

    found = show(many(500, lambda number: number % 25 == 0), is_yours=lambda item: item["mine"], files=files)
    assert len(found) == 500
    assert size(found) <= MOST + PICTURES // 10
    mine = [item for item in found.values() if item.is_yours]
    assert not any(item.is_cut for item in mine)
    assert all(item.pictures[0].name == "shot.png" for item in mine)
    assert sum(bool(item.pictures[0].data) for item in mine) == PICTURES // 79_000  # the rest are only named
    others = [item for item in found.values() if not item.is_yours]
    assert all(item.is_cut for item in others)
    assert all(len(item.body) <= 701 for item in others)


def test_what_was_just_sent_keeps_its_picture_when_ones_own_texts_fill_the_page():
    pixel = "data:image/jpeg;base64," + "A" * 50_000
    rows = [row(f"n{number}", description=f"Title\n{'A long story. ' * 500}") for number in range(300)]
    rows.append(row("sent", created_at=ago(minutes=1)))

    def files(item, _yours):
        return Files([Picture(name="picture.png", data=pixel)]) if item["id"] == "demo-sent" else Files()

    found = show(rows, is_yours=lambda _row: True, files=files)
    assert found["sent"].pictures[0].data == pixel
    assert size(found) <= MOST + PICTURES // 10
    assert any(item.is_cut for item in found.values())  # the page was full


@pytest.mark.parametrize(("begun", "usual"), [(4, None), (5, 180)])
def test_how_soon_suggestions_are_begun_needs_five_of_them_from_the_last_month(begun, usual):
    def suggestion(key, asked, started, **more):
        return row(key, "closed", created_at=ago(minutes=asked), started_at=ago(minutes=started), **more)

    took = [60, 120, 180, 240, 3000][:begun]
    rows = [suggestion(f"h{index}", minutes + 100, 100, labels=["from-hz"]) for index, minutes in enumerate(took)]
    rows += [suggestion(f"o{index}", 101, 100) for index in range(9)]  # not suggested in Heinzel
    rows += [suggestion("old", 60 * 24 * 41, 60 * 24 * 40, labels=["from-hz"])]
    rows += [row("waits", labels=["from-hz"])]
    assert begins_in(rows, NOW) == usual


def test_titles_stay_when_nothing_else_fits_and_the_newest_note_wins():
    found = list(show(many(20)).values())
    bare = fitted(found, most=1)
    assert [item.title for item in bare] == [item.title for item in found]
    assert all(item.is_cut and not item.body and not item.notes for item in bare)
    notes = "\n".join(f"10:00 2026-12-{day} {'x' * 400}{day}" for day in (20, 21, 22))
    kept = show([row("a", notes=notes)])["a"]
    assert [note.text[-2:] for note in kept.notes] == ["x…", "22"]


@pytest.mark.parametrize(
    ("reason", "outcome"),
    [
        ("The week view shows\n the numbers. ", "The week view shows the numbers."),
        ("Closed", ""),  # what bd writes when nobody gave a reason says nothing
        ("done.", ""),
        ("", ""),
        ("Not needed any more", "Not needed any more"),
    ],
)
def test_what_was_done_is_what_whoever_closed_it_wrote(reason, outcome):
    assert show([row("a", "closed", closed_at=ago(hours=1), close_reason=reason)])["a"].outcome == outcome
    assert show([row("a", close_reason=reason)])["a"].outcome == ""  # an open one has none


def test_one_that_was_opened_again_still_says_that_it_had_been_done():
    before = {"done_at": ago(minutes=30), "outcome": "It has numbers", "at": ago(minutes=20), "by": "human/mira"}
    odd = [before, "no table", {"at": ago(minutes=1)}, {"done_at": "never", "at": "today"}]
    mine = {"is_you": lambda by: by == "human/mira"}
    for kept in (json.dumps(odd), odd):  # as `bd` keeps it, and as a tracker that reads it itself hands it over
        (first, second) = show([row("a", metadata={"reopened": kept})], **mine)["a"].reopened
        assert (first.done_at, first.outcome, first.at) == (
            NOW - timedelta(minutes=30),
            "It has numbers",
            NOW - timedelta(minutes=20),
        )
        assert (first.is_by_you, second.done_at, second.is_by_you) == (True, None, False)
        assert not first.is_dropped
    never = [{**before, "outcome": "Not needed any more"}]
    assert show([row("a", metadata={"reopened": never})])["a"].reopened[0].is_dropped
    assert show([row("a", metadata={"reopened": "{"})])["a"].reopened == []
    many = json.dumps([{**before, "outcome": "x" * 5000}] * 50)
    found = show([row("a", metadata={"reopened": many})])["a"].reopened
    assert len(found) == 5 and all(len(entry.outcome) <= 301 for entry in found)
