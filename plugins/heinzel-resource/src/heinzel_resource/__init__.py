"""Bounded local measurements of the machine running hz, viewed by every head."""

import inspect
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from math import isfinite
from pathlib import Path
from shutil import disk_usage
from socket import gethostname
from threading import Lock
from time import monotonic
from typing import Any

import psutil
from heinzel import Check, DetailLine, GraphicRow, GraphicWidget, Module, Status, StatusItem, StatusMeter, Tone
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from rich.table import Table

module = Module("resource", "Show this computer's CPU, memory, disk and load.")

SAMPLE_SECONDS = 0.1
CACHE_SECONDS = 1.0
# Every view reports CPU as the mean of the readings of this many seconds, never one 100 ms snapshot.
SMOOTHING_SECONDS = 5.0
PERCENT_WARNING = 75
PERCENT_BAD = 90
PERCENT_MAX = 100
# A disk is normally fuller than CPU or memory are busy, so it warns later.
DISK_WARNING = 85
DISK_BAD = 95


class Resources(BaseModel):
    """A machine sample; unavailable values remain null with an explanation."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    hostname: str = Field(description="Hostname of the machine running hz.")
    sampled_at: AwareDatetime = Field(description="When the measurements were collected, in UTC.")
    cpu_percent: float | None = Field(ge=0, le=100, description="Machine CPU usage, 0 to 100 percent.")
    memory_percent: float | None = Field(ge=0, le=100, description="Machine memory usage, 0 to 100 percent.")
    memory_used_bytes: int | None = Field(ge=0, description="Memory not available to new programs, in bytes.")
    memory_total_bytes: int | None = Field(ge=1, description="Installed memory in bytes.")
    disk_free_bytes: int | None = Field(ge=0, description="Free space on the disk holding the home folder, in bytes.")
    disk_total_bytes: int | None = Field(ge=1, description="Size of the disk holding the home folder, in bytes.")
    load_1m: float | None = Field(ge=0, description="One-minute load average; unavailable on unsupported platforms.")
    logical_cores: int | None = Field(ge=1, description="Detected logical core count; null when unavailable.")
    problems: list[str] = Field(description="Why any measurement could not be read.")


class ResourceService:
    """One cached sampler, serialized across callers without a permanent worker."""

    def __init__(self) -> None:
        """No sampling until an operation asks for it."""
        self._lock = Lock()
        self._sample: Resources | None = None
        self._expires = 0.0
        self._cpu_readings: deque[tuple[float, float]] = deque()

    def sample(self) -> Resources:
        """Collect at most once a second; CPU measurement waits for a 100 ms interval."""
        with self._lock:
            if self._sample is not None and monotonic() < self._expires:
                return self._sample
            problems: list[str] = []
            # A positive interval takes its own before/after readings, even on a new request thread.
            cpu = _read(lambda: psutil.cpu_percent(interval=SAMPLE_SECONDS), "CPU usage", problems, maximum=100)
            cpu = self._smoothed(cpu)
            memory, memory_used, memory_total = _memory(problems)
            disk_free, disk_total = _disk(problems)
            load = _read(lambda: psutil.getloadavg()[0], "Load average", problems)
            cores = _read(lambda: psutil.cpu_count() or 0, "Core count", problems, minimum=1)
            self._sample = Resources(
                hostname=gethostname(),
                sampled_at=datetime.now(UTC),
                cpu_percent=cpu,
                memory_percent=memory,
                memory_used_bytes=memory_used,
                memory_total_bytes=memory_total,
                disk_free_bytes=disk_free,
                disk_total_bytes=disk_total,
                load_1m=load,
                logical_cores=int(cores) if cores is not None else None,
                problems=problems,
            )
            self._expires = monotonic() + CACHE_SECONDS
            return self._sample

    def _smoothed(self, cpu: float | None) -> float | None:
        """Mean of the valid readings in the last SMOOTHING_SECONDS; the one CPU figure of every view."""
        now = monotonic()
        while self._cpu_readings and now - self._cpu_readings[0][0] > SMOOTHING_SECONDS:
            self._cpu_readings.popleft()
        if cpu is None:
            return None
        self._cpu_readings.append((now, cpu))
        return sum(value for _, value in self._cpu_readings) / len(self._cpu_readings)


def _read(
    probe: Callable[[], float],
    name: str,
    problems: list[str],
    *,
    minimum: float = 0,
    maximum: float | None = None,
) -> float | None:
    """Keep one broken or unsupported native metric from hiding the remaining machine measurements."""
    try:
        value = probe()
    except (OSError, psutil.Error, NotImplementedError):
        value = None
    if value is not None and isfinite(value) and value >= minimum and (maximum is None or value <= maximum):
        return value
    problems.append(f"{name} is unavailable.")
    return None


def _memory(problems: list[str]) -> tuple[float | None, int | None, int | None]:
    """Percent, used and total from one reading; used is what is not available, so it agrees with the percent."""
    try:
        reading = psutil.virtual_memory()
    except (OSError, psutil.Error, NotImplementedError):
        reading = None
    percent = None
    if reading is not None and isfinite(reading.percent) and 0 <= reading.percent <= PERCENT_MAX:
        percent = reading.percent
    else:
        problems.append("Memory usage is unavailable.")
    if reading is not None and reading.total > 0 and 0 <= reading.available <= reading.total:
        return percent, reading.total - reading.available, reading.total
    problems.append("Memory size is unavailable.")
    return percent, None, None


def _disk(problems: list[str]) -> tuple[int | None, int | None]:
    """Free and total bytes of the disk holding the home folder, from one system call."""
    try:
        usage = disk_usage(Path.home())
    except (OSError, RuntimeError):  # RuntimeError: no home folder can be determined
        usage = None
    if usage is not None and usage.total > 0 and 0 <= usage.free <= usage.total:
        return usage.free, usage.total
    problems.append("Disk space is unavailable.")
    return None, None


module.service(ResourceService)


def _size(value: int, base: int) -> str:
    """Bytes in GB or TB: base 1024 for memory and 1000 for disks, as the machine's own tools count them."""
    gigabytes = value / base**3
    if gigabytes >= base:
        return f"{gigabytes / base:.1f} TB"
    return f"{gigabytes:.1f}".removesuffix(".0") + " GB" if gigabytes < 10 else f"{gigabytes:.0f} GB"  # noqa: PLR2004


