"""Factory timings. Keep each clock's actual endpoints and sample population explicit."""

from collections import Counter, defaultdict
from datetime import UTC, datetime
from math import isfinite
from statistics import median
from typing import Any

from heinzel_sm import _flow_wire as wire
from heinzel_sm import _handoffs
from heinzel_sm._facts import MIN_SAMPLES, MINUTE, Reading, dict_of, int_of, list_of, short_repo, time_of, words
from heinzel_sm._models import (
    FactoryConnection,
    FactoryFlow,
    FactoryItem,
    FactoryMeasurement,
    FactoryStage,
    FactoryTiming,
    PageRow,
)
from heinzel_sm._pace import observations
from heinzel_sm._sm import Answer
from heinzel_sm._stage import Promotions, promotions, was_candidate

HISTORY_LIMIT = 24
BACKLOG = "Issue created → worktree assigned (backlog wait)"
"""Backlog age, not a factory timing: labelled a wait, its median also said in days as the Backlog wait fact."""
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
    return {k: t for k, seen in times.items() if len(seen) == 1 and (t := next(iter(seen))) and t <= queue.cutoff}


def measure(label: str, start: datetime, end: datetime) -> FactoryMeasurement:
    return FactoryMeasurement(
        label=label, started_at=start, at=end, minutes=round((end - start).total_seconds() / MINUTE, 2)
    )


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
        if len(times) == 1 and end and starts[key] <= end <= min(queue.cutoff, activity.cutoff):
            sample = measure(f"{short_repo(key[0])} #{key[1]}", starts[key], end)
            measured.append(sample.model_copy(update={"repo": key[0], "pr": key[1]}))
    return measured


def _upload(rc: dict[str, Any], published: datetime, cutoff: datetime) -> datetime | None:
    rows = [s for s in map(dict_of, list_of(rc.get("stages"))) if s.get("name") == "PyPI"]
    if len(rows) != 1 or rows[0].get("done") is not True:
        return None
    at = time_of(wire.stamp(rows[0].get("at")))
    return at if at and published < at <= cutoff else None


def matching_rc(answer: Answer | None, version: str, published: datetime, now: datetime) -> dict[str, Any]:
    """The versioned receipt must agree with the publication's identity and time."""
    if not answer or answer.problem or answer.read_at.tzinfo is None or not published <= answer.read_at <= now:
        return {}
    rc = dict_of((answer.data or {}).get("newest"))
    if (
        rc.get("version") != version
        or ("tag" in rc and rc["tag"] != f"v{version}")
        or time_of(rc.get("published_at")) != published
    ):
        return {}
    return rc


def complete_rc(answer: Answer, version: str, published: datetime, now: datetime) -> bool:
    """A genuine upload and a terminal acceptance verdict let the producer reuse a receipt.

    A plain number has no upload to wait for: it reaches PyPI only when it is promoted.
    """
    rc = matching_rc(answer, version, published, now)
    accepted, rejected = rc.get("accepted"), rc.get("rejected")
    verdict = (accepted is True and rejected is False) or (accepted is False and rejected is True)
    uploaded = "rc" not in version or _upload(rc, published, answer.read_at) is not None
    return rc.get("published") is True and verdict and uploaded


def core_versions(activity: Reading) -> dict[str, datetime]:
    """Unambiguous Core publications, in publication order."""
    seen, _ = observations(activity, activity.cutoff)
    core = [r for r in map(dict_of, list_of(activity.data.get("releases"))) if short_repo(str(r.get("repo"))) == "Core"]
    owners = {wire.fields(r)["repo"] for r in core}
    if len(owners) != 1 or not all(owners):
        return {}
    counts = Counter(str(r.get("tag")) for r in core)
    return {v: seen[v] for v in sorted(seen, key=seen.__getitem__) if counts[f"v{v}"] == 1}


def _promoted(seen: dict[str, datetime], plain: Promotions, cutoff: datetime) -> list[FactoryMeasurement]:
    """How long each plain candidate was on Beta before the same files became the release."""
    return [
        measure(version, seen[version], stable)
        for version, stable in plain.items()
        if version in seen and stable is not None and seen[version] < stable <= cutoff
    ]


