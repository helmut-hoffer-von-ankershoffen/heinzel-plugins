"""Two surfaces never disagree, a part never exceeds its whole, and a median never rests on one sample.

One test per contradiction the owner found on the live page (plan of 21 Dec 2026, section b, items 1-8) and the
ones the gallery captures showed, each with the shapes of today's `hz sm factory --json` inputs, fictional data.
"""

from datetime import UTC, datetime, timedelta

import pytest

import heinzel_sm as sm
from heinzel_sm import _connections, _control, _metrics, _rc_phases
from heinzel_sm._facts import Reading, words
from heinzel_sm._models import (
    Activity,
    FactoryConnection,
    FactoryFlow,
    Queue,
    QueueStats,
    SmSettings,
)
from heinzel_sm._present import activity_page, age_words, queue_page
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 21, 12, tzinfo=UTC)
CORE = "example/heinzel"


def ago(minutes):
    return NOW - timedelta(minutes=minutes)


def reading(data, *, at=NOW):
    return Reading("Report", "sm", Answer(data, None, at), NOW, 15)


# 1. ETA, Releases candidate and flow table: one RC lead-time population


class Reports:
    """sm answers: 7 published RCs, the 4 newest with fresh stages, the 3 older only as retained receipts."""

    def __init__(self):
        self.tags = []
        self.fresh = {}
        self.kept = {}
        for i, minutes in enumerate((60, 62, 64, 30, 32, 34, 36)):
            version = f"0.9.99rc{5 + i}"
            published = NOW - timedelta(hours=8 - i)
            self.tags.append({"repo": CORE, "tag": "v" + version, "published_at": published.isoformat()})
            receipt = {
                "newest": {
                    "version": version,
                    "tag": "v" + version,
                    "published": True,
                    "start_kind": "request",
                    "start": (published - timedelta(minutes=minutes)).isoformat(),
                    "published_at": published.isoformat(),
                }
            }
            (self.fresh if i >= 3 else self.kept)[version] = receipt
        self.release = {
            "candidate": "0.9.99rc12",
            "candidate_pr": 1390,
            "candidate_requested_at": ago(10).isoformat(),
            "candidate_pr_opened_at": ago(8).isoformat(),
        }

    def read(self, *args):
        data = {
            ("why",): {"release": {"active": False, "version": ""}, "queue": {}},
            ("release",): self.release,
            ("status", "--activity"): {"releases": self.tags, "prs": {"open_list": []}, "unknown": []},
            **{("why", version): receipt for version, receipt in self.fresh.items()},
        }
        return Answer(data.get(args, {}), None, NOW)

    saved = read

    def retained(self, version):
        receipt = self.kept.get(version)
        return Answer(receipt, None, NOW) if receipt else None


def test_1_eta_candidate_and_flow_table_read_one_rc_lead_time_population(monkeypatch):
    subject = sm.SmService(SmSettings())
    subject.client = Reports()
    monkeypatch.setattr(sm, "now", lambda: NOW)
    factory = sm.factory(subject)
    edge = next(edge for edge in factory.connections if edge.destination == "rcs")
    assert len(edge.samples) == 7
    assert edge.median_minutes == 36
    assert f"{words(edge.median_minutes)} median over {len(edge.samples)} RCs" in factory.next[0].detail
    assert subject.releases().candidates[0].median_minutes == edge.median_minutes


# 2. A part longer than its whole is dropped and flagged


def handoff(version, pr, requested, opened, tagged):
    return {
        "version": version,
        "state": "published",
        "pr": pr,
        "requested_at": ago(requested).isoformat(),
        "pr_opened_at": ago(opened).isoformat(),
        "handed_off_at": ago(tagged).isoformat(),
    }


def whole_of(*spans):
    """The RC request → GitHub connection over (version, start minutes ago, end minutes ago)."""
    samples = [_connections.measure(version, ago(start), ago(end)) for version, start, end in spans]
    return FactoryConnection(
        source="prs", destination="rcs", label="RC request → GitHub", note="", **_connections.history(samples)
    )