def _of(part: int | None, total: int | None, base: int) -> str:
    return "Unavailable" if part is None or total is None else f"{_size(part, base)} of {_size(total, base)}"


def render(sample: Resources) -> Table:
    """The same measurements and detected capacity in a small table."""
    table = Table("Resource", "Usage")
    table.add_row("Hostname", sample.hostname)
    table.add_row("CPU", f"{sample.cpu_percent:g}%" if sample.cpu_percent is not None else "Unavailable")
    table.add_row("Memory", f"{sample.memory_percent:g}%" if sample.memory_percent is not None else "Unavailable")
    table.add_row("Memory used", _of(sample.memory_used_bytes, sample.memory_total_bytes, 1024))
    table.add_row("Disk free", _of(sample.disk_free_bytes, sample.disk_total_bytes, 1000))
    table.add_row("Load (1 min)", f"{sample.load_1m:g}" if sample.load_1m is not None else "Unavailable")
    table.add_row("Logical cores", str(sample.logical_cores) if sample.logical_cores is not None else "Unavailable")
    for problem in sample.problems:
        table.add_row("Note", problem)
    return table


@module.operation(render=render, audience="everyday")
def resource(service: ResourceService) -> Resources:
    """Show machine CPU/memory usage, free disk space, one-minute load and logical cores; sample once a second."""
    return service.sample()


__all__ = ["Resources", "module"]


def _tone(value: float | None, warn: float = PERCENT_WARNING, bad: float = PERCENT_BAD) -> Tone:
    return "neutral" if value is None else "bad" if value >= bad else "warn" if value >= warn else "ok"


def _percent(value: float | None) -> str:
    return "Unavailable" if value is None else f"{value:.0f}%"


def _disk_percent(sample: Resources) -> float | None:
    if sample.disk_free_bytes is None or sample.disk_total_bytes is None:
        return None
    return (sample.disk_total_bytes - sample.disk_free_bytes) / sample.disk_total_bytes * 100


def _load_tone(sample: Resources) -> Tone:
    if sample.load_1m is None or not sample.logical_cores:
        return "neutral"
    return (
        "bad"
        if sample.load_1m > 2 * sample.logical_cores
        else "warn"
        if sample.load_1m > sample.logical_cores
        else "ok"
    )


