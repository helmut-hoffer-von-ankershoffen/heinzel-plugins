"""The three headline galleries: Throughput, Lead time and Quality, each with several views of one range.

History comes from what GitHub publishes (`releases` and `prs.merged_list` of `sm status --activity`), so it does not
depend on what one Mac happened to record.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from statistics import median

from heinzel_sm._facts import (
    DAY,
    HOUR,
    MINUTE,
    Reading,
    dict_of,
    int_of,
    list_of,
    short_repo,
    time_of,
    words,
)
from heinzel_sm._models import Mark, Meter, Slide, TailRow, Tile, TileView, Tone
from heinzel_sm._sm import Answer

NOT_YET = "not available yet"
NEEDS_SM = "This sm does not list published releases yet; update sm."
RANGES = ((7, "7 d"), (30, "30 d"), (90, "90 d"))
LEAD_TARGET_MINUTES = 30
"""The owner's target for merge to release (13 Dec: 30 min, as the goal G1 is)."""
ACCEPTED_WINDOW = 30
PER_RELEASE = 12
"""Releases drawn one bar each."""
# sm lists a repository's newest 100 releases and drops drafts after that cut, so a list this long may be cut
CUT_FROM = 90
"""sm reads this many releases per repository; a full list may not reach back to the range's start."""
PRODUCTS = ("Core", "sm", "Plugins")

type Published = tuple[str, str, datetime]
"""Product, tag and time of one published release."""


def published(activity: Reading) -> list[Published]:
    """Published releases of the three products, oldest first; app mirror releases are not one."""
    return published_in(activity.data)


def published_in(data: dict[str, object]) -> list[Published]:
    """The published releases in an answer of `sm status --activity`."""
    found: list[Published] = []
    for row in map(dict_of, list_of(data.get("releases"))):
        product, tag, at = (
            short_repo(str(row.get("repo") or "")),
            str(row.get("tag") or ""),
            time_of(row.get("published_at")),
        )
        # `v1.2.3` for Core and sm, `name/v1.2.3` for a plugin: edge channels and app mirrors are not releases
        version = tag.partition("/")[2] if product == "Plugins" else tag
        if at is None or product not in PRODUCTS or not (version[:1] == "v" and version[1:2].isdigit()):
            continue
        found.append((product, tag, at))
    return sorted(found, key=lambda item: item[2])


def _window_start(activity: Reading, now: datetime, days: int) -> tuple[datetime, bool]:
    """The range's start, later when a cut list of a repository does not reach that far back."""
    wanted = now - timedelta(days=days)
    listed: dict[str, list[datetime]] = {}
    for row in map(dict_of, list_of(activity.data.get("releases"))):
        if (at := time_of(row.get("published_at"))) is not None:
            listed.setdefault(str(row.get("repo")), []).append(at)
    if "releases_cut" in activity.data:
        cut = [str(repo) for repo in list_of(activity.data.get("releases_cut"))]
    else:  # an older sm does not name them: a long list may be cut
        cut = [repo for repo, times in listed.items() if len(times) >= CUT_FROM]
    reach = [min(times) for repo, times in listed.items() if repo in cut]
    start = max([wanted, *reach])
    return start, start > wanted


def _day(at: datetime) -> str:
    return f"{at.astimezone():%-d %b}"


def _buckets(times: Sequence[datetime], start: datetime, now: datetime) -> list[float]:
    """One count per day from `start` to today."""
    first, last = start.astimezone().date(), now.astimezone().date()
    counts = [0.0] * ((last - first).days + 1)
    for at in times:
        index = (at.astimezone().date() - first).days
        if 0 <= index < len(counts):
            counts[index] += 1
    return counts


def _calendar(counts: Sequence[float], start: datetime) -> list[Mark]:
    top = max([1.0, *counts])
    first = start.astimezone().date()
    return [
        Mark(
            title=f"{first + timedelta(days=index):%-d %b}: {count:.0f} released",
            level=0 if not count else min(3, 1 + int(3 * (count - 1) / top)),
            tone="ok",
        )
        for index, count in enumerate(counts)
    ]


def _empty(name: str, text: str) -> Slide:
    return Slide(name=name, value=NOT_YET, state="placeholder", lines=[text])


def _unknown(label: str, names: Sequence[str], why: str) -> TileView:
    return TileView(
        label=label, slides=[Slide(name=name, value="unknown", state="unknown", lines=[why]) for name in names]
    )


