"""The Performance page: how fast hz is on each host and what its services use, from `sm status --performance`.

sm records one sample per host every half hour. This module only reads and arranges them: one line per host and metric
over three ranges, where a version changed, the current value, and the change against the previous version. Nothing is
filled in: a figure sm could not read and a host that was off are gaps, and fewer than `ENOUGH` samples say so instead
of drawing a line. Samples taken while a host was busy are marked, and left out of a comparison.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import groupby
from statistics import median
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from heinzel_sm._facts import MINUTE, Reading, dict_of, int_of, list_of, time_of
from heinzel_sm._flow_page import one_line
from heinzel_sm._models import READ_AT, Problem, Source, Tone, Verdict, plugin_version

ARGS = ("status", "--performance")
COMMAND = "sm status --performance"
ENOUGH = 3
"""The fewest samples a line, a median or a comparison rests on."""
NOTABLE = 10.0
"""A change of at least this many percent is coloured; less is noise."""
TOGETHER = timedelta(hours=3)
"""Hosts that took the same version this close together share one marker."""
STEP = 30
"""Minutes between two samples when sm does not say."""

NO_SIGN_IN = (
    "20 requests that hz refuses because they carry no sign-in. "
    "It times the web service up to its sign-in check, not a real operation."
)
type Unit = Literal["ms", "MB", "%"]
METRICS: tuple[tuple[str, str, Unit, str], ...] = (
    ("cli_start_ms", "Command start", "ms", "Time of `hz --version`, the faster of two runs."),
    ("cli_start_cpu_ms", "Command start, CPU time", "ms", "CPU time of the same command: it changes less with load."),
    ("cli_op_ms", "One operation", "ms", "Time of `hz system daemon status`, the faster of two runs."),
    ("api_p50_ms", "API reply, no sign-in (median)", "ms", NO_SIGN_IN),
    ("api_p95_ms", "API reply, no sign-in (p95)", "ms", f"{NO_SIGN_IN} This is the slowest but one."),
    ("web_rss_mb", "Memory, web service", "MB", "Resident memory of the web process."),
    ("daemon_rss_mb", "Memory, daemon", "MB", "Resident memory of the daemon process, without the jobs it starts."),
    ("web_cpu_pct", "CPU, web service", "%", "Mean since the previous sample; 100 % is one core."),
    ("daemon_cpu_pct", "CPU, daemon", "%", "Mean since the previous sample, without its jobs; 100 % is one core."),
)
RANGES: tuple[tuple[str, int, int], ...] = (("24 h", 24, 0), ("7 d", 7 * 24, 2), ("30 d", 30 * 24, 8))
"""(label, hours shown, hours per point): 0 draws every sample, else each point is a median."""


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PerformancePoint(_Data):
    """One point of a line. `value` null is a gap: the line breaks there."""

    at: AwareDatetime
    value: float | None = None
    high_load: bool = Field(default=False, description="Taken while the host was busy: read it with care.")


class PerformanceLine(_Data):
    """One host's line in one range."""

    host: str
    samples: int = Field(description="Samples with a value in this range.")
    points: list[PerformancePoint] = Field(
        default_factory=list[PerformancePoint], description="Empty with fewer than 3 samples: not enough data."
    )


class PerformanceRange(_Data):
    """One chart: a metric over one range, one line per host."""

    label: str
    hours: int = Field(description="How far the chart reaches back from `until`.")
    lines: list[PerformanceLine]


class PerformanceNow(_Data):
    """The newest reading of one host for one metric, and its change against the previous version."""

    host: str
    value: float | None = None
    text: str = Field(description="The value with its unit, or that there is none.")
    note: str = Field(default="", description="Why there is no value, or that the host was busy.")
    change_percent: float | None = Field(
        default=None,
        description="This version's median against the previous version's; null: not enough data.",
    )
    change: str = Field(default="", description="The change in words, with the previous version.")
    tone: Tone = "neutral"


class PerformanceMetric(_Data):
    """One figure on every host."""

    key: str
    label: str
    unit: Unit
    definition: str
    now: list[PerformanceNow]
    ranges: list[PerformanceRange]


class PerformanceRelease(_Data):
    """A version that appeared on one or more hosts: a marker in every chart."""

    version: str
    at: AwareDatetime = Field(description="The first sample that ran it.")
    hosts: list[str]


