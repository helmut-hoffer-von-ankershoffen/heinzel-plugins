"""The words of the Pull requests tab: what is stuck, who has to move, and the merges of a day."""

import json

import pytest
from view_harness import VIEW, run_view_script

pytestmark = pytest.mark.unit
GREEN = {"state": "green", "before": "green", "failing": [], "held": ""}
RED = GREEN | {"state": "red", "failing": ["Lint", "CI OK"]}


def pull(number, who="checks", place="queue", **more):
    empty = {"title": "", "url": "", "says": "", "waited_minutes": None, "is_green": False, "checks": []}
    empty |= {"before": None, "expected": None, "is_idle": False, "queued_days": None, "item": None}
    return empty | {"key": str(number), "name": f"Core #{number}", "place": place, "who": who} | more


def run(tmp_path, steps, *pulls, **more):
    page = {"pulls": pulls, "main": GREEN, "merged_day": 88, "usual_minutes": 10, "macs_do": []} | more
    source = f"""
process.env.TZ = "UTC";
const m = await import({json.dumps((VIEW.parent / "pulls" / "model.js").as_uri())});
const page = {json.dumps(page)}, now = Date.parse("2026-01-15T10:05:00Z"), HOUR = 3600000;
let out;
{steps}
console.log(JSON.stringify(out));"""
    return json.loads(run_view_script(tmp_path, source))


def sentence(tmp_path, *pulls, **more):
    return run(tmp_path, "out = m.sentence(page);", *pulls, **more)


WAITS = pull(1505, "mac", says="waits for a Mac", before=6, waited_minutes=40)


def test_the_sentence_says_what_is_stuck_and_who_has_to_move(tmp_path):
    assert sentence(tmp_path, WAITS, pull(2)) == (
        "Core #1505 waits for a Mac behind 6 jobs, 1 more is on its way to main, 88 merged in 24 hours."
    )
    assert sentence(tmp_path, WAITS | {"before": None}, merged_day=None) == "Core #1505 waits for a Mac."
    work = [pull(3, "builder", "work"), pull(4, "review", "work"), pull(5, "builder", "work")]
    assert sentence(tmp_path, *work, pull(6)) == (
        "Core #4 needs a review, 2 pull requests need a builder, 1 more is on its way to main, 88 merged in 24 hours."
    )


def test_a_red_main_and_a_hold_come_first(tmp_path):
    blocked = [pull(1, "main"), pull(2, "main"), pull(3)]
    assert sentence(tmp_path, *blocked, main=RED, merged_day=0) == (
        "Main is red, 2 pull requests wait for its repair, 1 more is on its way to main, nothing merged in 24 hours."
    )
    held = RED | {"held": "merge freeze is on"}
    assert sentence(tmp_path, *blocked, main=held, merged_day=5) == (
        "Main is red, all merges are held, 3 pull requests wait, 5 merged in 24 hours."
    )


def test_nothing_stuck_nothing_waiting_and_nobody_knows(tmp_path):
    assert sentence(tmp_path, pull(1, "queue"), pull(2)) == (
        "Nothing is stuck, 2 pull requests are on their way to main, 88 merged in 24 hours."
    )
    assert sentence(tmp_path) == "Nothing waits to merge, 88 merged in 24 hours."
    assert sentence(tmp_path, main=None, merged_day=None) == "Nothing waits to merge, nobody can say how main is."


def test_what_takes_three_times_the_usual_time_is_named(tmp_path):
    slow = pull(7, waited_minutes=86)
    assert "Core #7 for longer than usual" in sentence(tmp_path, slow, pull(8, waited_minutes=29))
    assert "usual" not in sentence(tmp_path, slow, usual_minutes=None)
    assert "usual" not in sentence(tmp_path, slow, usual_minutes=40)


def test_what_is_old_is_no_news(tmp_path):
    old = pull(9, "builder", "work", is_idle=True, queued_days=12, says="conflicts with main")
    assert sentence(tmp_path, old).startswith("Nothing waits to merge")
    assert run(tmp_path, "out = m.says(page.pulls[0], now);", old) == "Core #9, conflicts with main, queued 12 days ago"
    assert (
        run(tmp_path, "out = m.rowsWords(page.pulls);", old) == "1 pull request with sm's own reasons, 1 from days ago."
    )


