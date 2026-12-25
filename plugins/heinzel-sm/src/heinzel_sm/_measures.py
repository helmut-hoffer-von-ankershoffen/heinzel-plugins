"""Builds, release candidates and releases measured: `sm status --releases`, contract in sm's docs/status-releases.md.

sm computes every number; this module only words and arranges them, so the Releases page, the Today card, the terminal
and MCP say the same. A day or a value sm has no data for is a gap with its reason, never a zero.
"""

from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from heinzel_sm._facts import HOUR, Reading, dict_of, int_of, list_of, time_of, words
from heinzel_sm._models import (
    ChannelNow,
    Measure,
    MeasureCase,
    MeasureDay,
    ProcessMark,
    ReleaseMeasures,
    TimePart,
    TokenIssue,
    Tokens,
    TokenVersion,
    Tone,
    Trend,
    Verdict,
)

ARGS = ("status", "--releases")
COMMAND = "sm status --releases"
WHOLE_MINUTES = 10
"""From here on minutes are told without a fraction, and from an hour on in hours."""
MAX_CASES = 12
"""How many single cases a measure shows; sm sends at most 40."""
FIGURES = {
    "cli_start_ms": ("command start", "ms"),
    "cli_op_ms": ("one operation", "ms"),
    "api_p95_ms": ("API reply p95", "ms"),
    "web_rss_mb": ("web memory", "MB"),
    "daemon_rss_mb": ("daemon memory", "MB"),
    "web_cpu_pct": ("web CPU", "%"),
    "daemon_cpu_pct": ("daemon CPU", "%"),
}
"""The figures of one hz version on one host, as sm names them."""
UNITS = {
    "M tokens": "M",
    "%": "%",
    "ms": "ms",
    "MB": "MB",
    "days": "d",
    "per working hour": "per hour",
    "failures": "failures",
}
"""Units that follow the number; a count (`open`, `tests`) stands alone, its name says what it counts."""
UNREAD = "could not be read"
"""sm's note on a channel when GitHub did not list the releases."""
NO_BETA = "no release candidate under a plain number yet"
"""sm's note on Beta before its first version."""
ROLES = ("building", "reviewing", "coordinating", "other")
OUTLIER = 3
"""A day this many times above every other one is cut at the top edge of its chart, so the others stay readable."""
DEFINITIONS = {
    "lead_time_dev": "From the merge of a change to the publication of the first build that contains it. Median.",
    "builds_per_hour": "Builds published in working time (07:00 to 23:00) per working hour of the day.",
    "lead_time_stable": "From the merge of a change to the first release that contains it. Median. "
    "Also missed while a merged change waits longer than the target.",
    "candidates_released": "Of the release candidates that were decided, the share that became a release unchanged.",
    "bugs_on_stable": "Bugs a person met on a release of the product, those to be repaired at once or next.",
    "stable_fix_hours": "From the report of such a bug to the release with its fix. "
    "Also missed while one has no release with the fix.",
    "open_bugs": "Open bugs of every priority at the end of each day.",
    "hz_performance": "Start time of the newest measured build, compared with the last release on the same host. "
    "Worse means more than 10 % above it in any figure.",
    "first_try": "Pull request checks that were green without a second run, by the day of the check.",
    "tested_twice": "Wall time of CI runs on files that an earlier run of the same kind had already passed.",
    "runner_wait": "How long a job waited for a self-hosted Mac runner. Median.",
    "flaky_tests": "Tests that failed in the full local suite and passed alone.",
    "faults_before_build": "Faults stopped before a build, against product bugs found on a build or on main.",
    "tokens_per_bead": "All building and reviewing of the week, divided by the issues closed in it.",
    "coordination_per_build": "The coordinating sessions, chores and shipping, divided by the builds. "
    "It must fall as sm takes over.",
    "tokens_bead_median": "The work on one closed issue over its whole life, for issues whose agents name them.",
    "tokens_per_pr": "All building and reviewing of the week, divided by the merged pull requests of all repositories.",
    "tokens_per_build": "All work of the week, coordination included, divided by the builds.",
    "tokens_per_candidate": "All work between two release candidates.",
    "tokens_per_release": "All work between two releases, coordination included.",
    "tokens_dear_models": "The share of Opus and Fable; the cases say who used which model.",
    "tokens_review_round": "One run of a reviewer. Blocking findings are not recorded as numbers yet.",
    "tokens_lost": "Agents that never ended, and earlier runs of the same task. "
    "An agent that only waited cannot be told apart.",
    "tokens_cached": "How much of what the models read came from the cache, in plain tokens.",
}
"""How each measure is counted, as sm's docs/status-releases.md defines it."""
TRENDS: dict[Trend, str] = {
    "better": "better than in the 7 days before",
    "worse": "worse than in the 7 days before",
    "flat": "as in the 7 days before",
    "unknown": "",
}
"""sm compares the last 7 days with the 7 before them, and says nothing with under 3 days of data on a side."""
BERLIN = ZoneInfo("Europe/Berlin")
FEW_BUILDS = 3
"""With fewer builds since a change of the process nobody can say whether it helped."""


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _day(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _link(value: object) -> str | None:
    return str(value) if str(value or "").startswith("https://") else None


def _figure(value: float) -> str:
    """A number in as many digits as it can bear: `0.86`, `7.4`, `120`."""
    if value >= 100:  # noqa: PLR2004
        return f"{value:.0f}"
    return f"{value:.1f}".removesuffix(".0") if value >= 1 else f"{value:.2g}"


def shown(value: float, unit: str) -> str:
    """A value with its unit in words: `58 min`, `2 h 26 min`, `56.7 %`, `1.74 s`, `0.86 per hour`, `19`."""
    if unit == "min":
        return words(value) if value >= WHOLE_MINUTES else f"{_figure(value)} min"
    if unit == "h":
        return words(value * HOUR)
    if unit == "ms" and value >= 1000:  # noqa: PLR2004 - a second
        return f"{value / 1000:.2f} s"
    return f"{_figure(value)} {UNITS.get(unit, '')}".rstrip()


def _days(row: dict[str, Any], unit: str) -> list[MeasureDay]:
    found: list[MeasureDay] = []
    for entry in map(dict_of, list_of(row.get("days"))):
        day, value, n = _day(entry.get("date")), _number(entry.get("value")), int_of(entry.get("n"))
        if day is None:
            continue
        said = "no data" if value is None else shown(value, unit)
        cases = f" (n {n})" if value is not None and n else ""
        found.append(MeasureDay(day=day, value=value, text=f"{day.day} {day:%b}: {said}{cases}"))
    return found


def _top(days: list[MeasureDay], target: float | None) -> float:
    """The upper edge of the chart: the largest day or the target, unless one day would flatten all the others."""
    values = sorted((d.value for d in days if d.value is not None), reverse=True)
    bound = target or 0.0
    if len(values) > 2 and values[0] > OUTLIER * max(values[1], bound) > 0:  # noqa: PLR2004 - one against others
        return max(values[1], bound) * 1.25
    return max([bound, *values[:1]]) or 1.0


def _case(row: dict[str, Any], unit: str) -> MeasureCase:
    label = " ".join(part for part in (str(row.get("id") or ""), str(row.get("title") or "")) if part)
    value = _number(row.get("value"))
    figures = [
        f"{name} {shown(number, unit_)}"
        for key, (name, unit_) in FIGURES.items()
        if (number := _number(dict_of(row.get("figures")).get(key))) is not None
    ]
    worse = [FIGURES.get(str(key), (str(key), ""))[0] for key in list_of(row.get("worse"))]
    note = _plain(str(row.get("note") or ""))
    detail = [f"worse: {', '.join(worse)}" if worse and "worse" not in note else "", note, ", ".join(figures)]
    return MeasureCase(
        label=label or "unnamed",
        value="" if value is None else shown(value, str(row.get("unit") or unit)),
        detail=" · ".join(part for part in detail if part),
        href=_link(row.get("url")),
    )


def _plain(text: str) -> str:
    """A note of sm with the figures of hz named in words."""
    for key, (name, _) in FIGURES.items():
        text = text.replace(key, name)
    return text


def _status(met: object, *, known: bool, target: float | None) -> tuple[str, Tone]:
    if met is False:
        return ("missed" if target is not None else "worse than the last release"), "warn"
    if not known:
        return "not measured", "neutral"
    return ("met", "ok") if met is True else ("no target", "neutral")


NAMES = {
    "lead_time_dev": "From getting in to a test version",
    "builds_per_hour": "Test versions per hour",
    "lead_time_stable": "From getting in to the stable version",
    "candidates_released": "Test versions that became the stable one",
    "bugs_on_stable": "Bugs that reached the stable version",
    "stable_fix_hours": "Until a bug is repaired in the stable version",
    "hz_performance": "How fast hz starts",
    "first_try": "Tests passed at the first try",
    "tested_twice": "Time spent testing the same thing twice",
    "runner_wait": "Wait for a free Mac",
    "flaky_tests": "Tests that fail now and then without a fault",
    "faults_before_build": "Faults found before a version is made",
}
"""sm's measures in the words of a reader who never saw sm; any other keeps its name."""
ON_FLOW = {"builds_per_hour", "open_bugs", "first_try"}
"""Measures the Flow tab shows over its own time; one number twice, over two times, would contradict itself."""


def apart(measures: ReleaseMeasures) -> ReleaseMeasures:
    """The measures without those the Flow tab shows."""
    results = [one for one in measures.results if one.key not in ON_FLOW]
    levers = [one for one in measures.levers if one.key not in ON_FLOW]
    return measures.model_copy(update={"results": results, "levers": levers})


def _measure(row: dict[str, Any]) -> Measure:
    unit, value = str(row.get("unit") or ""), _number(row.get("value"))
    target, slowest, n = _number(row.get("target")), _number(row.get("slowest_tenth")), int_of(row.get("n"))
    lower = row.get("better") != "higher"
    status, tone = _status(row.get("met"), known=value is not None, target=target)
    said = str(row.get("trend"))
    trend: Trend = said if said in TRENDS else "unknown"  # pyright: ignore[reportAssignmentType]
    cases = [_case(case, unit) for case in map(dict_of, list_of(row.get("cases")))]
    days = _days(row, unit)
    top = _top(days, target)
    bound = "" if target is None else shown(target, unit)
    window = str(row.get("window") or "")
    if (day := _day(window)) is not None:
        window = f"{day.day} {day:%b}"
    return Measure(
        key=str(row.get("key") or ""),
        name=NAMES.get(str(row.get("key")), str(row.get("name") or row.get("key") or "")),
        value=value,
        text="no data" if value is None else shown(value, unit),
        known=value is not None,
        window=", ".join(part for part in (window, f"n {n}" if n and n != value else "") if part),
        slowest="" if slowest is None else f"slowest tenth {shown(slowest, unit)}",
        target="" if not bound else bound if target == 0 else f"at most {bound}" if lower else f"at least {bound}",
        target_value=target,
        top=top,
        top_text=shown(top, unit).removesuffix(" per hour"),
        definition=DEFINITIONS.get(str(row.get("key")), ""),
        status=status,
        tone=tone,
        trend=trend,
        trend_text=TRENDS[trend],
        note=" · ".join(_plain(str(row[part])) for part in ("gap", "note") if row.get(part)),
        next_step=str(row.get("next_step") or "") if status == "missed" else "",
        days=days,
        cases=cases[:MAX_CASES],
        more_cases=max(0, len(cases) - MAX_CASES),
    )


def _channel(row: dict[str, Any]) -> ChannelNow:
    age = _number(row.get("age_hours"))
    name, version, note = (str(row.get(part) or "") for part in ("name", "version", "note"))
    if not version and note == UNREAD:
        version = "unknown"  # never "none yet": sm could not look
    return ChannelNow(
        name=name,
        version=version,
        age="" if age is None or not version else words(age * HOUR),
        note=f"The first {name} has not been published yet." if note == NO_BETA else note,
        href=_link(row.get("url")),
    )


def _parts(data: dict[str, Any]) -> list[TimePart]:
    longest = str(data.get("longest_part") or "")
    found: list[TimePart] = []
    for row in map(dict_of, list_of(data.get("time_parts"))):
        name, minutes, n = str(row.get("name") or ""), _number(row.get("minutes")), int_of(row.get("n"))
        text = "no data" if minutes is None else shown(minutes, "min") + (f" (n {n})" if n else "")
        found.append(TimePart(name=name, minutes=minutes, text=text, longest=bool(name) and name == longest))
    return found


def _verdict(results: list[Measure], unknown: list[str], reading: Reading) -> Verdict:
    targeted = [m for m in results if m.target_value is not None]
    met = [m for m in targeted if m.status == "met"]
    details = [f"Not read: {text}" for text in unknown]
    if not reading.usable:
        details.insert(0, f"This reading is stale, {reading.source.age}.")
    if not targeted:
        return Verdict(tone="neutral", sentence="No result with a target yet.", details=details)
    open_ = sum(m.status == "not measured" for m in targeted)
    sentence = f"{len(met)} of {len(targeted)} targets met{f', {open_} not measured yet' if open_ else ''}."
    tone: Tone = "ok" if len(met) == len(targeted) and not details else "warn"
    return Verdict(tone=tone, sentence=sentence, details=details)


def _group(data: dict[str, Any], name: str) -> list[Measure]:
    return [_measure(row) for row in map(dict_of, list_of(data.get(name))) if row.get("key")]


def _millions(value: object) -> str:
    number = _number(value)
    return "no data" if number is None else shown(number, "M tokens")


def _token_measure(measure: Measure, steps: dict[str, str]) -> Measure:
    """A token measure has no target: it says `approximate`, and what to do once it gets worse."""
    step = steps.get(measure.key, "") if measure.trend == "worse" else ""
    return measure.model_copy(update={"status": "approximate" if measure.known else measure.status, "next_step": step})


def _token_version(row: dict[str, Any]) -> TokenVersion:
    changes, known = int_of(row.get("changes")) or 0, int_of(row.get("changes_known")) or 0
    contents = "not known" if _number(row.get("contents")) is None else _millions(row.get("contents"))
    said = "no change" if not changes else "1 change" if changes == 1 else f"{changes} changes"
    if _number(row.get("contents")) is not None and known < changes:
        contents, said = f"at least {contents}", f"{said}, {known} known"
    kind = str(row.get("kind") or "")
    return TokenVersion(
        version=str(row.get("version") or ""),
        kind="release candidate" if kind == "candidate" else kind,
        cutting=_millions(row.get("cutting")),
        contents=contents,
        changes=said,
        href=_link(row.get("url")),
    )


def _token_versions(rows: list[dict[str, Any]], marks: list[dict[str, Any]]) -> list[TokenVersion]:
    """The versions, newest first, each with the change of the process that came right after it."""
    found = [_token_version(row) for row in rows]
    dates = [time_of(row.get("published_at")) for row in rows]
    for mark in marks:
        at = time_of(mark.get("at"))
        after = next((i for i, date in enumerate(dates) if at is not None and date is not None and date < at), None)
        if at is None or after is None:
            continue
        since, before = (
            [
                value
                for row, date in zip(rows, dates, strict=True)
                if date is not None and start < date <= end and (value := _number(row.get("cutting"))) is not None
            ]
            for start, end in ((at, datetime.max.replace(tzinfo=UTC)), (at - timedelta(days=7), at))
        )
        text = f"{at.astimezone(BERLIN):%-d %b %H:%M}: {mark.get('text')}"
        if since and before:
            text += (
                f". Cutting, median: {shown(median(since), 'M tokens')} since then ({len(since)} so far), "
                f"{shown(median(before), 'M tokens')} in the 7 days before ({len(before)})"
            )
            text += ". Too few to judge" if len(since) < FEW_BUILDS else ""
        found[after] = found[after].model_copy(update={"since": text})
    return found


def _token_issue(row: dict[str, Any]) -> TokenIssue:
    parts = [
        f"size {row['size']}" if row.get("size") else "",
        str(row.get("status") or "").replace("_", " "),
        *(f"{name} {_millions(row.get(name))}" for name in ("building", "reviewing") if _number(row.get(name))),
    ]
    label = " ".join(part for part in (str(row.get("id") or ""), str(row.get("title") or "")) if part)
    return TokenIssue(label=label, tokens=_millions(row.get("tokens")), detail=" · ".join(p for p in parts if p))


def _tokens(data: dict[str, Any]) -> Tokens | None:
    if not isinstance(data.get("tokens"), dict):
        return None
    found = dict_of(data.get("tokens"))
    if found.get("gap"):
        return Tokens(gap=str(found["gap"]))
    steps = {
        str(row.get("key")): str(row.get("next_step") or "")
        for name in ("headline", "measures")
        for row in map(dict_of, list_of(found.get(name)))
    }
    roles = [f"{name} {_figure(n)} %" for name in ROLES if (n := _number(dict_of(found.get("roles")).get(name)))]
    lost = _number(found.get("unattributed"))
    return Tokens(
        split=f"{_millions(found.get('weighted'))} in 7 days: {', '.join(roles)}" if roles else "",
        unattributed="" if lost is None else f"{_figure(lost)} % of the work names no issue and no pull request",
        weights=str(found.get("weights") or ""),
        headline=[_token_measure(m, steps) for m in _group(found, "headline")],
        versions=_token_versions(
            [row for row in map(dict_of, list_of(found.get("versions"))) if row.get("version")],
            [dict_of(row) for row in list_of(data.get("marks"))],
        ),
        measures=[_token_measure(m, steps) for m in _group(found, "measures")],
        issues=[_token_issue(row) for row in map(dict_of, list_of(found.get("beads"))) if row.get("id")],
    )


def build(reading: Reading) -> ReleaseMeasures:
    """The measures from one answer of sm; without one, why there is none."""
    answer, data = reading.answer, reading.data
    if answer.problem is not None or answer.data is None:
        outdated = answer.problem is not None and answer.problem.kind == "outdated"
        said = "The installed sm does not measure releases yet." if outdated else reading.source.problem or "No answer."
        return ReleaseMeasures(
            verdict=Verdict(tone="warn", sentence=said),
            problem=answer.problem,
            source=reading.source,
            read_at=answer.read_at,
        )
    results = _group(data, "results")
    count, goal = int_of(data.get("builds_last_hour")), _number(data.get("builds_target"))
    marks = [(_day(row.get("date")), str(row.get("text") or "")) for row in map(dict_of, list_of(data.get("marks")))]
    return ReleaseMeasures(
        verdict=_verdict(results, [str(text) for text in list_of(data.get("unknown"))], reading),
        builds_last_hour=count,
        builds_target=goal,
        builds_text="unknown" if count is None else f"{count} of {goal:g}" if goal else str(count),
        channels=[_channel(row) for row in map(dict_of, list_of(data.get("channels")))],
        results=results,
        levers=_group(data, "levers"),
        tokens=_tokens(data),
        parts=_parts(data),
        marks=[ProcessMark(day=day, text=text) for day, text in marks if day is not None and text],
        since=_day(data.get("since")),
        source=reading.source,
        read_at=time_of(data.get("read_at")) or answer.read_at,
    )
