"""The page: how it goes in one sentence, three groups, one report beside them, and what a person can do there."""

import json
from datetime import datetime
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


def clock(stamp):
    """As the page says a time of day: in the time zone of whoever reads it."""
    return f"{datetime.fromisoformat(stamp).astimezone():%H:%M}"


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
    assert text.startswith("2 issues are being worked on, 1 of them is stuck, 2 wait. Done: 1 of yours ")
    for words in (
        "Builder on Pro, in the checks for 43 min",
        "Stuck: a test failed twice",
        "Waits for “Search finds a word”",  # a title inside a sentence stands in quotation marks
        "In 0.9.99rc54, not on this Mac yet",
        "Released in 0.9.98, on this Mac",
        "Not planned",
        "Finished, in no version yet",
    ):
        assert words in text
    assert found["rows"] == 8
    assert found["folded"] == []


def test_a_count_in_the_sentence_opens_what_it_counts_and_a_row_its_report(page):
    listed = page(BOARD, ["click", "Done: 1 of yours"])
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
    assert "Nobody has it yet. It is 2nd of the 2 that wait." in known
    blind = page(data(*waiting, has_flow=False), report="demo-b")["text"]
    assert "hz cannot see here who is working." in blind
    assert "Nobody works" not in blind
    assert "2 issues wait." in blind
    assert "As far as Heinzel can see, nobody has it yet. It is 2nd of the 2 that wait." in blind
    assert "It is next in line." in page(data(*waiting, has_flow=False), report="demo-a")["text"]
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


def test_a_place_in_the_line_says_what_it_is(page):
    items = [item(f"n{place}", place=place, is_yours=place == 2) for place in (1, 2, 3, 11, 12, 22)]
    items[2]["labels"] = ["from-hz"]
    items[1]["labels"] = ["from-hz"]
    text = page(data(*items, item("r", place=5, status="deferred")), report="demo-r")["text"]
    for words in ("1st in line, asked for today", "2nd in line, you suggested it today", "3rd in line, asked for"):
        assert words in text
    for words in ("11th", "12th", "22nd"):
        assert f"{words} in line" in text
    assert "Set aside for now" in text and "It is set aside for now." in text and "5th in line" not in text


@pytest.mark.parametrize(
    ("title", "body", "heading", "text"),
    [
        ("Show the week", "Show the week.", "Show the week", ""),
        ("Show the week", "Show the week. I plan by it.", "Show the week", "I plan by it."),
        ("Show the week…", "Show the week number here. Please.", "Show the week number here", "Please."),
        ("Where is it?", "Where is it? I looked.", "Where is it?", "I looked."),
        ("Show the week", "Show the weekend too.", "Show the week", "Show the weekend too."),
        ("Show the week", "Another text.", "Show the week", "Another text."),
        ("Show…", "Show " + "a " * 120, "Show…", "… " + ("a " * 120).strip()),
    ],
)
def test_the_beginning_of_a_text_is_not_said_twice(page, title, body, heading, text):
    found = page(data(item("a", place=1, title=title, body=body)), report="demo-a")
    assert f" {heading} Asked for today at" in found["text"]
    assert (f"It is next in line. {text} Asked" if text else "It is next in line. Asked") in found["text"]


def test_what_was_done_is_the_first_thing_one_reads(page):
    ends = {"since": NOW, "outcome": "The week view shows the numbers.", "is_yours": True, "acts": ["reopen"]}
    done = page(data(item("a", "done", body="Please.", **ends)), report="demo-a")["text"]
    assert " Title a What was done The week view shows the numbers. You asked for this today" in done
    assert done.count("The week view shows the numbers.") == 1
    dropped = {**ends, "outcome": "Not needed any more", "where": "not_planned"}
    text = page(data(item("a", "done", **dropped)), report="demo-a")["text"]
    assert " Title a Why it was closed Not needed any more. You asked for this today at" in text
    assert "It was closed today at" in text and "because" not in text
    assert "What was done" not in page(data(item("a", "done", since=NOW)), report="demo-a")["text"]


