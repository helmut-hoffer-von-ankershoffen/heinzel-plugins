"""Factory trends from the same SM activity snapshot as the delivery board."""

from datetime import UTC, datetime, timedelta

from heinzel_sm._facts import Reading, dict_of, list_of, short_repo, time_of
from heinzel_sm._flow_wire import version
from heinzel_sm._models import FactoryTrend
from heinzel_sm._read import tracker_unread

_HOURS = 24
_CUT_FROM = 90
_HOUR = timedelta(hours=1)


def _unread(issue: object) -> bool:
    text = str(issue).lower()
    if text.startswith("releases of "):
        repo = text.removeprefix("releases of ").partition(":")[0]
        if short_repo(repo) in {"Plugins", "sm"}:
            return False
    return "release" in text


def observations(activity: Reading, end: datetime) -> tuple[dict[str, datetime], datetime | None]:
    """Unique Core publications and the first boundary with complete coverage, shared by both views."""
    data = activity.data if activity.usable else {}
    rows = list_of(data.get("releases"))
    known = isinstance(data.get("releases"), list) and not any(_unread(issue) for issue in list_of(data.get("unknown")))
    cut = any(short_repo(str(repo)) == "Core" for repo in list_of(data.get("releases_cut")))
    seen: dict[str, datetime] = {}
    for row in map(dict_of, rows):
        if short_repo(str(row.get("repo"))) != "Core":
            continue
        tag = str(row.get("tag"))
        name = version(tag[1:]) if tag.startswith("v") else ""
        if not name:
            continue
        at = time_of(row.get("published_at"))
        if at is None or (name in seen and at != seen[name]):
            known = False
        else:
            seen[name] = at
    past = {tag: stamp for tag, stamp in seen.items() if stamp <= end}
    limited = cut or ("releases_cut" not in data and len(past) >= _CUT_FROM)
    start = min(past.values(), default=end) if limited else end - _HOURS * _HOUR
    return past, start if known else None


def _published(activity: Reading, end: datetime) -> list[FactoryTrend]:
    seen, start = observations(activity, end)
    counts: dict[str, list[int]] = {"rcs": [0] * _HOURS, "releases": [0] * _HOURS}
    for name, at in seen.items():
        age = (end - at) // _HOUR
        if 0 <= age < _HOURS:
            counts["rcs" if "rc" in name else "releases"][_HOURS - 1 - age] += 1
    # Use real elapsed hours across both changes of the local clock.
    ends = [end - i * _HOUR for i in reversed(range(_HOURS))]
    labels = [at.strftime("%d %b %H:%M UTC") for at in ends]
    return [
        FactoryTrend(
            key=key,
            label=label,
            unit="per hour",
            target=target,
            labels=labels,
            values=[
                n if start is not None and at - _HOUR >= start else None
                for n, at in zip(counts[key], ends, strict=True)
            ],
            note="Core publications in each preceding hour. A gap means the hour is unverified.",
        )
        for key, label, target in (("rcs", "Release candidates", 4), ("releases", "Stable releases", None))
    ]


def _bugs(activity: Reading) -> FactoryTrend:
    beads = dict_of(activity.data.get("beads"))
    history = list_of(beads.get("bug_history"))
    known = activity.usable and not tracker_unread(beads, list_of(activity.data.get("unknown")))
    by_day: dict[str, int | None] = {}
    for row in map(dict_of, history):
        counts = [row.get(f"P{i}") for i in range(4)]
        day = str(row.get("date"))
        verified = [n for n in counts if type(n) is int and n >= 0]
        by_day[day] = sum(verified) if len(verified) == len(counts) else None
    today = activity.answer.read_at.date()
    days = [(today - timedelta(days=i)).isoformat() for i in reversed(range(14))]
    return FactoryTrend(
        key="bugs",
        label="Open bugs",
        unit="daily",
        target=0,
        labels=days,
        values=[by_day.get(day) if known else None for day in days],
        note="Open, in progress and blocked across all priorities. Missing days stay blank.",
    )


def trends(activity: Reading) -> list[FactoryTrend]:
    """End at the observation, so time spent in a cache cannot turn missing hours into zeroes."""
    return [*_published(activity, activity.answer.read_at.astimezone(UTC)), _bugs(activity)]


def headline(series: list[FactoryTrend]) -> str:
    """One publication measure for the footer, Today and the menu panel."""
    by_key = {line.key: line for line in series}
    rc, stable = by_key["rcs"], by_key["releases"]
    count, releases = rc.values[-1], stable.values[-1]
    if count is None or releases is None:
        return "Core · last hour unverified"
    return f"Core · {count}/{rc.target} RCs · {releases} Stable in 60 min"
