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
    truth = {key: more.pop(key, usual) for key, usual in {"merged_day": 88, "to_main_minutes": 10}.items()}
    page = {"pulls": pulls, "main": GREEN, "truth": truth | {"waiting": None}, "macs_do": []} | more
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
IN = "88 got in within 24 hours"


def test_the_sentence_says_how_many_wait_and_how_many_need_somebody(tmp_path):
    assert sentence(tmp_path, pull(1), pull(2)) == f"2 changes wait to get in, nobody has to do anything, {IN}."
    assert sentence(tmp_path, WAITS, pull(2), to_main_minutes=30) == (
        f"2 changes wait to get in, nobody has to do anything, 1 waits for a Mac, {IN}."
    )
    work = [pull(3, "builder", "work"), pull(4, "review", "work"), pull(5, "builder", "work")]
    assert sentence(tmp_path, *work, pull(6)) == f"4 changes wait to get in, 3 of them need somebody, {IN}."
    assert sentence(tmp_path, work[0], merged_day=None) == "1 change waits to get in, 1 of them needs somebody."


def test_the_sentence_says_the_number_every_tab_counts(tmp_path):
    truth = {"waiting": {"all": 12, "needs": 3, "left": 1}, "merged_day": 59, "to_main_minutes": 13}
    assert sentence(tmp_path, pull(1), truth=truth) == (
        "12 changes wait to get in, 3 of them need somebody, 1 left for days, 59 got in within 24 hours."
    )


def test_a_program_that_fails_its_tests_and_a_hold_come_first(tmp_path):
    blocked = [pull(1, "main"), pull(2, "main"), pull(3)]
    assert sentence(tmp_path, *blocked, main=RED, merged_day=0) == (
        "The program does not pass its tests, 3 changes wait to get in, nothing got in within 24 hours."
    )
    held = RED | {"held": "merge freeze is on"}
    assert sentence(tmp_path, *blocked, main=held, merged_day=5) == (
        "The program does not pass its tests, nothing gets in now, 3 changes wait to get in, 5 got in within 24 hours."
    )
    assert sentence(tmp_path, *blocked, merged_day=None) == (
        "The program has to be tested again first, 3 changes wait to get in, nobody has to do anything."
    )


def test_nothing_waiting_and_nobody_knows(tmp_path):
    assert sentence(tmp_path) == f"Nothing waits to get in, {IN}."
    assert sentence(tmp_path, main=None, merged_day=None) == (
        "Nothing waits to get in, nobody can say whether the program passes its tests."
    )


def test_what_takes_three_times_the_usual_time_is_named(tmp_path):
    slow = pull(7, waited_minutes=86)
    assert "1 takes longer than usual" in sentence(tmp_path, slow, pull(8, waited_minutes=29))
    assert "usual" not in sentence(tmp_path, slow, to_main_minutes=None)
    assert "usual" not in sentence(tmp_path, slow, to_main_minutes=40)


def test_what_is_old_is_no_news(tmp_path):
    old = pull(9, "builder", "work", is_idle=True, queued_days=12, says="changes the same lines")
    said = sentence(tmp_path, old)
    assert said.startswith("1 change waits to get in, 1 left for days")
    assert "somebody" not in said
    assert (
        run(tmp_path, "out = m.says(page.pulls[0], now);", old) == "Core #9, changes the same lines, queued 12 days ago"
    )
    rows = run(tmp_path, "out = m.rowsWords(page.pulls);", old)
    assert rows == "Why each one waits, in sm's own words; 1 left for days."


def test_every_underlined_word_opens_what_it_counts(tmp_path):
    old = pull(9, "builder", "work", is_idle=True)
    pulls = [WAITS, pull(1, "review", "work"), pull(2, "builder", "work"), pull(3), pull(5, waited_minutes=90), old]
    steps = """out = m.headline(page).filter((part) => part.opens?.type === "pulls").map((part) =>
      [part.words, m.listed(page.pulls, part.opens.key, 10).found.length]);"""
    assert run(tmp_path, steps, *pulls) == [
        ["6 changes", 6],
        ["2 of them need somebody", 2],
        ["1 left for days", 1],
        ["1 waits for a Mac", 1],
        ["1", 1],
    ]


def test_the_story_says_why_how_long_and_who_moves(tmp_path):
    steps = "out = m.story(page.pulls[1], page.pulls, page.macs_do, now);"
    assert run(tmp_path, steps, pull(2), WAITS, macs_do=["a release", "main"]) == [
        "Core #1505 is number 2 of the 2 that get in by themselves.",
        "It waits for a Mac, for 40 min now.",
        "6 jobs are before it.",
        "The Macs work for a release and main now.",
        "Nobody has to do anything: it goes on when a Mac is free.",
    ]
    green = pull(3, "main", says="waits until the program is tested again", waited_minutes=22, is_green=True)
    assert run(tmp_path, steps, pull(2), green)[1:3] == [
        "It waits until the program is tested again.",
        "Its own tests have been fine for 22 min.",
    ]


def test_the_line_under_a_title(tmp_path):
    steps = "out = page.pulls.map((pull) => m.says(pull, now));"
    due = pull(2, says="1 test still runs", expected="2026-01-15T10:42:00Z")
    assert run(tmp_path, steps, WAITS, due, due | {"expected": "2026-01-15T09:00:00Z"}) == [
        "Core #1505, waits for a Mac, 6 jobs before it, for 40 min",
        "Core #2, 1 test still runs, gets in about 10:42",
        "Core #2, 1 test still runs",
    ]
    green = pull(3, "queue", says="is being brought up to date", waited_minutes=86, is_green=True)
    assert run(tmp_path, steps, green) == ["Core #3, is being brought up to date, green for 86 min"]


def test_the_program_in_words(tmp_path):
    steps = "out = [m.mainWords(page.main), m.mainStory(page.main).length];"
    assert run(tmp_path, steps, main=RED | {"held": "merge freeze"}) == [
        "Does not pass its tests: Lint and CI OK failed. Nothing gets in now.",
        3,
    ]
    assert run(tmp_path, steps, main=None)[0] == "Not known: sm could not read its tests."
    running = GREEN | {"state": "running"}
    assert run(tmp_path, steps, main=running)[0] == "Being tested: the last test passed."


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
        "1 got in yesterday between 10:05 and 11:00",
        "Nobody counted yesterday between 11:00 and 12:00",
        "Nothing got in today between 07:00 and 08:00",
        "3 got in today between 08:00 and 09:00",
        "1 got in today since 10:00",
    ]
