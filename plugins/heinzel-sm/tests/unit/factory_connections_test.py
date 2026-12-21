"""Factory connection clocks use matched events and keep each metric's population separate."""

from datetime import UTC, datetime, timedelta

import pytest

from heinzel_sm import _connections
from heinzel_sm._facts import Reading
from heinzel_sm._models import FactoryFlow
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, tzinfo=UTC)
CORE = "example/heinzel"
OTHER = "example/chart"


def ago(minutes):
    return NOW - timedelta(minutes=minutes)


def reading(data=None, *, age=0):
    return Reading("Report", "sm", Answer(data, None, ago(age)), NOW, 15)


def connections(activity, *, queue=None, goals=None, stages=None, flow=None):
    rows = _connections.build(flow or FactoryFlow(), activity, queue or reading(), goals or reading(), stages or {})
    return {row.destination: row for row in rows}


def queued(pr, added, *, repo=CORE):
    return {"repo": repo, "pr": pr, "status": "merged", "added": ago(added).timestamp()}


def merged(pr, at, *, repo=CORE):
    return {"repo": repo, "number": pr, "merged_at": ago(at).isoformat()}


def release(version, minutes, *, repo=CORE):
    return {"repo": repo, "tag": "v" + version, "published_at": ago(minutes).isoformat()}


def stage(version, /, **changes):
    newest = {
        "version": version,
        "start_kind": "request",
        "start": ago(50).isoformat(),
        "published_at": ago(30).isoformat(),
        "published": True,
        **changes,
    }
    return Answer({"newest": newest}, None, NOW)


def samples(row):
    return [(s.label, s.at, s.minutes) for s in row.samples]


def test_assignment_counts_distinct_listed_beads_without_claiming_assignment_times():
    flow = FactoryFlow.model_validate(
        {
            "beads": {"count": 12, "items": [{"id": "abc01"}, {"id": "abc02"}]},
            "worktrees": {
                "count": 3,
                "items": [{"id": str(i), "bead": bead} for i, bead in enumerate(["abc01", "abc01", "other"])],
            },
        }
    )
    assigned = connections(reading(), flow=flow)["worktrees"]
    assert assigned.facts[0].value == "1 of 2 listed tickets"
    assert assigned.samples == []
    assert assigned.median_minutes is None
    assert connections(reading())["worktrees"].facts == []


def test_merge_duration_matches_full_pr_keys_and_excludes_ambiguous_or_impossible_clocks():
    entries = [
        queued("7", 45),
        queued(7, 45),
        queued(7, 25, repo=OTHER),
        queued(8, 41),
        queued(8, 32),
        queued(9, 41),
        queued(10, 5),
        queued(11, 40),
    ]
    ends = [
        merged(7, 22),
        merged(7, 22),
        merged("7", 12, repo=OTHER),
        merged(8, 20),
        merged(9, 22),
        merged(9, 23),
        merged(10, 10),
        merged(11, 1),
        merged(7, 13, repo="another/heinzel"),
    ]
    row = connections(reading({"prs": {"merged_list": ends}}), queue=reading({"entries": entries}, age=2))["prs"]
    assert samples(row) == [("Core #7", ago(22), 23), ("chart #7", ago(12), 13)]
    assert row.median_minutes is None  # under MIN_SAMPLES: the samples, no median


def test_merge_history_uses_the_newest_24_samples_for_both_plot_and_median():
    # The source sends newest first. The first minute back has duration one minute.
    ends = [merged(i, i) for i in range(1, 28)]
    entries = [queued(i, 2 * i) for i in range(1, 28)]
    row = connections(reading({"prs": {"merged_list": ends}}), queue=reading({"entries": entries}))["prs"]
    assert [s.minutes for s in row.samples] == list(range(24, 0, -1))
    assert row.median_minutes == 12.5


@pytest.mark.parametrize("done", [True, False], ids=["delivered", "github-up-other-deliveries-pending"])
def test_github_clock_requires_its_own_request_and_publication_endpoints(done):
    rc = "1.2.0rc1"
    activity = reading({"releases": [release(rc, 30)]})
    stages = {rc: stage(rc, published=done, end=ago(9).isoformat(), minutes=41)}
    row = connections(activity, stages=stages)["rcs"]
    assert samples(row) == [(rc, ago(30), 20)]
    assert row.median_minutes is None  # under MIN_SAMPLES: the samples, no median


