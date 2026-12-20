"""The release notice job uses verified facts and the shared SDK's delivery policy."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from heinzel import JobInactive, NoticeKind, Notifications

from heinzel_sm._models import Problem, SmSettings
from heinzel_sm._notices import LIFETIME, POLL_SECONDS, poll, watch
from heinzel_sm._sm import Answer, SmClient

pytestmark = pytest.mark.unit
START = datetime(2026, 12, 19, 10, tzinfo=UTC)
MINUTE = timedelta(minutes=1)


def answer(at, version="1.2.3", *, live_at=None):
    return Answer({"tail_rows": [{"version": version, "live_at": (live_at or at).isoformat()}]}, None, at)


@pytest.fixture
def job(tmp_path):
    settings = SmSettings(snapshot_dir=str(tmp_path), release_notices=True, stale_minutes=2)
    client = Mock(spec=SmClient)
    notifications = Mock(spec=Notifications)
    notifications.enabled.return_value = True
    notifications.emit_once.return_value = True
    return settings, client, notifications


def test_a_verified_live_release_after_the_quiet_baseline_is_sent_once(job):
    _, client, notifications = job
    client.read.return_value = answer(START)
    assert poll(*job, now=START) == 0
    notifications.emit_once.assert_not_called()

    released = START + MINUTE
    client.read.return_value = answer(released, "1.2.4")
    assert poll(*job, now=released) == 1
    assert poll(*job, now=released + MINUTE) == 0
    notifications.emit_once.assert_called_once_with(
        NoticeKind.PLUGIN,
        "Core 1.2.4 passed its live check",
        "Verified 19 Dec 2026 at 10:01 UTC.",
        route="/plugins/sm/releases",
        command="hz sm releases",
        key="sm:core-live:1.2.4",
    )
    client.read.assert_called_with("release")


@pytest.mark.parametrize("gap", ["missing", "stale", "missed", "disabled"])
def test_a_gap_resets_the_baseline_without_replaying_release_history(job, gap):
    _, client, notifications = job
    client.read.return_value = answer(START)
    assert poll(*job, now=START) == 0
    if gap == "missing":
        client.read.return_value = Answer(None, Problem(kind="failed", message="private error"), START + MINUTE)
    elif gap == "stale":
        client.read.return_value = answer(START - 3 * MINUTE)
    elif gap == "disabled":
        notifications.enabled.return_value = False
    if gap != "missed":
        assert poll(*job, now=START + MINUTE) == 0
    notifications.enabled.return_value = True
    recovered = START + (4 if gap == "missed" else 2) * MINUTE
    client.read.return_value = answer(recovered, "1.2.4")
    assert poll(*job, now=recovered) == 0
    notifications.emit_once.assert_not_called()


def test_opt_out_does_not_read_sm(job):
    settings, client, notifications = job
    assert poll(settings.model_copy(update={"release_notices": False}), client, notifications, now=START) == 0
    client.read.assert_not_called()
    notifications.emit_once.assert_not_called()


def test_a_release_is_not_lost_while_the_producer_snapshot_is_cached(job):
    _, client, notifications = job
    client.read.return_value = answer(START)
    assert poll(*job, now=START) == 0
    assert poll(*job, now=START + MINUTE) == 0
    assert poll(*job, now=START + 2 * MINUTE) == 0

    client.read.return_value = answer(START + 2 * MINUTE, "1.2.4", live_at=START + MINUTE)
    assert poll(*job, now=START + 3 * MINUTE) == 1
    notifications.emit_once.assert_called_once()


def test_corrected_proof_times_never_announce_an_already_observed_version(job):
    _, client, notifications = job
    client.read.return_value = answer(START)
    assert poll(*job, now=START) == 0
    client.read.return_value = answer(START + MINUTE)
    assert poll(*job, now=START + MINUTE) == 0
    client.read.return_value = answer(START + 2 * MINUTE, "1.2.4")
    assert poll(*job, now=START + 2 * MINUTE) == 1
    client.read.return_value = answer(START + 3 * MINUTE, "1.2.4")
    assert poll(*job, now=START + 3 * MINUTE) == 0
    notifications.emit_once.assert_called_once()


def test_a_temporarily_unrecorded_notice_retries_without_duplicating_confirmed_versions(job):
    _, client, notifications = job
    client.read.return_value = answer(START)
    assert poll(*job, now=START) == 0
    at = START + MINUTE
    rows = [{"version": v, "live_at": at.isoformat()} for v in ("1.2.4", "1.2.4", "1.2.5")]
    client.read.return_value = Answer({"tail_rows": rows}, None, at)
    notifications.emit_once.side_effect = [False, True, True]
    assert poll(*job, now=at) == 1
    assert poll(*job, now=at + MINUTE) == 1
    assert [call.kwargs["key"] for call in notifications.emit_once.call_args_list] == [
        "sm:core-live:1.2.4",
        "sm:core-live:1.2.5",
        "sm:core-live:1.2.4",
    ]


def test_a_future_proof_or_publication_without_live_evidence_stays_quiet(job):
    _, client, notifications = job
    client.read.return_value = answer(START)
    assert poll(*job, now=START) == 0
    at = START + MINUTE
    rows = [
        {"version": "1.2.4", "state": "ACCEPTED"},
        {"version": "1.2.5", "live_at": (at + MINUTE).isoformat()},
    ]
    client.read.return_value = Answer({"tail_rows": rows, "published": "1.2.4"}, None, at)
    assert poll(*job, now=at) == 0
    notifications.emit_once.assert_not_called()


def test_a_temporarily_empty_tail_does_not_repeat_a_live_notice(job):
    _, client, notifications = job
    client.read.return_value = answer(START)
    assert poll(*job, now=START) == 0
    client.read.return_value = Answer({"tail_rows": []}, None, START + MINUTE)
    assert poll(*job, now=START + MINUTE) == 0
    client.read.return_value = answer(START + 2 * MINUTE)
    assert poll(*job, now=START + 2 * MINUTE) == 0
    notifications.emit_once.assert_not_called()


def test_the_watch_polls_every_minute_in_one_process_and_still_notifies(job):
    _, client, notifications = job
    clock = [START]
    versions = iter(["1.2.3", "1.2.3", "1.2.4"])

    def sleep(seconds):
        assert seconds == POLL_SECONDS
        clock[0] += MINUTE

    def read(*_):
        return answer(clock[0], next(versions, "1.2.4"))

    client.read.side_effect = read
    assert watch(*job, sleep=sleep, clock=lambda: clock[0]) is None
    assert client.read.call_count == LIFETIME // MINUTE + 1
    notifications.emit_once.assert_called_once()
    assert notifications.emit_once.call_args.kwargs["key"] == "sm:core-live:1.2.4"


def test_the_watch_rests_when_notices_are_off_and_reads_nothing(job):
    settings, client, notifications = job
    off = settings.model_copy(update={"release_notices": False})
    sleeps = []
    assert isinstance(watch(off, client, notifications, sleep=sleeps.append), JobInactive)
    assert sleeps == []
    client.read.assert_not_called()
