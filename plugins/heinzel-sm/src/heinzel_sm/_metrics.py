"""The three headline galleries: Throughput, Lead time and Quality, each with several views of one range.

History comes from what GitHub publishes (`releases` and `prs.merged_list` of `sm status --activity`), so it does not
depend on what one Mac happened to record.
"""

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from heinzel_sm._facts import (
    DAY,
    HOUR,
    MIN_SAMPLES,
    MINUTE,
    Reading,
    dict_of,
    int_of,
    list_of,
    short_repo,
    time_of,
    urgency,
    words,
)
from heinzel_sm._models import Layer, Mark, Meter, Slide, TailRow, Tile, TileView, Tone
from heinzel_sm._read import tracker_unread
from heinzel_sm._sm import Answer

NOT_YET = "not available yet"
NEEDS_SM = "This sm does not list published releases yet; update sm."
RANGES = ((7, "7 d"), (30, "30 d"), (90, "90 d"))
LEAD_TARGET_MINUTES = 60
"""The owner's target for the stable release: a pull request's merge to the release that holds it."""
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
        # `v1.2.3` for Core and sm, `name/v1.2.3` for a plugin: Dev builds and app mirrors are not releases
        version = tag.partition("/")[2] if product == "Plugins" else tag
        if (
            at is None
            or product not in PRODUCTS
            or ".dev" in version
            or not (version[:1] == "v" and version[1:2].isdigit())
        ):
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


def _day_titles(inside: Sequence[tuple[str, datetime]], start: datetime, counts: Sequence[float]) -> list[str]:
    """One sentence per day: `Sat 13 Dec: 5 published (Core 2, sm 1, Plugins 2)`, for hover, focus and tap."""
    first = start.astimezone().date()
    titles: list[str] = []
    for index, count in enumerate(counts):
        day = first + timedelta(days=index)
        split = [
            f"{name} {n}"
            for name in PRODUCTS
            if (n := sum(1 for product, at in inside if product == name and at.astimezone().date() == day))
        ]
        said = f"{count:.0f} published" + (f" ({', '.join(split)})" if split else "")
        titles.append(f"{day:%a %-d %b}: {said}")
    return titles


def _calendar(counts: Sequence[float], titles: Sequence[str]) -> list[Mark]:
    top = max([1.0, *counts])
    return [
        Mark(
            title=titles[index],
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
        "A release counts when it is published, whether or not a host recorded its deployment. The headline is "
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
                    label=label,
                    slides=[*[_empty(name, NEEDS_SM) for name in names[:3]], *goal_slides(goals, "g3", now=now)],
                )
            )
            continue
        start, clipped = _window_start(activity, now, days)
        inside = [(product, at) for product, _, at in found if at >= start]
        span = max(1.0, (now - start).total_seconds() / (DAY * HOUR * MINUTE))
        counts = _buckets([at for _, at in inside], start, now)
        titles = _day_titles(inside, start, counts)
        last_day = sum(at >= now - timedelta(days=1) for _, at in inside)
        by_product = [sum(product == name for product, _ in inside) for name in PRODUCTS]
        value = f"{per_day(by_product, span)}, {last_day} in 24 h"
        lines = [
            f"{len(inside)} published in {span:.0f} days" + (f", history read from {_day(start)}" if clipped else "")
        ]
        views.append(
            TileView(
                label=label,
                slides=[
                    Slide(name="Calendar", value=value, lines=lines, marks=_calendar(counts, titles)),
                    Slide(
                        name="Timeline",
                        value=value,
                        lines=lines,
                        bars=counts,
                        bar_labels=[_day(start), _day(now)],
                        bar_titles=titles,
                    ),
                    Slide(
                        name="By product",
                        value=f"{len(inside)} releases",
                        lines=lines,
                        meters=[
                            Meter(label=name, value=count, text=str(count))
                            for name, count in zip(PRODUCTS, by_product, strict=True)
                        ],
                    ),
                    *goal_slides(goals, "g3", now=now),
                ],
            )
        )
    return Tile(key="throughput", title="Throughput", definition=definition, views=views)