class HostUpdates(_Data):
    """Whether hz on a host updates itself, as that hz said it."""

    itself: bool | None = Field(default=None, description="None: not known.")
    why: str = Field(default="", description="In hz's words why it does not, or why nobody knows.")
    since: AwareDatetime | None = Field(default=None, description="The first sample that said so.")
    changed: bool = Field(default=False, description="Whether one before said the opposite; else maybe for longer.")


class PerformanceHost(_Data):
    """A host, what it runs and when it was measured last."""

    host: str
    version: str = ""
    channel: str = ""
    sampled_at: AwareDatetime | None = None
    note: str = Field(default="", description="Why it is not measured now, when it is not.")
    updates: HostUpdates = Field(default_factory=HostUpdates)


class Performance(_Data):
    """The Performance page as data: response times, memory and CPU of hz per host, over time."""

    verdict: Verdict
    problem: Problem | None = None
    hosts: list[PerformanceHost] = Field(default_factory=list[PerformanceHost])
    metrics: list[PerformanceMetric] = Field(default_factory=list[PerformanceMetric])
    releases: list[PerformanceRelease] = Field(default_factory=list[PerformanceRelease])
    until: AwareDatetime | None = Field(default=None, description="The right edge of every chart.")
    sources: list[Source] = Field(default_factory=list[Source])
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    plugin_version: str = Field(default_factory=plugin_version, description="This plugin's version, for the header.")


class _Sample:
    """One row of sm's answer that names a time and a host."""

    def __init__(self, row: dict[str, Any], at: datetime) -> None:
        self.at = at
        self.host = str(row.get("host"))
        self.version = str(row.get("hz_version") or "")
        self.channel = str(row.get("channel") or "")
        self.high_load = row.get("high_load") is True
        self.missing = dict_of(row.get("missing"))
        self._row = row

    def value(self, key: str) -> float | None:
        found = self._row.get(key)
        return float(found) if isinstance(found, int | float) and not isinstance(found, bool) else None


def shown(value: float, unit: Unit) -> str:
    """A value with its unit, in as many digits as it can bear: `3.34 s`, `2.1 ms`, `112 MB`, `0.65 %`."""
    if unit == "ms" and value >= 1000:  # noqa: PLR2004 - a second
        return f"{value / 1000:.2f} s"
    digits = 0 if value >= 100 else 1 if value >= 10 or unit == "ms" else 2  # noqa: PLR2004
    return f"{value:.{digits}f} {unit}"


def title(host: str) -> str:
    return host[:1].upper() + host[1:]


def _samples(data: dict[str, Any]) -> list[_Sample]:
    rows = [(time_of(row.get("time")), row) for row in map(dict_of, list_of(data.get("samples")))]
    found = [_Sample(row, at) for at, row in rows if at is not None and row.get("host")]
    return sorted(found, key=lambda sample: sample.at)


def _middle(samples: Sequence[_Sample], key: str) -> tuple[float | None, bool]:
    """The median, of the samples without high load when there are any, and whether it rests on busy ones."""
    calm = [v for s in samples if not s.high_load and (v := s.value(key)) is not None]
    busy = [v for s in samples if s.high_load and (v := s.value(key)) is not None]
    values = calm or busy
    return (median(values) if values else None), bool(busy and not calm)