def parts_of(whole, records):
    found = _rc_phases.attach([whole], FactoryFlow(), reading({"rc_handoffs": records}), reading({}))[0]
    return {part.label: part for part in found.intervals}, {fact.label: fact for fact in found.facts}


def test_2_a_part_longer_than_its_whole_is_dropped_and_flagged():
    whole = whole_of(("0.9.99rc2", 100, 50), ("0.9.99rc6", 140, 100), ("0.9.99rc7", 160, 100))
    records = [
        handoff("0.9.99rc2", 2, 500, 80, 60),  # 420 min to the PR, inside a whole of 50 min
        handoff("0.9.99rc6", 6, 140, 130, 120),
    ]
    parts, facts = parts_of(whole, records)
    assert [s.label for s in parts["Request → PR opened"].samples] == ["0.9.99rc6"]
    said = facts["Request → PR opened: part and whole disagree"]
    assert (said.value, said.tone) == ("1 of 2 samples not shown (0.9.99rc2 7 h of 50 min)", "warn")
    assert len(facts) == len({fact.label for fact in found_facts(whole, records)})  # one row per part, unique keys


def found_facts(whole, records):
    return _rc_phases.attach([whole], FactoryFlow(), reading({"rc_handoffs": records}), reading({}))[0].facts


def test_2b_parts_compare_per_rc_one_population():
    """Review finding 2: slow newest RCs stay visible; parts of RCs without a whole are not shown, and said."""
    spans = [(f"0.9.99rc{n}", 300 + 50 * n, 255 + 50 * n) for n in range(10, 20)]  # ten at 45 min
    spans += [("0.9.99rc20", 900, 100), ("0.9.99rc21", 790, 90), ("0.9.99rc22", 680, 80)]  # 800, 700, 600
    whole = whole_of(*spans)
    assert whole.median_minutes == 45
    records = [
        handoff("0.9.99rc20", 20, 900, 400, 150),
        handoff("0.9.99rc21", 21, 790, 390, 140),
        handoff("0.9.99rc22", 22, 680, 380, 130),
        handoff("0.9.99rc8", 8, 600, 177, 170),  # 423 min, no whole for rc8
        handoff("0.9.99rc9", 9, 600, 177, 170),
    ]
    parts, facts = parts_of(whole, records)
    shown = parts["Request → PR opened"]
    assert [s.label for s in shown.samples] == ["0.9.99rc20", "0.9.99rc21", "0.9.99rc22"]
    assert shown.median_minutes == 400  # above the whole's 45 min median, true for these RCs, shown
    assert facts["Request → PR opened: no measured whole"].value == "2 samples without a measured whole, not shown"
    assert not any("disagree" in label for label in facts)


# 3. Backlog age is a wait, not a factory timing


def test_3_ticket_backlog_age_is_labelled_a_wait_and_said_in_days():
    rows = [
        {"bead": f"abc0{i}", "created_at": ago(18338 + i).isoformat(), "assigned_at": ago(1).isoformat()}
        for i in range(4)
    ]
    work = reading({"assignments": rows})
    edge = _connections.build(FactoryFlow(), reading({}), reading({}), reading({}), {}, work=work)[0]
    assert "backlog wait" in edge.label
    assert "not build time" in edge.note
    said = next(fact.value for fact in edge.facts if fact.label == "Backlog wait")
    assert said == f"median {words(edge.median_minutes)} over 4 issues"
    assert " d " in said


# 4. Per-stage figures from one outlier are not medians