def per_day(by_product: Sequence[int], span: float) -> str:
    """`Core 3.6, sm 8.6, Plugins 3.1 per day`: products release at their own pace, so their sum is no rate."""
    rates = ", ".join(f"{name} {count / span:.1f}" for name, count in zip(PRODUCTS, by_product, strict=True))
    return f"{rates} per day"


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
    return [_stage_meter(name, all_) for name, all_ in spent.items()], versions


def _stage_meter(name: str, minutes: Sequence[float]) -> Meter:
    """A stage's median from MIN_SAMPLES releases on; fewer releases show their samples, not a median."""
    if len(minutes) >= MIN_SAMPLES:
        return Meter(label=name, value=median(minutes), text=f"{words(median(minutes))} median of {len(minutes)}")
    return Meter(label=name, value=None, text=samples_words(minutes))


def samples_words(minutes: Sequence[float]) -> str:
    """`1 sample: 13 h 18 min`; the samples themselves where a median would mislead."""
    count = len(minutes)
    return f"{count} sample{'s' if count != 1 else ''}: " + ", ".join(words(m) for m in minutes)


def _goal_found(goals: Reading, key: str) -> dict[str, object]:
    found = {str(g.get("key")): dict_of(g) for g in list_of(goals.data.get("goals"))} if goals.usable else {}
    return found.get(key, {})


def _lead_row(label: str, minutes: float | None, target: float, stretch: float | None, missing: str) -> Meter:
    """One lead time as a bar with its target tick and, when there is one, its stretch tick."""
    wanted = f"target {words(target)}"
    if minutes is None:
        return Meter(label=label, value=None, text=f"{missing} · {wanted}", target=target, stretch=stretch)
    met = minutes <= target
    tone: Tone = "ok" if met else "bad"
    return Meter(
        label=label,
        value=minutes,
        text=f"{words(minutes)} · {wanted}",
        tone=tone,
        target=target,
        stretch=stretch,
    )


def goal_reading(goal: dict[str, object], days: int, now: datetime) -> tuple[float | None, str]:
    """A goal's median over DAYS days and its words, the one statement every surface makes about it.

    The median is sm's, shown only from MIN_SAMPLES samples in the range on; else the samples of the range, or that
    there is none and when the last one ended. The count is sm's per window (`counts`); without it, sm's sample list
    (capped, newest first) gives it exactly when it reaches past the range's start, else only a lower bound.
    """
    start = now - timedelta(days=days)
    ends = [
        (at, minutes)
        for row in map(dict_of, list_of(goal.get("samples")))
        if (at := time_of(row.get("end"))) is not None and (minutes := _number(row.get("minutes"))) is not None
    ]
    inside = [minutes for at, minutes in sorted(ends) if start <= at]
    value = _number(dict_of(goal.get("medians")).get(f"{days}d"))
    counted = int_of(dict_of(goal.get("counts")).get(f"{days}d"))
    exact = counted is not None or len(inside) < len(ends)
    count = counted if counted is not None else len(inside)
    if value is not None and count >= MIN_SAMPLES:
        return value, f"{words(value)} median of {days} d, {'' if exact else 'at least '}{count} samples"
    if inside:
        return None, f"in {days} d {samples_words(inside)}"
    last = max((at for at, _ in ends), default=None)
    return None, f"no sample in {days} d" + (f", last {last:%-d %b}" if last else "")


def _lead_slide(goals: Reading, days: int, middle: float | None, count: int, now: datetime) -> Slide:
    """The three lead times of a range, the RC first: its row is the card's headline."""
    rows: list[Meter] = []
    medians: dict[str, float | None] = {}
    for goal, label, fallback_target, fallback_stretch in (("g1", "RC", 30.0, 20.0), ("g2", "Plugin", 10.0, 5.0)):
        found = _goal_found(goals, goal)
        value, said = goal_reading(found, days, now) if found else (None, "not measured yet")
        target = _number(found.get("target")) or fallback_target
        stretch = _number(found.get("stretch")) or fallback_stretch
        medians[goal] = value
        rows.append(_lead_row(label, value, target, stretch, said))
    rows.append(
        _lead_row("Release", middle, LEAD_TARGET_MINUTES, None, "no merge of the range is in a release yet"),
    )
    rc = medians["g1"]
    head = (
        f"RC: {rows[0].text.partition(' · ')[0]}"
        if rc is None
        else f"RC {words(rc)}, {'met' if rc <= (rows[0].target or 30.0) else 'not met'}"
    )
    return Slide(
        name="Targets",
        value=head,
        details=[
            "Bars show the median time. Dark marks show the target and light marks show the stretch target.",
            (
                "RC runs from request to signed Mac release and TestFlight. Plugin runs from merge to PyPI. "
                "Release runs from merge to stable publication."
            ),
            *(f"{row.label} stretch target {words(row.stretch)}" for row in rows if row.stretch is not None),
            f"{count} merged pull requests in a release"
            if count
            else "No merged pull request of the range is in a release.",
        ],
        meters=rows,
    )