def throughput(activity: Reading, now: datetime, goals: Reading) -> Tile:
    definition = (
        "Published GitHub releases of Core, sm and the plugins, per day of the range. "
        "A release counts when it is published, whether or not a Mac recorded it going live. The headline is "
        "the average per day of the range, "
        "then the last 24 hours. G3, the share of VM time spent in a job in working hours (goal: at least 70 "
        "%), is the last view."
    )
    names = ("Calendar", "Timeline", "By product", "G3")
    found = published(activity) if activity.usable else []
    views: list[TileView] = []
    for days, label in RANGES:
        if not activity.usable:
            views.append(_unknown(label, names, activity.why_not))
            continue
        if not found:
            views.append(
                TileView(
                    label=label, slides=[*[_empty(name, NEEDS_SM) for name in names[:3]], *goal_slides(goals, "g3")]
                )
            )
            continue
        start, clipped = _window_start(activity, now, days)
        inside = [(product, at) for product, _, at in found if at >= start]
        span = max(1.0, (now - start).total_seconds() / (DAY * HOUR * MINUTE))
        counts = _buckets([at for _, at in inside], start, now)
        last_day = sum(at >= now - timedelta(days=1) for _, at in inside)
        value = f"{len(inside) / span:.1f} releases/day, {last_day} in 24 h"
        lines = [
            f"{len(inside)} published in {span:.0f} days" + (f", history read from {_day(start)}" if clipped else "")
        ]
        by_product = [sum(product == name for product, _ in inside) for name in PRODUCTS]
        views.append(
            TileView(
                label=label,
                slides=[
                    Slide(name="Calendar", value=value, lines=lines, marks=_calendar(counts, start)),
                    Slide(name="Timeline", value=value, lines=lines, bars=counts, bar_labels=[_day(start), _day(now)]),
                    Slide(
                        name="By product",
                        value=f"{len(inside)} releases",
                        lines=lines,
                        meters=[
                            Meter(label=name, value=count, text=str(count))
                            for name, count in zip(PRODUCTS, by_product, strict=True)
                        ],
                    ),
                    *goal_slides(goals, "g3"),
                ],
            )
        )
    return Tile(key="throughput", title="Throughput", definition=definition, views=views)


def _leads(activity: Reading, found: Sequence[Published]) -> tuple[list[tuple[str, str, datetime, float]], int]:
    """Each merged pull request up to the next publish of its product, and how many wait for one.

    A row is `(product, release, merged_at, minutes)`. Plugins release one by one, so a merge cannot be tied to its
    release and they are left out.
    """
    done: list[tuple[str, str, datetime, float]] = []
    waiting = 0
    for row in map(dict_of, list_of(dict_of(activity.data.get("prs")).get("merged_list"))):
        product, merged = short_repo(str(row.get("repo") or "")), time_of(row.get("merged_at"))
        if merged is None or product not in ("Core", "sm"):
            continue
        after = next(((tag, at) for name, tag, at in found if name == product and at >= merged), None)
        if after is None:
            waiting += 1
            continue
        done.append((product, after[0], merged, (after[1] - merged).total_seconds() / MINUTE))
    return done, waiting


def cut_minutes(read: Answer, published_at: datetime | None) -> float | None:
    """Minutes from the first stage's start to the publish, for a release whose stages were read."""
    if read.data is None or read.problem is not None:
        return None
    stages = [dict_of(stage) for stage in list_of(read.data.get("stages"))]
    starts = [at for stage in stages if (at := time_of(stage.get("start"))) is not None]
    if published_at is None:
        published_at = next((time_of(s.get("end")) for s in stages if s.get("name") == "tag and release"), None)
    if not starts or published_at is None or published_at <= min(starts):
        return None
    return (published_at - min(starts)).total_seconds() / MINUTE


def _stage_meters(stages: dict[str, Answer]) -> tuple[list[Meter], list[str]]:
    """The median minutes of each release stage over the releases whose stages were read."""
    spent: dict[str, list[float]] = {}
    versions: list[str] = []
    for version, read in stages.items():
        rows = [dict_of(stage) for stage in list_of((read.data or {}).get("stages"))]
        timed = [
            (str(row.get("name")), (end - start).total_seconds() / MINUTE)
            for row in rows
            if not str(row.get("name", "")).startswith(" ")
            and (start := time_of(row.get("start"))) is not None
            and (end := time_of(row.get("end"))) is not None
            and end >= start
        ]
        if timed:
            versions.append(version)
        for name, minutes in timed:
            spent.setdefault(name, []).append(minutes)
    return [Meter(label=name, value=median(all_), text=words(median(all_))) for name, all_ in spent.items()], versions