def _points(samples: Sequence[_Sample], key: str, hours: int, step: int) -> list[PerformancePoint]:
    """The points of one line; a null point stands wherever the next one is too far away to be connected."""
    if hours:
        width = hours * 3600
        buckets = [(k, list(g)) for k, g in groupby(samples, key=lambda s: int(s.at.timestamp() // width))]
        found = [
            (datetime.fromtimestamp((k + 0.5) * width, UTC), *_middle(group, key))
            for k, group in buckets  # the last bucket is still filling: its point must not lie in the future
        ]
        found = [(min(at, samples[-1].at), value, busy) for at, value, busy in found]
        reach = timedelta(hours=hours * 1.5)
    else:
        found = [(s.at, s.value(key), s.high_load) for s in samples]
        reach = timedelta(minutes=step * 2.5)
    points: list[PerformancePoint] = []
    for at, value, busy in found:
        if points and at - points[-1].at > reach:
            points.append(PerformancePoint(at=points[-1].at + (at - points[-1].at) / 2))
        points.append(PerformancePoint(at=at, value=value, high_load=busy and value is not None))
    return points


def _range(
    samples: dict[str, list[_Sample]], key: str, until: datetime, step: int, span: tuple[str, int, int]
) -> PerformanceRange:
    label, hours, width = span
    lines: list[PerformanceLine] = []
    for host, own in samples.items():
        window = [s for s in own if until - timedelta(hours=hours) <= s.at <= until]
        count = sum(s.value(key) is not None for s in window)
        points = _points(window, key, width, step) if count >= ENOUGH else []
        lines.append(PerformanceLine(host=host, samples=count, points=points))
    return PerformanceRange(label=label, hours=hours, lines=lines)


def _runs(samples: Sequence[_Sample]) -> list[tuple[str, list[_Sample]]]:
    """The versions a host ran, in order, each with its samples; a sample without a version belongs to none."""
    return [(v, list(group)) for v, group in groupby((s for s in samples if s.version), key=lambda s: s.version)]


def _change(samples: Sequence[_Sample], key: str) -> tuple[float | None, str, Tone]:
    """This version's median against the previous version's; samples at high load are left out on both sides."""
    runs = _runs(samples)
    if len(runs) < 2:  # noqa: PLR2004 - this version and the one before
        return None, "no previous version sampled", "neutral"
    (previous, before), (_, after) = runs[-2], runs[-1]
    old, new = ([v for s in part if not s.high_load and (v := s.value(key)) is not None] for part in (before, after))
    if min(len(old), len(new)) < ENOUGH:
        return None, f"not enough data to compare with {previous}", "neutral"
    base = median(old)
    if base <= 0:
        return None, f"{previous} measured 0: no percentage", "neutral"
    percent = (median(new) - base) / base * 100
    tone: Tone = "warn" if percent >= NOTABLE else "ok" if percent <= -NOTABLE else "neutral"
    if not round(percent):
        return round(percent, 1), f"unchanged against {previous}", tone
    sign = "+" if percent > 0 else "\u2212"
    return round(percent, 1), f"{sign}{abs(percent):.0f} % against {previous}", tone


def _now(host: str, samples: Sequence[_Sample], metric: tuple[str, Unit], late: str) -> PerformanceNow:
    key, unit = metric
    percent, change, tone = _change(samples, key)
    newest = samples[-1] if samples else None
    if newest is None or late:
        return PerformanceNow(host=host, text="no current value", note=late or "no sample yet", change=change)
    value = newest.value(key)
    if value is None:
        reason = str(newest.missing.get(key) or "sm gave no reason")
        return PerformanceNow(host=host, text="not read", note=reason, change_percent=percent, change=change, tone=tone)
    note = "measured at high load" if newest.high_load else ""
    return PerformanceNow(
        host=host, value=value, text=shown(value, unit), note=note, change_percent=percent, change=change, tone=tone
    )


def _releases(samples: dict[str, list[_Sample]]) -> list[PerformanceRelease]:
    """Every change of version on a host; hosts that changed to the same one within `TOGETHER` share a marker.

    A history's first version is no change, and a host that follows days later gets its own marker.
    """
    changes = sorted((group[0].at, version, host) for host, own in samples.items() for version, group in _runs(own)[1:])
    found: list[PerformanceRelease] = []
    for at, version, host in changes:
        for i, known in enumerate(found):
            if known.version == version and at - known.at <= TOGETHER and host not in known.hosts:
                found[i] = known.model_copy(update={"hosts": [*known.hosts, host]})
                break
        else:
            found.append(PerformanceRelease(version=version, at=at, hosts=[host]))
    return found


def _late(newest: _Sample | None, error: str, until: datetime, step: int) -> str:
    """Why a host has no current value; empty when its newest sample is recent."""
    if newest is not None and until - newest.at <= timedelta(minutes=step * 2.5):
        return ""
    since = (
        f"last sample {newest.at:%b} {newest.at.day} {newest.at:%H:%M} UTC" if newest is not None else "no sample yet"
    )
    return f"{since}: {error}" if error else since


def _verdict(metrics: Sequence[PerformanceMetric], late: dict[str, str]) -> Verdict:
    slower = [f"{m.label} on {n.host} {n.change}" for m in metrics for n in m.now if n.tone == "warn"]
    compared = any(n.change_percent is not None for m in metrics for n in m.now)
    details = [f"{host}: {why}" for host, why in late.items() if why]
    if slower:
        count = f"{len(slower)} figures are" if len(slower) > 1 else "1 figure is"
        sentence = f"{count} at least {NOTABLE:.0f} % higher than on the previous version."
        return Verdict(tone="warn", sentence=sentence, details=[*slower[:3], *details])
    if not compared:
        return Verdict(tone="neutral", sentence="Not enough data yet to compare two versions.", details=details)
    sentence = f"No figure is {NOTABLE:.0f} % or more higher than on the previous version."
    return Verdict(tone="warn" if details else "ok", sentence=sentence, details=details)


def _updates(row: dict[str, Any]) -> HostUpdates:
    """What hz on that host said of its own updates; anything but a plain yes or no is not known."""
    if "updates" not in row:
        return HostUpdates(why="this sm is too old to ask")
    said, why = row["updates"], one_line(str(row.get("updates_why") or "")).replace("`", "")
    if not isinstance(said, bool):
        return HostUpdates(why=why)
    return HostUpdates(
        itself=said, why=why, since=time_of(row.get("updates_since")), changed=row.get("updates_changed") is True
    )


def _without(reading: Reading, problem: Problem | None, sentence: str) -> Performance:
    return Performance(
        verdict=Verdict(tone="warn", sentence=sentence),
        problem=problem,
        sources=[reading.source],
        read_at=reading.source.read_at,
    )


def build(reading: Reading) -> Performance:
    """The page from one answer of sm; an sm without performance samples is said plainly, with what to do."""
    problem = reading.answer.problem
    if problem is not None and problem.kind == "outdated":
        said = "The installed sm does not record performance yet, so there is no trend to show."
        return _without(reading, problem, said)
    if problem is not None or reading.answer.data is None:
        return _without(reading, problem, problem.message if problem else "No answer from sm.")
    data = reading.data
    rows = _samples(data)
    if not rows:
        said = str(data.get("problem") or "").strip()
        return _without(reading, None, f"No performance samples: {said}." if said else "No performance samples yet.")
    until = max(reading.cutoff.astimezone(UTC), rows[-1].at)
    step = int_of(data.get("interval_minutes")) or STEP
    states = {str(row.get("host")): row for row in map(dict_of, list_of(data.get("hosts"))) if row.get("host")}
    names = list(dict.fromkeys([*states, *(s.host for s in rows)]))
    samples = {title(name): [s for s in rows if s.host == name] for name in names}
    errors = {title(name): str(row.get("error") or "") for name, row in states.items()}
    updates = {title(name): _updates(row) for name, row in states.items()}
    late = {h: _late(own[-1] if own else None, errors.get(h, ""), until, step) for h, own in samples.items()}
    metrics = [
        PerformanceMetric(
            key=key,
            label=label,
            unit=unit,
            definition=definition,
            now=[_now(host, own, (key, unit), late[host]) for host, own in samples.items()],
            ranges=[_range(samples, key, until, step, span) for span in RANGES],
        )
        for key, label, unit, definition in METRICS
    ]
    hosts = [
        PerformanceHost(
            host=host,
            version=own[-1].version if own else "",
            channel=own[-1].channel if own else "",
            sampled_at=own[-1].at if own else None,
            note=late[host],
            updates=updates.get(host) or HostUpdates(),
        )
        for host, own in samples.items()
    ]
    verdict = _verdict(metrics, late)
    if not reading.usable:
        verdict = verdict.model_copy(update={"tone": "warn", "details": ["This reading is stale.", *verdict.details]})
    return Performance(
        verdict=verdict,
        hosts=hosts,
        metrics=metrics,
        releases=_releases(samples),
        until=until,
        sources=[reading.source],
        read_at=reading.source.read_at,
    )


def reading(answer: Any, now: datetime, stale_minutes: int) -> Reading:  # noqa: ANN401 - an `_sm.Answer`
    return Reading("Performance", COMMAND, answer, now, stale_minutes + MINUTE)
