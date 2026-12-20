"""Machine samples are bounded and shared, including concurrent callers and missing measurements."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier, local
from types import SimpleNamespace

import psutil
import pytest
from rich.console import Console

from heinzel_resource import Resources, ResourceService, render

pytestmark = pytest.mark.unit
CPU_PERCENT = psutil.cpu_percent


@pytest.fixture
def probe(monkeypatch):
    import heinzel_resource as resources

    monkeypatch.setattr(resources, "gethostname", lambda: "workshop.local")
    calls = []
    monkeypatch.setattr(resources.psutil, "cpu_percent", lambda *, interval: calls.append(interval) or 12.5)
    monkeypatch.setattr(
        resources.psutil,
        "virtual_memory",
        lambda: SimpleNamespace(percent=40.0, total=16 * 1024**3, available=6 * 1024**3),
    )
    monkeypatch.setattr(resources, "disk_usage", lambda _: SimpleNamespace(total=500 * 1000**3, free=212 * 1000**3))
    monkeypatch.setattr(resources.psutil, "getloadavg", lambda: (3.0, 2.0, 1.0))
    monkeypatch.setattr(resources.psutil, "cpu_count", lambda: 10)
    monkeypatch.setattr(resources, "monotonic", lambda: 10.0)
    monkeypatch.setattr(resources, "datetime", SimpleNamespace(now=lambda _: datetime(2026, 10, 25, tzinfo=UTC)))
    return calls


def test_concurrent_callers_share_one_sample(probe):
    service = ResourceService()
    with ThreadPoolExecutor(max_workers=8) as pool:
        samples = list(pool.map(lambda _: service.sample(), range(8)))
    assert all(sample is samples[0] for sample in samples)
    assert probe == [0.1]
    sample = samples[0]
    assert (sample.cpu_percent, sample.memory_percent, sample.load_1m, sample.logical_cores) == (12.5, 40, 3, 10)
    assert sample.sampled_at.utcoffset().total_seconds() == 0
    assert sample.hostname == "workshop.local"
    assert sample.problems == []
    console = Console(record=True)
    console.print(render(sample))
    output = console.export_text()
    assert "workshop.local" in output
    assert "CPU" in output


def test_expired_cache_collects_again(probe, monkeypatch):
    monkeypatch.setattr("heinzel_resource.monotonic", lambda: 10.0)
    service = ResourceService()
    first = service.sample()
    monkeypatch.setattr("heinzel_resource.monotonic", lambda: 12.0)
    assert service.sample() is not first
    assert probe == [0.1, 0.1]


@pytest.mark.parametrize("cores_raise", [False, True])
def test_unavailable_measurements_are_not_zeros(probe, monkeypatch, cores_raise):
    def unavailable(*args, **kwargs):
        raise OSError

    monkeypatch.setattr("heinzel_resource.psutil.cpu_percent", unavailable)
    monkeypatch.setattr("heinzel_resource.psutil.virtual_memory", unavailable)
    monkeypatch.setattr("heinzel_resource.psutil.getloadavg", unavailable)
    monkeypatch.setattr("heinzel_resource.psutil.cpu_count", unavailable if cores_raise else lambda: None)
    monkeypatch.setattr("heinzel_resource.disk_usage", unavailable)
    sample = ResourceService().sample()
    assert (sample.cpu_percent, sample.memory_percent, sample.load_1m, sample.logical_cores) == (None, None, None, None)
    assert (sample.memory_used_bytes, sample.memory_total_bytes) == (None, None)
    assert (sample.disk_free_bytes, sample.disk_total_bytes) == (None, None)
    assert len(sample.problems) == 6
    assert sample.model_dump(mode="json")["cpu_percent"] is None
    console = Console(record=True)
    console.print(render(sample))
    assert "Unavailable" in console.export_text()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0, 101.0])
def test_invalid_percentages_are_unavailable_without_losing_other_metrics(probe, monkeypatch, bad):
    monkeypatch.setattr("heinzel_resource.psutil.cpu_percent", lambda **_: bad)
    monkeypatch.setattr(
        "heinzel_resource.psutil.virtual_memory", lambda: SimpleNamespace(percent=bad, total=8, available=2)
    )
    sample = ResourceService().sample()
    assert sample.cpu_percent is sample.memory_percent is None
    assert (sample.load_1m, sample.logical_cores) == (3.0, 10)
    assert sample.problems == ["CPU usage is unavailable.", "Memory usage is unavailable."]
    assert "NaN" not in sample.model_dump_json()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0])
def test_invalid_load_and_zero_cores_are_unavailable(probe, monkeypatch, bad):
    monkeypatch.setattr("heinzel_resource.psutil.getloadavg", lambda: (bad, 0, 0))
    monkeypatch.setattr("heinzel_resource.psutil.cpu_count", lambda: 0)
    sample = ResourceService().sample()
    assert sample.load_1m is sample.logical_cores is None
    assert sample.problems == ["Load average is unavailable.", "Core count is unavailable."]


def test_actual_psutil_first_sample_uses_two_readings_on_each_request_thread(probe, monkeypatch):
    times = CPU_PERCENT.__globals__["_ntp"].scputimes
    state = local()
    ready = Barrier(2)
    waits = []

    def cpu_times():
        count = getattr(state, "calls", 0)
        state.calls = count + 1
        if count == 0:
            ready.wait(timeout=2)
        values = dict.fromkeys(times._fields, 0)
        return times(**{**values, "user": 10 * count, "idle": 100 + 10 * count})

    monkeypatch.setattr(psutil, "cpu_percent", CPU_PERCENT)
    monkeypatch.setattr(psutil, "_last_cpu_times", {})
    monkeypatch.setattr(psutil, "cpu_times", cpu_times)
    monkeypatch.setattr(psutil, "time", SimpleNamespace(sleep=waits.append))
    with ThreadPoolExecutor(max_workers=2) as pool:
        samples = list(pool.map(lambda _: ResourceService().sample(), range(2)))
    assert [sample.cpu_percent for sample in samples] == [50.0, 50.0]
    assert waits == [0.1, 0.1]


def test_resource_model_rejects_nonfinite_json_values():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Resources(
            hostname="workshop.local",
            sampled_at=datetime(2026, 10, 25, tzinfo=UTC),
            cpu_percent=float("nan"),
            memory_percent=1,
            memory_used_bytes=1,
            memory_total_bytes=2,
            disk_free_bytes=1,
            disk_total_bytes=2,
            load_1m=1,
            logical_cores=1,
            problems=[],
        )


@pytest.mark.parametrize(
    ("cpu", "load", "tone", "load_tone"), [(20, 3, "ok", "ok"), (80, 11, "warn", "warn"), (95, 21, "bad", "bad")]
)
def test_visualizer_keeps_percentages_and_load_capacity_distinct(probe, cpu, load, tone, load_tone):
    from heinzel_resource import machine, overview, sampling

    sample = ResourceService().sample().model_copy(update={"cpu_percent": cpu, "load_1m": load})
    status = machine(sample)
    assert status.tone == tone
    assert [meter.label for meter in status.meters] == ["CPU", "Memory", "Disk", "Load (scaled)"]
    assert [meter.value for meter in status.meters] == pytest.approx([cpu, 40, 57.6, min(100, load * 5)])
    assert status.meters[3].tone == load_tone
    assert "workshop.local" in status.detail[0].text
    assert len(status.detail) == 5  # five facts, no explanatory tail
    assert not any("queued work" in line.text or "twice the" in line.text for line in status.detail)
    card = overview(sample)
    assert (card.value, card.caption, card.detail, card.tone) == (f"CPU {cpu}%", "workshop.local", None, tone)
    assert [(row.label, row.value, row.detail) for row in card.rows] == [
        ("Memory used", "10 GB", "of 16 GB"),
        ("Disk free", "212 GB", "of 500 GB"),
        ("Load (1 min)", f"{load:.2f}", "10 cores"),
    ]
    assert sampling(ResourceService())[0].status.value == "up"


def test_partial_resources_keep_unavailable_meters_and_health_explanations(probe):
    from heinzel_resource import machine, overview, sampling

    service = ResourceService()
    partial = service.sample().model_copy(
        update={"cpu_percent": None, "load_1m": None, "logical_cores": None, "problems": ["CPU usage is unavailable."]}
    )
    service._sample = partial
    assert machine(partial).meters[0].value is None
    assert machine(partial).meters[3].tone == "neutral"
    assert machine(partial).tone == "warn"
    assert overview(partial).value == "CPU Unavailable"
    assert sampling(service)[0].status.value == "degraded"


@pytest.mark.parametrize(
    ("update", "tone"),
    [
        ({}, "ok"),
        ({"memory_percent": 92.0}, "bad"),
        ({"disk_free_bytes": 50}, "warn"),
        ({"disk_free_bytes": 5}, "bad"),
        ({"load_1m": 11.0}, "warn"),
    ],
)
def test_card_and_footer_take_the_worst_tone(probe, update, tone):
    from heinzel_resource import machine, overview

    sample = ResourceService().sample().model_copy(update={"cpu_percent": 10.0, "disk_total_bytes": 400, **update})
    sample = sample.model_copy(update={"disk_free_bytes": update.get("disk_free_bytes", 300)})
    assert overview(sample).tone == machine(sample).tone == tone


def test_card_says_what_is_missing(probe, monkeypatch):
    from heinzel_resource import machine, overview

    def unavailable(*args):
        raise OSError

    monkeypatch.setattr("heinzel_resource.disk_usage", unavailable)
    monkeypatch.setattr("heinzel_resource.psutil.cpu_count", lambda: None)
    sample = ResourceService().sample()
    card = overview(sample)
    assert (card.rows[1].value, card.rows[1].detail, card.rows[1].tone) == ("Unavailable", None, "neutral")
    assert card.rows[2].detail == "Cores unknown"
    assert card.detail == "Disk space is unavailable. Core count is unavailable."
    assert card.tone == "warn"
    assert "Disk free: Unavailable" in [line.text for line in machine(sample).detail]


@pytest.mark.parametrize(("total", "available"), [(0, 0), (8, 9), (8, -1)])
def test_inconsistent_memory_and_disk_sizes_are_unavailable(probe, monkeypatch, total, available):
    monkeypatch.setattr(
        "heinzel_resource.psutil.virtual_memory",
        lambda: SimpleNamespace(percent=40.0, total=total, available=available),
    )
    monkeypatch.setattr("heinzel_resource.disk_usage", lambda _: SimpleNamespace(total=total, free=available))
    sample = ResourceService().sample()
    assert sample.memory_percent == 40
    assert sample.memory_used_bytes is sample.memory_total_bytes is None
    assert sample.disk_free_bytes is sample.disk_total_bytes is None
    assert sample.problems == ["Memory size is unavailable.", "Disk space is unavailable."]


def test_large_disks_read_in_terabytes_and_the_table_shows_both_sizes(probe, monkeypatch):
    monkeypatch.setattr(
        "heinzel_resource.disk_usage", lambda _: SimpleNamespace(total=4 * 1000**4, free=1500 * 1000**3)
    )
    console = Console(record=True, width=100)
    console.print(render(ResourceService().sample()))
    output = console.export_text()
    assert "1.5 TB of 4.0 TB" in output
    assert "10 GB of 16 GB" in output


def test_cpu_is_one_smoothed_reading_for_footer_card_and_health(probe, monkeypatch):
    from heinzel_resource import SMOOTHING_SECONDS, machine, overview, sampling

    clock = [10.0]
    readings = iter([90.0, 10.0, 20.0, 40.0])
    monkeypatch.setattr("heinzel_resource.monotonic", lambda: clock[0])
    monkeypatch.setattr("heinzel_resource.psutil.cpu_percent", lambda *, interval: next(readings))
    service = ResourceService()
    for tick in range(3):
        clock[0] = 10.0 + 2 * tick
        sample = service.sample()
    assert sample.cpu_percent == pytest.approx(40.0)  # mean of 90, 10, 20, not the last snapshot
    footer = next(m.value for m in machine(sample).meters if m.label == "CPU")
    card = overview(sample).value
    assert footer == sample.cpu_percent
    assert card == f"CPU {sample.cpu_percent:.0f}%"
    assert sampling(service)[0].detail.endswith("available")  # same cached sample
    clock[0] = 10.0 + SMOOTHING_SECONDS + 2.5  # old readings age out of the window
    assert service.sample().cpu_percent == pytest.approx(30.0)  # only 20 and 40 remain