def _tones(sample: Resources) -> tuple[Tone, Tone, Tone, Tone]:
    """CPU, memory, disk and load."""
    return (
        _tone(sample.cpu_percent),
        _tone(sample.memory_percent),
        _tone(_disk_percent(sample), DISK_WARNING, DISK_BAD),
        _load_tone(sample),
    )


def _worst(sample: Resources) -> Tone:
    """The worst of the four; a missing measurement is at least a warning."""
    tones = _tones(sample)
    return "bad" if "bad" in tones else "warn" if "warn" in tones or sample.problems else "ok"


def _load(sample: Resources) -> str:
    return f"{sample.load_1m:.2f}" if sample.load_1m is not None else "Unavailable"


@module.status(source="resource", name="machine", refresh="2s", order=600, slots={"footer": True, "sidebar": False})
def machine(sample: Resources) -> StatusItem:
    load_percent = (
        min(100.0, sample.load_1m / (2 * sample.logical_cores) * 100)
        if sample.load_1m is not None and sample.logical_cores
        else None
    )
    cpu_tone, memory_tone, disk_tone, load_tone = _tones(sample)
    return StatusItem(
        text="Computer resources",
        tone=_worst(sample),
        meters=[
            StatusMeter(label="CPU", value=sample.cpu_percent, tone=cpu_tone),
            StatusMeter(label="Memory", value=sample.memory_percent, tone=memory_tone),
            StatusMeter(label="Disk", value=_disk_percent(sample), tone=disk_tone),
            StatusMeter(label="Load (scaled)", value=load_percent, tone=load_tone),
        ],
        detail=[
            DetailLine(text=f"Host: {sample.hostname}"[:80]),
            DetailLine(text=f"CPU: {_percent(sample.cpu_percent)}"),
            DetailLine(text=f"Memory: {_percent(sample.memory_percent)}"),
            DetailLine(text=f"Disk free: {_of(sample.disk_free_bytes, sample.disk_total_bytes, 1000)}"),
            DetailLine(text=f"Load (1 min): {_load(sample)}; {sample.logical_cores or '?'} logical cores"),
            *[DetailLine(text=problem[:80], tone="warn") for problem in sample.problems],
        ],
    )


def _size_row(label: str, part: int | None, total: int | None, base: int, tone: Tone) -> GraphicRow:
    if part is None or total is None:
        return GraphicRow(label=label, value="Unavailable")
    return GraphicRow(label=label, value=_size(part, base), detail=f"of {_size(total, base)}", tone=tone)


DOCTOR = "/doctor"
"""The Doctor: every health check, with what keeps this computer busy; the Today card opens it (its detail page)."""


def _detail_options() -> dict[str, Any]:
    """The Doctor as the widget's detail page (`detail`); a core before 0.9.78 shows no Open button."""
    return {"detail": DOCTOR} if "detail" in inspect.signature(Module.widget).parameters else {}


@module.widget(source="resource", name="machine", refresh="1m", order=600, **_detail_options())
def overview(sample: Resources) -> GraphicWidget:
    """One Today card: CPU large over the machine's name, then memory, disk and load side by side."""
    _, memory_tone, disk_tone, load_tone = _tones(sample)
    cores = sample.logical_cores
    return GraphicWidget(
        label="Computer resources",
        value=f"CPU {_percent(sample.cpu_percent)}",
        caption=sample.hostname[:80] or None,
        detail=" ".join(sample.problems)[:160] or None,
        rows=[
            _size_row("Memory used", sample.memory_used_bytes, sample.memory_total_bytes, 1024, memory_tone),
            _size_row("Disk free", sample.disk_free_bytes, sample.disk_total_bytes, 1000, disk_tone),
            GraphicRow(
                label="Load (1 min)",
                value=_load(sample),
                detail=f"{cores} core{'s' if cores != 1 else ''}" if cores else "Cores unknown",
                tone=load_tone,
            ),
        ],
        tone=_worst(sample),
    )


@module.health
def sampling(service: ResourceService) -> list[Check]:
    sample = service.sample()
    return [
        Check(
            name="machine resources",
            status=Status.DEGRADED if sample.problems else Status.UP,
            detail=f"{sample.hostname}: " + ("; ".join(sample.problems) or "CPU, memory, disk and load available"),
        )
    ]
