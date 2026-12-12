"""The Overview: honest verdict, three tiles, delivery matrix and runner squares from the five snapshot files."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sm_fakes import FIXTURES

from heinzel_sm import ROUTES, TABS, _control, _overview, health_item, render_control
from heinzel_sm._models import Host, Problem, SmSettings, host_image, newest_image
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
FILES = {
    ("release",): "overview-release.json",
    ("why",): "overview-why.json",
    ("queue", "list"): "overview-queue.json",
    ("status", "--activity"): "overview-activity.json",
    ("status", "--runners"): "overview-runners.json",
    ("why", "1.4.3"): "overview-stages.json",
}


class Stub:
    """A client answering from fixtures; `ages` makes a command's answer older, `broken` makes it fail."""

    def __init__(self, ages=None, broken=()):
        self.ages, self.broken = ages or {}, set(broken)

    def read(self, *args):
        at = NOW - timedelta(minutes=self.ages.get(args, 0))
        if args in self.broken or args not in FILES:
            return Answer(None, Problem(kind="timeout", message="no answer"), at)
        return Answer(json.loads((FIXTURES / FILES[args]).read_text()), None, at)


def build(**options):
    return _overview.build(Stub(**options), SmSettings(), NOW)


def tile(page, key):
    return next(t for t in page.tiles if t.key == key)


def test_overview_is_the_first_tab_and_has_a_route():
    assert TABS[0] == "overview"
    assert ROUTES["overview"] == "/plugins/sm/overview"
    assert "events" in TABS


def test_verdict_names_the_live_version_with_a_time():
    page = build()
    assert page.verdict.tone == "ok"
    assert page.verdict.sentence.startswith("Core 1.4.4 live for 2 h")
    assert "next" not in page.verdict.sentence.lower()
    assert "1 pull request queued" in page.verdict.sentence


def test_a_stale_release_source_never_shows_a_version():
    page = build(ages={("release",): 90})
    assert "1.4.4" not in page.verdict.sentence
    assert page.verdict.tone == "warn"
    assert "unknown" in page.verdict.sentence
    assert page.sources[0].state == "stale"
    assert page.delivery[0].live.state == "unknown"
    assert tile(page, "throughput").views[0].value == "unknown"


def test_a_failed_why_makes_the_release_state_unknown_but_keeps_the_live_version():
    page = build(broken={("why",)})
    assert page.verdict.sentence.startswith("Core 1.4.4 live")
    assert "Release state unknown" in page.verdict.sentence
    assert page.delivery[0].live.text == "1.4.4"
    assert page.delivery[0].next.state == "unknown"


def test_throughput_counts_live_releases_per_day_with_history():
    view = tile(build(), "throughput").views[0]
    assert view.value == "0.7 releases/day"
    assert "history starts 9 Jan" in view.lines[0]
    assert sum(view.bars) == 4


def test_lead_time_shows_both_parts_and_never_a_sum():
    view = tile(build(), "lead").views[0]
    assert view.value == "1 h 30 min cut to live"
    assert any(line.startswith("Wait for the cut: about") and "estimate" in line for line in view.lines)
    assert "no sum is shown" in tile(build(), "lead").definition


def test_lead_time_says_not_available_without_stage_data():
    page = build(broken={("why", "1.4.3")})
    assert tile(page, "lead").views[0].value == _overview.NOT_YET


def test_quality_counts_bugs_under_one_rule_and_accepted_releases():
    view = tile(build(), "quality").views[0]
    assert view.value == "7 open bugs"
    assert not any(_overview.NOT_YET in line for line in view.lines)
    assert any("3 of 4" in line for line in view.lines)


def test_delivery_has_one_row_per_product():
    rows = build().delivery
    assert [row.product for row in rows] == ["Core", "sm", "Plugins"]
    assert rows[0].live.text == "1.4.4"
    assert rows[0].sub == "1 PRs open"
    assert rows[1].next is None
    assert rows[1].live is None
    assert rows[2].sub == "1 PRs open, 1 need work"
    assert _overview.NOT_YET not in build().model_dump_json(include={"delivery"})


def test_delivery_counts_the_week_of_a_repository_when_sm_does():
    class Merged(Stub):
        def read(self, *args):
            if args != ("status", "--activity"):
                return super().read(*args)
            prs = {"open_list": [], "repos": [{"repo": "example-org/steuermaschine", "merged_week": 4}]}
            return Answer({"prs": prs}, None, NOW)

    rows = _overview.build(Merged(), SmSettings(), NOW).delivery
    assert rows[1].sub == "0 PRs open, 4 merged in 7 d"
    assert rows[2].sub == "0 PRs open"


def test_runner_squares_per_vm_with_held_and_unknown_states():
    glance = build().runners
    mini, pro, air = glance.hosts
    assert [b.state for b in mini.cores] == ["busy", "idle", "host"]
    assert mini.cores[0].squares == 4
    assert mini.memory[0].squares == 3
    assert [b.state for b in pro.cores[:2]] == ["idle", "held"]
    assert pro.cores[1].caption.startswith("memory")
    assert {b.state for b in air.cores[:2]} == {"unknown"}
    assert glance.line.startswith("30 cores: 4 in a job, 8 in idle VMs, 4 held")
    assert "from config" in glance.caption


def test_events_are_releases_that_went_live_newest_first():
    events = build().events
    assert [e.text for e in events] == ["Core 1.4.4 live", "Core 1.4.3 live", "Core 1.4.2 live", "Core 1.4.0 live"]