def test_4_stage_figures_from_one_sample_are_samples_and_no_stage_exceeds_its_whole():
    lead = {
        "key": "lead",
        "title": "request to RC published",
        "unit": "min",
        "value": 800.0,
        "n": 1,
        "stages": [{"name": f"stage {i}", "minutes": 798.0} for i in range(4)] + [{"name": "tail", "minutes": 900.0}],
    }
    slide = _metrics.acceleration(reading({"metrics": [lead]})).views[0].slides[0]
    assert not any(line.startswith("Median per stage") for line in slide.lines)
    assert any("1 sample" in line for line in slide.lines)
    assert not any("tail" in line for line in slide.lines)
    assert any(detail.startswith("Stage tail not shown") for detail in slide.details)
    assert slide.value == "13 h 20 min, 1 sample, no median"
    assert slide.meters[0].value is None

    stages = {
        "0.9.99rc3": Answer(
            {"stages": [{"name": "CI", "start": ago(800).isoformat(), "end": ago(2).isoformat()}]}, None, NOW
        )
    }
    tile = _metrics.lead(reading({"releases": [], "prs": {}}), stages, NOW, reading({}))
    by_stage = next(s for s in tile.views[0].slides if s.name == "By stage")
    assert [(m.label, m.value, m.text) for m in by_stage.meters] == [("CI", None, "1 sample: 13 h 18 min")]


# 5 and 6. G1 and G2 say one thing on every slide; a passed due date goes


def goal(key, *, ends, medians, unit="min"):
    return {
        "key": key,
        "label": key.upper(),
        "unit": unit,
        "target": 30.0 if key == "g1" else 10.0 if key == "g2" else 70.0,
        "latest": 1.0,
        "median5": 6.0,
        "median10": 6.0,
        "n": len(ends),
        "met": True,
        "due": "2026-12-15 15:30",
        "due_at": "2026-12-15T15:30:00+01:00",
        "medians": medians,
        "samples": [{"id": f"s{i}", "end": end.isoformat(), "minutes": 6.0} for i, end in enumerate(ends)],
    }


GOALS = reading(
    {
        "goals": [
            goal("g1", ends=[ago(60 * h) for h in (1, 2, 3, 4)], medians={"7d": 41.0}),
            goal("g2", ends=[NOW - timedelta(days=d) for d in (9, 10, 11, 12, 13)], medians={"30d": 6.0}),
            goal("g3", ends=[ago(60)], medians={}, unit="%"),
        ]
    }
)


def slides(tile, label="7 d"):
    return {s.name: s for s in next(view for view in tile.views if view.label == label).slides}


def test_5_g2_says_one_thing_on_the_targets_row_and_on_its_own_slide():
    lead = slides(_metrics.lead(reading({"releases": [], "prs": {}}), {}, NOW, GOALS))
    for row, name in (("RC", "G1"), ("Plugin", "G2")):
        said = next(m for m in lead["Targets"].meters if m.label == row).text.partition(" · ")[0]
        assert said in lead[name].value
    assert "not measured" not in lead["Targets"].meters[1].text
    assert lead["G2"].value == "no verdict: no sample in 7 d, last 12 Dec"
    assert lead["G1"].value == "not met: 41 min median of 7 d, at least 4 samples"


def test_6_a_passed_due_date_is_not_shown():
    lead = slides(_metrics.lead(reading({"releases": [], "prs": {}}), {}, NOW, GOALS))
    throughput = slides(_metrics.throughput(reading({"releases": []}), NOW, GOALS))
    for shown in (lead["G1"], lead["G2"], throughput["G3"]):
        assert not any(line.startswith("Due") for line in shown.lines)


# 7. Releases of different products are not summed into one rate


def test_7_the_release_rate_is_per_product_never_a_sum():
    rows = [
        *({"repo": CORE, "tag": f"v1.0.{i}", "published_at": ago(60 * i + 5).isoformat()} for i in range(25)),
        *(
            {"repo": "example/steuermaschine", "tag": f"v2.0.{i}", "published_at": ago(60 * i + 5).isoformat()}
            for i in range(60)
        ),
        *(
            {"repo": "example/heinzel-plugins", "tag": f"demo/v0.1.{i}", "published_at": ago(60 * i + 5).isoformat()}
            for i in range(22)
        ),
    ]
    value = slides(_metrics.throughput(reading({"releases": rows}), NOW, reading({})))["Calendar"].value
    assert "releases/day" not in value
    assert value.startswith("Core 3.6, sm 8.6, Plugins 3.1 per day")


# 8. Urgent issues beside urgent bugs say which is which


