"""The Overview: honest verdict, three tiles, delivery matrix and runner squares from the five snapshot files."""

import json
import re
from datetime import UTC, datetime, timedelta

import pytest
from sm_fakes import FIXTURES

import heinzel_sm
from heinzel_sm import (
    ROUTES,
    TABS,
    _control,
    _metrics,
    _overview,
    _performance,
    _read,
    _truth,
    health_item,
    render_control,
)
from heinzel_sm._models import First, Host, HostPoint, HostUsage, Problem, SmSettings, host_image, newest_image
from heinzel_sm._routes import RENAMED
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
FILES = {
    ("release",): "overview-release.json",
    ("why",): "overview-why.json",
    ("queue", "list"): "overview-queue.json",
    ("status", "--activity"): "overview-activity.json",
    ("status", "--runners"): "overview-runners.json",
    ("status", "--metrics"): "overview-metrics.json",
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


def slide(page, key, name, label=""):
    view = next(v for v in tile(page, key).views if v.label == label) if label else tile(page, key).views[0]
    return next(s for s in view.slides if s.name == name)


def test_the_flow_took_the_overview_s_place_as_the_first_tab():
    assert TABS[0] == "flow"
    assert RENAMED["overview"] == "flow"
    assert ROUTES["overview"] == "/plugins/sm/overview"  # still answers: it redirects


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
    assert tile(page, "quality").views[0].slides[2].value == "unknown"  # Accepted


def test_a_failed_why_makes_the_release_state_unknown_but_keeps_the_live_version():
    page = build(broken={("why",)})
    assert page.verdict.sentence.startswith("Core 1.4.4 live")
    assert "Release state unknown" in page.verdict.sentence
    assert page.delivery[0].live.text == "1.4.4"
    assert page.delivery[0].next.state == "unknown"


def test_throughput_counts_published_releases_not_only_those_this_mac_saw():
    page = build()
    assert [s.name for s in tile(page, "throughput").views[0].slides] == ["Calendar", "Timeline", "By product", "G3"]
    by_product = slide(page, "throughput", "By product")
    assert [(m.label, m.text) for m in by_product.meters] == [("Core", "3"), ("sm", "1"), ("Plugins", "1")]
    assert by_product.value == "5 releases"  # the app mirror release is not one
    assert sum(slide(page, "throughput", "Timeline").bars) == 5
    assert len(slide(page, "throughput", "Calendar", "30 d").marks) == 31


class Listed(Stub):
    """sm's activity answer with `releases` in place of the fixture's."""

    def __init__(self, releases, cut=None):
        super().__init__()
        self.releases, self.cut = releases, cut

    def read(self, *args):
        answer = super().read(*args)
        if args != ("status", "--activity"):
            return answer
        named = {} if self.cut is None else {"releases_cut": self.cut}
        return Answer({**answer.data, "releases": self.releases, **named}, None, NOW)


def releases_every_two_hours(count, repo="example-org/heinzel-plugins", tag="tides/v0.{}.0"):
    return [
        {"repo": repo, "tag": tag.format(i), "published_at": (NOW - timedelta(hours=2 * i + 1)).isoformat()}
        for i in range(count)
    ]


def test_a_cut_release_list_starts_the_range_where_it_reaches_and_says_so():
    # sm lists the newest 100 and then drops a draft: 99 rows are still a cut list
    page = _overview.build(Listed(releases_every_two_hours(99)), SmSettings(), NOW)
    since = f"{(NOW - timedelta(hours=197)).astimezone():%-d %b}"
    for name in ("Calendar", "Timeline", "By product"):
        month = slide(page, "throughput", name, "30 d")
        assert month.lines == [f"99 published in 8 days, history read from {since}"]
    assert (
        slide(page, "throughput", "Calendar", "30 d").value == "Core 0.0, sm 0.0, Plugins 12.1 per day, 12 in 24 h"
    )  # products are not summed
    assert slide(page, "throughput", "Timeline", "90 d").bar_labels[0] == since


def test_a_short_release_list_covers_the_whole_range():
    page = _overview.build(Listed(releases_every_two_hours(40)), SmSettings(), NOW)
    assert slide(page, "throughput", "Calendar", "30 d").lines == ["40 published in 30 days"]


def test_sm_naming_the_cut_lists_overrides_the_length_of_a_list():
    rows = releases_every_two_hours(99)
    whole = _overview.build(Listed(rows, cut=[]), SmSettings(), NOW)
    assert slide(whole, "throughput", "Calendar", "30 d").lines == ["99 published in 30 days"]
    cut = _overview.build(Listed(rows[:40], cut=["example-org/heinzel-plugins"]), SmSettings(), NOW)
    assert (
        slide(cut, "throughput", "Calendar", "30 d").lines[0].startswith("40 published in 3 days, history read from ")
    )


def test_dev_builds_and_other_tags_are_not_releases():
    rows = releases_every_two_hours(1, "example-org/heinzel", "v1.4.{}")
    rows += releases_every_two_hours(1, "example-org/heinzel", "channel")
    rows += releases_every_two_hours(1, "example-org/heinzel", "v0.9.11.dev{}")
    page = _overview.build(Listed(rows), SmSettings(), NOW)
    assert slide(page, "throughput", "By product").value == "1 releases"


def test_by_stage_is_empty_when_no_release_stages_are_read():
    page = build(broken={args for args in FILES if args[0] == "why" and args[1:] not in ((), ("main",))})
    stages = slide(page, "lead", "By stage")
    assert (stages.state, stages.meters, stages.lines) == ("placeholder", [], ["No release stages were read."])


def test_lead_time_is_merge_to_the_next_release_of_the_product():
    page = build()
    assert [s.name for s in tile(page, "lead").views[0].slides] == [
        "Targets",
        "Per release",
        "By stage",
        "By product",
        "G1",
        "G2",
    ]
    now = slide(page, "lead", "Targets")
    assert now.value == "RC 41 min, not met"  # the headline is the RC lead time (G1)
    assert [(m.label, m.target, m.stretch) for m in now.meters] == [
        ("RC", 30.0, 20.0),
        ("Plugin", 10.0, 5.0),
        ("Release", 60.0, None),
    ]
    assert [m.value for m in now.meters] == [
        41.0,
        None,
        30.0,
    ]  # 30 min each; G2 has 1 sample, no median: #55 to 1.4.4, sm #2 to 0.3.0
    assert [m.tone for m in now.meters] == ["bad", "neutral", "ok"]
    assert [row.text for row in now.meters] == [
        "41 min · target 30 min",
        "in 7 d 1 sample: 6 min · target 10 min",
        "30 min · target 1 h",
    ]
    assert now.lines == []
    assert "Plugin stretch target 5 min" in now.details
    assert now.details[-1] == "2 merged pull requests in a release"
    assert [m.label for m in slide(page, "lead", "By product").meters] == ["Core", "sm", "Plugins"]
    assert slide(page, "lead", "By stage").meters


def test_the_galleries_say_what_is_missing():
    class Old(Stub):
        def read(self, *args):
            if args != ("status", "--activity"):
                return super().read(*args)
            return Answer({"prs": {"open_list": []}}, None, NOW)

    page = _overview.build(Old(broken={("why", "1.4.3")}), SmSettings(), NOW)
    assert slide(page, "throughput", "Calendar").value == _metrics.NOT_YET
    assert slide(page, "lead", "Per release").lines == [_metrics.NEEDS_SM]


def test_quality_counts_bugs_under_one_rule_and_accepted_releases():
    page = build()
    bugs = slide(page, "quality", "Bugs")
    assert bugs.value == "7 bugs not closed"  # the bars count the same bugs
    assert [(m.label, m.value) for m in bugs.meters] == [
        ("At once", 1),
        ("Next", 2),
        ("Later", 3),
        ("Some day", 1),
        ("Releases accepted", 3),
    ]
    assert bugs.meters[-1].text == "3 of 4"
    assert [m.tone for m in bugs.meters[:4]] == ["warn", "neutral", "neutral", "neutral"]  # an open bug is no failure
    assert [m.tone for m in slide(page, "quality", "Accepted").marks] == ["ok", "bad", "ok", "ok"]
    assert slide(page, "quality", "Issues closed").value == "5 closed in 2 days"


def test_delivery_has_one_row_per_product_with_the_pull_requests_on_their_way():
    rows = build().delivery
    assert [row.product for row in rows] == ["Core", "sm", "Plugins"]
    assert rows[0].live.text == "1.4.4"
    assert rows[0].sub == "1 PR open"
    assert (rows[0].next.text, rows[0].next.detail) == ("not started", "1 PR in flight")
    assert [(p.label, p.state) for p in rows[0].pulls] == [("#57", "queued")]
    assert rows[1].next is None
    assert rows[1].live is None
    assert [p.state for p in rows[1].pulls] == ["ready"]
    assert rows[2].sub == "1 PR open, 1 needs work"
    assert rows[2].pulls == []


def test_an_unstarted_release_and_an_unverified_or_held_queue_have_no_eta():
    core, queued = build().next
    assert (core.label, core.value) == ("Core release", "not started")
    assert core.eta is None  # nothing says when it is cut: no time that only moves with the clock
    assert core.detail.startswith("Once cut, a release takes about ")
    assert (queued.label, queued.eta, queued.detail) == ("Core #57", None, "No estimate yet.")

    class Held(Stub):
        def read(self, *args):
            answer = super().read(*args)
            if args == ("queue", "list"):
                answer.data["stats"]["blockers"] = ["merge freeze is on"]
            return answer

    core, queued = _overview.build(Held(), SmSettings(), NOW).next
    assert "Held: merge freeze is on" in queued.detail
    assert queued.eta is None
    assert "Held" in core.detail


def test_a_release_in_flight_counts_down_and_says_when_it_runs_long():
    class Flight(Stub):
        def __init__(self, age):
            super().__init__()
            self.age = age

        def read(self, *args):
            answer = super().read(*args)
            if args == ("why",):
                answer.data["release"] |= {"active": True, "version": "1.4.5", "age_minutes": self.age}
            return answer

    early = _overview.build(Flight(1), SmSettings(), NOW).next[0]
    assert early.eta is not None
    assert early.eta > NOW
    late = _overview.build(Flight(10_000), SmSettings(), NOW).next[0]
    assert late.eta is None
    assert late.detail.startswith("Running longer than the usual ")


class Running(Stub):
    """The Mini runs `running`; `recorded` is the newest version sm has a health proof on record for."""

    def __init__(self, running, recorded):
        super().__init__()
        self.running, self.recorded = running, recorded

    def read(self, *args):
        answer = super().read(*args)
        if args == ("release",):
            data = answer.data
            data["live"] = self.recorded
            data["state"] = {**data.get("state", {}), "live": self.recorded, "running": self.running}
            if not self.recorded:
                data["tail_rows"] = [row | {"live_at": ""} for row in data["tail_rows"]]
        return answer


@pytest.mark.parametrize(
    ("recorded", "words"), [("1.4.2", "health proof last recorded for 1.4.2"), ("", "no health proof")]
)
def test_a_running_version_without_a_health_proof_is_not_called_live(recorded, words):
    page = _overview.build(Running("1.4.9", recorded), SmSettings(), NOW)
    assert page.verdict.sentence.startswith(f"Core 1.4.9 running, {words}.")
    assert page.verdict.tone == "warn"
    cell = page.delivery[0].live
    assert (cell.text, cell.detail, cell.tone, cell.heading) == ("1.4.9", f"running, {words}", "warn", "Running")
    control = _control.build(Running("1.4.9", recorded), SmSettings(), NOW)
    part = next(part for part in control.parts if part.label == "Release")
    assert part.value == f"Core 1.4.9 running, {words}"
    assert part.tone == "warn"
    assert "1.4.9 live" not in page.model_dump_json() + control.model_dump_json()


def test_last_health_check_without_a_current_probe_is_history():
    source = Running("", "1.4.4")
    page = _overview.build(source, SmSettings(), NOW)
    assert page.verdict.sentence.startswith("Core stable 1.4.4 last verified 2 h ago.")
    cell = page.delivery[0].live
    assert (cell.heading, cell.detail, cell.tone) == ("Last verified", "2 h ago", "neutral")
    part = next(p for p in _control.build(source, SmSettings(), NOW).parts if p.label == "Release")
    assert part.value == "Core stable 1.4.4 last verified 2 h ago"  # with its age, as the header says
    assert part.tone == "neutral"


def test_a_running_version_with_a_health_proof_is_live():
    page = _overview.build(Running("1.4.4", "1.4.4"), SmSettings(), NOW)
    assert page.verdict.sentence.startswith("Core 1.4.4 live")
    cell = page.delivery[0].live
    assert (cell.tone, cell.heading) == ("ok", "")


def test_the_cores_add_up_to_the_total():
    line = build().runners.line
    total, _, parts = line.partition(" cores: ")
    assert sum(int(part.split()[0]) for part in parts.split(", ")) == int(total)


def test_pull_requests_whose_checks_still_run_are_in_flight_not_needing_work():
    class Pending(Stub):
        def read(self, *args):
            answer = super().read(*args)
            if args == ("status", "--activity"):
                row = {"repo": "example-org/steuermaschine", "number": 9, "title": "t", "state": "pending"}
                answer.data["prs"]["open_list"] = [row]
            return answer

    sm = _overview.build(Pending(), SmSettings(), NOW).delivery[1]
    assert sm.sub.startswith("1 PR open, 1 in CI")
    assert [pull.state for pull in sm.pulls] == ["in CI"]


def test_no_memory_warning_once_every_vm_of_a_mac_is_up():
    vm = {"name": "v", "job": ""}
    reasons = ["memory: not enough available for another VM"]
    base = {"name": "mini", "slots": 2, "availability": "idle", "reasons": reasons}
    full, room = (Host.model_validate(base | {"vms": [vm] * count}) for count in (2, 1))
    assert [host.reason for host in _overview.glance([full, room], "").hosts] == ["", reasons[0]]


def test_events_tell_merges_and_releases_not_only_failures():
    events = build().events
    assert events == sorted(events, key=lambda e: e.at, reverse=True)
    texts = [e.text for e in events]
    assert "Merged Core #56: Change 56" in texts
    assert "sm v0.3.0 released" in texts
    assert "Core 1.4.4 live" in texts
    assert "Core v1.4.4 released" not in texts  # said once, as going live
    assert {"merge", "release"} <= {e.kind for e in events}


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
    assert [b.squares for b in mini.cores] == [3, 3, 4]
    assert [(m.name, m.gb) for m in mini.memory] == [("VM 1", 7.0), ("VM 2", 7.0), ("macOS", 10.0)]
    assert mini.memory_total == "14 GB of 24 GB reserved by VMs"
    assert [v.name for v in pro.vms] == ["VM 1", "VM 2"]
    assert pro.vms[1].text == "no VM"
    assert [b.state for b in pro.cores[:2]] == ["idle", "held"]
    assert pro.cores[1].caption.startswith("memory")
    assert (air.word, air.tone, air.sizes) == ("status unknown", "warn", "unknown")
    assert not any((air.cores, air.memory, air.vms, air.history, air.load, air.image))
    assert glance.line.startswith("28 cores: 3 in a job, 9 in idle VMs, 6 held")
    assert "read from each host" in glance.caption


def test_a_host_with_cpu_and_pressure_gets_its_load_line_and_the_sizing_hint():
    usage = HostUsage(
        samples=96,
        cpu_busy_avg=61.4,
        cpu_busy_p95=100.0,
        cpu_from="load",
        pressure_normal=0.21,
        pressure_warn=0.79,
        pressure_critical=0.0,
    )
    point = HostPoint(
        at="2026-01-15T09:45:00Z", slots=2, cpu_busy=80.0, cpu_from="idle", pressure_warn=0.5, pressure_critical=0.25
    )
    drawn = _overview.glance([Host(name="mini", slots=2, history=[point], usage=usage)], "").hosts[0]
    assert drawn.load == (
        "Host CPU busy (from load): 61 % on average, p95 100 %; "
        "memory pressure normal 21 %, warn 79 %, critical 0 % of the samples."
    )
    assert drawn.hint.startswith("How to read: dark bars")
    assert "capacity is unused" in drawn.hint
    assert drawn.history[0].cpu_busy == 80.0
    assert drawn.history[0].pressure_critical == 0.25
    old = _overview.glance([Host(name="air", slots=2, history=[HostPoint(at=point.at)])], "").hosts[0]
    assert (old.load, old.hint, old.history[0].cpu_busy) == ("", "", None)  # an older sm: no overlay, no hint
    two = _overview.glance([Host(name="a", slots=2, usage=usage), Host(name="b", slots=2, usage=usage)], "").hosts
    assert [bool(host.hint) for host in two] == [True, False]  # the hint once, under the first chart that has overlays
    assert _overview.load_line(HostUsage(samples=3, cpu_busy_avg=12.0, cpu_busy_p95=30.0, cpu_from="idle")) == (
        "Host CPU busy: 12 % on average, p95 30 %."
    )
    assert _overview.load_line(HostUsage(samples=3)) == ""


def test_no_tile_or_cell_says_beads():
    """Issues, not beads; the one exception is the source of the bug counts, named on owner request (i73m9)."""
    # The factory flow and its connections explicitly name beads. Check vocabulary on the existing cards.
    text = build().model_dump_json(exclude={"flow", "connections"}).lower()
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
    assert (mini.free, mini.busy, pro.free, pro.busy) == (1, 1, 1, 0)
    assert (air.free, air.busy) == (None, None)
    assert (air.offered, air.usable, air.tone) == (2, None, "warn")
    assert page.consequence == "2 free · 1 busy · 1 unavailable · 2 of 3 hosts measured"


def test_the_verdict_names_what_needs_a_look():
    page = control()
    assert page.verdict.tone == "warn"
    assert page.verdict.sentence == "Check Controller, Runner air."
    parts = {part.label: part for part in page.parts}
    assert parts["Readings"].value == "5 of 5 fresh"
    assert parts["Merge queue"].value == "1 pull request queued"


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


def test_footer_shows_operational_exceptions_before_release_queue_and_pace():
    rest = "The Mini holds the queue. 9 changes got in."
    first = First(mood="mixed", lead="Somebody holds everything back.", rest=rest)
    page = control().model_copy(update={"first": first})
    item = health_item(page)
    assert item.text == "How hz is made: somebody holds everything back"  # as on every tab, not a count of its own
    assert (item.presentation, item.icon, item.tone) == ("icon", "ship-wheel", "warn")
    assert item.effect.path == ROUTES["flow"]
    lines = [line.text for line in item.detail]
    assert lines[:2] == ["The Mini holds the queue.", "9 changes got in."]
    assert lines[2:4] == ["Mac out of reach · air", "Nobody knows which Mac leads the others"]
    assert page.queue in lines
    assert page.release in lines
    assert page.pace not in lines
    assert lines[-1].startswith("Oldest sample ")
    assert len(lines) <= 7


@pytest.mark.parametrize(
    ("first", "said", "tone"),
    [
        (First(mood="good", lead="Today goes well.", but="slower than before"), "today goes well", "ok"),
        (First(mood="bad", lead="Nothing gets in."), "nothing gets in", "bad"),
        (None, "nobody can say yet how it goes", "neutral"),
    ],
)
def test_the_footer_judges_as_every_tab_does(first, said, tone):
    page = control().model_copy(update={"first": first})  # two parts of it are out of order: they stand below
    item = health_item(page)
    assert (item.text, item.tone) == (f"How hz is made: {said}", tone)
    assert ("But slower than before." in [line.text for line in item.detail]) == bool(first and first.but)


def test_many_problems_still_fit_the_footer_item():
    page = control(broken={("release",), ("why",), ("queue", "list"), ("status", "--activity")})
    item = health_item(page)
    assert len(item.detail) <= 10
    assert render_control(page).row_count == len(page.offers) + len(page.parts)


def test_an_unknown_offer_is_said_not_guessed():
    offer = _control._offer(Host.model_validate({"name": "air", "error": "ssh timed out"}))
    assert (offer.offered, offer.usable, offer.tone) == (None, None, "warn")
    assert _control._consequence([offer]) == "Free capacity unknown."


def test_detail_tabs_share_relevant_tiles_and_machines_holds_the_four_former_tabs():
    class Service:
        def overview(self):
            return build()

        def releases(self):
            return _read.releases(Stub())

        def queue(self):
            return _read.queue(Stub())

        def runners(self):
            return _read.runners(Stub(), "heinzel-mac")

        def activity(self):
            return _read.activity(Stub())

        def control(self):
            return control()

        def facts(self):
            return _truth.agree(_truth.Told(None, None, self.queue(), self.runners(), self.activity()), NOW)

        def performance(self):
            return _performance.build(_performance.reading(Stub().read("status", "--performance"), NOW, 15))

    over, service = build(), Service()
    machines = heinzel_sm.machines_page(service)
    assert machines.around.events == over.events
    assert machines.around.events
    assert machines.around.services == control()
    assert machines.around.performance.problem is not None
    assert [mac.name for mac in machines.macs] == [host.name for host in over.runners.hosts]
    assert [section.title for section in machines.jobs][:2] == ["Active GitHub jobs", "Waiting for a runner"]
    assert heinzel_sm.releases_page(service).channels
    queue = heinzel_sm.queue_page(service).more
    assert queue.delivery == queue.next == []
    assert [t.key for t in heinzel_sm.activity_page(service).tiles] == ["quality"]


def test_overview_metrics_stay_on_overview_and_footer_shows_each_operational_fact_once():
    page = control()
    cards = {tile.title: tile.views[0].slides[0].value for tile in _overview.build(Stub(), SmSettings(), NOW).tiles}
    assert [(row.label, row.value) for row in page.cards] == [
        (name, cards[name]) for name in ("Throughput", "Lead time", "Quality")
    ]
    lines = [line.text for line in health_item(page).detail]
    assert lines.count(page.release) == lines.count(page.queue) == 1
    assert not any(line.startswith(("Lead time", "Quality", "Throughput")) for line in lines)


def test_the_release_line_says_published_and_live_when_they_differ():
    class Newer(Stub):
        def read(self, *args):
            answer = super().read(*args)
            if args == ("release",):
                data = {**answer.data, "published": "9.9.9"}
                return Answer(data, None, answer.read_at)
            return answer

    assert "published 9.9.9" in _control.build(Newer(), SmSettings(), NOW).release


def test_the_goals_sit_in_the_lead_and_throughput_cards_with_target_and_samples():
    page = build()
    g1, g2 = slide(page, "lead", "G1"), slide(page, "lead", "G2")
    assert g1.value == "not met: 41 min median of 7 d, at least 3 samples"  # what the Targets row says
    assert [m.label for m in g1.meters] == [
        "Latest",
        "Median of newest 5",
        "Median of newest 10",
        "Target",
        "Stretch",
    ]
    assert g1.meters[3].text == "at most 30 min"
    assert g1.meters[4].text == "at most 20 min"
    assert len(g1.marks) == 3
    assert any("v1.4.1" in mark.title and "waiting for TestFlight" in mark.title for mark in g1.marks)
    assert g1.lines == ["Due 15 Dec 15:30"]  # the samples are the squares, said on hover; not a line each
    assert g1.details[0].startswith("Request time not measured yet")
    assert g2.meters[3].text == "at most 10 min"
    assert g2.marks[0].tone == "ok"
    g3 = slide(page, "throughput", "G3")
    assert g3.value == "VMs busy: 48 % of offered time, target 70 %, not met"
    assert g3.lines == ["Last hour 55 %, median of the last 5 hours 30 %", "Alpha 69 %", "Due 15 Dec 15:30"]
    assert g3.meters == []
    assert (g3.bars, g3.bar_top, g3.bar_titles) == (
        [55.0],
        100.0,
        ["Wed 10:00: 55 % (110.0 of 200.0 VM-minutes in a job)"],
    )
    assert "Only working hours count: 07:00 to 23:00 (Europe/Berlin)." in g3.details
    assert "Median of the last 10 hours: 34 %." in g3.details
    assert "Total, last 24 h: 48 % busy of 1600 VM-minutes up; 3296 core-minutes idle." in g3.details
    assert _metrics.LEAD_TARGET_MINUTES == 60
    assert next(s.name for s in tile(page, "acceleration").views[0].slides).startswith("request to RC published")
    assert slide(page, "acceleration", "PR open to merge (24 h median)").meters[0].tone == "bad"


def test_g3_reads_at_a_glance_with_one_bar_per_hour_and_a_word_per_mac():
    hours = [
        {"id": f"hour Mon {h}:00", "start": f"2026-12-14T{h - 1}:00:00Z", "value": v, "note": f"{v} raw"}
        for h, v in ((20, 2.0), (19, 0.0), (18, 9.0))
    ]  # newest first, as sm lists them
    goal = {
        "key": "g3",
        "label": "G3",
        "unit": "%",
        "target": 70.0,
        "latest": 17.0,
        "median5": 0.0,
        "median10": 1.0,
        "met": False,
        "due": "2026-12-15 15:30",
        "due_at": "bad",
        "samples": hours,
        "notes": ["working hours 07:00-23:00 Europe/Berlin only; idle core-minutes at 4 cores per VM (setting x)"],
        "window_24h": [
            {"host": "mini", "up_minutes": 1310.0, "utilization": 20.0, "idle_core_minutes": 6123.0},
            {"host": "air", "up_minutes": 0.0, "utilization": 0.0, "idle_core_minutes": 1312.0},
            {"host": "total", "up_minutes": 1310.0, "utilization": 17.0, "idle_core_minutes": 7435.0},
        ],
    }
    g3 = _metrics._goal_slide(goal)
    assert len(g3.lines) <= 5
    assert g3.lines == ["Last hour 2 %, median of the last 5 hours 0 %", "Mini 20 %, Air off", "Due 2026-12-15 15:30"]
    assert g3.bars == [9.0, 0.0, 2.0]  # oldest on the left
    assert g3.bar_labels == ["Mon 18:00", "Mon 20:00"]
    assert "Air, last 24 h: 0 % busy of 0 VM-minutes up; 1312 core-minutes idle (off)." in g3.details
    assert "Idle core-minutes count 4 cores per VM." in g3.details
    assert not any("setting" in line or "gate" in line for line in [g3.value, *g3.lines, *g3.details])


def test_every_overview_slide_stays_short_and_keeps_the_rest_in_its_disclosure():
    page = build()
    for card in page.tiles:
        for view in card.views:
            for shown in view.slides:
                rows = len(shown.meters) + len(shown.lines) + bool(shown.bars) + bool(shown.marks)
                assert rows <= 8, (card.key, shown.name, rows)
                assert len(shown.lines) <= 5, (card.key, shown.name)
    accel = slide(page, "acceleration", "request to RC published (median of last 10)")
    assert accel.lines == ["Trend: flat", "Median per stage: CI 38 min, wait for merge 1 min, merge to published 8 min"]
    assert accel.details == [
        "24 h: 55 min, n 10. 7 d: 55 min; target at most 20 min.",
        "Not measured yet: PyPI upload; TestFlight upload.",
        "10 of the last 10 releases have a release pull request.",
    ]


def test_without_sm_status_metrics_each_goal_says_unknown_and_the_cards_still_build():
    page = build(broken={("status", "--metrics")})
    assert slide(page, "lead", "G1").state == "unknown"
    assert slide(page, "throughput", "G3").state == "unknown"
    assert tile(page, "acceleration").views[0].slides[0].state == "unknown"


def test_every_bar_and_square_says_its_value_with_the_split_by_product():
    page = build()
    timeline, calendar = slide(page, "throughput", "Timeline"), slide(page, "throughput", "Calendar")
    assert len(timeline.bar_titles) == len(timeline.bars) == len(calendar.marks)
    assert [m.title for m in calendar.marks] == timeline.bar_titles
    for title, count in zip(timeline.bar_titles, timeline.bars, strict=True):
        assert f": {count:.0f} published" in title
        if count:
            assert "Core" in title or "sm" in title or "Plugins" in title
    assert re.match(r"^[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}: ", timeline.bar_titles[-1])
    per_release = slide(page, "lead", "Per release")
    assert len(per_release.bar_titles) == len(per_release.bars)
    assert "from merge to publish" in per_release.bar_titles[0]
    closed = slide(page, "quality", "Issues closed")
    assert len(closed.bar_titles) == len(closed.bars)
    assert closed.bar_titles[-1].endswith("issues closed")


def test_the_quality_card_has_a_bug_history_per_priority_for_each_range():
    page = build()
    assert [v.label for v in tile(page, "quality").views] == ["7 d", "30 d", "90 d"]
    for label, days in (("7 d", 7), ("30 d", 30), ("90 d", 90)):
        chart = slide(page, "quality", "Bug history", label)
        assert len(chart.bars) == days
        assert [layer.label for layer in chart.layers] == ["At once", "Next", "Later", "Some day"]
        assert all(len(layer.values) == days for layer in chart.layers)
        assert len(chart.bar_titles) == days
        assert chart.bars[-1] == sum(layer.values[-1] for layer in chart.layers)
    last = slide(page, "quality", "Bug history", "7 d").bar_titles[-1]
    assert re.match(
        r"^[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}: At once \d, Next \d+, Later \d+, Some day \d \(\d+ not closed\)$", last
    )
    assert "tracker" in slide(page, "quality", "Bug history").lines[0]


def test_an_sm_without_the_bug_history_says_so_and_never_mixes_tickets_with_bugs():
    class Old(Stub):
        def read(self, *args):
            answer = super().read(*args)
            if args == ("status", "--activity"):
                beads = {
                    k: v
                    for k, v in answer.data["beads"].items()
                    if k not in {"open_bugs_by_priority", "bug_history", "bug_history_note"}
                }
                return Answer({**answer.data, "beads": beads}, None, answer.read_at)
            return answer

    page = _overview.build(Old(), SmSettings(), NOW)
    assert slide(page, "quality", "Bugs").value == "7 bugs not closed"
    assert "update sm" in slide(page, "quality", "Bugs").lines[0]
    assert slide(page, "quality", "Bug history").state == "placeholder"


def test_the_pane_shows_the_rc_lead_time_first():
    cards = {row.label: row.value for row in control().cards}
    assert cards["Lead time"] == "RC 41 min, not met"


class Beads(Stub):
    """The overview fixture with its `beads` part changed by CHANGE and `unknown` set to UNKNOWN."""

    def __init__(self, change, unknown=()):
        super().__init__()
        self.change, self.unknown = change, list(unknown)

    def read(self, *args):
        answer = super().read(*args)
        if args != ("status", "--activity"):
            return answer
        return Answer(
            {**answer.data, "beads": self.change(answer.data["beads"]), "unknown": self.unknown}, None, answer.read_at
        )


def _all_in_progress(beads):
    history = [{**day, "opened": 1, "closed": 0} for day in beads["bug_history"]]
    history[-1] = {**history[-1], "opened": 3}
    return {
        **beads,
        "contract": 2,
        "tracker": "beads",
        "read": True,
        "open_bugs_by_priority": {"P0": 13, "P1": 20, "P2": 7, "P3": 0},
        "bugs_by_status": {
            "open": {"P0": 0, "P1": 0, "P2": 0, "P3": 0},
            "in_progress": {"P0": 13, "P1": 20, "P2": 7, "P3": 0},
            "blocked": {"P0": 0, "P1": 0, "P2": 0, "P3": 0},
        },
        "bug_history": history,
    }


def test_bugs_that_are_all_in_progress_are_counted_with_the_split_and_the_tracker():
    page = _overview.build(Beads(_all_in_progress), SmSettings(), NOW)
    bugs = slide(page, "quality", "Bugs")
    assert bugs.value == "40 bugs not closed"
    assert [(m.label, m.value) for m in bugs.meters][:4] == [
        ("At once", 13),
        ("Next", 20),
        ("Later", 7),
        ("Some day", 0),
    ]
    assert bugs.lines[0] == "Open 0, in progress 40, from the list of issues."
    assert "the same in every range" in bugs.lines[1]
    assert bugs.lines[1].endswith("In the last 7 d: 9 bugs opened, 0 closed.")  # six days of 1 and today's 3
    assert slide(page, "quality", "Bugs", "30 d").lines[1].endswith("In the last 30 d: 32 bugs opened, 0 closed.")


def test_an_unread_tracker_shows_unknown_never_zero_bugs():
    def unread(beads):
        return {**beads, "read": False, "open_bugs_by_priority": {"P0": 0, "P1": 0, "P2": 0, "P3": 0}}

    page = _overview.build(Beads(unread, ["beads: the tracker refused (list --status, exit 1)"]), SmSettings(), NOW)
    bugs = slide(page, "quality", "Bugs")
    assert (bugs.value, bugs.state) == ("unknown", "unknown")
    assert [m.label for m in bugs.meters] == ["Releases accepted"]  # no bars of 0 for the bugs
    assert "the tracker refused" in bugs.lines[0]
    assert "wrong 0" in bugs.lines[0]
    assert slide(page, "quality", "Bug history").state == "unknown"
    # an sm before contract 2 says it only in `unknown`
    page = _overview.build(Beads(lambda beads: beads, ["beads: the tracker refused"]), SmSettings(), NOW)
    assert slide(page, "quality", "Bugs").value == "unknown"


def test_read_false_alone_makes_the_bugs_and_the_tickets_closed_unknown():
    def unread(beads):
        return {**beads, "read": False}

    page = _overview.build(Beads(unread), SmSettings(), NOW)  # no `beads: ` line in `unknown`: `read` alone decides
    for name in ("Bugs", "Bug history", "Issues closed"):
        shown = slide(page, "quality", name)
        assert (shown.value, shown.state) == ("unknown", "unknown"), name
    assert "not read" in slide(page, "quality", "Issues closed").lines[0]


def test_footer_explains_reading_failures_without_raw_ssh_errors():
    page = control(broken={("why",)}, ages={("release",): 120})
    lines = [line.text for line in health_item(page).detail]
    assert "No current reading for Release state" in lines
    assert "Stale reading for Releases" in lines
    assert "Mac out of reach · air" in lines
    assert not any("ssh" in line for line in lines)


def test_failed_attempts_do_not_make_missing_facts_look_fresh():
    page = control(broken=set(FILES))
    lines = [line.text for line in health_item(page).detail]
    assert any("No current reading" in line for line in lines)
    assert not any("sample" in line or "last hour" in line or "ago" in line for line in lines)


@pytest.mark.parametrize("cut", ["private path", "1.2.3rc1234567", "1.2.3rc0"])
def test_invalid_candidate_is_never_used_as_a_fallback(cut):
    class Bad(Stub):
        def read(self, *args):
            answer = super().read(*args)
            if args == ("release",):
                return Answer({**answer.data, "candidate": cut}, None, answer.read_at)
            if args == ("why",):
                return Answer({**answer.data, "release": {}}, None, answer.read_at)
            return answer

    assert cut not in _overview.build(Bad(), SmSettings(), NOW).model_dump_json()
    assert cut not in _control.build(Bad(), SmSettings(), NOW).model_dump_json()
    assert cut not in _read.releases(Bad()).model_dump_json()


def test_unhealthy_fleet_groups_exceptions_without_crowding_out_the_evidence_age():
    page = control(broken={("why",)})
    fleet = [
        page.parts[0].model_copy(update={"label": f"Runner mac-{i}", "value": "offline", "tone": "bad"})
        for i in range(12)
    ]
    fleet.append(page.parts[0].model_copy(update={"label": "Runner spare", "value": "gated", "tone": "warn"}))
    item = health_item(page.model_copy(update={"parts": [*page.parts, *fleet]}))
    lines = [line.text for line in item.detail]
    assert any(line.startswith("12 Macs offline") for line in lines)
    assert "Mac out of reach · air" in lines
    assert "Mac with no room for new tests · spare" in lines
    assert "No current reading for Release state" in lines
    assert "Nobody knows which Mac leads the others" in lines
    assert lines[-1].startswith("Oldest sample ")
    assert len(lines) <= 10


def test_oversized_versions_do_not_reach_numeric_sort_or_release_views():
    giant = "1.2.3rc" + "9" * 5000

    class Oversized(Stub):
        def read(self, *args):
            answer = super().read(*args)
            if args == ("release",):
                return Answer(
                    {"tails": [f"{giant} tail: ACCEPTED"], "tail_rows": [{"version": giant}]}, None, answer.read_at
                )
            if args == ("why",):
                return Answer({"release": {"active": True, "version": giant}}, None, answer.read_at)
            return answer

    assert giant not in _read.releases(Oversized()).model_dump_json()
    assert giant not in _overview.build(Oversized(), SmSettings(), NOW).model_dump_json()


def test_host_probe_diagnostics_stay_private_and_confirmed_outage_stays_bad():
    from heinzel_sm._present import _host_row

    probe = Host(
        name="probe",
        slots=2,
        availability="offline",
        error="private diagnostic",
        reasons=["private reason"],
        warnings=["private warning"],
    )
    outage = Host(name="down", slots=2, supervisor="down", reasons=["private reason"])
    for host, usable, tone in ((probe, None, "warn"), (outage, 0, "bad")):
        offer = _control._offer(host)
        part = _control._host_part(host, "")
        row = _host_row(host, "")
        assert (offer.usable, offer.tone, part.tone, row.tone) == (usable, tone, tone, tone)
        assert all("private" not in item.model_dump_json() for item in (offer, part, row))


def test_unavailable_glance_hosts_hide_diagnostics_and_previously_reported_capacity():
    details = {
        "slots": 2,
        "cores": 10,
        "mem_gb": 32,
        "golden": "hz-golden-v99",
        "vms": [{"name": "vm", "job": "private job"}],
        "reasons": ["private reason"],
    }
    probe = Host.model_validate({"name": "probe", "error": "private diagnostic", **details})
    down = Host.model_validate({"name": "down", "supervisor": "down", **details})
    healthy = Host(name="up", golden="hz-golden-v7")

    glance = _overview.glance([probe, down, healthy], "")
    assert [(host.word, host.tone) for host in glance.hosts[:2]] == [("status unknown", "warn"), ("offline", "bad")]
    assert not glance.hosts[2].behind
    assert "private" not in glance.model_dump_json()
    assert "hz-golden-v99" not in glance.model_dump_json()
    assert all(not (host.cores or host.memory or host.vms or host.history or host.load) for host in glance.hosts[:2])


def test_failed_runner_refresh_makes_retained_capacity_stale_immediately():
    class Retained(Stub):
        def read(self, *args):
            if args != ("status", "--runners"):
                return super().read(*args)
            answer = super().read(*args)
            return Answer({**answer.data, "_refresh_failed": True}, None, NOW)

    client = Retained()
    page = _overview.build(client, SmSettings(), NOW)
    assert page.runners.state == "unknown"
    assert not page.runners.hosts
    assert next(source for source in page.sources if source.name == "Runners").state == "stale"
    control = _control.build(client, SmSettings(), NOW)
    assert not control.offers