def _publications(
    activity: Reading,
    stages: dict[str, Answer],
    fresh_after: datetime,
    *,
    retained: dict[str, Answer] | None = None,
) -> tuple[list[FactoryMeasurement], list[FactoryMeasurement], FactoryTiming | None]:
    """Request, wheel delivery and promotion are independently observed for the same Core RC."""
    seen, since = observations(activity, activity.cutoff)
    core = [r for r in map(dict_of, list_of(activity.data.get("releases"))) if short_repo(str(r.get("repo"))) == "Core"]
    owners = {wire.fields(r)["repo"] for r in core}
    if len(owners) != 1 or not all(owners):
        return [], [], None
    counts = Counter(str(r.get("tag")) for r in core)
    requests: list[FactoryMeasurement] = []
    uploads: list[FactoryMeasurement] = []
    receipts: list[datetime] = []
    latest: dict[str, datetime] = {}
    used_retained = False
    plain = promotions(activity.data)
    for version, stamp in seen.items():
        base, _, suffix = version.partition("rc")
        if not was_candidate(version, plain):
            continue
        if suffix and base in seen and stamp < seen[base]:
            latest[base] = max(latest.get(base, stamp), stamp)
        fresh = stages.get(version)
        answer = fresh if fresh and fresh.read_at.tzinfo is not None and fresh.read_at >= fresh_after else None
        if counts[f"v{version}"] != 1:
            continue
        if answer is None and retained is not None:
            answer = retained.get(version)
        rc = matching_rc(answer, version, stamp, activity.observed_at)
        if answer is None or not rc:
            continue
        start = time_of(rc.get("start"))
        if rc.get("start_kind") == "request" and start and start <= stamp:
            requests.append(measure(version, start, stamp))
        if at := _upload(rc, stamp, min(answer.read_at, activity.observed_at)):
            uploads.append(measure(version, stamp, at))
            receipts.append(answer.read_at)
            used_retained |= answer is not fresh or answer.read_at < fresh_after
    finals = [measure(v, at, seen[v]) for v, at in latest.items() if since is not None]
    finals += _promoted(seen, plain, activity.cutoff) if since is not None else []
    delivery = (
        FactoryTiming(
            label="GitHub → PyPI",
            note=(
                "From GitHub publication to the recorded PyPI upload of the same RC. Includes retained receipts."
                if used_retained
                else "From GitHub publication to the recorded PyPI upload of the same RC."
            ),
            read_at=min(receipts),
            **history(uploads),
        )
        if uploads
        else None
    )
    return requests, finals, delivery


RC_LEAD = "RC request → GitHub"


def request_history(
    activity: Reading,
    stages: dict[str, Answer],
    fresh_after: datetime,
    *,
    retained: dict[str, Answer] | None = None,
) -> FactoryTiming:
    """The one RC lead-time population: the ETA, the Releases candidate and the flow table read the same samples."""
    requests, _, _ = _publications(activity, stages, fresh_after, retained=retained)
    return FactoryTiming(label=RC_LEAD, note="", **history(requests))


def _stats(data: dict[str, Any], key: str) -> dict[str, Any]:
    empty: dict[str, Any] = {}
    return next((m for m in map(dict_of, list_of(data.get("metrics"))) if m.get("key") == key), empty)


def _duration(value: object) -> str:
    if isinstance(value, int | float) and not isinstance(value, bool) and isfinite(value) and value >= 0:
        return words(value)
    return ""


def _samples(count: int) -> str:
    return f"{count} sample{'s' if count != 1 else ''}, no median"


def _pr_stats(data: dict[str, Any]) -> list[PageRow]:
    rows: list[PageRow] = []
    for key, label in (("open_to_merge", "Opened → merged"), ("green_to_merged", "Green → merged")):
        metric = _stats(data, key)
        count = int_of(metric.get("n"))
        duration, week = _duration(metric.get("value")), _duration(metric.get("week"))
        if count and count > 0 and duration and metric.get("unit") == "min":
            text = f"{duration} median · {count} in 24 h" if count >= MIN_SAMPLES else f"{count} in 24 h, no median"
            rows.append(PageRow(label=label, value=text, detail=f"7-day median {week}" if week else None))
    return rows


def _ci_stats(data: dict[str, Any]) -> list[PageRow]:
    metric = _stats(data, "lead")
    names = {"CI": "Stable PR CI", "wait for merge": "Stable merge wait", "merge to published": "Stable merge → GitHub"}
    count = int_of(metric.get("n"))
    if not count or count < 0:
        return []
    return [
        PageRow(
            label=names[name], value=f"{duration} median" if count >= MIN_SAMPLES else f"{duration}, {_samples(count)}"
        )
        for stage in map(dict_of, list_of(metric.get("stages")))
        if (name := str(stage.get("name"))) in names and (duration := _duration(stage.get("minutes")))
    ]


