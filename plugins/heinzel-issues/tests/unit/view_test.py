"""The page: how it goes in one sentence, three groups, one report beside them, and what a person can do there."""

import json
from pathlib import Path

import pytest
from nodejs_wheel import node

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
VIEW = ROOT / "src" / "heinzel_issues" / "views" / "index.js"
HARNESS = Path(__file__).with_name("view_harness.mjs")
NOW = "2026-12-24T14:30:00Z"
LONG = {"features": ["form-long-values"]}


def item(key, group="next", **more):
    asked = {"asked_at": "2026-12-24T08:00:00Z", "status": "open"}
    return {"id": f"demo-{key}", "title": f"Title {key}", "group": group, **asked, **more}


def data(*items, **more):
    known = {"ready": True, "now": NOW, "as_of": NOW, "has_flow": True, "extra_labels": []}
    return {**known, "items": list(items), **more}


@pytest.fixture
def page(tmp_path):
    """Open the page, do some steps, and say what stands there then."""

    def run(shown=None, *steps, **more):
        file = tmp_path / "scenario.json"
        file.write_text(json.dumps({"data": shown, "steps": steps, **more}))
        # The Node.js that pyright[nodejs] brings into every test environment, so this never depends on the machine.
        answer = node(
            [str(HARNESS), str(VIEW), str(file)],
            return_completed_process=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert answer.returncode == 0, answer.stderr
        return json.loads(answer.stdout)

    return run


BOARD = data(
    item(
        "k",
        "now",
        kind="bug",
        is_yours=True,
        station="checks",
        since="2026-12-24T13:47:00Z",
        worker={"title": "Builder", "place": "Pro"},
    ),
    item("p", "now", kind="bug", station="checks", since="2026-12-24T12:00:00Z", stuck="a test failed twice"),
    item("a", kind="wish", place=1),
    item("w", kind="wish", place=2, is_yours=True, waits_for=["Search finds a word"], acts=["note", "drop"]),
    item(
        "d",
        "done",
        kind="wish",
        is_yours=True,
        since="2026-12-24T13:40:00Z",
        where="candidate",
        version="0.9.99rc54",
        is_here="no",
    ),
    item("e", "done", since="2026-12-22T13:40:00Z", where="released", version="0.9.98", is_here="yes"),
    item("f", "done", is_yours=True, since="2026-12-20T13:40:00Z", where="not_planned"),
    item("g", "done", since="2026-12-20T13:40:00Z", where="main"),
)


def test_one_sentence_says_how_it_goes_and_every_group_stands_there(page):
    found = page(BOARD)
    text = found["text"]
    assert text.startswith("2 issues are being worked on, 1 of them is stuck, 2 wait, 1 of yours is done.")
    for words in (
        "Builder on Pro, in the checks for 43 min",
        "Stuck: a test failed twice",
        "Waits for “Search finds a word”",  # a title inside a sentence stands in quotation marks
        "In 0.9.99rc54, not on this Mac yet",
        "Released in 0.9.98, on this Mac",
        "Not planned",
        "On main, in no version yet",
    ):
        assert words in text
    assert found["rows"] == 8
    assert found["folded"] == []


def test_a_count_in_the_sentence_opens_what_it_counts_and_a_row_its_report(page):
    listed = page(BOARD, ["click", "1 of yours"])
    assert "Yours, done" in listed["text"]
    opened = page(BOARD, ["click", "2 issues"], ["click", "Title k"])
    assert opened["report"] == "demo-k"
    assert "Back" in opened["buttons"]
    back = page(BOARD, ["click", "2 issues"], ["click", "Title k"], ["click", "Back"])
    assert (back["report"], "Back" in back["buttons"]) == (None, False)
    assert page(BOARD, ["click", "Title k"], ["click", "Close"])["report"] is None


def test_that_nobody_works_is_only_said_when_sm_says_who_works(page):
    waiting = [item("a", place=1), item("b", place=2)]
    known = page(data(*waiting), report="demo-b")["text"]
    assert "Nobody works on an issue right now, 2 wait." in known
    assert "Nobody works on anything right now." in known
    assert "Nobody has begun it; 1 other is taken before it." in known
    blind = page(data(*waiting, has_flow=False), report="demo-b")["text"]
    assert "hz cannot see here who is working." in blind
    assert "Nobody" not in blind
    assert "2 issues wait." in blind
    assert "1 other is taken before it." in blind
    assert "It is taken next." in page(data(*waiting, has_flow=False), report="demo-a")["text"]
    assert "Nothing waits." in page(data(has_flow=False))["text"]
    begun = item("c", "now", since="2026-12-24T12:00:00Z")  # the tracker itself says so
    told = page(data(begun, *waiting, has_flow=False))
    assert "1 issue is being worked on, 2 wait." in told["text"]
    assert "hz cannot see here" not in told["text"]
    assert told["ways"] == 0
    assert page(BOARD)["ways"] == 2


def test_a_version_that_nobody_named_is_not_denied(page):
    found = page(data(item("d", "done", since="2026-12-23T12:00:00Z"), has_flow=False), report="demo-d")["text"]
    assert "Done yesterday at" in found
    assert "version" not in found


def test_a_link_opens_one_report_and_one_that_is_gone_says_so(page):
    assert "Builder on Pro works on it, now in the checks for 43 min." in page(BOARD, report="demo-k")["text"]
    assert "It is not on the board any more." in page(BOARD, report="demo-zz")["text"]


def test_a_report_tells_what_was_asked_its_way_the_notes_and_where_it_is(page):
    full = item(
        "k",
        "done",
        is_yours=True,
        body="It moves by a pixel.",
        pictures=[{"name": "clock.png", "data": "data:image/jpeg;base64,/9j/"}, {"name": "big.png"}],
        files=["log.txt"],
        trail=[
            {"station": "asked", "at": "2026-12-22T08:00:00Z"},
            {"station": "building", "at": "2026-12-23T08:00:00Z"},
            {"station": "candidate", "at": NOW},
        ],
        notes=[{"text": "The digits differ.", "at": "2026-12-23T09:00:00Z"}],
        since=NOW,
        where="candidate",
        version="0.9.99rc54",
        priority=1,
        labels=["core"],
        pull_request=412,
        is_cut=True,
    )
    found = page(data(full), report="demo-k")
    for words in (
        "You asked for this",
        "It moves by a pixel.",
        "Sent with it: big.png, log.txt",
        "Asked on Tuesday",
        "Work began yesterday",
        "In 0.9.99rc54 today",
        "The digits differ.",
        "Some of the text is left out here",
        "Priority P1",
        "Pull request #412",
        "Labels core",
    ):
        assert words in found["text"]
    assert found["pictures"] == ["data:image/jpeg;base64,/9j/"]  # a picture without a preview is only named
    told = page(
        data(item("x", "done", since=NOW, where="released", version="0.9.98", began_at="2026-12-24T09:00:00Z")),
        report="demo-x",
    )
    assert "Asked today" in told["text"] and "Work began today" in told["text"] and "Released in 0.9.98" in told["text"]


ACTS = ["note", "first", "drop"]


def test_what_one_can_do_is_offered_only_where_one_may(page):
    third = data(item("a", place=1), item("b", place=2), item("c", place=3, acts=ACTS))
    found = page(third, ["click", "Do this next"], report="demo-c")
    assert found["calls"] == [["first", {"id": "demo-c"}]]
    dropped = page(third, ["click", "Not needed any more"], report="demo-c")
    assert dropped["calls"] == [["drop", {"id": "demo-c"}, {"summary": "“Title c” is closed. You can open it again."}]]
    others = page(third, report="demo-b")["buttons"]
    assert not {"Do this next", "Not needed any more", "Open again"} & set(others)
    first = page(data(item("a", place=1, acts=ACTS)), report="demo-a")["buttons"]
    assert "Do this next" not in first and "Not needed any more" in first
    done = page(data(item("a", "done", since=NOW, acts=["note", "reopen"])), ["click", "Open again"], report="demo-a")
    assert done["calls"] == [["reopen", {"id": "demo-a"}]]


def test_a_change_that_fails_says_why_and_one_that_was_called_off_says_nothing(page):
    shown = data(item("a", place=1), item("b", place=2, acts=ACTS))
    assert page(shown, ["click", "Do this next"], report="demo-b", fail="The tracker refused: no")["alerts"] == [
        "The tracker refused: no"
    ]
    assert page(shown, ["click", "Do this next"], report="demo-b", fail="Cancelled")["alerts"] == []


def test_a_note_is_sent_and_stays_when_it_fails(page):
    shown = data(item("a", place=1, acts=ACTS))
    typed = ["type", "Add a note", "Only on the phone"]
    assert "Add" not in page(shown, report="demo-a")["buttons"]  # nothing to add yet
    assert "Add" in page(shown, typed, report="demo-a")["buttons"]
    sent = page(shown, typed, ["send", "Add a note"], report="demo-a")
    assert sent["calls"] == [["note", {"id": "demo-a", "text": "Only on the phone"}]]
    assert ["Add a note", ""] in sent["fields"]
    failed = page(shown, typed, ["send", "Add a note"], report="demo-a", fail="The tracker refused: no")
    assert (failed["alerts"], ["Add a note", "Only on the phone"] in failed["fields"]) == (
        ["The tracker refused: no"],
        True,
    )
    assert page(shown, ["send", "Add a note"], report="demo-a")["calls"] == []


def test_a_note_saved_on_the_click_is_sent_once_and_comes_back_when_it_is_refused(page):
    shown, features = data(item("a", place=1, acts=ACTS)), ["save-on-click", "save-retry"]
    typed = ["type", "Add a note", "Only on the phone"]
    twice = page(
        shown, typed, ["send", "Add a note"], ["send", "Add a note"], report="demo-a", features=features, hangs=True
    )
    assert twice["calls"] == [["note", {"id": "demo-a", "text": "Only on the phone"}]]
    refused = page(shown, typed, ["send", "Add a note"], report="demo-a", features=features, fail="No: full")
    assert (refused["alerts"], ["Add a note", "Only on the phone"] in refused["fields"]) == (["No: full"], True)


def test_only_who_can_open_it_again_is_told_so(page):
    for acts, summary in ((ACTS, "“Title a” is closed. You can open it again."), (["drop"], "“Title a” is closed.")):
        shown = data(item("a", place=1, acts=acts))
        asked = page(shown, ["click", "Not needed any more"], report="demo-a")["calls"]
        assert asked == [["drop", {"id": "demo-a"}, {"summary": summary}]]


def test_a_change_on_its_way_and_a_refused_one_are_shown_where_they_belong(page):
    refused = {"name": "0017-ab", "what": "first", "problem": "The tracker refused: the disk is full"}
    shown = data(item("a", place=1, saving="note"), item("b", place=2, refused=refused, acts=ACTS), waiting=1)
    found = page(shown, ["click", "Try again"], report="demo-b")
    assert "1 change kept on this Mac, goes to the tracker as soon as it answers." in found["text"]
    assert found["alerts"][0].startswith("▲ “Do this next” was not saved: The tracker refused: the disk is full.")
    assert found["calls"] == [["retry", {"name": "0017-ab"}]]
    assert "Do this next" not in found["buttons"]  # "Try again" is that very act; the others stay
    assert "Not needed any more" in found["buttons"]
    assert page(shown, ["click", "Put it away"], report="demo-b")["calls"] == [["dismiss", {"name": "0017-ab"}]]
    kept = page(shown, report="demo-a")["text"]
    assert "Kept on this Mac, goes to the tracker as soon as it answers." in kept
    lost = data(item("n", refused={**refused, "what": "create"}))
    gone = page(lost, ["click", "Put it away"], report="demo-n")
    assert "This report is only on this Mac" in gone["alerts"][0]
    assert gone["calls"][0][2] == {"summary": "This report is only here; its words are gone then."}


def test_the_words_of_a_refused_note_stand_above_what_can_be_done_with_it(page):
    refused = {"name": "0017-ab", "what": "note", "problem": "no room", "text": "The third digit\nis wrong."}
    shown = data(item("a", place=1, refused=refused))
    found = page(shown, report="demo-a")["text"]
    assert "The note was not saved: no room. The third digit is wrong. Try again Put it away" in found
    put_away = page(shown, ["click", "Put it away"], report="demo-a")["calls"]
    assert put_away == [
        ["dismiss", {"name": "0017-ab"}, {"summary": "This note is only here; its words are gone then."}]
    ]


def test_what_was_refused_is_counted_at_the_top_and_opens(page):
    refused = {"name": "0017-ab", "what": "note", "problem": "no room"}
    shown = data(
        item("a", place=1), item("b", place=2, refused=refused), item("c", group="done", refused=refused), refused=2
    )
    for width in (390, 1440):
        found = page(shown, ["click", "2 changes"], width=width, window=width)
        assert "▲ 2 changes were not saved." in found["text"]
        assert found["rows"] == 3 + 2  # the board, and the list of the two it is about
    assert "▲ 1 change was not saved." in page(data(item("b", refused=refused), refused=1))["text"]
    assert "not saved" not in page(data(item("a", place=1)))["text"].lower()
    held = page({**data(), "ready": False, "problem": "The tracker did not answer.", "refused": 1})["text"]
    assert "1 change was not saved. You can try again once the tracker can be read." in held


def test_the_filter_and_the_search_narrow_every_group(page):
    assert page(BOARD, ["click", "Yours"])["rows"] == 4
    assert page(BOARD, ["click", "Bugs"])["rows"] == 2
    assert page(BOARD, ["click", "Wishes"])["checked"] == ["Wishes"]
    found = page(BOARD, ["type", "Search issues", "0.9.98 title"])
    assert (found["rows"], "Nothing here matches." in found["text"]) == (1, True)


def test_a_phone_folds_done_and_opens_the_search_over_the_filter(page):
    phone = page(BOARD, width=390)
    assert phone["folded"] == ["Done 4 The last 14 days"]
    assert ["Search issues", ""] not in phone["fields"]
    assert phone["choices"] == ["Show"]
    opened = page(BOARD, ["click", "Search"], width=390)
    assert ["Search issues", ""] in opened["fields"]
    assert opened["choices"] == []
    assert "Search issues" in opened["focused"]
    found = page(BOARD, ["click", "Search"], ["type", "Search issues", "title g"], width=390)
    assert (found["rows"], found["folded"]) == (1, [])  # what was found is not hidden in a fold
    closed = page(
        BOARD, ["click", "Search"], ["type", "Search issues", "title g"], ["click", "Close the search"], width=390
    )
    assert (closed["rows"], closed["choices"]) == (8, ["Show"])
    assert page(BOARD, ["click", "Search"], ["key", "Search issues", "Escape"], width=390)["choices"] == ["Show"]


def test_a_side_panel_shows_a_report_in_place_of_the_list_and_a_phone_over_it(page):
    panel = page(BOARD, ["click", "Title k"], width=390, window=1440)
    assert ("Back" in panel["buttons"], "Close" in panel["buttons"]) == (True, False)
    assert page(BOARD, ["click", "Title k"], ["click", "Back"], width=390, window=1440)["report"] is None
    listed = page(BOARD, ["click", "2 issues"], ["click", "Title p"], ["click", "Back"], width=390, window=1440)
    assert (listed["report"], "Back" in listed["buttons"]) == (None, True)  # back to the list it was opened from
    phone = page(BOARD, ["click", "Title k"], width=390)
    assert ("Back" in phone["buttons"], "Close" in phone["buttons"]) == (False, True)


def test_a_long_group_ends_in_a_count_that_opens_the_rest(page):
    shown = data(*[item(f"n{number}", place=number + 1) for number in range(30)])
    assert page(shown)["rows"] == 8
    assert page(shown, ["click", "22 more"])["rows"] == 38


def test_old_data_an_empty_tracker_loading_and_errors_are_one_plain_sentence(page):
    old = page(data(item("a", place=1), as_of="2026-12-24T13:43:00Z", is_old=True))["text"]
    assert ", 47 min ago: what changed since is not here." in old
    empty = page(data())["text"]
    for words in ("Nobody works on an issue right now.", "Nothing waits.", "Nothing got done in the last 14 days."):
        assert words in empty
    assert page(None, loading=True)["text"] == "Reading what is being worked on."
    assert page(None)["text"] == "Issues cannot be shown here."
    assert page(None, abi=2)["error"] == "Issues requires Heinzel plugin SDK 1"
    assert page(BOARD, width=0)["rows"] == 0  # nothing is drawn before the page has a width


ASK = "What should be different?"
BUG = "Dark mode loses the focus ring"


def test_one_line_asks_and_everything_else_opens_only_after_typing(page):
    found = page(BOARD, ["type", ASK, BUG])
    assert found["first"]["choices"] == ["Show"]
    assert found["choices"] == ["What it is", "Can you still use it?", "Show"]
    assert found["checked"] == ["Bug", "All"]  # its kind is read from the words; the question has no answer yet
    sent = page(BOARD, ["type", ASK, BUG], ["send"])
    assert sent["calls"] == [["send", {"text": BUG, "kind": "bug"}]]  # and goes without one
    assert "Received. It stands under Next." in sent["text"]
    assert [ASK, ""] in sent["fields"]
    kept = page(BOARD, ["type", ASK, BUG], ["send"], answer={"title": BUG, "is_saved": False})["text"]
    assert "Kept on this Mac, goes to the tracker as soon as it answers." in kept and "Received" not in kept
    wish = page(BOARD, ["type", ASK, "I would like a dark theme"], ["send"])
    assert wish["calls"] == [["send", {"text": "I would like a dark theme", "kind": "feature"}]]


def test_the_persons_answers_win_and_a_file_goes_along_where_hz_can_confirm_one(page):
    steps = (["type", ASK, "A dark theme"], ["click", "Bug"], ["click", "With a workaround"])
    sent = page(BOARD, *steps, ["choose", "shot.txt", "hello"], ["send"], **LONG)
    told = {
        "text": "A dark theme",
        "kind": "bug",
        "usable": "workaround",
        "file_name": "shot.txt",
        "file_data": "aGVsbG8=",
    }
    assert sent["calls"] == [["send", told]]
    assert "Add a picture" not in page(BOARD, ["type", ASK, "x"])["buttons"]
    switched = page(BOARD, *steps, ["click", "Wish"], ["send"])
    assert switched["calls"] == [["send", {"text": "A dark theme", "kind": "feature"}]]
    large = page(BOARD, ["type", ASK, "x"], ["choose", "big.txt", "x" * (2 * 1024 * 1024 + 1)], ["send"], **LONG)
    assert (large["calls"], large["alerts"]) == ([], ["big.txt is larger than 2 MiB."])


def test_a_failed_send_keeps_the_words(page):
    failed = page(BOARD, ["type", ASK, BUG], ["send"], fail="The tracker refused: no")
    assert (failed["alerts"], [ASK, BUG] in failed["fields"]) == (["The tracker refused: no"], True)
    called_off = page(BOARD, ["type", ASK, BUG], ["send"], fail="Cancelled")
    assert called_off["alerts"] == []
    assert "Not sent; your text is still here." in called_off["text"]


def test_pointing_is_offered_only_where_hz_can(page):
    assert "Point at it" not in page(BOARD)["buttons"]
    found = page(BOARD, ["click", "Point at it"], canPoint=True)
    assert found["pointed"] == 1  # once, without an argument


def test_setting_it_up_is_a_form_and_sends_only_what_was_filled_in(page):
    off = {"ready": False, "problem": "Issue tracking is not set up.", "folder": "~/old", "extra_labels": []}
    found = page(off, ["send"])
    assert "Issue tracking is not set up." in found["text"]
    assert "hz " not in found["text"]  # no terminal command anywhere
    assert found["calls"] == [["connect", {"path": "~/old", "labels": ""}]]
    assert "Issue tracking is set up." in found["text"]
    failed = page(off, ["send"], fail="No database there")
    assert failed["alerts"] == ["No database there"]
    assert page({**off, "folder": None}, ["send"])["calls"] == []