def lead(activity: Reading, stages: dict[str, Answer], now: datetime, goals: Reading) -> Tile:
    definition = (
        f"From a pull request's merge to the next published release of its product (Core and sm), median; "
        f"target {words(LEAD_TARGET_MINUTES)}. Going live on a Mac comes after the publish and is not included. "
        "sm lists the merges of the last 14 days. G1 (request to a release signed for Mac and iOS "
        "TestFlight, at most 30 min, stretch 20) and "
        "G2 (plugin merge to the wheel on PyPI, at most 10 min) follow, each with its last samples. The "
        "request time is not measured yet: "
        "G1 starts when the release pull request opens."
    )
    names = ("Now", "Per release", "By stage", "By lane", "G1", "G2")
    found = published(activity) if activity.usable else []
    done, waiting = _leads(activity, found)
    stage_meters, versions = _stage_meters(stages)
    views: list[TileView] = []
    for days, label in RANGES:
        if not activity.usable:
            views.append(_unknown(label, names, activity.why_not))
            continue
        extra = goal_slides(goals, "g1", "g2")
        inside = [item for item in done if item[2] >= now - timedelta(days=days)]
        by_stage = (
            Slide(
                name="By stage",
                value=f"{len(versions)} release{'s' if len(versions) != 1 else ''} read",
                lines=[f"Median per stage of {', '.join(versions)}."],
                meters=stage_meters,
            )
            if stage_meters
            else _empty("By stage", "No release stages were read.")
        )
        if not inside:
            text = NEEDS_SM if not found else "No merge of the range is in a published release."
            slides = [_empty("Now", text), _empty("Per release", text), by_stage, _empty("By lane", text), *extra]
            views.append(TileView(label=label, slides=slides))
            continue
        minutes = [item[3] for item in inside]
        middle = median(minutes)
        lines = [f"{len(minutes)} merged pull requests" + (f", {waiting} wait for a release" if waiting else "")]
        by_release: dict[str, list[float]] = {}
        for product, tag, _, taken in sorted(inside, key=lambda item: item[2]):
            by_release.setdefault(f"{product} {tag}", []).append(taken)
        per = {key: median(taken) for key, taken in by_release.items()}
        order = list(per)[-PER_RELEASE:]
        lanes = [(name, [item[3] for item in inside if item[0] == name]) for name in ("Core", "sm")]
        views.append(
            TileView(
                label=label,
                slides=[
                    Slide(
                        name="Now",
                        value=f"{words(middle)} merge to release",
                        lines=lines,
                        meters=[
                            Meter(
                                label="Median",
                                value=middle,
                                text=words(middle),
                                tone="ok" if middle <= LEAD_TARGET_MINUTES else "warn",
                            ),
                            Meter(
                                label="Target",
                                value=LEAD_TARGET_MINUTES,
                                text=words(LEAD_TARGET_MINUTES),
                                tone="neutral",
                            ),
                        ],
                    ),
                    Slide(
                        name="Per release",
                        value=f"last {len(order)} releases",
                        lines=["Median minutes from merge to publish, one bar per release."],
                        bars=[round(per[key]) for key in order],
                        bar_labels=[order[0], order[-1]],
                    ),
                    by_stage,
                    Slide(
                        name="By lane",
                        value="median per product",
                        meters=[
                            Meter(
                                label=name,
                                value=median(values) if values else None,
                                text=words(median(values)) if values else "no merge released",
                            )
                            for name, values in lanes
                        ]
                        + [Meter(label="Plugins", value=None, text="not measured")],
                    ),
                    *extra,
                ],
            )
        )
    return Tile(key="lead", title="Lead time", definition=definition, views=views)


