"""Detail pages preserve observed counts, PR links and uncertainty."""

import pytest

from heinzel_sm._models import Activity, MainCi, Queue, QueueEta, QueueItem, Runners, Speed, TrendDay, Wait
from heinzel_sm._present import activity_page, queue_page, runners_page

pytestmark = pytest.mark.unit


def test_a_shared_main_blocker_keeps_every_pr_link_on_the_page():
    items = [
        QueueItem(
            key=f"core/{i}",
            number=i,
            repo="org/heinzel",
            state="queued",
            reason="not armed: main's CI run 123 has not completed",
            url=f"https://github.com/org/heinzel/pull/{i}",
        )
        for i in range(1, 5)
    ]
    value = Queue(items=items, main=MainCi(state="running"))
    rows = next(section for section in queue_page(value).sections if section.title == "Pull requests").rows
    assert [(row.value, row.href) for row in rows] == [("Waiting for main", item.url) for item in items]


def test_an_estimate_requires_a_known_basis_and_clear_merge_conditions():
    item = QueueItem(key="core/1", state="queued", repo="org/heinzel", number=1)
    eta = QueueEta(estimate=True, basis="median CI 17 min", total_minutes=17, items=[{"key": item.key, "minutes": 17}])
    value = Queue(items=[item], main=MainCi(state="green"), eta=eta)
    assert "ETA 17 min" in queue_page(value).sections[0].rows[0].value
    for changes in (
        {"main": None},
        {"freeze": True},
        {"main": MainCi(state="running")},
        {"eta": eta.model_copy(update={"basis": ""})},
    ):
        blocked = value.model_copy(update=changes)
        assert "ETA" not in queue_page(blocked).sections[0].rows[0].value


def test_runner_queue_depth_is_a_count_and_missing_measurements_are_not_times():
    sample = Runners(
        macos_queued=0, wait_hosted=Wait(jobs=0), speed_hosted=Speed(runs=0), speed_self_hosted=Speed(runs=0)
    )
    page = runners_page(sample)
    wait_rows = next(section.rows for section in page.sections if section.title == "Waiting for a runner")
    assert (wait_rows[0].value, wait_rows[0].detail) == ("0 waiting", None)
    assert (wait_rows[1].value, wait_rows[1].detail) == ("0 jobs", None)
    assert (
        next(section.rows for section in page.sections if section.title.startswith("Speed"))[0].value
        == "No comparable runs"
    )


def test_ticket_priorities_are_named_and_partial_pr_counts_are_not_shown_as_zero():
    value = Activity(
        prs_complete=False, open_by_priority={"P0": 23}, open_by_kind={"bug": 59}, trend=[TrendDay(date="2026-03-01")]
    )
    page = activity_page(value)
    assert (
        page.headline
        == "Not every pull request could be read · 23 open issues to do at once, of any kind, not only bugs"
    )
    assert "0 merged" not in page.model_dump_json()
    assert [series.name for series in page.chart.series] == ["Closed issues"]
