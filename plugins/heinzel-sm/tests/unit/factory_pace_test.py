"""Factory trends preserve the observation time and distinguish missing data from zeroes."""

from datetime import UTC, datetime, timedelta

import pytest

from heinzel_sm._facts import Reading
from heinzel_sm._pace import trends
from heinzel_sm._sm import Answer

pytestmark = pytest.mark.unit

READ_AT = datetime(2026, 12, 19, 10, 5, tzinfo=UTC)
CORE = "example-org/heinzel"
ZERO_BUGS = {"date": "2026-12-19", "P0": 0, "P1": 0, "P2": 0, "P3": 0}


def observed(data, *, age_minutes=0):
    answer = Answer(data, None, READ_AT)
    return trends(Reading("Activity", "sm status --activity", answer, READ_AT + timedelta(minutes=age_minutes), 30))


def publication(tag, minutes_ago, repo=CORE):
    return {"repo": repo, "tag": tag, "published_at": (READ_AT - timedelta(minutes=minutes_ago)).isoformat()}


def test_publications_use_rolling_hours_for_core_only():
    duplicate = publication("v1.5.0rc2", 20)
    rcs, stable, _ = observed(
        {
            "releases": [
                publication("v1.5.0rc1", 1439),
                publication("v1.5.0rc0", 1440),
                duplicate,
                duplicate.copy(),
                publication("v1.5.0rc3", -1),
                publication("v1.4.0", 60),
                publication("v1.4.1", 0),
                publication("v1.4.2", 10, "example-org/heinzel-app"),
                publication("tides/v0.1.0", 15, "example-org/heinzel-plugins"),
                publication("ios/v1.4.1", 10),
            ],
        },
        age_minutes=15,
    )
    assert rcs.values == [1, *([0] * 22), 1]
    assert stable.values == [0] * 22 + [1, 1]
    assert rcs.labels[-1] == "19 Dec 10:05 UTC"
    assert stable.labels == rcs.labels


def test_truncated_publications_show_only_completely_observed_hours():
    rcs, stable, _ = observed(
        {
            "releases": [publication("v1.5.0rc1", 210), publication("v1.5.0rc2", 30)],
            "releases_cut": [CORE],
        }
    )
    assert rcs.values == [None] * 21 + [0, 0, 1]
    assert stable.values == [None] * 21 + [0, 0, 0]


def test_conflicting_publication_times_make_the_trends_unknown():
    rcs, stable, _ = observed({"releases": [publication("v1.5.0rc1", 10), publication("v1.5.0rc1", 50)]})
    assert rcs.values == stable.values == [None] * 24


@pytest.mark.parametrize(
    ("data", "age_minutes"),
    [(None, 0), ({"releases": [], "beads": {"bug_history": [ZERO_BUGS]}}, 31)],
)
def test_missing_or_stale_observation_has_no_known_values(data, age_minutes):
    rcs, stable, bugs = observed(data, age_minutes=age_minutes)
    assert rcs.values == stable.values == [None] * 24
    assert bugs.values == [None] * 14


def test_partial_observation_preserves_successful_release_read():
    rcs, stable, bugs = observed(
        {"releases": [], "beads": {"bug_history": [ZERO_BUGS]}, "unknown": ["beads: tracker unavailable"]}
    )
    assert rcs.values == stable.values == [0] * 24
    assert bugs.values == [None] * 14


def test_partial_observation_preserves_zero_bugs_and_marks_unverified_days_unknown():
    rcs, stable, bugs = observed(
        {
            "releases": [],
            "unknown": ["Core releases unavailable"],
            "beads": {
                "bug_history": [
                    {"date": "2026-12-16", "P0": 0, "P1": 2, "P2": 3, "P3": 1},
                    {"date": "2026-12-18", "P0": 1, "P1": 0, "P2": 0},
                    ZERO_BUGS,
                ]
            },
        }
    )
    assert rcs.values == stable.values == [None] * 24
    assert bugs.labels[-1] == "2026-12-19"
    assert bugs.values == [None] * 10 + [6, None, None, 0]


def test_unrelated_plugin_failure_does_not_hide_core():
    rcs, stable, _ = observed({"releases": [], "unknown": ["releases of org/heinzel-plugins: timed out"]})
    assert rcs.values == stable.values == [0] * 24


@pytest.mark.parametrize("ages", [(-1, 2), (2, -1)])
def test_conflicting_future_duplicate_is_order_independent(ages):
    rcs, stable, _ = observed({"releases": [publication("v1.2.3rc4", age) for age in ages]})
    assert rcs.values == stable.values == [None] * 24


def test_glance_labels_the_hour_and_target_and_never_guesses_zero():
    from heinzel_sm._pace import headline

    assert headline(observed({"releases": []})) == "Core · Last hour · 0/4 RCs · 0 stable"
    assert headline(observed({})) == "Core · last hour unverified"