@pytest.mark.parametrize(
    "change",
    [
        {"start_kind": "release's creation (no request recorded here)"},
        {"version": "1.2.0rc2"},
        {"published_at": ago(29).isoformat()},
        {"start": ago(29).isoformat()},
        {"start": "2026-01-15T08:30:00"},
        {"start": None},
    ],
)
def test_unmatched_request_clocks_remain_unknown(change):
    rc = "1.2.0rc1"
    activity = reading({"releases": [release(rc, 30)]})
    row = connections(activity, stages={rc: stage(rc, **change)})["rcs"]
    assert row.samples == []
    assert row.median_minutes is None


def test_stable_interval_uses_last_prior_rc_of_its_version_in_observed_history():
    rows = [
        release("1.2.0rc1", 2400),
        release("1.2.0rc2", 1800),
        release("1.2.0", 120),
        release("1.2.0rc3", 60),
        release("1.3.0rc1", 150),
        release("2.0.0", 90),
    ]
    row = connections(reading({"releases": rows, "releases_cut": []}))["releases"]
    assert samples(row) == [("1.2.0", ago(120), 1680)]
    assert row.median_minutes is None  # under MIN_SAMPLES: the samples, no median


def test_stable_interval_never_joins_tags_from_different_owners():
    rows = [release("1.2.0rc1", 65), release("1.2.0", 30, repo="another/heinzel")]
    row = connections(reading({"releases": rows}))["releases"]
    assert row.samples == []
    assert row.median_minutes is None


def test_missing_or_stale_inputs_do_not_turn_into_measurements():
    rc = "1.2.0rc1"
    data = {"prs": {"merged_list": [merged(7, 15)]}, "releases": [release(rc, 30), release("1.2.0", 20)]}
    queue = {"entries": [queued(7, 45)]}
    rows = connections(reading(data, age=20), queue=reading(queue), stages={rc: stage(rc)})
    for destination in ("prs", "rcs", "releases"):
        assert rows[destination].samples == []
        assert rows[destination].median_minutes is None
    assert connections(reading(data), queue=reading(queue, age=20))["prs"].median_minutes is None
    assert connections(reading(data))["rcs"].median_minutes is None
    # Partial history cannot prove there was no later RC for this final.
    incomplete = connections(reading({**data, "unknown": ["releases of Core: failed"]}), stages={rc: stage(rc)})
    assert incomplete["releases"].median_minutes is None


def test_pr_and_stage_medians_use_their_own_sample_populations():
    metrics = [
        {"key": "open_to_merge", "unit": "min", "n": 12, "value": 8.5, "week": 10.1},
        {"key": "green_to_merged", "unit": "min", "n": 4, "value": 0.0, "week": None},
        {
            "key": "lead",
            "unit": "min",
            "n": 2,
            "stages": [
                {"name": "CI", "minutes": 10.5},
                {"name": "wait for merge", "minutes": None},
                {"name": "merge to published", "minutes": 3.5},
            ],
        },
    ]
    releases = [
        {
            "tag": "v1.2." + str(i),
            "pr": i,
            "stages": [
                {"name": "CI", "minutes": ci},
                {"name": "merge to published", "minutes": 3.5},
            ],
        }
        for i, ci in [(1, 10.5), (2, None)]
    ]
    data = {"metrics": metrics, "releases": releases}
    rows = connections(reading(), goals=reading(data))
    assert [(r.label, r.value, r.detail) for r in rows["prs"].facts] == [
        ("Opened → merged", "8 min median · 12 in 24 h", "7-day median 10 min"),  # words(), as everywhere
        ("Green → merged", "under 1 min median · 4 in 24 h", None),
    ]
    assert not rows["rcs"].facts
    ci, published = rows["releases"].facts
    assert (ci.label, published.label) == ("Stable PR CI", "Stable merge → GitHub")
    assert "10 min" in ci.value
    assert "2 release PRs" not in ci.value
    assert "4 min" in published.value
    assert rows["rcs"].samples == []
    assert rows["rcs"].median_minutes is None
    stale = connections(reading(), goals=reading(data, age=20))
    assert stale["prs"].facts == []
    assert stale["rcs"].facts == stale["releases"].facts == []
