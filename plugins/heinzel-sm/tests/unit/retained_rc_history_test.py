"""Completed local RC measurements have a separate lifetime from live forecasting."""

from datetime import UTC, datetime, timedelta

import pytest

import heinzel_sm as sm
from heinzel_sm import _connections, _overview, _snapshot
from heinzel_sm._facts import Reading
from heinzel_sm._models import FactoryFlow, SmSettings
from heinzel_sm._sm import Answer, SmClient

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 20, 10, tzinfo=UTC)
REPO = "example/heinzel"


def reading(data):
    return Reading("Report", "sm", Answer(data, None, NOW), NOW, 15)


def document(version, published, **changes):
    return {
        "newest": {
            "version": version,
            "tag": f"v{version}",
            "published": True,
            "published_at": published.isoformat(),
            "start_kind": "request",
            "start": (published - timedelta(minutes=45)).isoformat(),
            "accepted": True,
            "rejected": False,
            "stages": [{"name": "PyPI", "done": True, "at": (published + timedelta(minutes=2)).isoformat()}],
            **changes,
        }
    }


def test_archived_local_receipts_extend_only_the_historical_charts(tmp_path):
    def no_command(*args, **kwargs):
        pytest.fail("Loading historical receipts must not start a command")

    settings = SmSettings(snapshot_dir=str(tmp_path))
    files = _snapshot.Snapshots(settings, run=no_command)
    client = SmClient(settings, snapshots=files, run=no_command)
    rows = []
    for i in range(1, 28):
        version = f"1.2.3rc{i}"
        published = NOW - timedelta(hours=28 - i)
        at = published + timedelta(minutes=10)
        data = document(version, published)
        if i == 26:
            at = NOW + timedelta(minutes=1)
        if i == 27:
            data = document(version, published, published_at=(published - timedelta(seconds=1)).isoformat())
        _snapshot.save(tmp_path, ("why", version), data, None, at)
        rows.append({"repo": REPO, "tag": f"v{version}", "published_at": published.isoformat()})
    activity = reading({"releases": rows})
    attempts = []

    class Counted:
        def retained(self, version):
            attempts.append(version)
            return client.retained(version)

    retained = _overview._retained_rcs(Counted(), activity)
    edge = _connections.build(FactoryFlow(), activity, reading({}), reading({}), {}, retained=retained)[2]
    assert attempts == [f"1.2.3rc{i}" for i in range(4, 28)]
    assert [sample.label for sample in edge.samples] == [f"1.2.3rc{i}" for i in range(4, 26)]
    assert edge.secondary is not None
    assert [sample.label for sample in edge.secondary.samples] == [sample.label for sample in edge.samples]
    assert edge.median_minutes == 45
    assert edge.secondary.median_minutes == 2
    assert "retained receipts" in edge.note
    assert _connections.request_history(activity, retained, activity.fresh_after).samples == []


def test_retained_remote_receipt_never_starts_ssh(tmp_path):
    def no_ssh(*args, **kwargs):
        pytest.fail("Historical receipt lookup must not open SSH")

    settings = SmSettings(snapshot_dir=str(tmp_path), snapshot_host="remote")
    files = _snapshot.Snapshots(settings, run=no_ssh)
    client = SmClient(settings, snapshots=files, run=no_ssh)
    receipt = client.retained("1.2.3rc1")
    assert receipt is not None
    assert receipt.problem is not None


@pytest.mark.parametrize("changes", [{}, {"accepted": False}, {"stages": []}, {"rejected": True}])
def test_only_completed_nested_rc_receipts_can_skip_a_refresh(changes):
    published = NOW - timedelta(hours=1)
    version = "1.2.3rc1"
    answer = Answer(document(version, published, **changes), None, NOW)
    assert _connections.complete_rc(answer, version, published, NOW) is (not changes)


def test_producer_reuses_completed_receipts_until_freshness_requires_a_read(tmp_path, monkeypatch):
    settings = SmSettings(snapshot_dir=str(tmp_path))
    files = _snapshot.Snapshots(settings)
    versions = {"1.2.3rc1": {}, "1.2.3rc2": {"accepted": False}, "1.2.3rc3": {"stages": []}}
    rows = []
    calls = []
    stamp = NOW
    for index, (version, changes) in enumerate(versions.items()):
        published = NOW - timedelta(hours=3 - index)
        data = document(version, published, **changes)
        _snapshot.save(tmp_path, ("why", version), data, None, NOW)
        rows.append({"repo": REPO, "tag": f"v{version}", "published_at": published.isoformat()})

    class Client:
        def read(self, *args):
            if args == ("status", "--activity"):
                return Answer({"releases": rows}, None, stamp)
            calls.append(args)
            return Answer({}, None, stamp)

    monkeypatch.setattr(sm, "now", lambda: stamp)
    sm._read_release_stages(Client(), files, settings)
    assert calls == [("why", "1.2.3rc2"), ("why", "1.2.3rc3")]
    calls.clear()
    stamp += timedelta(minutes=11)
    sm._read_release_stages(Client(), files, settings)
    assert calls == [("why", version) for version in versions]
