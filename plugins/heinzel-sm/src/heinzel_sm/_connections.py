"""Factory timings. Keep each clock's actual endpoints and sample population explicit."""

from collections import defaultdict
from datetime import UTC, datetime
from math import isfinite
from statistics import median
from typing import Any

from heinzel_sm import _flow_wire as wire
from heinzel_sm._facts import MINUTE, Reading, dict_of, int_of, list_of, short_repo, time_of
from heinzel_sm._models import FactoryConnection, FactoryFlow, FactoryItem, FactoryMeasurement, FactoryStage, PageRow
from heinzel_sm._pace import observations
from heinzel_sm._sm import Answer

_LIMIT = 24
_MAX_EPOCH = 253402300799
type Key = tuple[str, int]


def _epoch(raw: object) -> datetime | None:
    if isinstance(raw, int | float) and not isinstance(raw, bool) and 0 < raw < _MAX_EPOCH:
        return datetime.fromtimestamp(raw, UTC)
    return None


def _queue_times(queue: Reading, state: str) -> dict[Key, datetime]:
    """Ambiguous retries cannot be paired with the right clock. Ignore those PRs."""
    times: dict[Key, set[datetime | None]] = defaultdict(set)
    if queue.usable:
        for entry in map(dict_of, list_of(queue.data.get("entries"))):
            if entry.get("status") != state:
                continue
            fields = wire.fields(entry)
            if fields["repo"] and fields["pr"]:
                times[fields["repo"], fields["pr"]].add(_epoch(entry.get("added")))
    return {
        k: t for k, seen in times.items() if len(seen) == 1 and (t := next(iter(seen))) and t <= queue.answer.read_at
    }


def _measure(label: str, start: datetime, end: datetime) -> FactoryMeasurement:
    return FactoryMeasurement(label=label, at=end, minutes=round((end - start).total_seconds() / MINUTE, 2))


def _merges(activity: Reading, queue: Reading) -> list[FactoryMeasurement]:
    if not activity.usable:
        return []
    starts = _queue_times(queue, "merged")
    ends: dict[Key, set[datetime | None]] = defaultdict(set)
    for row in map(dict_of, list_of(dict_of(activity.data.get("prs")).get("merged_list"))):
        repo, pr = wire.fields(row)["repo"], wire.number(row.get("number"))
        if repo and pr and (repo, pr) in starts:
            ends[repo, pr].add(time_of(row.get("merged_at")))
    measured: list[FactoryMeasurement] = []
    for key, times in ends.items():
        end = next(iter(times))
        if len(times) == 1 and end and starts[key] <= end <= min(queue.answer.read_at, activity.answer.read_at):
            measured.append(_measure(f"{short_repo(key[0])} #{key[1]}", starts[key], end))
    return measured


def _publications(
    activity: Reading, stages: dict[str, Answer]
) -> tuple[list[FactoryMeasurement], list[FactoryMeasurement]]:
    """Only request timestamps, never a release creation fallback. Promotion requires a matching final."""
    seen, since = observations(activity, activity.answer.read_at)
    owners = {
        wire.fields(r)["repo"]
        for r in map(dict_of, list_of(activity.data.get("releases")))
        if short_repo(str(r.get("repo"))) == "Core"
    }
    if len(owners) != 1 or not all(owners):
        return [], []
    requests: list[FactoryMeasurement] = []
    latest: dict[str, datetime] = {}
    for version, stamp in seen.items():
        base, _, suffix = version.partition("rc")
        if not suffix:
            continue
        if base in seen and stamp < seen[base]:
            latest[base] = max(latest.get(base, stamp), stamp)
        answer = stages.get(version)
        if not answer or answer.problem:
            continue
        rc = dict_of((answer.data or {}).get("newest"))
        start = time_of(rc.get("start"))
        if (
            rc.get("version") == version
            and rc.get("start_kind") == "request"
            and time_of(rc.get("published_at")) == stamp
            and start
            and start <= stamp
        ):
            requests.append(_measure(version, start, stamp))
    finals = [_measure(v, at, seen[v]) for v, at in latest.items() if since is not None]
    return requests, finals


def _stats(data: dict[str, Any], key: str) -> dict[str, Any]:
    empty: dict[str, Any] = {}
    return next((m for m in map(dict_of, list_of(data.get("metrics"))) if m.get("key") == key), empty)


def _duration(value: object) -> str:
    if isinstance(value, int | float) and not isinstance(value, bool) and isfinite(value) and value >= 0:
        return f"{value:.1f} min"
    return ""