def test_every_underlined_word_opens_what_it_counts(tmp_path):
    pulls = [WAITS, pull(1, "review", "work"), pull(2, "builder", "work"), pull(3, "builder", "work"), pull(4), pull(5)]
    steps = """out = m.headline(page).filter((part) => part.opens?.type === "pulls").map((part) =>
      [part.words, m.listed(page.pulls, part.opens.key, 10).found.length]);"""
    assert run(tmp_path, steps, *pulls) == [["2 pull requests", 2], ["2 more", 2]]


def test_the_story_says_why_how_long_and_who_moves(tmp_path):
    steps = "out = m.story(page.pulls[1], page.pulls, page.macs_do, now);"
    assert run(tmp_path, steps, pull(2), WAITS, macs_do=["a release", "main"]) == [
        "Core #1505 is number 2 of 2 in the merge queue.",
        "It waits for a Mac, for 40 min now.",
        "6 jobs are before it.",
        "The Macs work for a release and main now.",
        "Nobody has to do anything: it goes on when a Mac is free.",
    ]
    green = pull(3, "main", says="waits until main is green again", waited_minutes=22, is_green=True)
    assert run(tmp_path, steps, pull(2), green)[1:3] == [
        "It waits until main is green again.",
        "Its own checks have been green for 22 min.",
    ]


def test_the_line_under_a_title(tmp_path):
    steps = "out = page.pulls.map((pull) => m.says(pull, now));"
    due = pull(2, says="1 check is still running", expected="2026-01-15T10:42:00Z")
    assert run(tmp_path, steps, WAITS, due, due | {"expected": "2026-01-15T09:00:00Z"}) == [
        "Core #1505, waits for a Mac, 6 jobs before it, for 40 min",
        "Core #2, 1 check is still running, on main about 10:42",
        "Core #2, 1 check is still running",
    ]
    green = pull(3, "queue", says="the queue is updating it", waited_minutes=86, is_green=True)
    assert run(tmp_path, steps, green) == ["Core #3, the queue is updating it, green for 86 min"]


def test_main_in_words(tmp_path):
    steps = "out = [m.mainWords(page.main), m.mainStory(page.main).length];"
    assert run(tmp_path, steps, main=RED | {"held": "merge freeze"}) == [
        "Red: Lint and CI OK failed. All merges are held.",
        2,
    ]
    assert run(tmp_path, steps, main=None)[0] == "Not known: sm could not read its checks."
    running = GREEN | {"state": "running"}
    assert run(tmp_path, steps, main=running)[0] == "Being checked: the run before was green."


def test_a_day_is_24_hours_and_no_hour_is_invented(tmp_path):
    steps = """
const merged = (at) => ({key: at, trail: [{station: "main", at}]});
const hours = [["2026-01-14T10", 9], ["2026-01-15T08", 3], ["2026-01-15T07", 0]];
const times = ["2026-01-14T10:01", "2026-01-14T10:30", "2026-01-15T08:10", "2026-01-15T10:01"];
const flow = {now, hours: hours.map(([at, count]) => ({at: `${at}:00:00Z`, merged: count})),
  items: times.map((at) => merged(`${at}:00Z`))};
const all = m.columns(flow, m.DAY);
const counts = all.map((column) => column.count).filter((count) => count !== null);
out = [all.length, counts, m.total(all), ...[0, 1, 21, 22, 24].map((index) => m.hourWords(all[index], now))];"""
    assert run(tmp_path, steps) == [
        25,
        [1, 0, 3, 1],
        5,
        "1 merged yesterday between 10:05 and 11:00",
        "Nobody counted yesterday between 11:00 and 12:00",
        "Nothing merged today between 07:00 and 08:00",
        "3 merged today between 08:00 and 09:00",
        "1 merged today since 10:00",
    ]