def test_after_open_again_both_stay_in_what_happened(page):
    before = {
        "done_at": "2026-12-24T13:04:00Z",
        "outcome": "The week view shows the numbers.",
        "at": "2026-12-24T13:09:00Z",
    }
    lines = "Sent today {} Done: The week view shows the numbers. today {} Opened again by you today {} "
    times = [clock(stamp) for stamp in ("2026-12-24T08:00:00Z", before["done_at"], before["at"])]
    mine = item("a", place=1, is_yours=True, reopened=[{**before, "is_by_you": True}])
    assert lines.format(*(f"at {time}" for time in times)).strip() in page(data(mine), report="demo-a")["text"]
    trail = [{"station": "asked", "at": "2026-12-24T08:00:00Z"}, {"station": "building", "at": NOW}]
    others = item("a", "now", trail=trail, since=NOW, reopened=[{"at": before["at"]}])
    text = page(data(others), report="demo-a")["text"]
    assert f"Done Opened again today at {times[2]} Work began today" in text and "by you" not in text


def test_one_that_was_closed_undone_and_opened_again_was_never_done(page):
    before = {"done_at": "2026-12-24T13:04:00Z", "at": "2026-12-24T13:09:00Z", "is_by_you": True, "is_dropped": True}
    mine = item("a", place=1, is_yours=True, reopened=[{**before, "outcome": "Not needed any more"}])
    text = page(data(mine), report="demo-a")["text"]
    assert "Closed: Not needed any more today at" in text and "Done:" not in text


@pytest.mark.parametrize("shown", ["asked", "steps", "notes", "text"])
def test_a_word_without_an_end_breaks_instead_of_running_out_of_the_box(shown):
    """What others write can be one long link; the page itself is measured in a browser."""
    style = VIEW.with_name("style.css").read_text()
    rules = [rule.partition("{") for rule in style.split("}")]
    said = [rule for names, _, rule in rules if f".hzi-{shown}" in [name.strip() for name in names.split(",")]]
    assert any("overflow-wrap: anywhere" in rule for rule in said)


def test_what_one_sent_is_sent_and_what_others_asked_for_is_asked(page):
    ours = [item("a", place=1, is_yours=True), item("b", place=2, labels=["from-hz"]), item("c", place=3)]
    said = [page(data(*ours), report=f"demo-{key}")["text"] for key in "abc"]
    assert ["Sent today at" in text for text in said] == [True, True, False]
    assert ["Asked today at" in text for text in said] == [False, False, True]


def test_what_got_done_for_one_is_a_quiet_word_and_only_for_a_week(page):
    late = item("late", "done", is_yours=True, since="2026-12-18T14:00:00Z")
    old = item("old", "done", is_yours=True, since="2026-12-16T14:00:00Z")
    waits = item("a", place=1)
    found = page(data(waits, late, old), ["click", "Done: 1 of yours"])
    assert found["first"]["text"].startswith("Nobody works on an issue right now, 1 waits. Done: 1 of yours ")
    assert found["rows"] == 3 + 1  # the list beside the board has the one it counted
    alone = page(data(waits, old))["text"]
    assert alone.startswith("Nobody works on an issue right now, 1 waits, 1 is done. ") and "of yours" not in alone


def test_the_column_with_the_row_stays_beside_its_report(page):
    shown = {"width": 900, "window": 1440}
    text = page(BOARD, report="demo-d", **shown)["text"]
    assert "Title e" in text and "Title p" not in text and "Title w" not in text
    assert "Title w" in page(BOARD, report="demo-w", **shown)["text"]
    for wide in ({**shown, "width": 1100}, shown):
        closed = page(BOARD, ["click", "Close"], report="demo-d", **wide)["text"]
        assert "Title e" in closed and "Title p" in closed and "Title w" in closed
    assert "Title p" in page(BOARD, report="demo-d", width=1100)["text"]
    many = data(*(item(f"n{place}", place=place) for place in range(1, 12)))
    far = page(many, report="demo-n10")  # behind "more" otherwise
    assert (far["current"], far["rows"], "2 more" in far["buttons"]) == (["Title n10"], 9, True)


def test_closing_a_report_goes_back_to_its_row_also_where_a_click_gives_no_focus(page):
    found = page(BOARD, ["click", "Title k"], ["click", "Close"])  # as in Safari: nothing has the focus after a click
    assert found["focused"][-1] == "[aria-current]"


def test_what_one_can_do_stands_last(page):
    for of in (item("a", place=2, acts=ACTS), item("a", "done", since=NOW, acts=["note", "reopen"])):
        found = page(data(of), report="demo-a")
        assert found["last"].endswith(("Do this next Not needed any more", "Open again"))