def test_8_p0_tickets_are_not_read_as_bugs():
    page = activity_page(Activity(open_by_priority={"P0": 23}, open_bugs_by_priority={"P0": 0}))
    assert "23 open issues to do at once, of any kind, not only bugs" in page.headline
    fewer = activity_page(Activity(open_by_priority={"P0": 0, "P1": 3}, open_bugs_by_priority={"P0": 1, "P1": 2}))
    row = next(row for section in fewer.sections for row in section.rows if row.label == "Open, by urgency")
    assert row.detail == "Status open only; bugs in progress or blocked count too in Bugs (at once 1)"


# From the gallery captures (V1): the Queue page, the footer and the age words


def test_queue_blocker_and_merge_freeze_row_agree():
    page = queue_page(Queue(freeze=False, stats=QueueStats(blockers=["merge freeze is on"])))
    rows = {row.label: row for section in page.sections for row in section.rows}
    assert rows["Merge freeze"].value == "on"


def test_an_age_under_a_minute_has_one_wording():
    assert age_words(NOW, NOW) == "under 1 min ago"
    assert words(0.2) == "under 1 min"


def test_the_footer_says_how_long_ago_core_was_last_verified():
    class Stable:
        def read(self, *args):
            data = {
                ("release",): {
                    "tail_rows": [{"version": "1.4.2", "state": "ACCEPTED", "live_at": ago(20).isoformat()}],
                    "live": "1.4.2",
                }
            }
            return Answer(data.get(args, {}), None, NOW)

        saved = read

    plane = _control.build(Stable(), SmSettings(), NOW)
    assert "last verified 20 min ago" in plane.release


# Review of 703be185, findings 1, 3 and 4


def test_r1_a_stage_rounded_by_sm_is_not_longer_than_its_whole():
    lead = {"key": "lead", "unit": "min", "value": 800.376, "n": 5, "stages": [{"name": "PyPI", "minutes": 800.4}]}
    slide = _metrics.acceleration(reading({"metrics": [lead]})).views[0].slides[0]
    assert "Median per stage: PyPI 13 h 20 min" in slide.lines
    assert not any("not shown" in detail for detail in slide.details)


def test_r3_a_goal_median_carries_its_own_window_count():
    capped = goal("g1", ends=[ago(60 * h) for h in range(1, 11)], medians={"7d": 47.0, "30d": 50.0, "90d": 50.0})
    assert _metrics.goal_reading(capped, 30, NOW) == (50.0, "50 min median of 30 d, at least 10 samples")
    counted = {**capped, "counts": {"7d": 12, "30d": 25, "90d": 40}}
    assert [_metrics.goal_reading(counted, d, NOW)[1] for d in (7, 30, 90)] == [
        "47 min median of 7 d, 12 samples",
        "50 min median of 30 d, 25 samples",
        "50 min median of 90 d, 40 samples",
    ]
    reaching = goal("g1", ends=[ago(60), ago(120), ago(180), NOW - timedelta(days=9)], medians={"7d": 41.0})
    assert _metrics.goal_reading(reaching, 7, NOW)[1] == "41 min median of 7 d, 3 samples"
    few = {**capped, "counts": {"30d": 2}}
    assert _metrics.goal_reading(few, 30, NOW)[0] is None


def test_r5_pr_and_stable_stage_rows_have_no_median_under_three_samples():
    metrics = [
        {"key": "open_to_merge", "unit": "min", "value": 8.5, "n": 2},
        {"key": "lead", "unit": "min", "value": 50.0, "n": 1, "stages": [{"name": "CI", "minutes": 10.5}]},
    ]
    edges = _connections.build(FactoryFlow(), reading({}), reading({}), reading({"metrics": metrics}), {})
    prs = next(edge for edge in edges if edge.destination == "prs")
    stable = next(edge for edge in edges if edge.destination == "releases")
    assert [(f.label, f.value) for f in prs.facts] == [("Opened → merged", "2 in 24 h, no median")]
    assert [(f.label, f.value) for f in stable.facts] == [("Stable PR CI", "10 min, 1 sample, no median")]
