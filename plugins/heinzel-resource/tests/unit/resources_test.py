"""Machine samples are bounded and shared, including concurrent callers and missing measurements."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import NamedTuple

import psutil
import pytest
from rich.console import Console

from heinzel_resource import Resources, ResourceService, render

pytestmark = pytest.mark.unit


class Machine:
    """A clock and processor counters a test moves by hand; `reads` counts the looks at the counters."""

    def __init__(self):
        self.now, self.busy, self.idle, self.reads = 10.0, 100.0, 900.0, 0

    def run(self, seconds, percent):
        """Let `seconds` pass with the processor `percent` busy."""
        self.now += seconds
        self.busy += seconds * percent / 100
        self.idle += seconds * (100 - percent) / 100

    def counters(self):
        self.reads += 1
        return Counters(self.busy, self.idle)


class Counters(NamedTuple):
    user: float
    idle: float


@pytest.fixture
def probe(monkeypatch):
    """A machine with an earlier reading from when the plugin was loaded, 12.5 percent busy since."""
    import heinzel_resource as resources

    machine = Machine()
    monkeypatch.setattr(resources.psutil, "cpu_times", machine.counters)
    monkeypatch.setattr(resources, "monotonic", lambda: machine.now)
    monkeypatch.setattr(resources, "_AT_LOAD", resources._cpu_reading())
    machine.run(2, 12.5)
    machine.reads = 0
    monkeypatch.setattr(resources, "gethostname", lambda: "workshop.local")
    monkeypatch.setattr(
        resources.psutil,
        "virtual_memory",
        lambda: SimpleNamespace(percent=40.0, total=16 * 1024**3, available=6 * 1024**3),
    )
    monkeypatch.setattr(resources, "disk_usage", lambda _: SimpleNamespace(total=500 * 1000**3, free=212 * 1000**3))
    monkeypatch.setattr(resources.psutil, "getloadavg", lambda: (3.0, 2.0, 1.0))
    monkeypatch.setattr(resources.psutil, "cpu_count", lambda: 10)
    monkeypatch.setattr(resources, "datetime", SimpleNamespace(now=lambda _: datetime(2026, 10, 25, tzinfo=UTC)))
    return machine


def test_concurrent_callers_share_one_sample(probe):
    service = ResourceService()
    with ThreadPoolExecutor(max_workers=8) as pool:
        samples = list(pool.map(lambda _: service.sample(), range(8)))
    assert all(sample is samples[0] for sample in samples)
    assert probe.reads == 1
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


def test_expired_cache_collects_again(probe):
    service = ResourceService()
    first = service.sample()
    probe.run(2, 50)
    assert service.sample() is not first
    assert probe.reads == 2


@pytest.mark.parametrize("cores_raise", [False, True])
def test_unavailable_measurements_are_not_zeros(probe, monkeypatch, cores_raise):
    def unavailable(*args, **kwargs):
        raise OSError

    monkeypatch.setattr("heinzel_resource.psutil.cpu_times", unavailable)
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
    broken = float("nan") if bad == 101 else bad  # any count of seconds above zero is a valid counter
    monkeypatch.setattr("heinzel_resource.psutil.cpu_times", lambda: Counters(broken, broken))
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


@pytest.fixture
def no_waiting(monkeypatch):
    """Any sleep, and psutil's own sampling, fails the test."""

    def refuse(*args, **kwargs):
        pytest.fail("a request waited for a sample")

    monkeypatch.setattr(time, "sleep", refuse)
    monkeypatch.setattr(psutil, "cpu_percent", refuse)


def test_no_request_waits_and_each_collection_reads_the_counters_once(probe, no_waiting):
    service = ResourceService()
    for _ in range(20):
        service.sample()  # within the second: the cached sample
    assert probe.reads == 1
    for expected in range(2, 12):
        probe.run(2, 30)
        service.sample()
        assert probe.reads == expected


def test_real_counters_answer_without_waiting(no_waiting):
    sample = ResourceService().sample()
    assert sample.cpu_percent is None or 0 <= sample.cpu_percent <= 100