def test_no_tile_or_cell_says_beads():
    text = build().model_dump_json().lower()
    assert "bead" not in text


@pytest.mark.parametrize(
    ("minutes", "text"), [(0.2, "under 1 min"), (47, "47 min"), (76, "1 h 16 min"), (300, "5 h"), (3180, "2 d 5 h")]
)
def test_durations_in_words(minutes, text):
    assert _overview.words(minutes) == text


def _images(*hosts):
    return [Host.model_validate(host) for host in hosts]


def test_a_host_or_vm_behind_the_newest_image_is_flagged():
    old, current = _images(
        {"name": "mini", "golden": "hz-golden-v9"},
        {"name": "pro", "golden": "hz-golden-v10", "vms": [{"name": "vm-1", "golden": "hz-golden-v9"}]},
    )
    latest = newest_image([old, current], "hz-golden-v10")
    assert latest == "hz-golden-v10"
    assert host_image(old, latest) == ("image hz-golden-v9, behind hz-golden-v10", True)
    assert host_image(current, latest) == (
        "image hz-golden-v10 · a VM on image hz-golden-v9, behind hz-golden-v10",
        True,
    )


def test_without_golden_latest_the_newest_reported_image_counts():
    hosts = _images({"name": "mini", "golden": "hz-golden-v6"}, {"name": "pro", "golden": "hz-golden-v7"})
    assert newest_image(hosts) == "hz-golden-v7"
    assert host_image(hosts[0], "hz-golden-v7")[1] is True
    assert host_image(hosts[1], "hz-golden-v7") == ("image hz-golden-v7", False)


def test_the_top_level_golden_latest_reaches_the_runner_squares():
    hosts = [{"name": "mini", "golden": "hz-golden-v6", "vms": [{"name": "vm-1", "golden": None}]}]

    class Latest(Stub):
        def read(self, *args):
            if args != ("status", "--runners"):
                return super().read(*args)
            return Answer({"golden_latest": "hz-golden-v7", "hosts": hosts}, None, NOW)

    (mini,) = _overview.build(Latest(), SmSettings(), NOW).runners.hosts
    assert (mini.image, mini.behind) == ("image hz-golden-v6, behind hz-golden-v7", True)


def test_no_image_fields_show_nothing():
    hosts = _images({"name": "air", "golden": None, "vms": [{"name": "vm-1"}]})
    assert newest_image(hosts) == ""
    assert host_image(hosts[0], "") == ("", False)
    assert all(not host.image and not host.behind for host in build().runners.hosts)


# The Control Plane and the footer item


def control(**options):
    return _control.build(Stub(**options), SmSettings(), NOW)


def test_each_mac_shows_its_offer_and_how_many_can_take_a_job():
    page = control()
    mini, pro, air = page.offers
    assert (mini.offered, mini.usable, mini.note) == (2, 2, "")
    assert (pro.offered, pro.usable, pro.tone) == (2, 1, "warn")
    assert pro.note.startswith("memory")
    assert pro.note.endswith("1 can take jobs")
    assert (air.offered, air.usable, air.tone) == (2, 0, "bad")
    assert page.consequence == "3 of 6 offered VMs can take jobs now."


def test_the_verdict_names_what_needs_a_look():
    page = control()
    assert page.verdict.tone == "bad"
    assert page.verdict.sentence == "Check Driver, Runner air."
    parts = {part.label: part for part in page.parts}
    assert parts["Readings"].value == "5 of 5 fresh"
    assert parts["Merge queue"].value == "1 pull request queued, all merged in about 30 min"


def test_unreadable_runners_offer_nothing_and_say_why():
    page = control(ages={("status", "--runners"): 60})
    assert page.offers == []
    assert page.consequence.startswith("Runners unknown: runners are")
    assert {part.label: part.value for part in page.parts}["Readings"] == "4 of 5 fresh"


def test_the_driver_and_a_blocked_queue_come_from_sm():
    class Blocked(Stub):
        def read(self, *args):
            if args != ("queue", "list"):
                return super().read(*args)
            data = {"stats": {"queued": 2, "blockers": ["main red"]}, "this_host": {"name": "air", "driver": "pro"}}
            return Answer(data, None, NOW - timedelta(minutes=1))

    page = _control.build(Blocked(), SmSettings(), NOW)
    assert page.driver == "pro"
    assert page.queue == "blocked: main red"


def test_the_footer_item_is_one_line_with_health_driver_queue_and_release():
    item = health_item(control())
    assert item.text == "sm: 2 to check"
    assert (item.presentation, item.icon) == ("icon", "rocket")
    assert item.tone == "bad"
    assert item.effect.path == ROUTES["overview"]
    assert [line.text.split(":")[0] for line in item.detail[1:4]] == ["Driver", "Queue", "Release"]
    assert len(item.detail) <= 8


def test_many_problems_still_fit_the_footer_item():
    page = control(broken={("release",), ("why",), ("queue", "list"), ("status", "--activity")})
    item = health_item(page)
    assert len(item.detail) <= 8
    assert render_control(page).row_count == len(page.offers) + len(page.parts)


def test_an_unknown_offer_is_said_not_guessed():
    offer = _control._offer(Host.model_validate({"name": "air", "error": "ssh timed out"}))
    assert offer.offered is None
    assert _control._consequence([offer]) == "The offer is unknown."