def history(samples: list[FactoryMeasurement]) -> dict[str, Any]:
    """The newest samples and their median; under MIN_SAMPLES there is no median, only the samples."""
    recent = sorted(samples, key=lambda sample: sample.at)[-HISTORY_LIMIT:]
    middle = median(row.minutes for row in recent) if len(recent) >= MIN_SAMPLES else None
    return {"samples": recent, "median_minutes": round(middle, 2) if middle is not None else None}


def build(  # noqa: PLR0913 - share the overview's independently aged reports
    flow: FactoryFlow,
    activity: Reading,
    queue: Reading,
    goals: Reading,
    stages: dict[str, Answer],
    *,
    work: Reading | None = None,
    retained: dict[str, Answer] | None = None,
    spans: tuple[list[_handoffs.Interval], list[_handoffs.Opening]] | None = None,
) -> list[FactoryConnection]:
    """Observed transitions, the measured clocks around them and the reasons for gaps."""
    data = goals.data if goals.usable else {}
    # Work and per-version receipts use the same short freshness budget.
    requests, finals, delivery = _publications(activity, stages, (work or activity).fresh_after, retained=retained)
    checked = {item.bead for item in flow.worktrees.items if item.bead}
    assigned = sum(item.id in checked for item in flow.beads.items)
    tracked = flow.worktrees.count is not None and flow.beads.count is not None
    facts = (
        [PageRow(label="Linked active work", value=f"{assigned} of {len(flow.beads.items)} listed issues")]
        if tracked
        else []
    )
    assignments, openings = spans or _handoffs.intervals(work, activity, queue)
    queued = FactoryTiming(
        label="Queued → merged",
        read_at=min(activity.answer.read_at, queue.answer.read_at),
        note="Matched queue entries and merged PRs by repository and number. Checkout time is excluded.",
        **history(_merges(activity, queue)),
    )
    primary = queued
    if work and openings:
        primary = FactoryTiming(
            label="Worktree assigned → PR opened",
            read_at=min(work.answer.read_at, activity.answer.read_at),
            note="Matched a single assignment and PR on the same repository and branch.",
            **history(
                [
                    measure(*row.span).model_copy(
                        update={"bead": row.bead, "repo": row.identity[0], "pr": row.identity[1]}
                    )
                    for row in openings
                ]
            ),
        )
    waits = history([measure(*span).model_copy(update={"bead": span[0]}) for span in assignments])
    if (wait := waits["median_minutes"]) is not None:
        count = len(waits["samples"])
        facts = [*facts, PageRow(label="Backlog wait", value=f"median {words(wait)} over {count} issues")]
    return [
        FactoryConnection(
            source="beads",
            destination="worktrees",
            label=BACKLOG,
            facts=facts,
            read_at=work.answer.read_at if work and work.usable else None,
            note="How long an issue waited before a worktree was assigned, including closed issues. "
            "A wait in the backlog, not build time."
            if assignments
            else "No recorded assignment times."
            if work and work.usable
            else "Waiting for a fresh worktree report.",
            **waits,
        ),
        FactoryConnection(
            source="worktrees",
            destination="prs",
            facts=_pr_stats(data),
            secondary=queued if openings and queued.samples else None,
            **primary.model_dump(),
        ),
        FactoryConnection(
            source="prs",
            destination="rcs",
            label=RC_LEAD,
            secondary=delivery,
            read_at=activity.answer.read_at,
            note=(
                "Timed from the recorded request, including retained receipts. The ETA uses the same samples."
                if retained
                else "Timed from the recorded request to GitHub publication. The ETA uses the same samples."
            ),
            **history(requests),
        ),
        FactoryConnection(
            source="rcs",
            destination="releases",
            label="Last RC → stable",
            facts=_ci_stats(data),
            read_at=activity.answer.read_at,
            note="Publication interval for the same Core version. A pending candidate has no stable finish.",
            **history(finals),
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
            item.model_copy(
                update={
                    "eta": release.eta,
                    "timing": "Publication" if release.eta else "",
                    "timing_detail": release.detail or "",
                }
            )
            if not item.timing_detail and release.value.partition(",")[0] == item.id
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