def test_the_first_answer_without_an_earlier_reading_says_no_value_yet_and_never_zero(probe, monkeypatch):
    from heinzel_resource import NO_CPU_YET, machine, overview, sampling

    monkeypatch.setattr("heinzel_resource._AT_LOAD", None)
    service = ResourceService()
    first = service.sample()
    assert (first.cpu_percent, first.problems) == (None, [NO_CPU_YET])
    assert first.memory_percent == 40
    assert overview(first).value == "CPU no value yet"
    footer = machine(first)
    assert footer.meters[0].value is None
    assert "CPU: no value yet" in [line.text for line in footer.detail]
    assert (footer.tone, overview(first).tone, sampling(service)[0].status.value) == ("ok", "ok", "up")
    console = Console(record=True, width=100)
    console.print(render(first))
    assert "no value yet" in console.export_text()
    probe.run(2, 25)
    second = service.sample()
    assert (second.cpu_percent, second.problems) == (25.0, [])


@pytest.mark.parametrize("gap", [0.05, 91])
def test_a_reading_too_close_or_too_old_gives_no_value_instead_of_a_wrong_one(probe, monkeypatch, gap):
    from heinzel_resource import NO_CPU_YET, _cpu_reading

    monkeypatch.setattr("heinzel_resource._AT_LOAD", _cpu_reading())
    probe.run(gap, 100)
    service = ResourceService()
    assert service.sample().problems == [NO_CPU_YET]
    probe.run(60, 20)  # the Today card alone asks once a minute: since its previous reading
    assert service.sample().cpu_percent == pytest.approx(20.0, abs=0.1)


def test_the_figure_is_the_one_psutil_computes_from_the_same_counters(monkeypatch):
    from heinzel_resource import CpuReading, _busy_percent

    fields = type(psutil.cpu_times())
    old = fields(*range(100, 100 + len(fields._fields)))
    new = old._replace(user=old.user + 30, system=old.system + 11, idle=old.idle + 59)
    counters = iter([old, new])
    monkeypatch.setattr(psutil, "cpu_times", lambda: next(counters))
    monkeypatch.setattr(psutil, "time", SimpleNamespace(sleep=lambda _: None))
    ours = _busy_percent(CpuReading(0, old._asdict()), CpuReading(2, new._asdict()))
    assert ours == pytest.approx(41.0)
    assert psutil.cpu_percent(interval=0.1) == pytest.approx(ours, abs=0.1)


def test_a_counter_reset_is_unavailable_never_a_wrong_number_and_recovers(probe):
    service = ResourceService()
    service.sample()
    probe.busy = probe.idle = 0.0
    probe.now += 2
    reset = service.sample()
    assert (reset.cpu_percent, reset.problems) == (None, ["CPU usage is unavailable."])
    for _ in range(3):  # until the readings from before the reset have left the window
        probe.run(2, 30)
        sample = service.sample()
    assert (sample.cpu_percent, sample.problems) == (30.0, [])


def test_linux_guest_and_disk_wait_time_are_not_counted_as_work_twice():
    from heinzel_resource import CpuReading, _busy_percent

    old = CpuReading(0, dict.fromkeys(("user", "system", "idle", "iowait", "guest"), 100.0))
    new = CpuReading(2, {"user": 130.0, "system": 110.0, "idle": 140.0, "iowait": 120.0, "guest": 110.0})
    assert _busy_percent(old, new) == pytest.approx(40.0)  # 40 of 100: guest time is in user already
    assert _busy_percent(old, old) is None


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


def test_cpu_is_one_smoothed_figure_for_footer_card_and_health(probe):
    from heinzel_resource import machine, overview, sampling

    service = ResourceService()
    service.sample()
    for percent in (90, 10, 20):
        probe.run(2, percent)
        sample = service.sample()
    assert sample.cpu_percent == pytest.approx(40.0)  # the last 6 seconds, not the last 2
    footer = next(m.value for m in machine(sample).meters if m.label == "CPU")
    assert footer == sample.cpu_percent
    assert overview(sample).value == f"CPU {footer:.0f}%"
    assert sampling(service)[0].detail.endswith("available")  # same cached sample
    probe.run(4, 40)
    assert service.sample().cpu_percent == pytest.approx((2 * 20 + 4 * 40) / 6, abs=0.1)  # older readings aged out