@pytest.mark.parametrize(
    ("more", "words"),
    [
        ({"kind": "wish"}, "Wish"),
        ({"kind": "bug", "is_yours": True}, "Bug, yours"),
        ({"kind": "chore"}, "Chore"),
        ({}, "Neither a bug nor a wish"),
        ({"kind": "bug", "stuck": "a test failed"}, "Bug, stuck"),
    ],
)
def test_every_sign_says_in_words_what_it_means(page, more, words):
    assert page(data(item("a", "now", **more)))["signs"] == [words]


def test_where_one_pointed_stands_apart_from_ones_words(page):
    along = {"Page": "Today", "Element": "Today: 3 checks", "Version": "0.9.99", "Window": "390 x 844", "Look": "dark"}
    text = page(data(item("a", place=1, body="Smaller.", along=along)), report="demo-a")["text"]
    assert "Sent along: page “Today”, “3 checks”, version 0.9.99" in text
    assert "Window 390 x 844" in text and "Look dark" in text


@pytest.mark.parametrize(
    ("more", "said"),
    [
        ({"worker": {"title": "Builder"}, "station": "review"}, "Builder works on it, now in review for 30 min."),
        ({"station": "review"}, "It is in review for 30 min. Who has it cannot be seen here."),
        ({}, "Who has it cannot be seen here."),
    ],
)
def test_one_that_is_begun_says_who_has_it_or_that_this_cannot_be_seen(page, more, said):
    begun = item("a", "now", since="2026-12-24T14:00:00Z", **more)
    assert said in page(data(begun), report="demo-a")["text"]


@pytest.mark.parametrize("more", [{"place": 1}, {"place": 4, "status": "deferred"}, {"place": 4, "waits_for": ["X"]}])
@pytest.mark.parametrize("has_flow", [True, False])
def test_one_that_waits_always_says_that_nobody_has_it_yet(page, more, has_flow):
    text = page(data(item("a", **more), has_flow=has_flow), report="demo-a")["text"]
    assert "Nobody has it yet." in text if has_flow else "nobody has it yet." in text


def test_a_place_is_told_in_the_line_the_top_of_the_page_counts(page):
    waiting = [item(f"n{place}", place=place) for place in range(1, 198)]
    near = page(data(*waiting), report="demo-n10")["text"]
    assert "197 wait." in near and "It is 10th of the 197 that wait." in near
    far = page(data(*waiting), report="demo-n155")["text"]
    assert "It is one of the 197 that wait." in far and "come first" not in far
    assert "Place in line 155th of 197" in far  # the number stays within reach


@pytest.mark.parametrize(
    ("minutes", "words"),
    [(45, "within an hour"), (200, "within a few hours"), (900, "within a day"), (4000, "within 3 days")],
)
def test_how_soon_suggestions_are_begun_is_said_beside_one_that_waits(page, minutes, words):
    fresh = item("a", place=1, labels=["from-hz"], asked_at="2026-12-24T14:00:00Z")
    assert f"Suggestions are usually begun {words}." in page(data(fresh, begins_in=minutes), report="demo-a")["text"]


@pytest.mark.parametrize(
    ("more", "minutes"),
    [
        ({"labels": ["from-hz"]}, None),  # too few were begun to say
        ({"labels": ["from-hz"]}, 30_000),  # weeks: saying it helps nobody
        ({"labels": ["from-hz"]}, 60),  # it has waited longer than that by now
        ({}, 900),  # not a suggestion
        ({"labels": ["from-hz"], "status": "deferred"}, 900),
        ({"labels": ["from-hz"], "waits_for": ["X"]}, 900),
    ],
)
def test_how_soon_is_left_out_where_it_would_not_be_honest(page, more, minutes):
    text = page(data(item("a", place=1, **more), begins_in=minutes), report="demo-a")["text"]
    assert "usually" not in text


def test_do_this_next_says_what_it_does_before_it_is_pressed(page):
    waiting = [item("a", place=1, acts=["first"]), item("b", place=2, acts=["first"])]
    said = "“Do this next” moves it ahead of everything else that waits; it starts when somebody is free"
    text = page(data(*waiting), report="demo-b")["text"]
    assert said in text and "no button moves it back" in text
    assert "“Do this next”" not in page(data(*waiting), report="demo-a")["text"]  # it is first: no button
    aside = item("c", place=3, acts=["first"], status="deferred")
    assert "ends the setting aside and moves it ahead" in page(data(*waiting, aside), report="demo-c")["text"]