def quality(releases: Reading, activity: Reading, rows: Sequence[TailRow]) -> Tile:
    definition = "Open tickets by priority, releases accepted (from sm release) and tickets closed per day."
    bugs: Slide
    closed: Slide
    if activity.usable:
        beads = dict_of(activity.data.get("beads"))
        by_kind, by_priority = dict_of(beads.get("open_by_kind")), dict_of(beads.get("open_by_priority"))
        count = int_of(by_kind.get("bug"))
        priorities = [(name, int_of(by_priority.get(name))) for name in ("P0", "P1", "P2", "P3")]
        total = sum(n for _, n in priorities if n is not None)
        bugs = Slide(
            name="Bugs",
            value=NOT_YET if count is None else f"{total} open tickets, {count} bugs",
            state="placeholder" if count is None else "known",
            lines=[f"Bars: all {total} open tickets by priority; {count} of them are bugs."]
            if total and count is not None
            else [],
            meters=[
                Meter(
                    label=name,
                    value=n,
                    text=str(n),
                    tone="bad" if name == "P0" and n else "warn" if name == "P1" else "neutral",
                )
                for name, n in priorities
                if n is not None
            ],
        )
        trend = [dict_of(day) for day in list_of(activity.data.get("trend"))]
        values = [float(int_of(day.get("beads_closed")) or 0) for day in trend]
        closed = (
            Slide(
                name="Tickets closed",
                value=f"{sum(values):.0f} closed in {len(values)} days",
                bars=values,
                bar_labels=[str(trend[0].get("date", ""))[5:], str(trend[-1].get("date", ""))[5:]],
            )
            if trend
            else _empty("Tickets closed", "sm reports no trend.")
        )
    else:
        bugs = Slide(name="Bugs", value="unknown", state="unknown", lines=[f"Bugs: {activity.why_not}."])
        closed = Slide(name="Tickets closed", value="unknown", state="unknown", lines=[activity.why_not])
    if releases.usable:
        window = rows[-ACCEPTED_WINDOW:]
        decided = [row for row in window if row.state == "ACCEPTED" or row.state.startswith("NOT ACCEPTED")]
        accepted = sum(row.state == "ACCEPTED" for row in decided)
        said = f"{accepted} of {len(decided)} releases accepted"
        bugs = bugs.model_copy(update={"lines": [*bugs.lines, f"Releases accepted: {accepted} of {len(decided)}."]})
        acceptance = Slide(
            name="Accepted",
            value=said,
            lines=[f"The last {len(window)} Core releases, oldest first."],
            marks=[
                Mark(
                    title=f"{row.version}: {'accepted' if row.state == 'ACCEPTED' else 'not accepted'}",
                    level=3,
                    tone="ok" if row.state == "ACCEPTED" else "bad",
                )
                for row in decided
            ],
        )
    else:
        acceptance = Slide(name="Accepted", value="unknown", state="unknown", lines=[releases.why_not])
    view = TileView(label="", slides=[bugs, acceptance, closed])
    return Tile(key="quality", title="Quality", definition=definition, views=[view])


GOAL_NOTE = "Met when the median of the last 5 samples is on the right side of the target."
NO_METRICS = "No goal figures: sm status --metrics is not fresh or this sm lacks it; update sm."


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _shown(value: float | None, unit: str) -> str:
    return "not measured" if value is None else f"{value:.0f} %" if unit == "%" else words(value)


def _goal_slide(goal: dict[str, object]) -> Slide:
    """One objective of `sm status --metrics` as a slide.

    Its figures against the target, then the last samples one per line.
    """
    unit = str(goal.get("unit") or "min")
    higher = unit == "%"
    raw = goal.get("met")
    met: bool | None = raw if isinstance(raw, bool) else None
    mark = {True: "met", False: "not met", None: "no data"}[met]
    target, stretch = _number(goal.get("target")), _number(goal.get("stretch"))
    tone: Tone = "ok" if met is True else "bad" if met is False else "neutral"
    figures = (("Latest", "latest"), ("Median of 5", "median5"), ("Median of 10", "median10"))
    meters = [
        Meter(label=name, value=_number(goal.get(key)), text=_shown(_number(goal.get(key)), unit), tone=tone)
        for name, key in figures
    ]
    meters.append(
        Meter(label="Target", value=target, text=f"{'at least' if higher else 'at most'} {_shown(target, unit)}")
    )
    if stretch is not None:
        meters.append(
            Meter(
                label="Stretch",
                value=stretch,
                text=f"at most {_shown(stretch, unit)}",
                tone="ok" if goal.get("stretch_met") else "neutral",
            )
        )
    samples = [dict_of(row) for row in list_of(goal.get("samples"))]
    marks: list[Mark] = []
    lines = [f"{mark}; due {goal.get('due')}", *[str(n) for n in list_of(goal.get("notes"))][:1]]
    if higher:
        lines += [
            f"{row.get('host')}: {_shown(_number(row.get('utilization')), '%')} of "
            f"{_number(row.get('up_minutes')) or 0:.0f} VM-min up, "
            f"{_number(row.get('idle_core_minutes')) or 0:.0f} idle core-min in 24 h"
            for row in map(dict_of, list_of(goal.get("window_24h")))
        ]
    for row in samples:
        value = _number(row.get("value")) if higher else _number(row.get("minutes"))
        good = value is not None and target is not None and (value >= target if higher else value <= target)
        text = (
            f"{row.get('id')}: {_shown(value, unit)}, "
            f"{str(row.get('start') or '')[5:16]} to {str(row.get('end') or '')[5:16]}"
            + (f" ({row['note']})" if row.get("note") else "")
        )
        marks.append(Mark(title=text, level=3, tone="ok" if good else "bad" if value is not None else "neutral"))
        lines.append(text)
    return Slide(
        name=str(goal.get("label") or ""),
        value=f"{mark}: {_shown(_number(goal.get('latest')), unit)}, "
        f"median of 5 {_shown(_number(goal.get('median5')), unit)}",
        lines=lines,
        meters=meters,
        marks=marks,
    )