def _pr_stats(data: dict[str, Any]) -> list[PageRow]:
    rows: list[PageRow] = []
    for key, label in (("open_to_merge", "Opened → merged"), ("green_to_merged", "Green → merged")):
        metric = _stats(data, key)
        count = int_of(metric.get("n"))
        duration, week = _duration(metric.get("value")), _duration(metric.get("week"))
        if count and count > 0 and duration and metric.get("unit") == "min":
            text = f"{duration} median · {count} in 24 h"
            rows.append(PageRow(label=label, value=text, detail=f"7-day median {week}" if week else None))
    return rows


def _ci_stats(data: dict[str, Any]) -> list[PageRow]:
    metric = _stats(data, "lead")
    names = {"CI": "Release PR CI", "wait for merge": "Wait for merge", "merge to published": "Merge → published"}
    count = int_of(metric.get("n"))
    if not count or count < 0:
        return []
    return [
        PageRow(label=names[name], value=f"{duration} median")
        for stage in map(dict_of, list_of(metric.get("stages")))
        if (name := str(stage.get("name"))) in names and (duration := _duration(stage.get("minutes")))
    ]


def _history(samples: list[FactoryMeasurement]) -> dict[str, Any]:
    recent = sorted(samples, key=lambda sample: sample.at)[-_LIMIT:]
    middle = median(row.minutes for row in recent) if recent else None
    return {"samples": recent, "median_minutes": round(middle, 2) if middle is not None else None}


def build(
    flow: FactoryFlow, activity: Reading, queue: Reading, goals: Reading, stages: dict[str, Answer]
) -> list[FactoryConnection]:
    """Observed transitions, the measured clocks around them and the reasons for gaps."""
    data = goals.data if goals.usable else {}
    requests, finals = _publications(activity, stages)
    checked = {item.bead for item in flow.worktrees.items if item.bead}
    assigned = sum(item.id in checked for item in flow.beads.items)
    tracked = flow.worktrees.count is not None and flow.beads.count is not None
    work = (
        [PageRow(label="Linked active work", value=f"{assigned} of {len(flow.beads.items)} listed beads")]
        if tracked
        else []
    )
    return [
        FactoryConnection(
            source="beads",
            destination="worktrees",
            label="Checkout assignments",
            facts=work,
            note="Assignment times are not recorded." if tracked else "Waiting for a fresh worktree report.",
        ),
        FactoryConnection(
            source="worktrees",
            destination="prs",
            label="Queued → merged",
            facts=_pr_stats(data),
            read_at=min(activity.answer.read_at, queue.answer.read_at),
            note="Matched queue entries and merged PRs by repository and number. Checkout time is excluded.",
            **_history(_merges(activity, queue)),
        ),
        FactoryConnection(
            source="prs",
            destination="rcs",
            label="RC request → GitHub",
            facts=_ci_stats(data),
            read_at=activity.answer.read_at,
            note="Timed from the recorded request. Stage medians start when the release PR opens.",
            **_history(requests),
        ),
        FactoryConnection(
            source="rcs",
            destination="releases",
            label="Last RC → stable",
            read_at=activity.answer.read_at,
            note="Publication interval for the same Core version. A pending candidate has no stable finish.",
            **_history(finals),
        ),
    ]


def timed(flow: FactoryFlow, queue: Reading, release: PageRow, by_pr: dict[Key, PageRow]) -> FactoryFlow:
    """Attach the same ETA to the same repository and PR across the CLI, MCP and page."""
    starts = _queue_times(queue, "queued")
    items: list[FactoryItem] = []
    for item in flow.prs.items:
        row = by_pr.get((item.repo, item.pr or 0))
        timing = "Merge" if row and row.eta else row.detail if row else ""
        items.append(
            item.model_copy(
                update={
                    "queued_at": starts.get((item.repo, item.pr or 0)),
                    "eta": row.eta if row else None,
                    "timing": timing or "",
                }
            )
        )

    def candidates(stage: FactoryStage) -> list[FactoryItem]:
        return [
            item.model_copy(update={"eta": release.eta, "timing": "Publication"})
            if release.eta and release.value.partition(",")[0] == item.id
            else item
            for item in stage.items
        ]

    return flow.model_copy(
        update={
            "prs": flow.prs.model_copy(update={"items": items}),
            "rcs": flow.rcs.model_copy(update={"items": candidates(flow.rcs)}),
            "releases": flow.releases.model_copy(update={"items": candidates(flow.releases)}),
        }
    )