def test_a_part_that_quotes_its_own_words_gets_no_second_quotes(page):
    along = {"Page": "Today", "Part": "Today: Button “Add”", "Version": "0.9.99"}
    text = page(data(item("a", place=1, along=along)), report="demo-a")["text"]
    assert "Sent along: page “Today”, Button “Add”, version 0.9.99" in text


def test_part_is_read_like_element_and_neither_word_is_shown(page):
    along = {"Page": "Today", "Part": "Today: 3 checks", "Version": "0.9.99"}
    text = page(data(item("a", place=1, along=along)), report="demo-a")["text"]
    assert "Sent along: page “Today”, “3 checks”, version 0.9.99" in text
    assert "Part" not in text and "Element" not in text


def test_a_link_opens_one_report_and_one_that_is_gone_says_so(page):
    assert "Builder on Pro works on it, now in the checks for 43 min." in page(BOARD, report="demo-k")["text"]
    gone = page(BOARD, report="demo-zz")["text"]  # sent a moment ago, or done long ago: the page cannot know which
    assert "Not on the board If it was sent just now, it shows here within half a minute." in gone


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
        "Sent with it, not shown here: big.png, log.txt",
        "Sent on Tuesday",
        "Work began yesterday",
        "In 0.9.99rc54 today",
        "The digits differ.",
        "This page leaves some of the text out",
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
    assert "Sent. It stands under Next." in sent["text"]
    assert [ASK, ""] in sent["fields"]
    kept = page(BOARD, ["type", ASK, BUG], ["send"], answer={"title": BUG, "is_saved": False})["text"]
    assert "Kept on this Mac, goes to the tracker as soon as it answers." in kept and "Sent." not in kept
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


def test_settings_shows_setup_status_and_offers_the_saved_folder(page):
    status = {"connection": "needed", "can_set_up": True, "saved_folder": True, "revision": "shown"}
    found = page(status, ["click", "Use saved Beads folder"])
    assert found["calls"] == [["connect-tracker", {"revision": "shown"}]]
    assert "Issue tracking is set up." in found["text"]
    assert "More options" not in found["text"]
    assert "Beads is set up on this Mac." in page({**status, "connection": "beads"})["text"]
    guest = page({**status, "can_set_up": False})
    assert not guest["buttons"]
    assert "The owner can set up issue tracking" in guest["text"]


LEFT = [
    {"name": "0017-ab", "what": "create", "title": "The bell rings twice", "text": "Since Monday."},
    {"name": "0018-cd", "what": "note", "item": "demo-a", "text": "Only at night."},
    {"name": "0019-ef", "what": "first", "item": "demo-b"},
]


@pytest.mark.parametrize("is_ready", [False, True])
def test_what_waits_for_a_tracker_that_is_gone_shows_its_words_and_can_be_put_away(page, is_ready):
    gone = {"ready": is_ready, "folder": "/home/mira/board", "waiting": 2, "refused": 1, "left": LEFT}
    found = page(data(item("a", place=1), **gone), ["click", "Put it away"])
    for words in (
        "3 changes are kept on this Mac for the tracker that was in /home/mira/board",
        "New report: “The bell rings twice” Since Monday.",
        "Note to demo-a Only at night.",
        "“Do this next” for demo-b",
    ):
        assert words in found["text"]
    assert found["buttons"].count("Put it away") == 3
    # Where the form for the folder is not on the page, it says where to choose one.
    where = "Say with hz setup issues where it is now" if is_ready else "Pick below the place it was moved to"
    assert f"{where}, or put it back, and it gets them. If it is gone for good, put them away." in found["text"]
    assert "as soon as it answers" not in found["text"] and "not saved" not in found["text"]
    assert found["calls"] == [
        ["dismiss", {"name": "0017-ab"}, {"summary": "This report is only here; its words are gone then."}]
    ]
    cut = {
        **LEFT[0],
        "title": "The bell rings when somebody has o…",
        "text": "The bell rings when somebody has opened.",
    }
    text = page(data(**{**gone, "left": [cut]}))["text"]  # a title that was cut stands there whole, and once
    assert "New report: “The bell rings when somebody has opened” Put it away" in text
    one = page(data(**{**gone, "left": LEFT[2:]}), ["click", "Put it away"], fail="No: busy")
    assert "1 change is kept on this Mac for the tracker" in one["text"]
    assert (one["calls"], one["alerts"]) == ([["dismiss", {"name": "0019-ef"}]], ["No: busy"])