def lead(activity: Reading, stages: dict[str, Answer], now: datetime, goals: Reading) -> Tile:
    definition = (
        "Three lead times, each with a target and a stretch tick, median of the range. RC (G1): request to a "
        "release signed for Mac and iOS TestFlight, at most 30 min, stretch 20; the request time is not measured "
        "yet, so it starts when the release pull request opens. Plugin (G2): a plugin pull request's merge to its "
        "wheel on PyPI, at most 10 min, stretch 5. Release: a pull request's merge to the next published release "
        "of its product (Core and sm), at most 1 h. Deployment to a host comes after the publish and is not "
        "included. sm lists the merges of the last 14 days; G1 and G2 reach back as far as sm kept their samples."
    )
    names = ("Targets", "Per release", "By stage", "By product", "G1", "G2")
    found = published(activity) if activity.usable else []
    done, waiting = _leads(activity, found)
    stage_meters, versions = _stage_meters(stages)
    views: list[TileView] = []
    for days, label in RANGES:
        if not activity.usable:
            views.append(_unknown(label, names, activity.why_not))
            continue
        extra = goal_slides(goals, "g1", "g2", days=days, now=now)
        inside = [item for item in done if item[2] >= now - timedelta(days=days)]
        by_stage = (
            Slide(
                name="By stage",
                value=f"{len(versions)} release{'s' if len(versions) != 1 else ''} read",
                lines=[
                    f"Per stage of {', '.join(versions)}: the median from {MIN_SAMPLES} releases on, else the samples."
                ],
                meters=stage_meters,
            )
            if stage_meters
            else _empty("By stage", "No release stages were read.")
        )
        if not inside:
            text = NEEDS_SM if not found else "No merge of the range is in a published release."
            slides = [
                _lead_slide(goals, days, None, 0, now),
                _empty("Per release", text),
                by_stage,
                _empty("By product", text),
                *extra,
            ]
            views.append(TileView(label=label, slides=slides))
            continue
        minutes = [item[3] for item in inside]
        middle = median(minutes)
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
                    _lead_slide(goals, days, middle, len(minutes), now),
                    Slide(
                        name="Per release",
                        value=f"last {len(order)} releases",
                        lines=["Median minutes from merge to publish, one bar per release."]
                        + ([f"{waiting} merged pull requests wait for a release."] if waiting else []),
                        bars=[round(per[key]) for key in order],
                        bar_labels=[order[0], order[-1]],
                        bar_titles=[f"{key}: {words(per[key])} from merge to publish" for key in order],
                    ),
                    by_stage,
                    Slide(
                        name="By product",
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


BUG_TONES: dict[str, Tone] = {"P0": "warn", "P1": "neutral", "P2": "neutral", "P3": "neutral"}
"""Only what is to be done at once stands out, and not in red: an open bug is no failure."""


def _tracker_gone(activity: Reading, beads: dict[str, Any]) -> str | None:
    """Why sm could not read the bead tracker (its `read` and `unknown`), or None; unread, its zeros are no count."""
    return tracker_unread(beads, list_of(activity.data.get("unknown")))


def _split(beads: dict[str, Any]) -> str:
    """`Open 137, in progress 40, from the list of issues.`; without the split (an older sm) only where it is from."""
    by_status = dict_of(beads.get("bugs_by_status"))
    if not by_status:
        return "Open or in progress, from the list of issues."
    sums = {status: sum(int_of(n) or 0 for n in dict_of(by_status.get(status)).values()) for status in by_status}
    parts = [f"open {sums.get('open', 0)}", f"in progress {sums.get('in_progress', 0)}"]
    if sums.get("blocked"):
        parts.append(f"blocked {sums['blocked']}")
    return f"{', '.join(parts).capitalize()}, from the list of issues."


def _window(history: list[dict[str, Any]], days: int) -> str:
    """`In the last 7 d: 23 bugs opened, 9 closed.`; empty when sm does not count them per day (an older sm)."""
    if not history or "opened" not in history[-1]:
        return ""
    opened = sum(int_of(day.get("opened")) or 0 for day in history)
    shut = sum(int_of(day.get("closed")) or 0 for day in history)
    return f" In the last {days} d: {opened} bugs opened, {shut} closed."


def _bug_slides(activity: Reading, days: int) -> tuple[Slide, Slide]:
    """(the bugs not closed now by priority, the same over DAYS days) from `beads` of `sm status --activity`.

    Not closed means open, in progress or blocked: a bug a Heinzel works on is still a bug. The bars are the count now,
    the same in every range; the range picks the opened and closed counts and the days of the history.
    """
    if not activity.usable:
        gone = [f"Bugs: {activity.why_not}."]
        return (
            Slide(name="Bugs", value="unknown", state="unknown", lines=gone),
            Slide(name="Bug history", value="unknown", state="unknown", lines=gone),
        )
    beads = dict_of(activity.data.get("beads"))
    if (why := _tracker_gone(activity, beads)) is not None:
        gone = [f"Bugs: the list of issues was not read ({why}); no count is shown rather than a wrong 0."]
        return (
            Slide(name="Bugs", value="unknown", state="unknown", lines=gone),
            Slide(name="Bug history", value="unknown", state="unknown", lines=gone),
        )
    bugs_now = dict_of(beads.get("open_bugs_by_priority"))
    if not bugs_now:  # an sm that counts tickets only: say so, never mix the two
        count = int_of(dict_of(beads.get("open_by_kind")).get("bug"))
        old = "This sm does not count open bugs by priority; update sm."
        return (
            Slide(
                name="Bugs",
                value=NOT_YET if count is None else f"{count} bugs not closed",
                state="known" if count is not None else "placeholder",
                lines=[old],
            ),
            _empty("Bug history", old),
        )
    counts = [(name, int_of(bugs_now.get(name)) or 0) for name in BUG_TONES]
    total = sum(n for _, n in counts)
    history = [dict_of(day) for day in list_of(beads.get("bug_history"))][-days:]
    bugs = Slide(
        name="Bugs",
        value=f"{total} bugs not closed",
        lines=[
            _split(beads),
            f"Bars: the bugs not closed now, by how urgent they are; the same in every range.{_window(history, days)}",
        ],
        meters=[
            Meter(label=urgency(name).capitalize(), value=n, text=str(n), tone=BUG_TONES[name] if n else "neutral")
            for name, n in counts
        ],
    )
    if not history:
        return bugs, _empty("Bug history", "This sm does not report the bug history; update sm.")
    layers = [
        Layer(
            label=urgency(name).capitalize(),
            values=[float(int_of(day.get(name)) or 0) for day in history],
            tone=BUG_TONES[name],
        )
        for name in BUG_TONES
    ]
    totals = [sum(layer.values[i] for layer in layers) for i in range(len(history))]
    titles: list[str] = []
    for index, day in enumerate(history):
        said = ", ".join(f"{layer.label} {layer.values[index]:.0f}" for layer in layers)
        titles.append(f"{_date_words(str(day.get('date')))}: {said} ({totals[index]:.0f} not closed)")
    first, last = int(totals[0]), int(totals[-1])
    note = str(beads.get("bug_history_note") or "")
    note = note[:1].upper() + note[1:]  # sm says it without a capital; here it follows a full stop
    chart = Slide(
        name="Bug history",
        value=f"{last} bugs not closed, {'+' if last >= first else ''}{last - first} in {len(history)} days",
        lines=[f"Bugs not closed at the end of each day, the most urgent at the bottom. {note}".strip()],
        bars=totals,
        bar_labels=[str(history[0].get("date"))[5:], str(history[-1].get("date"))[5:]],
        bar_titles=titles,
        layers=layers,
    )
    return bugs, chart


def _date_words(text: str) -> str:
    try:
        return f"{datetime.fromisoformat(text):%a %-d %b}"
    except ValueError:
        return text


def quality(releases: Reading, activity: Reading, rows: Sequence[TailRow]) -> Tile:
    definition = (
        "From: the list of issues and sm's record of the releases. Counted: every bug that is not closed, by how "
        "urgent it is. The buttons choose how many days the curves go back. How: the days before "
        "today are worked out from when each bug was opened and closed."
    )
    closed: Slide
    gone = _tracker_gone(activity, dict_of(activity.data.get("beads"))) if activity.usable else None
    if gone is not None:
        closed = Slide(
            name="Issues closed",
            value="unknown",
            state="unknown",
            lines=[f"Issues: the list of issues was not read ({gone}); no count is shown rather than a wrong 0."],
        )
    elif activity.usable:
        trend = [dict_of(day) for day in list_of(activity.data.get("trend"))]
        values = [float(int_of(day.get("beads_closed")) or 0) for day in trend]
        closed = (
            Slide(
                name="Issues closed",
                value=f"{sum(values):.0f} closed in {len(values)} days",
                bars=values,
                bar_labels=[str(trend[0].get("date", ""))[5:], str(trend[-1].get("date", ""))[5:]],
                bar_titles=[
                    f"{_date_words(str(day.get('date')))}: {int_of(day.get('beads_closed')) or 0} issues closed"
                    for day in trend
                ],
            )
            if trend
            else _empty("Issues closed", "sm reports no trend.")
        )
    else:
        closed = Slide(name="Issues closed", value="unknown", state="unknown", lines=[activity.why_not])
    accepted_meter: Meter | None = None
    if releases.usable:
        window = rows[-ACCEPTED_WINDOW:]
        decided = [row for row in window if row.state == "ACCEPTED" or row.state.startswith("NOT ACCEPTED")]
        accepted = sum(row.state == "ACCEPTED" for row in decided)
        accepted_meter = Meter(
            label="Releases accepted",
            value=float(accepted),
            text=f"{accepted} of {len(decided)}",
            tone="ok" if accepted == len(decided) else "warn",
        )
        acceptance = Slide(
            name="Accepted",
            value=f"{accepted} of {len(decided)} releases accepted",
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
    views: list[TileView] = []
    for days, label in RANGES:
        bugs, chart = _bug_slides(activity, days)
        if accepted_meter is not None:
            bugs = bugs.model_copy(update={"meters": [*bugs.meters, accepted_meter]})
        views.append(TileView(label=label, slides=[bugs, chart, acceptance, closed]))
    return Tile(key="quality", title="Quality", definition=definition, views=views)


SM_ZONE = ZoneInfo("Europe/Berlin")
"""The zone sm writes a due date without one in."""
GOAL_NOTE = "Met when the median of the last 5 samples is on the right side of the target."
NO_METRICS = "No goal figures: sm status --metrics is not fresh or this sm lacks it; update sm."


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _shown(value: float | None, unit: str) -> str:
    return "not measured" if value is None else f"{value:.0f} %" if unit == "%" else words(value)


def _due(goal: dict[str, object], now: datetime | None) -> str:
    """`Due 15 Dec 15:30`, in the time zone sm wrote it in; a passed due date is not shown."""
    try:
        due = datetime.fromisoformat(str(goal.get("due_at")))
    except ValueError:
        said = str(goal.get("due") or "")
        try:  # an older sm writes only the local `2026-12-15 15:30`, in sm's zone
            passed = now is not None and datetime.fromisoformat(said).replace(tzinfo=SM_ZONE) <= now
        except ValueError:
            passed = False
        return f"Due {said}" if said and not passed else ""
    if now is not None and (due if due.tzinfo else due.replace(tzinfo=SM_ZONE)) <= now:
        return ""
    return f"Due {due:%-d %b %H:%M}"


def _goal_slide(goal: dict[str, object], days: int | None = None, now: datetime | None = None) -> Slide:
    """One objective of `sm status --metrics` as a slide.

    Its figures against the target and one square per recent sample (its words on hover, focus and tap); how it is
    counted goes into the slide's closed disclosure. A share in % (G3) is drawn by `_busy_slide`.
    """
    unit = str(goal.get("unit") or "min")
    if unit == "%":
        return _busy_slide(goal, now)
    target, stretch = _number(goal.get("target")), _number(goal.get("stretch"))
    raw = goal.get("met")
    met: bool | None = raw if isinstance(raw, bool) else None
    count = len(list_of(goal.get("samples")))
    headline = f"{_shown(_number(goal.get('latest')), unit)}, median of 5 {_shown(_number(goal.get('median5')), unit)}"
    if days is not None and now is not None:
        value, headline = goal_reading(goal, days, now)
        met = None if value is None or target is None else value <= target
    elif count < MIN_SAMPLES:
        met, headline = None, f"latest {_shown(_number(goal.get('latest')), unit)}, {count} of {MIN_SAMPLES} samples"
    mark = {True: "met", False: "not met", None: "no verdict"}[met]
    tone: Tone = "ok" if met is True else "bad" if met is False else "neutral"
    figures = (
        ("Latest", "latest", 1),
        ("Median of newest 5", "median5", MIN_SAMPLES),
        ("Median of newest 10", "median10", MIN_SAMPLES),
    )
    meters = [
        Meter(label=name, value=_number(goal.get(key)), text=_shown(_number(goal.get(key)), unit), tone=tone)
        if count >= least
        else Meter(label=name, value=None, text=f"{count} of {least} samples, no median")
        for name, key, least in figures
    ]
    meters.append(Meter(label="Target", value=target, text=f"at most {_shown(target, unit)}"))
    if stretch is not None:
        meters.append(
            Meter(
                label="Stretch",
                value=stretch,
                text=f"at most {_shown(stretch, unit)}",
                tone="ok" if goal.get("stretch_met") else "neutral",
            )
        )
    marks: list[Mark] = []
    details = [str(n)[:1].upper() + str(n)[1:] + "." for n in list_of(goal.get("notes"))]
    for row in map(dict_of, list_of(goal.get("samples"))):
        value = _number(row.get("minutes"))
        good = value is not None and target is not None and value <= target
        text = (
            f"{row.get('id')}: {_shown(value, unit)}, "
            f"{str(row.get('start') or '')[5:16]} to {str(row.get('end') or '')[5:16]}"
            + (f" ({row['note']})" if row.get("note") else "")
        )
        marks.append(Mark(title=text, level=3, tone="ok" if good else "bad" if value is not None else "neutral"))
    if marks:
        details.append("Squares: the last samples, newest first; hover or tap one for its times.")
    return Slide(
        name=str(goal.get("label") or ""),
        value=f"{mark}: {headline}",
        lines=[due] if (due := _due(goal, now)) else [],
        meters=meters,
        marks=marks,
        details=details,
    )


def _host(name: object) -> str:
    return str(name or "?")[:1].upper() + str(name or "?")[1:]


def _busy_slide(goal: dict[str, object], now: datetime | None) -> Slide:
    """G3, the share of offered VM time spent in a job, readable at a glance.

    The headline, the last hour, one word per Mac, one bar per working hour and the due date; how it is counted, the
    idle core-minutes and the median of 10 are in the closed disclosure.
    """
    raw = goal.get("met")
    mark = {True: "met", False: "not met"}.get(raw) if isinstance(raw, bool) else "no data"
    target = _number(goal.get("target"))
    hours = sorted(map(dict_of, list_of(goal.get("samples"))), key=lambda row: str(row.get("start") or ""))
    newest = _number(hours[-1].get("value")) if hours else None
    macs = [row for row in map(dict_of, list_of(goal.get("window_24h"))) if row.get("host") != "total"]
    lines = [f"Last hour {_shown(newest, '%')}, median of the last 5 hours {_shown(_number(goal.get('median5')), '%')}"]
    if macs:
        lines.append(
            ", ".join(
                f"{_host(row.get('host'))} "
                + (_shown(_number(row.get("utilization")), "%") if _number(row.get("up_minutes")) else "off")
                for row in macs
            )
        )
    if due := _due(goal, now):
        lines.append(due)
    note = " ".join(str(n) for n in list_of(goal.get("notes")))
    details = ["The share of the time the hosts offered a VM slot that a VM spent running a job."]
    if found := re.search(r"working hours (\d\d:\d\d)-(\d\d:\d\d) (\S+)", note):
        details.append(f"Only working hours count: {found[1]} to {found[2]} ({found[3]}).")
    details += [
        "A host offers a VM slot while its runner is up and nothing holds it back (power, memory, maintenance).",
        f"Median of the last 10 hours: {_shown(_number(goal.get('median10')), '%')}.",
    ]
    details += [
        f"{_host(row.get('host'))}, last 24 h: {_shown(_number(row.get('utilization')), '%')} busy of "
        f"{_number(row.get('up_minutes')) or 0:.0f} VM-minutes up; {_number(row.get('idle_core_minutes')) or 0:.0f} "
        "core-minutes idle" + ("" if _number(row.get("up_minutes")) or row.get("host") == "total" else " (off)") + "."
        for row in map(dict_of, list_of(goal.get("window_24h")))
    ]
    if cores := re.search(r"(\d+) cores per VM", note):
        details.append(f"Idle core-minutes count {cores[1]} cores per VM.")
    if hours:
        details.append("Bars: one per working hour, oldest on the left; hover or tap a bar for its exact minutes.")

    def said(row: dict[str, object]) -> str:
        hour = str(row.get("id") or "").removeprefix("hour ")
        return f"{hour}: {_shown(_number(row.get('value')), '%')}" + (f" ({row['note']})" if row.get("note") else "")

    return Slide(
        name=str(goal.get("label") or ""),
        value=f"VMs busy: {_shown(_number(goal.get('latest')), '%')} of offered time, "
        f"target {_shown(target, '%')}, {mark}",
        lines=lines,
        bars=[_number(row.get("value")) or 0.0 for row in hours],
        bar_top=100.0,
        bar_titles=[said(row) for row in hours],
        bar_labels=[
            str(hours[0].get("id") or "").removeprefix("hour "),
            str(hours[-1].get("id") or "").removeprefix("hour "),
        ]
        if hours
        else [],
        details=details,
    )


def goal_slides(reading: Reading, *keys: str, days: int | None = None, now: datetime | None = None) -> list[Slide]:
    """One slide per goal of KEYS (g1, g2, g3); with DAYS, it says what the range's Targets row says.

    An unreadable or missing `sm status --metrics` is an unknown slide for each, never a gap.
    """
    if not reading.usable:
        return [
            Slide(name=key.upper(), value="unknown", state="unknown", lines=[reading.source.problem or NO_METRICS])
            for key in keys
        ]
    found = {str(goal.get("key")): dict_of(goal) for goal in list_of(reading.data.get("goals"))}
    return [_goal_slide(found[key], days, now) if key in found else _empty(key.upper(), NO_METRICS) for key in keys]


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
    lines = [f"Trend: {row.get('trend')}"]
    count = int_of(row.get("n")) or 0
    now_text = as_text(value)
    if unit == "min" and value is not None and count < MIN_SAMPLES:  # a duration is a median: none under 3 samples
        now_text, value, tone = f"{now_text}, {count} sample{'s' if count != 1 else ''}, no median", None, "neutral"
    details = [f"24 h: {now_text}, n {count}. 7 d: {as_text(week)}; {wanted}."]
    whole = _number(row.get("value"))
    stages: list[dict[str, Any]] = []
    for st in map(dict_of, list_of(row.get("stages"))):
        part = _number(st.get("minutes"))
        # sm rounds a stage to 0.1 min and not the whole: compare at its precision
        if part is not None and whole is not None and round(part, 1) > round(whole, 1):
            details.append(
                f"Stage {st.get('name')} not shown: {as_text(part)}, part and whole {as_text(whole)} disagree."
            )
        else:
            stages.append(st)
    if stages:
        said = ", ".join(f"{st.get('name')} {as_text(_number(st.get('minutes')))}" for st in stages)
        lines.append(
            f"Median per stage: {said}"
            if count >= MIN_SAMPLES
            else f"Per stage, {count} sample{'s' if count != 1 else ''}, no median: {said}"
        )
    if list_of(row.get("not_measured")):
        details.append("Not measured yet: " + "; ".join(str(x) for x in list_of(row.get("not_measured"))) + ".")
    if row.get("note"):
        details.append(str(row["note"])[:1].upper() + str(row["note"])[1:] + ".")
    return Slide(
        name=str(row.get("title") or ""),
        value=now_text,
        lines=lines,
        meters=[
            Meter(label="Now", value=value, text=now_text, tone=tone),
            Meter(label="7 days", value=week, text=as_text(week)),
            Meter(label="Target", value=target, text=as_text(target)),
        ],
        details=details,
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
