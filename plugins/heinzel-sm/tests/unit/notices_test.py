"""The release notice job uses verified facts and the shared SDK's delivery policy."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from heinzel import NoticeKind, Notifications

from heinzel_sm._models import Problem, SmSettings
from heinzel_sm._notices import poll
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
        "Core 1.2.4 is live",
        "Steuermaschine recorded a successful live check.",
        route="/plugins/sm/releases",
        command="hz sm releases",
        key=f"sm:core-live:1.2.4:{released.isoformat()}",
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
