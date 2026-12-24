"""The Pull requests page as data: who has to move, and why, from sm's own words."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from heinzel_sm import _pulls
from heinzel_sm._flow_page import FlowDocument
from heinzel_sm._models import Host, Job, MainCi, Page, Problem, Queue, QueueItem, QueueStats, Runners

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)
CORE = "example-org/heinzel"
FLOW = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "flow.json").read_text())
SILENT = Problem(kind="failed", message="sm did not answer")
MAC_ONLY = (
    "waiting 40 min: CI OK has not run yet (macOS unit and integration tests, macOS apps and CLI end-to-end"
    " still running)"
)


def item(number=7, state="queued", reason="", **more):
    data = {"key": str(number), "number": number, "repo": CORE, "state": state, "reason": reason}
    return QueueItem.model_validate(data | more)


def job(name="macOS tests", **more):
    return Job.model_validate({"job": name, "repo": CORE, "label": "heinzel-mac-ci"} | more)


def runners(*now, waiting=None, busy=2, **more):
    host = Host(name="pro", availability="busy" if busy else "available", busy_slots=busy, slots=2)
    data = {"read_at": NOW, "hosts": [host], "jobs_now": list(now), "jobs_waiting": waiting, "jobs_complete": True}
    return Runners.model_validate(data | more)


def build(*items, macs=None, flow=None, **more):
    value = Queue.model_validate({"read_at": NOW, "items": list(items)} | more)
    return _pulls.build(value, Page(title="Queue", headline="1 queued"), macs or Runners(), flow, NOW)


def one(state, reason, macs=None, **more):
    [pull] = build(item(state=state, reason=reason, **more), macs=macs).pulls
    return pull


@pytest.mark.parametrize(
    ("state", "reason", "who", "says"),
    [
        ("queued", "not armed: main's latest run is not green yet", "main", "waits until main is green again"),
        ("queued", "merge freeze: auto-merge off until it lifts", "freeze", "waits until the merge freeze lifts"),
        ("queued", "not armed: unresolved review thread", "review", "a review comment is still open"),
        ("queued", "not armed: changed protected paths", "review", "changes protected files and needs a review"),
        ("queued", "waits for batch #19, then joins the next batch", "queue", "merges with the next batch"),
        ("queued", "#12 is armed; one Core PR at a time", "queue", "waits for #12, one merges at a time"),
        ("queued", "not armed: checks not settled", "checks", "its checks have no result yet"),
        ("queued", "", "unknown", ""),
        ("queued", "something new sm learned to say", "unknown", "something new sm learned to say"),
        ("needs work", "merge conflicts", "builder", "conflicts with main"),
        ("needs work", "failing checks: web tests", "builder", "a check failed: web tests"),
        ("needs work", "something new sm learned to say", "builder", "something new sm learned to say"),
        ("needs work", "", "builder", "needs work"),
    ],
)
def test_each_reason_says_who_has_to_move(state, reason, who, says):
    pull = one(state, reason)
    assert (pull.who, pull.says) == (who, says)


def test_a_path_of_this_mac_never_reaches_the_page():
    pull = one("queued", "diverged from main; the queue's update runs (log: /Users/someone/logs/7.log)")
    assert (pull.who, pull.says) == ("queue", "the queue is updating it")
    assert "someone" not in pull.model_dump_json()
    assert "someone" not in one("queued", "a new reason (log: /Users/someone/7.log)").model_dump_json()


def test_a_queued_one_that_a_person_has_to_touch_stands_with_the_work():
    assert one("queued", "not armed: unresolved review thread").place == "work"
    assert one("queued", "merge freeze").place == "queue"


def test_checks_are_counted_with_those_sm_only_counts():
    pull = one("queued", "waiting 5 min: checks pending: Acceptance (ubuntu, browser), Lint, Test (+25)")
    assert (pull.who, pull.says, pull.waited_minutes) == ("checks", "28 checks are still running", 5)
    assert pull.checks == ["Acceptance (ubuntu, browser)", "Lint", "Test"]
    assert one("queued", "checks pending: Lint").says == "1 check is still running"
    some = one("queued", "CI OK has not run yet (Lint, Test and 3 more still running)")
    assert (some.says, some.checks) == ("5 checks are still running", ["Lint", "Test"])


def test_it_waits_for_a_mac_behind_the_jobs_that_came_first():
    waiting = [job(branch="main"), job(branch="v1.4.3", label="heinzel-mac-release"), job(pr=9), job(pr=7), job(pr=7)]
    busy = [job(branch="main"), job(branch="v1.4.3", label="heinzel-mac-release"), job(branch="main"), job(pr=9)]
    page = build(item(reason=MAC_ONLY), macs=runners(*busy, waiting=waiting))
    [pull] = page.pulls
    assert (pull.who, pull.says, pull.before, pull.waited_minutes) == ("mac", "waits for a Mac", 3, 40)
    assert page.macs_do == ["main", "a release", "Core #9"]


def test_an_sm_that_does_not_list_the_waiting_jobs_gives_no_number():
    pull = one("queued", MAC_ONLY, runners(job(branch="main"), waiting=None))
    assert (pull.who, pull.before) == ("mac", None)


@pytest.mark.parametrize(
    ("macs", "says"),
    [
        (runners(job(pr=7)), "only its Mac tests are left, and they run"),
        (runners(busy=0), "only its Mac tests are left, none runs yet"),
        (runners(busy=1), "only its Mac tests are left, none runs yet"),
        (runners(jobs_complete=False), "only its Mac tests are left"),
        (runners(read_at=NOW - timedelta(hours=2)), "only its Mac tests are left"),
        (Runners(problem=SILENT), "only its Mac tests are left"),
    ],
)
def test_it_does_not_wait_for_a_mac_while_that_is_not_known(macs, says):
    pull = one("queued", MAC_ONLY, macs)
    assert (pull.who, pull.says, pull.before) == ("checks", says, None)


def test_one_other_check_is_enough_to_not_blame_the_macs():
    reason = "checks pending: macOS tests, Lint"
    assert one("queued", reason, runners()).who == "checks"
    assert one("queued", "checks pending: macOS tests (+2)", runners()).who == "checks"


def test_green_for_how_long_is_not_waiting_for_how_long():
    green = one("queued", "green checks and unmerged for 2 h: merge freeze is on")
    assert (green.waited_minutes, green.is_green) == (120, True)
    waits = one("queued", "waiting 12 min: merge freeze")
    assert (waits.waited_minutes, waits.is_green) == (12, False)
    assert one("queued", "merge freeze").waited_minutes is None


def test_a_title_loses_the_kind_its_mark_shows():
    assert one("queued", "", title="fix(web): the footer stays put").title == "The footer stays put"
    assert one("queued", "", title="feat!: a new door").title == "A new door"
    assert one("queued", "", title="Note: keep this").title == "Note: keep this"


def test_only_addresses_on_github_become_links():
    assert not one("queued", "", url="https://example.org/pull/7").url
    address = f"https://github.com/{CORE}/pull/7"
    assert one("queued", "", url=address).url == address


def test_the_change_behind_a_pull_request_comes_from_the_flow():
    flow = FlowDocument.model_validate(FLOW)
    known = next(entry for entry in flow.items if entry.repo == "core" and entry.pr)
    [pull] = build(item(known.pr), flow=flow).pulls
    assert pull.item == known.key
    [stranger] = build(item(999_999), flow=flow).pulls
    assert stranger.item is None


def test_main_and_what_holds_every_merge():
    main = MainCi(state="red", failing=["Lint"], head="abcdef0123456789", run=12)
    page = build(item(), main=main, freeze=True, stats=QueueStats(merged_24h=3, merged_7d=20))
    assert (page.main.state, page.main.failing, page.main.commit) == ("red", ["Lint"], "abcdef01")
    assert page.main.url == f"https://github.com/{CORE}/actions/runs/12"
    assert page.main.held
    assert (page.merged_day, page.merged_week, page.usual_minutes) == (3, 20, None)
    assert build(item()).main is None


def test_a_queue_nobody_could_read_shows_nothing_as_known():
    page = build(problem=SILENT)
    assert (page.pulls, page.main, page.merged_day) == ([], None, None)
    assert page.problem.message == "sm did not answer"