def goal_slides(reading: Reading, *keys: str) -> list[Slide]:
    """One slide per goal of KEYS (g1, g2, g3).

    An unreadable or missing `sm status --metrics` is an unknown slide for each, never a gap.
    """
    if not reading.usable:
        return [
            Slide(name=key.upper(), value="unknown", state="unknown", lines=[reading.source.problem or NO_METRICS])
            for key in keys
        ]
    found = {str(goal.get("key")): dict_of(goal) for goal in list_of(reading.data.get("goals"))}
    return [_goal_slide(found[key]) if key in found else _empty(key.upper(), NO_METRICS) for key in keys]


def _metric_slide(row: dict[str, object]) -> Slide:
    unit = str(row.get("unit") or "")
    value, week, target = _number(row.get("value")), _number(row.get("week")), _number(row.get("target"))
    higher = row.get("better") == "higher"

    def as_text(v: float | None) -> str:
        if v is None:
            return "not measured"
        return words(v) if unit == "min" else f"{v:.1f} {unit}"

    tone: Tone = "ok" if row.get("met") is True else "bad" if row.get("met") is False else "neutral"
    wanted = f"target {'at least' if higher else 'at most'} {as_text(target)}"
    lines = [f"7 days: {as_text(week)}; trend: {row.get('trend')}; {wanted}; {row.get('n')} samples"]
    stages = [dict_of(st) for st in list_of(row.get("stages"))]
    if stages:
        lines.append(
            "Median per stage: " + ", ".join(f"{st.get('name')} {as_text(_number(st.get('minutes')))}" for st in stages)
        )
    if list_of(row.get("not_measured")):
        lines.append("Not measured yet: " + "; ".join(str(x) for x in list_of(row.get("not_measured"))))
    if row.get("note"):
        lines.append(str(row["note"]))
    return Slide(
        name=str(row.get("title") or ""),
        value=as_text(value),
        lines=lines,
        meters=[
            Meter(label="Now", value=value, text=as_text(value), tone=tone),
            Meter(label="7 days", value=week, text=as_text(week)),
            Meter(label="Target", value=target, text=as_text(target)),
        ],
    )


def acceleration(reading: Reading) -> Tile:
    definition = (
        "Is development accelerating? Request to release, PR open to merge, green to merged, CI runs per PR, "
        "merges and releases per 24 h; "
        "each with its value, 7-day figure, trend and target, from `sm status --metrics`."
    )
    if not reading.usable:
        slide = Slide(
            name="Acceleration",
            value="unknown",
            state="unknown",
            lines=[reading.source.problem or "sm status --metrics is not fresh. Update sm."],
        )
        return Tile(
            key="acceleration", title="Acceleration", definition=definition, views=[TileView(label="", slides=[slide])]
        )
    slides = [_metric_slide(dict_of(row)) for row in list_of(reading.data.get("metrics"))]
    return Tile(
        key="acceleration",
        title="Acceleration",
        definition=definition,
        views=[TileView(label="", slides=slides or [_empty("Acceleration", NEEDS_SM)])],
    )
