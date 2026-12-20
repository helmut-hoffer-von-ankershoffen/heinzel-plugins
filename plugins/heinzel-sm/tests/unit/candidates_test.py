"""Release candidates in flight on the releases widget: stage, TestFlight, elapsed time and ETA, from sm's answers."""

from datetime import UTC, datetime, timedelta

import pytest
from heinzel import GraphicWidget

from heinzel_sm import _candidates
from heinzel_sm._models import Releases
from heinzel_sm._present import releases_page, releases_widget

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
LEAD = {
    "key": "lead",
    "stages": [
        {"name": "CI", "minutes": 20.0},
        {"name": "wait for merge", "minutes": 1.0},
        {"name": "merge to published", "minutes": 9.0},
    ],
}
RATE = {"key": "rcs_per_day", "value": 4.0, "target": 8.0}
GROUP = "ios: v1.5.0rc1 TestFlight build 7 IN_BETA_TESTING, in the internal group"
UPLOADED = "ios: v1.5.0rc1 TestFlight build 7 PROCESSING"


def rc_metrics(*, accepted=False, minutes_ago=58, lead=True):
    created = (NOW - timedelta(minutes=minutes_ago)).isoformat()
    return {
        "metrics": [LEAD, RATE] if lead else [RATE],
        "rc": {
            "newest": {
                "version": "1.5.0rc1",
                "published": True,
                "accepted": accepted,
                "created_at": created,
                "stages": [{"name": "TestFlight upload accepted", "done": True}],
            }
        },
    }


def candidates(*, release=None, why=None, queue=None, metrics=None, final="1.4.2"):
    return _candidates.build(
        final=final,
        release=release or {},
        why=why or {},
        queue=queue or {},
        metrics=metrics if metrics is not None else {"metrics": [LEAD, RATE]},
        now=NOW,
    )


def widget(found, **fields):
    value = Releases(
        published="1.4.2",
        accepted="1.4.2",
        live="1.4.2",
        candidates=found,
        rc_rate=_candidates.rate({"metrics": [RATE]}),
        **fields,
    )
    card = releases_widget(value)
    assert isinstance(card, GraphicWidget)
    return value, card


def test_only_a_final_says_no_release_in_flight_and_the_rate():
    value, card = widget(candidates())
    assert (card.value, card.caption) == ("v1.4.2", "No release in flight · 4 RCs in 24 h")
    assert card.rows == []  # Identical published, accepted and live versions share the headline.
    assert releases_page(value).sections[1].rows[-1].value == "RCs: 4 in the last 24 h, target 8 per day"


def test_a_published_candidate_with_its_tail_running_keeps_the_final_as_the_headline():
    found = candidates(why={"ios": GROUP}, metrics=rc_metrics())
    _value, card = widget(found)
    assert [(c.version, c.stage, c.testflight) for c in found] == [
        ("1.5.0rc1", "tail running", "in the internal group")
    ]
    assert card.value == "v1.4.2"
    assert card.caption == "Stable · 4 RCs in 24 h"
    assert card.detail is None
    row = card.rows[-1]
    assert (row.label, row.value, row.detail) == ("v1.5.0rc1", "Acceptance", "Pending")
    assert row.hint == "Published · awaiting acceptance"


def test_a_candidate_that_is_only_cut_gets_its_eta_from_the_median_publish_time():
    found = candidates(
        release={"candidate": "1.5.0rc2"},
        queue={"freeze_holder": "merge-freeze since 12-18 08:48; sm release resume 1.5.0rc2 unfinished"},
    )
    assert [(c.version, c.stage, c.elapsed_minutes) for c in found] == [("1.5.0rc2", "cut", 12.0)]
    assert found[0].testflight == "not uploaded yet"
    assert found[0].eta_minutes == pytest.approx(18.0)  # 30 min median, 12 min elapsed
    _, card = widget(found)
    assert card.rows[-1].detail == "ETA 18 min"
    assert card.rows[-1].hint == "cut 12 min; published in about 18 min"


def test_a_candidate_whose_release_pr_checks_run_is_in_release_pr_ci():
    found = candidates(release={"candidate": "1.5.0rc2"}, why={"age_minutes": 31, "checks": {"pending": 2}})
    assert (found[0].stage, found[0].eta_minutes) == ("release PR CI", None)  # past the median: no estimate


def test_an_accepted_candidate_stays_until_it_is_in_the_internal_group():
    waiting = candidates(why={"ios": UPLOADED}, metrics=rc_metrics(accepted=True))
    assert [(c.stage, c.testflight, c.next_stage) for c in waiting] == [
        ("accepted", "uploaded, not in the internal group", "in the internal TestFlight group")
    ]
    assert candidates(why={"ios": GROUP}, metrics=rc_metrics(accepted=True)) == []


def test_without_a_sample_the_estimate_is_none_and_the_page_says_so():
    found = candidates(
        release={"candidate": "1.5.0rc2"},
        queue={"freeze_holder": "since 12-18 08:48 1.5.0rc2"},
        metrics={"metrics": []},
    )
    assert found[0].eta_minutes is None
    value, card = widget(found)
    assert card.rows[-1].detail == "no estimate"
    detail = releases_page(value).sections[1].rows[0].detail
    assert detail == "12 min since the cut · TestFlight: not uploaded yet · published: no estimate"


def test_a_candidate_older_than_the_newest_final_is_not_in_flight():
    assert candidates(final="1.5.0", metrics=rc_metrics(), release={"candidate": "1.4.9rc3"}) == []


def test_a_cut_past_the_usual_time_says_so_instead_of_inventing_an_estimate():
    found = candidates(release={"candidate": "1.5.0rc2"}, why={"age_minutes": 33})
    _value, card = widget(found)
    assert card.rows[-1].detail == "past median"
    assert card.rows[-1].hint == "cut 33 min; published: past the usual 30 min"


@pytest.mark.parametrize(
    ("published", "accepted", "final", "expected"),
    [
        (True, True, "1.4.2", "1.5.0rc1"),
        (True, True, "1.5.0", None),
        (True, False, "1.4.2", None),
        (True, "false", "1.4.2", None),
        (False, True, "1.4.2", None),
    ],
)
def test_completed_rc_is_visible_alongside_stable_only_with_proof(published, accepted, final, expected):
    metrics = {"rc": {"newest": {"version": "1.5.0rc1", "published": published, "accepted": accepted}}}
    accepted_rc = _candidates.accepted_rc(metrics, final)
    assert accepted_rc == expected
    card = releases_widget(Releases(published=final, accepted=final, live=final, accepted_rc=accepted_rc))
    assert card.value == f"v{final}"
    assert card.detail == ("Accepted · v1.5.0rc1" if expected else None)
