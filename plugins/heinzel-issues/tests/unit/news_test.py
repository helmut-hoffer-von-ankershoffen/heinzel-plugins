"""What became of a request is told once, the furthest step only, and nothing on the first look."""

from datetime import UTC, datetime, timedelta

import pytest

from heinzel_issues._news import Memory, News, Stand, look, notice

pytestmark = pytest.mark.unit

T0 = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def stand(key="a", **more):
    return Stand(**{"id": f"demo-{key}", "title": f"Title {key}", "asked_at": T0 - timedelta(days=1), **more})


def told(*looks):
    """The leads of every look after the other, one look each five minutes."""
    memory, said = Memory(), []
    for index, stands in enumerate(looks):
        now = T0 + timedelta(minutes=5 * index)
        news, memory = look(stands, memory, now, now)
        said.append([f"{piece.stand.id}: {piece.lead}" for piece in news])
    return said


DONE = {"is_done": True}
CANDIDATE = {**DONE, "version": "0.9.99rc54"}


def test_a_request_is_told_of_at_each_of_its_four_steps_and_never_twice():
    steps = [
        [stand()],
        [stand(began=True)],
        [stand(began=True)],
        [stand(**DONE)],
        [stand(**CANDIDATE, is_here="no")],
        [stand(**CANDIDATE, is_here="yes")],
        [stand(**{**DONE, "version": "0.9.99", "is_released": True}, is_here="yes")],
    ]
    assert told(*steps) == [
        [],
        ["demo-a: Work began"],
        [],
        ["demo-a: Done"],
        ["demo-a: In 0.9.99rc54"],
        ["demo-a: On your Mac"],
        [],  # the release of what one has already is no news
    ]


def test_the_first_look_says_nothing_and_later_only_what_is_new():
    old = [stand("a", **CANDIDATE), stand("b", began=True)]
    late = stand("c", **DONE)  # it was there all the time, only nobody could see it
    fresh = stand("d", asked_at=T0 + timedelta(minutes=7), began=True)
    assert told(old, old, [*old, late, fresh]) == [[], [], ["demo-d: Work began"]]
    # What was asked for after the tracker was read was not there to be seen.
    _, memory = look(old, Memory(), T0 + timedelta(minutes=10), T0)
    news, _ = look([*old, late, fresh], memory, T0 + timedelta(minutes=15), T0 + timedelta(minutes=14))
    assert [piece.stand.id for piece in news] == ["demo-d"]


def test_several_steps_in_between_make_one_piece_of_news():
    assert told([stand()], [stand(**CANDIDATE, is_here="yes")]) == [[], ["demo-a: On your Mac"]]
    assert told([stand()], [stand(**CANDIDATE)]) == [[], ["demo-a: In 0.9.99rc54"]]


def test_what_nobody_says_this_time_is_not_forgotten():
    whole, bare = stand(**CANDIDATE, is_here="yes"), stand(**DONE)
    assert told([stand()], [whole], [bare], [], [whole]) == [[], ["demo-a: On your Mac"], [], [], []]


def test_one_that_is_opened_again_is_news_again():
    looks = [[stand()], [stand(**DONE)], [stand()], [stand(began=True)], [stand(**DONE)]]
    assert told(*looks)[1:] == [["demo-a: Done"], [], ["demo-a: Work began"], ["demo-a: Done"]]


def test_heinzel_itself_tells_that_a_suggestion_is_done_and_issues_the_rest():
    looks = [[stand(is_told=True)], [stand(is_told=True, **DONE)], [stand(is_told=True, **CANDIDATE)]]
    assert told(*looks) == [[], [], ["demo-a: In 0.9.99rc54"]]
    at_once = [
        [stand(is_told=True)],
        [stand(is_told=True, **CANDIDATE)],
        [stand(is_told=True, **CANDIDATE, is_here="yes")],
    ]
    assert told(*at_once) == [[], [], ["demo-a: On your Mac"]]  # its own notice names the version already
    assert told([stand(is_told=True)], at_once[2]) == [[], ["demo-a: On your Mac"]]  # which its own never says


def test_done_once_more_is_another_piece_of_news():
    first, second = (News("done", stand(**DONE, turn=T0 + timedelta(hours=hours))) for hours in (1, 2))
    assert first.key == News("done", first.stand).key != second.key  # core drops a repeated key for a day


def test_it_is_remembered_when_something_was_first_seen_as_it_is_now():
    def seen(*states, memory=None):
        for index, state in enumerate(states):
            now = T0 + timedelta(minutes=5 * index)
            _, memory = look([stand(state=state)], memory or Memory(), now, now)
        return memory.known["demo-a"].changed_here

    assert seen("next", "next") is None  # it was like that when anybody looked first
    assert seen("next", "done") == seen("next", "done", "done") == T0 + timedelta(minutes=5)
    assert seen("next", "done", "next") == T0 + timedelta(minutes=10)


def test_the_news_says_what_was_done_where_somebody_wrote_it():
    said = notice([News("done", stand(**DONE, outcome="The week view shows the numbers."))])
    assert said.body == "You asked for this. The week view shows the numbers."
    longer = notice([News("version", stand(**CANDIDATE, is_here="no", outcome="word " * 100))]).body
    assert longer.startswith("You asked for this. word") and longer.endswith("word… Update Heinzel to have it.")
    assert len(longer) < 280


@pytest.mark.parametrize(
    ("stage", "more", "title", "body"),
    [
        ("began", {"began": True}, "Work began: Title a", "You asked for this. Open it to see how far it is."),
        ("done", DONE, "Done: Title a", "You asked for this. Open it to see what was done."),
        (
            "version",
            {**CANDIDATE, "is_here": "no"},
            "In 0.9.99rc54: Title a",
            "You asked for this. Update Heinzel to have it.",
        ),
        (
            "version",
            {**DONE, "version": "1.2.0", "is_released": True},
            "Released in 1.2.0: Title a",
            "You asked for this. Open it to see what was done.",
        ),
        ("here", CANDIDATE, "On your Mac: Title a", "You asked for this. The Heinzel you use has it."),
    ],
)
def test_one_piece_of_news_names_the_request_and_opens_it(stage, more, title, body):
    found = notice([News(stage, stand(**more))])
    assert (found.title, found.body, found.report) == (title, body, "demo-a")


def test_several_at_once_are_one_notice_with_the_furthest_first():
    news = [
        News("began", stand("a")),
        News("done", stand("b")),
        News("version", stand("c", **CANDIDATE)),
        News("here", stand("d")),
        News("here", stand("e", title="T" * 90)),
        News("began", stand("f")),
    ]
    found = notice(news)
    assert (found.title, found.report) == ("6 of your requests moved on", None)
    assert found.body == (
        f"On your Mac: “Title d”, “{'T' * 69}…”. In 0.9.99rc54: “Title c”. Done: “Title b”. And 2 more."
    )
    assert found.key == notice(news[::-1]).key != notice(news[1:]).key


def test_what_was_not_there_for_long_is_forgotten():
    _, memory = look([stand()], Memory(), T0, T0)
    _, later = look([], memory, T0 + timedelta(days=89), T0)
    assert list(later.known) == ["demo-a"]
    _, gone = look([], later, T0 + timedelta(days=91), T0)
    assert gone.known == {}
