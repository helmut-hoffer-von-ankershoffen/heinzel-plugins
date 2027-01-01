"""The card on Today, the bottom bar and the detail pages: pure functions of what sm answered."""

import re
from datetime import datetime
from math import isfinite
from textwrap import wrap

from heinzel import CardWidget, ListEntry, ListWidget

from heinzel_sm import _first, _forecast, _trains
from heinzel_sm._control import HOST_PROBE_UNKNOWN, host_offline
from heinzel_sm._facts import proof_words, short_repo, time_of, urgency, waiting_words, words
from heinzel_sm._flow_page import FlowPage
from heinzel_sm._models import (
    Activity,
    Candidate,
    Chart,
    First,
    Host,
    Job,
    Mood,
    Page,
    PageRow,
    PageSection,
    Problem,
    Queue,
    QueueItem,
    ReleaseGlance,
    Releases,
    RepoActivity,
    Runner,
    Runners,
    Series,
    Span,
    Stage,
    ThisHost,
    Tone,
    Wait,
    Waiting,
    host_image,
    image_note,
    newest_image,
)
from heinzel_sm._overview import plain_blocker
from heinzel_sm._routes import ROUTES

TEXT = 80
BODY = 280
RECENT_JOBS = 20
CONCLUSION_TONES: dict[str, Tone] = {"success": "ok", "failure": "bad"}
NONE = "—"
QUEUE = "Merge queue"
ROLE_WORDS = {"runner-ci": "CI runner", "runner-release": "release runner"}
AVAILABILITY_TONES: dict[str, Tone] = {
    "idle": "ok",
    "online": "ok",
    "busy": "neutral",
    "gated": "warn",
    "offline": "bad",
}
MAIN_TONE: dict[str, Tone] = {"green": "ok", "red": "bad", "running": "neutral", "unknown": "warn"}


def clip(text: str, limit: int) -> str:
    """One line of at most `limit` characters; a cut ends in an ellipsis so it never reads as complete."""
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def _v(version: str | None) -> str:
    return f"v{version}" if version else NONE


UNKNOWN = "unknown"


def when(text: str) -> str:
    """An ISO time of sm as `12 Dec 17:03` in this Mac's time; anything else stays as it is."""
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        return text
    return f"{found.astimezone():%-d %b %H:%M}" if found.tzinfo else text


def _took(start: str, end: str) -> str:
    try:
        minutes = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 60
    except (ValueError, TypeError):
        return ""
    return f"took {words(minutes)}" if minutes >= 0 else ""


MADE = "How hz is made"
"""What all of this is about, for somebody who never heard of sm."""
MOODS: dict[Mood, Tone] = {"good": "ok", "mixed": "warn", "bad": "bad", "unknown": "neutral"}


def flow_widget(value: FlowPage) -> CardWidget | ListWidget:
    """The Flow sentence and the release activity, on a single Today card."""
    first = value.truth.first.get("day")
    if first is None and value.problem is not None:
        card = problem_card(MADE, value.problem)
    else:
        first = first or First(lead=_first.UNKNOWN)
        body = " ".join(filter(None, (_first.spoken(first), _first.after(first))))
        card = CardWidget(title=MADE, body=clip(body, BODY), tone=MOODS[first.mood])
    glance = value.release_glance
    if not glance or not glance.lines:
        return card
    entries: list[ListEntry] = []
    for line in glance.lines:
        title, _, detail = line.partition(" · ")
        entries.append(ListEntry(text=title, detail=detail or None, tone=glance.tone if not entries else "neutral"))
    # The host clamps a card body to three lines. List entries have their own text and detail slots.
    flow = wrap(card.body or "", width=44, break_on_hyphens=False)
    if len(flow) > 2 * (8 - len(entries)):
        flow = wrap(card.body or "", width=TEXT, break_on_hyphens=False)
    for index in range(0, len(flow), 2):
        continuation = flow[index + 1] if index + 1 < len(flow) else None
        entries.append(ListEntry(text=flow[index], detail=continuation, tone=card.tone))
    return ListWidget(title=MADE, size="medium", items=entries)


def problem_card(title: str, problem: Problem) -> CardWidget:
    """A widget that says plainly why there is nothing to show, and what to do."""
    body = problem.message if problem.kind == "outdated" else f"{problem.message} {problem.fix or ''}".strip()
    return CardWidget(title=title, body=clip(body, BODY), tone="warn")


def problem_page(title: str, problem: Problem, commands: list[str]) -> Page:
    """A detail page that is only the problem."""
    if problem.kind == "outdated":
        return Page(title=title, headline=problem.message, tone="warn", commands=commands)
    return Page(title=title, headline=problem.message, tone="warn", problem=problem, commands=commands)


# Releases


def _release_tone(value: Releases) -> Tone:
    if value.blockers or any(candidate.stage == "rejected" for candidate in value.candidates):
        return "bad"
    if value.unread or value.active or value.unproven or (value.published and value.live != value.published):
        return "warn"
    return "ok"


def _release_line(value: Releases) -> str:
    if value.active:
        return f"{_v(value.version)}: {value.phase or 'in flight'}"
    current = next((candidate for candidate in value.candidates if candidate.stage != "accepted"), None)
    if current:
        stage = "awaiting acceptance" if current.stage == "tail running" else current.stage
        return f"{_v(current.version)} · {stage}"
    if value.published:
        return f"{'Published' if 'rc' in value.published else 'Stable'} {_v(value.published)} · no active cut"
    if value.accepted_rc:
        return f"Accepted candidate {_v(value.accepted_rc)}"
    if value.unproven or value.live:
        return f"{'Running' if value.unproven else 'Last verified'} {_v(value.unproven or value.live)}"
    return "No active cut"


def rc_rate_line(value: Releases) -> str | None:
    """SM metric 5b combines stable and candidate Core versions. Only the hourly series separates them."""
    if value.rc_rate is None:
        return None
    count = value.rc_rate.count
    return f"{count:g} Core version{'s' if count != 1 else ''} published in the last 24 h"


def _past_publish_median(candidate: Candidate) -> float | None:
    median = candidate.median_minutes
    if candidate.next_stage == "published" and median is not None and candidate.elapsed_minutes is not None:
        return median if candidate.elapsed_minutes >= median else None
    return None


def _eta_text(candidate: Candidate) -> str:
    """The wait to the next stage from a median, or plainly that there is no estimate."""
    if not candidate.next_stage:
        return ""
    if (past := _past_publish_median(candidate)) is not None:
        return f"published: past the usual {words(past)}"
    if candidate.eta_minutes is None:
        return f"{candidate.next_stage}: no estimate"
    return f"{candidate.next_stage} in about {words(candidate.eta_minutes)}"


def _in_flight(value: Releases) -> list[Candidate]:
    """The declared active cut first, then other known active versions, newest first."""
    found = {c.version: c for c in value.candidates if c.stage not in {"accepted", "rejected"}}
    if value.active and value.version and not any(c.version == value.version for c in value.candidates):
        found[value.version] = Candidate(
            version=value.version,
            stage=value.phase or "in flight",
            elapsed_minutes=value.flight_age_minutes,
            testflight=value.flight_testflight,
        )
    return sorted(
        found.values(),
        key=lambda c: (value.active and c.version == value.version, _trains.order(c.version)),
        reverse=True,
    )


def _publication_hint(candidate: Candidate, blocked: bool) -> str:
    """Only show a remaining publication estimate based on measured request-to-publication history."""
    elapsed, median = candidate.elapsed_minutes, candidate.median_minutes
    if (
        blocked
        or candidate.next_stage != "published"
        or candidate.elapsed_from != "request"
        or elapsed is None
        or median is None
        or not (isfinite(elapsed) and isfinite(median) and elapsed >= 0 and median > 0)
    ):
        return ""
    if elapsed >= median:
        return f"Publication past the usual {words(median)}"
    left = candidate.eta_minutes
    return f"Publication in about {words(left)}" if left is not None and 0 < left <= median else ""


GLANCE_STAGES = {
    "cut",
    "candidate CI",
    "release PR CI",
    "PR recorded",
    "tagged",
    "published",
    "tail running",
    "acceptance",
    "signing",
    "publishing",
    "in flight",
}
FLIGHT_STATES = {
    "archive in progress",
    "upload accepted",
    "upload accepted; group not reported",
    "checks failed",
    "in the internal group",
    "processing",
    "queued",
    "running",
    "pending",
    "in beta testing",
}


def _glance_testflight(status: str) -> str:
    """Only public milestones belong on Today or in the footer."""
    if not status:
        return ""
    if status in FLIGHT_STATES or re.fullmatch(
        r"build [0-9]{1,12} (?:· in the internal group|processing|valid|in beta testing|expired|invalid)", status
    ):
        return f"TestFlight: {status}"
    if re.fullmatch(r"build [0-9]{1,12} [a-z ]{1,20}, not in the internal group", status):
        return "TestFlight: outside internal group"
    if re.fullmatch(
        r"build [0-9]{1,12} of an unpublished tag, internal group only, waiting for the publish since .+", status
    ):
        return "TestFlight: waiting for publication"
    for prefix, label in (("superseded by ", "superseded"), ("step running since ", "running")):
        if status.startswith(prefix):
            return f"TestFlight: {label}"
    return "TestFlight: status unknown"


def _in_flight_glance(value: Releases, active: list[Candidate]) -> ReleaseGlance:
    candidate = active[0]
    elapsed = candidate.elapsed_minutes
    if elapsed is None and candidate.version == value.version:
        elapsed = value.flight_age_minutes
    stage = candidate.stage if candidate.stage in GLANCE_STAGES else "in flight"
    if stage == "tail running":
        stage = "awaiting acceptance"
    blocked = candidate.version == value.version and bool(value.blockers)
    stage = f"blocked at {stage}" if blocked else stage
    count = f" · +{len(active) - 1} in flight" if len(active) > 1 else ""
    length = max(0, TEXT - len(count))
    length -= len(f"Release {_v(candidate.version)} · ")
    age = f" · {words(elapsed)} elapsed" if elapsed is not None and isfinite(elapsed) and elapsed >= 0 else ""
    headline = f"Release {_v(candidate.version)} · {clip(stage, max(1, length - len(age)))}{age}{count}"
    testflight = _glance_testflight(candidate.testflight)
    eta = _publication_hint(candidate, blocked)
    return ReleaseGlance(
        lines=[clip(line, TEXT) for line in (headline, eta, testflight) if line],
        tone="warn" if blocked else "neutral",
    )


def release_glance(value: Releases, now: datetime) -> ReleaseGlance:
    """Use one release snapshot for both surfaces, with acceptance stated on its own line."""
    if value.problem or value.activity_at is None:
        return ReleaseGlance(lines=["Release status unavailable"], tone="warn")
    if is_stale(value.activity_at, now, value.stale_minutes):
        return ReleaseGlance(lines=["Release status is stale"], tone="warn")

    accepted = max((v for v in (value.accepted_rc, value.accepted) if v), key=_trains.order, default=None)
    rejected = max(
        (one.version for one in value.candidates if one.stage == "rejected"), key=_trains.order, default=None
    )
    if active := _in_flight(value):
        glance = _in_flight_glance(value, active)
    elif rejected and (not accepted or _trains.order(rejected) > _trains.order(accepted)):
        glance = ReleaseGlance(lines=[f"Release {_v(rejected)} · rejected"], tone="bad")
    elif (
        value.active
        or value.unread
        or not value.metrics_complete
        or not value.metrics_at
        or is_stale(value.metrics_at, now, value.stale_minutes)
    ):
        glance = ReleaseGlance(lines=["Release status incomplete"], tone="warn")
    else:
        glance = ReleaseGlance(lines=["No release in flight"])
    if accepted:
        status = value.accepted_rc_testflight if accepted == value.accepted_rc else ""
        line = f"Last accepted {_v(accepted)}"
        if status:
            line = f"{line} · {_glance_testflight(status)}"
        return glance.model_copy(update={"lines": [*glance.lines, clip(line, TEXT)]})
    return glance


def _live_tone(value: Releases) -> Tone:
    if value.live is None:
        return "warn" if value.unread else "neutral"
    if not value.running:
        return "neutral"
    return "ok" if value.live == value.published else "warn"


def _version_row(value: Releases, label: str, version: str | None, detail: str, tone: Tone) -> PageRow:
    """A version row; one sm could not read says so, with the reason, instead of naming an older version."""
    if version is None and value.unread:
        return PageRow(label=label, value=UNKNOWN, detail=f"Not read: {value.unread}", tone="warn")
    return PageRow(label=label, value=_v(version), detail=detail, tone=tone)


STAGE_TONES: dict[str, Tone] = {"success": "ok", "published": "ok", "merged": "ok", "failure": "bad"}
SHARD = "shard "
TESTFLIGHT_STAGE = "iOS (TestFlight)"
IOS_PHASE = "ios "
IOS_PHASE_LABELS = {
    "lock wait": "Wait for iOS build lock",
    "checkout": "Check out source",
    "archive": "Archive iOS app",
    "verify": "Verify iOS archive",
    "upload": "Upload to TestFlight",
    "wait for publish": "Wait for release publication",
    "ASC listing": "Wait for build in App Store Connect",
    "ASC processing": "App Store Connect processing",
    "internal group": "Add build to internal TestFlight group",
    "What to Test": "Set TestFlight What to Test",
}
TESTFLIGHT_RESULTS: dict[str, tuple[str, Tone]] = {
    "clean": ("Completed", "ok"),
    "success": ("Succeeded", "ok"),
    "completed": ("Completed", "neutral"),
    "running": ("In progress", "neutral"),
    "in_progress": ("In progress", "neutral"),
    "pending": ("Pending", "neutral"),
    "queued": ("Queued", "neutral"),
    "not-clean": ("Failed", "bad"),
    "failure": ("Failed", "bad"),
    "cancelled": ("Cancelled", "warn"),
    "timed_out": ("Timed out", "bad"),
    "skipped": ("Skipped", "neutral"),
}


def _stage_row(stage: Stage) -> PageRow:
    detail = " · ".join(part for part in (when(stage.end) if stage.end else "", _took(stage.start, stage.end)) if part)
    result = stage.result or "not yet"
    tone = STAGE_TONES.get(result.split()[0], "neutral")
    return PageRow(label=stage.name, value=result, detail=detail or None, tone=tone)


def _testflight_stage_row(stage: Stage) -> PageRow:
    """The iOS receipt supplies a result for the overall run and timing spans for its phases."""
    phase = stage.name.startswith(IOS_PHASE)
    name = stage.name.removeprefix(IOS_PHASE)
    label = IOS_PHASE_LABELS.get(name, _name(name)) if phase else name
    result, separator, qualifier = stage.result.strip().partition(", ")
    value, tone = TESTFLIGHT_RESULTS.get(result.lower(), (result, "neutral"))
    start, end = time_of(stage.start), time_of(stage.end)
    if end is not None and (start is None or end >= start):
        detail = _summary(f"Ended {when(stage.end)}", _took(stage.start, stage.end))
        observed = "Finished"
    elif start is not None:
        detail = f"Started {when(stage.start)}"
        observed = "Started"
    else:
        detail = None
        observed = "No status reported"
    if not value:
        value = observed if phase else "No status reported"
    return PageRow(label=label, value=value + separator + qualifier, detail=detail, tone=tone)


def _stage_rows(stages: list[Stage]) -> list[PageRow]:
    """Each stage; the acceptance shards that passed are one line, so only a failing one takes room."""
    shards = [stage for stage in stages if stage.name.startswith(SHARD)]
    rows = [
        _testflight_stage_row(stage) if stage.name == TESTFLIGHT_STAGE else _stage_row(stage)
        for stage in stages
        if not stage.name.startswith((SHARD, IOS_PHASE))
    ]
    if shards:
        other = [stage for stage in shards if stage.result != "success"]
        passed = len(shards) - len(other)
        rows.append(
            PageRow(
                label="Acceptance shards",
                value=f"{passed} of {len(shards)} passed",
                tone="ok" if not other else "warn",
            )
        )
        rows += [_stage_row(stage.model_copy(update={"name": stage.name.removeprefix(SHARD)})) for stage in other]
    return rows


def _tail_row(version: str, state: str) -> PageRow:
    words_of = state.replace("NOT ACCEPTED", "not accepted").replace("ACCEPTED", "accepted")
    tone: Tone = "ok" if words_of == "accepted" else "warn" if words_of.startswith("not") else "neutral"
    return PageRow(label=_v(version), value=words_of, tone=tone)


CHAIN = re.compile(r"^CI release chain: run \d+ (?P<what>[^:]+): (?P<result>\w+)(?P<steps>.*)$")
SHOUTED = re.compile(r"\b[A-Z]{2,}(?:[_-][A-Z]+)+\b")
"""A state code such as `IN_BETA_TESTING` or `NOT-CLEAN`."""


def _ios_line(text: str) -> str:
    """The TestFlight state of the newest build; builds it superseded say nothing any more."""
    parts = [part.removeprefix("ios: ") for part in text.split("; ios: ") if " superseded by " not in part]
    said = "; ".join(parts) or text
    said = re.sub(r"\bbuild ([0-9]+) \([0-9.]+ \(\1\)\)", r"build \1", said)
    return SHOUTED.sub(lambda found: found[0].lower().replace("_", " ").replace("-", " "), said)


def _note_row(line: str) -> PageRow:
    if found := CHAIN.match(line):
        steps = [step.strip() for step in found["steps"].split("·") if step.strip()]
        failed = found["result"] == "failure"
        return PageRow(
            label="Release CI",
            value=f"{found['what']} {'failed' if failed else found['result']}",
            detail=", ".join(steps) or None,
            tone="warn" if failed else "neutral",
        )
    if line.startswith("ios: "):
        status = _ios_line(line.removeprefix("ios: "))
        return PageRow(label="iOS", value=status, tone="warn" if "not clean" in status else "neutral")
    return PageRow(label="Note", value=line)


def _note_rows(notes: list[str]) -> list[PageRow]:
    """The lines from sm: indented ones belong to the line above, and "no release in flight" is already the headline."""
    joined: list[str] = []
    for note in notes:
        if note.startswith(" ") and joined:
            joined[-1] += f" · {note.strip()}"
        elif note.strip() != "no release in flight":
            joined.append(note)
    return [_note_row(line) for line in joined]


def _live_row(value: Releases) -> PageRow:
    if value.unproven:
        detail = proof_words(_v(value.live) if value.live else "")
        return PageRow(label="Running", value=_v(value.unproven), detail=detail, tone="warn")
    if value.live is None and not value.unread:
        return PageRow(label="Live", value="not recorded", detail="No recorded health check")
    at = f"Verified {when(value.live_at.isoformat())} · " if value.live_at else ""
    if value.live and not value.running:
        return _version_row(
            value, "Last verified", value.live, at.removeprefix("Verified ") + "Current version not reported", "neutral"
        )
    return _version_row(value, "Live", value.live, at + "Running version reported", _live_tone(value))


def _candidate_page_row(candidate: Candidate) -> PageRow:
    elapsed = (
        f"{words(candidate.elapsed_minutes)} since {candidate.elapsed_from}"
        if candidate.elapsed_minutes is not None
        else ""
    )
    milestone = "" if candidate.stage == "tail running" and candidate.eta_minutes is None else _eta_text(candidate)
    parts = (elapsed, f"TestFlight: {candidate.testflight}" if candidate.testflight else "", milestone)
    return PageRow(
        label=_v(candidate.version),
        value="Awaiting acceptance" if candidate.stage == "tail running" else candidate.stage.capitalize(),
        detail=" · ".join(part for part in parts if part),
        tone="bad" if candidate.stage == "rejected" else "ok" if candidate.stage == "accepted" else "neutral",
    )


def _candidate_rows(value: Releases, notes: list[PageRow]) -> list[PageRow]:
    ios = {row.value.partition(" ")[0]: row for row in notes if row.label == "iOS"}
    rows: list[PageRow] = []
    for candidate in value.candidates:
        note = ios.pop(_v(candidate.version), None)
        fact = note.value.partition(" ")[2].removeprefix("TestFlight ") if note else candidate.testflight
        row = _candidate_page_row(candidate.model_copy(update={"testflight": fact}))
        rows.append(row.model_copy(update={"href": value.release_links.get(candidate.version)}))
    if value.accepted_rc and not any(c.version == value.accepted_rc for c in value.candidates):
        label = _v(value.accepted_rc)
        note = ios.pop(label, None)
        fact = note.value.partition(" ")[2].removeprefix("TestFlight ") if note else value.accepted_rc_testflight
        rows.append(
            PageRow(
                label=label,
                value="Accepted",
                href=value.release_links.get(value.accepted_rc),
                detail=f"TestFlight: {fact}" if fact else "TestFlight not reported for this build",
                tone="ok",
            )
        )
    return [*rows, *ios.values()]


def _version_rows(value: Releases) -> list[PageRow]:
    live = _live_row(value)
    if value.published and value.published == value.accepted:
        row = _version_row(value, "Published and accepted", value.published, "Release tail accepted", "neutral")
        if value.live == value.published and not value.unproven:
            if value.running:
                detail = live.detail
            elif value.live_at:
                detail = f"Last verified {when(value.live_at.isoformat())} · current version not reported"
            else:
                detail = "Health check recorded · current version not reported"
            return [row.model_copy(update={"detail": detail, "tone": live.tone})]
        return [row.model_copy(update={"detail": None}), live]
    return [
        _version_row(value, "Published", value.published, "Tagged and released", "neutral"),
        PageRow(label="Accepted", value=_v(value.accepted), detail="Release tail accepted"),
        live,
    ]


def releases_page(value: Releases) -> Page:
    """Deployment proof, the builds being delivered and the milestones behind them."""
    commands = ["sm why", "sm release", *([f"sm why {value.newest}"] if value.newest else [])]
    if value.problem is not None:
        return problem_page("Releases", value.problem, commands)
    sections: list[PageSection] = []
    actions = [PageRow(label="Blocker", value=blocker, tone="bad") for blocker in value.blockers]
    if value.next and value.next not in value.blockers and value.next not in commands:
        actions.append(PageRow(label="Next", value=value.next))
    if actions:
        sections.append(PageSection(title="Release actions", rows=actions))
    notes = _note_rows(value.notes)
    builds = _candidate_rows(value, notes)
    if builds:
        sections.append(PageSection(title="Builds and TestFlight", rows=builds))
    sections.append(PageSection(title="Versions", rows=_version_rows(value)))
    if value.newest and (value.stages or value.unread):
        sections.append(
            PageSection(
                title=f"Stages of {_v(value.newest)}",
                preview=0,
                rows=_stage_rows(value.stages),
                empty=f"Not read: {value.unread}" if value.unread else None,
            )
        )
        ios_phases = [_testflight_stage_row(stage) for stage in value.stages if stage.name.startswith(IOS_PHASE)]
        if ios_phases:
            sections.append(
                PageSection(title=f"iOS and TestFlight timings for {_v(value.newest)}", preview=0, rows=ios_phases)
            )
    history = [_tail_row(version, state) for version, state in value.recent]
    if history:
        sections.append(PageSection(title="Recent releases", preview=0, rows=history))
    remaining = [row for row in notes if row.label != "iOS"]
    if remaining:
        sections.append(PageSection(title="From sm", rows=remaining))
    return Page(
        title="Releases",
        headline=_release_line(value),
        tone=_release_tone(value),
        summary=None if value.measures else rc_rate_line(value),
        read_at=value.read_at,
        commands=[*commands, "sm status --releases"] if value.measures else commands,
        sections=sections,
        measures=value.measures,
    )


# This host


def _name(name: str) -> str:
    return name[:1].upper() + name[1:]


def this_host_line(host: ThisHost | None) -> str | None:
    """`This host: Air · CI runner · controller: Mini`, from sm's `this_host`; None when sm names none."""
    if host is None or not host.name:
        return None
    if not host.listed:
        return f"This host: {host.name} · not in config/hosts.toml (read-only)"
    roles = ", ".join(ROLE_WORDS.get(role, role) for role in host.roles) or "no role"
    who = (
        "controller"
        if host.is_driver
        else f"controller: {_name(host.driver)}"
        if host.driver
        else "no controller named"
    )
    return f"This host: {_name(host.name)} · {roles} · {who}"


def _summary(*parts: str | None) -> str | None:
    return " · ".join(part for part in parts if part) or None


# Merge queue


def _eta_words(value: Queue) -> str | None:
    eta = value.eta
    queued = [item for item in value.items if item.state == "queued"]
    if (
        eta is None
        or eta.total_minutes is None
        or not isfinite(eta.total_minutes)
        or eta.total_minutes <= 0
        or not _forecast.supported(value)
        or not queued
        or any(not _forecast.eligible(item) for item in queued)
    ):
        return None
    return f"all merged in about {_minutes(eta.total_minutes)}"


def _stats_words(value: Queue) -> str | None:
    stats = value.stats
    if stats is None:
        return None
    median = (
        f" · {_minutes(stats.queued_to_merged_median_minutes)} as a rule once its tests are green"
        if stats.queued_to_merged_median_minutes
        else ""
    )
    return f"{stats.merged_24h} changes in 24 h, {stats.merged_7d} pull requests in 7 days{median}"


def _eta_of(value: Queue, item: QueueItem) -> str:
    minutes = _forecast.minutes_for(value, item)
    return _minutes(minutes) if minutes is not None else ""


def _main_line(value: Queue) -> str:
    if value.main is None:
        return "main CI unknown"
    if value.main.state == "running":
        return f"main CI running (last {value.main.last_completed})"
    return f"main CI {value.main.state}"


def _queue_tone(value: Queue) -> Tone:
    main = MAIN_TONE[value.main.state] if value.main else "warn"
    if main == "bad" or value.freeze or value.advice:
        return "bad" if main == "bad" else "warn"
    return "warn" if any(item.state != "queued" and not is_idle(item) for item in value.items) else main


GREEN_FOR = re.compile(r"^green checks and unmerged for (?P<age>[^:]+): (?P<why>.+)$")
"""sm's usual reason opens with how long a green PR waits; a card puts that beside the PR so the cause stays visible."""


HEX = re.compile(r" ?\(?\b(?=[0-9a-f]*[0-9])(?=[0-9]*[a-f])[0-9a-f]{8,40}\b\)?")
FAILING = re.compile(r"^checks (?!pending)(?P<checks>[^;]+?)(?:; (?:tests .*|no failing test found in the log))?$")


REASONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"^BLOCKED with green checks for (?P<age>[^:]+): required check contexts missing from the PR rollup: "
            r"(?P<missing>[^;]+).*$"
        ),
        r"blocked for \g<age> though checks are green: GitHub is missing the required check \g<missing>",
    ),
    (re.compile(r"^.*is diverged against main.*$"), "main moved on: update the branch and let CI test it again"),
    (re.compile(r"^.*main's latest run is not green.*$"), "waits until main is fixed"),
    (re.compile(r"^.*(required checks not green: )"), r"\1"),
    (FAILING, r"failing checks: \g<checks>"),
    (re.compile(r"^(checks pending.*)$"), r"\1"),
)
"""sm's known reasons as patterns, each with its words; the first that fits wins."""


def plain_reason(text: str) -> str:
    """The reason from sm without commit ids, test ids and rule names: what holds it and what to do."""
    if match := GREEN_FOR.match(text):
        return f"checks green, unmerged for {match['age']}: {plain_reason(match['why'])}"
    for pattern, said in REASONS:
        if pattern.search(text):
            return pattern.sub(said, text)
    return HEX.sub("", text).replace("not armed: ", "auto-merge not set: ")


STALE_DAYS = 5
"""A pull request that needs work and has sat in the queue this long is idle, not a blocker."""
WAITING = re.compile(r"checks pending|^waiting|pending", re.IGNORECASE)


def is_idle(item: QueueItem) -> bool:
    return item.state != "queued" and item.idle_days is not None and item.idle_days >= STALE_DAYS


def _needs_work(value: Queue) -> list[QueueItem]:
    return [item for item in value.items if item.state != "queued"]


def _badge(item: QueueItem) -> tuple[str, Tone]:
    """The status of a pull request in one or two words and its tone: armed, waiting for CI, not armed, needs work."""
    if item.state != "queued":
        return ("idle" if is_idle(item) else item.state), "neutral" if is_idle(item) else "warn"
    if item.batch_pr:
        return f"In batch #{item.batch_pr}", "neutral"
    if "not armed" in item.reason or item.unarmed:
        return "not armed", "warn"
    if WAITING.search(item.reason):
        return "waiting for CI", "neutral"
    return "armed", "ok"


def _counts(value: Queue) -> str:
    """How many changes wait to get in, need somebody or were left: what every tab counts, else what the queue says."""
    left = sum(is_idle(item) for item in value.items)
    alone = Waiting(all=len(value.items), needs=len(_needs_work(value)) - left, left=left)
    return waiting_words(value.waiting or alone)


FREEZE_SINCE = re.compile(r"since \d\d-\d\d (?P<time>\d\d:\d\d)")
FREEZE_RELEASE = re.compile(r"resume (?P<version>[0-9][0-9.]*(?:rc\d+)?)")


def freeze_words(value: Queue) -> str:
    """Who holds the merge freeze, from sm's words: `Merge freeze: release 0.9.99rc5 cutting since 08:47`."""
    note = value.freeze_note
    since, release = FREEZE_SINCE.search(note), FREEZE_RELEASE.search(note)
    if release is None:
        reason = value.stats.blockers[0] if value.stats and value.stats.blockers else ""
        if reason == "merge freeze (incident)":
            return "Merge freeze (owner unconfirmed)"
        return f"Merge freeze: {reason}" if reason else "Merge freeze is on"
    cutting = " cutting" if "rc" in release["version"] else ""
    return f"Merge freeze: release {release['version']}{cutting}" + (f" since {since['time']}" if since else "")


def _eta_rows(value: Queue) -> list[PageRow]:
    rows: list[PageRow] = []
    if text := _eta_words(value):
        basis = value.eta.basis if value.eta else ""
        rows.append(PageRow(label="Queue estimate", value=text, detail=basis or None))
    if value.stats is not None:
        rows.append(PageRow(label="Merged", value=_stats_words(value) or NONE))
        green = value.main is not None and value.main.last_completed == "green"
        rows += [
            PageRow(label="Blocker", value=plain_blocker(blocker, green), tone="warn")
            for blocker in value.stats.blockers
        ]
    return rows


def _pr_label(item: QueueItem) -> str:
    return f"{short_repo(item.repo)} #{item.number}" if item.repo and item.number else item.key


def _main_wait(item: QueueItem) -> bool:
    return item.state == "queued" and "main's CI run" in item.reason and "has not completed" in item.reason


def _pr_row(value: Queue, item: QueueItem) -> PageRow:
    badge, tone = _badge(item)
    eta = _eta_of(value, item)
    reason = plain_reason(item.reason)
    status = {"armed": "Auto-merge on", "not armed": "Auto-merge off"}.get(badge, badge)
    if item.batch_pr:
        reason = ""
    elif badge == "needs work" and reason == "merge conflicts":
        status, reason = "Resolve conflicts", ""
    elif _main_wait(item) or "is diverged against main" in item.reason:
        green = GREEN_FOR.match(item.reason)
        reason = f"checks green · waited {green['age']}" if green else ""
        if "is diverged against main" in item.reason:
            status = "Update branch" + (" · auto-merge off" if badge == "not armed" else "")
            tone = "warn"
        else:
            status = "Waiting for main"
    elif reason.startswith("required checks not green: "):
        reason = f"Awaiting green checks · {reason.removeprefix('required checks not green: ')}"
        status = "Auto-merge off" if badge == "not armed" else "Checks not green yet"
        tone = "warn"
    elif reason.startswith("failing checks: "):
        status, tone = "Fix failing checks", "bad"
        reason = reason.removeprefix("failing checks: ")
    elif badge == "not armed":
        reason = reason.replace("auto-merge not set: ", "")
    return PageRow(
        label=_pr_label(item),
        value=f"{status} · ETA {eta}" if eta else status,
        detail=" · ".join(part for part in (item.title, reason) if part) or None,
        tone=tone,
        href=item.url or None,
    )


def _main_rows(value: Queue) -> list[PageRow]:
    rows: list[PageRow] = []
    if value.main is not None:
        if value.main.run is not None:
            repo = next((item.repo for item in value.items if item.repo.endswith("/heinzel")), "")
            rows.append(
                PageRow(
                    label="Run",
                    value="open on GitHub" if repo else str(value.main.run),
                    detail=f"commit {value.main.head[:8]}" if value.main.head else None,
                    href=f"https://github.com/{repo}/actions/runs/{value.main.run}" if repo else None,
                )
            )
        rows += [PageRow(label="Failing", value=job, tone="bad") for job in value.main.failing]
    frozen = freeze_on(value)
    rows.append(PageRow(label="Merge freeze", value="on" if frozen else "off", tone="warn" if frozen else "ok"))
    return rows


def freeze_on(value: Queue) -> bool:
    """The freeze flag or a blocker naming the freeze: the Blocker row and the Merge freeze row never disagree."""
    blockers = value.stats.blockers if value.stats else []
    return value.freeze or any("merge freeze" in blocker.lower() for blocker in blockers)


def queue_page(value: Queue) -> Page:
    """The queue with every reason in words, main's CI and the advice."""
    commands = ["sm why", "sm queue list", "sm why main"]
    if value.problem is not None:
        return problem_page(QUEUE, value.problem, commands)
    held = bool(value.stats and value.stats.blockers)
    advice = [PageRow(label="Advice", value=HEX.sub("", line), tone="warn") for line in value.advice]
    # Needs-work entries are outside the merge order. Keep the queue itself in source order.
    attention = [item for item in _needs_work(value) if not is_idle(item)]
    remaining = [item for item in value.items if item.state == "queued" or is_idle(item)]
    waiting = sum(_main_wait(item) for item in value.items)
    rows = [_pr_row(value, item) for item in [*attention, *remaining]]
    if value.waiting and (more := value.waiting.all - len(value.items)) > 0:  # the number above counts them too
        rows.append(PageRow(label=f"{more} more", value="not in sm's queue yet; the tab Pull requests names them"))
    return Page(
        title=QUEUE,
        headline=f"{_counts(value)} · {_main_line(value)}" + (" · merging held" if held else ""),
        tone="warn" if held and _queue_tone(value) != "bad" else _queue_tone(value),
        summary=f"Auto-merge waits for main CI on {waiting} PRs." if waiting > 1 else None,
        read_at=value.read_at,
        commands=commands,
        sections=[
            PageSection(
                title="Pull requests",
                rows=rows,
                empty="Nothing is queued.",
            ),
            *([PageSection(title="Queue history and estimates", rows=told)] if (told := _eta_rows(value)) else []),
            PageSection(title="main", rows=_main_rows(value)),
            *([PageSection(title="Main-red advice", rows=advice)] if advice else []),
        ],
    )


# Runners


def _minutes(value: float | None) -> str:
    if value is None:
        return NONE
    return f"{value * 60:.0f} s" if value < 1 else words(value)


def _runners_tone(value: Runners) -> Tone:
    if not value.registrations_complete:
        return "warn"
    online = [runner for runner in value.runners if runner.status == "online"]
    if not online:
        return "bad"
    if not value.jobs_complete or not value.history_complete:
        return "warn"
    return "warn" if len(online) < len(value.runners) else "ok"


def _online(value: Runners) -> str:
    if not value.registrations_complete:
        return "Runners unknown"
    online = sum(runner.status == "online" for runner in value.runners)
    return f"{online} of {len(value.runners)} online"


def _runners_line(value: Runners) -> str:
    busy = sum(r.busy for r in value.runners if r.status == "online")
    usage = f"{busy} busy" if value.registrations_complete else "Busy count unknown"
    count = len(value.jobs_now)
    jobs = f"{count} GitHub job{'s' if count != 1 else ''}" if value.jobs_complete else "GitHub jobs unknown"
    return f"{usage} · {jobs}"


def _gain(hosted: float | None, own: float | None) -> str:
    if hosted is None or own is None:
        return NONE
    if own <= 0 or hosted <= own:
        return f"{_minutes(own)} vs {_minutes(hosted)} hosted"
    return f"{hosted / own:.1f}x faster ({_minutes(own)} vs {_minutes(hosted)})"


def _faster_tone(hosted: float | None, own: float | None) -> Tone:
    """Self-hosted against hosted: ok when ours is faster, attention when slower, info when unknown or equal."""
    if hosted is None or own is None or hosted == own:
        return "neutral"
    return "ok" if own < hosted else "warn"


def _speed_rows(value: Runners) -> list[PageRow]:
    hosted, own = value.speed_hosted, value.speed_self_hosted
    if hosted is None and own is None:
        return []
    if not any(
        side.wait_median_minutes is not None or side.run_median_minutes is not None for side in (hosted, own) if side
    ):
        return [PageRow(label="Comparison", value="No comparable runs")]
    return [
        PageRow(
            label="macOS job wait",
            value=_gain(hosted.wait_median_minutes if hosted else None, own.wait_median_minutes if own else None),
            detail="Median wait for a runner of the jobs that ran green on both sides",
            tone=_faster_tone(hosted.wait_median_minutes if hosted else None, own.wait_median_minutes if own else None),
        ),
        PageRow(
            label="Full macOS run",
            value=_gain(hosted.run_median_minutes if hosted else None, own.run_median_minutes if own else None),
            detail=f"Median run time · {(own and own.runs) or 0} self-hosted, "
            f"{(hosted and hosted.runs) or 0} hosted runs",
            tone=_faster_tone(hosted.run_median_minutes if hosted else None, own.run_median_minutes if own else None),
        ),
    ]


def _wait_row(label: str, wait: Wait | None) -> PageRow:
    if wait is None:
        return PageRow(label=label, value="No sample")
    count = f"{wait.jobs} jobs" if wait.jobs is not None else None
    if wait.median_minutes is None:
        return PageRow(
            label=label,
            value=count or "No sample",
            detail=f"90th percentile {_minutes(wait.p90_minutes)}" if wait.p90_minutes is not None else None,
        )
    percentile = f"90th percentile {_minutes(wait.p90_minutes)}" if wait.p90_minutes is not None else None
    return PageRow(label=label, value=f"median {_minutes(wait.median_minutes)}", detail=_summary(percentile, count))


def _job_counts(value: Runners) -> str:
    """The outcomes, adding up to the total: an older sm also counts jobs that were skipped or have no outcome."""
    dropped = f"; {value.jobs_dropped} more were cancelled before a Mac took them" if value.jobs_dropped else ""
    text = f"{value.jobs_succeeded} succeeded, {value.jobs_failed} failed, {value.jobs_cancelled} cancelled"
    rest = value.jobs_total - value.jobs_succeeded - value.jobs_failed - value.jobs_cancelled
    return (f"{text}, {rest} skipped or without a result" if rest > 0 else text) + dropped


def _job_row(job: Job) -> PageRow:
    took = _minutes(job.minutes)
    waited = f"waited {_minutes(job.wait_minutes)}" if job.wait_minutes else ""
    parts = (
        short_repo(job.repo),
        job.host or job.runner or job.label,
        when(job.started) if job.started else "",
        f"took {took}" if took != NONE else "",
        waited,
    )
    return PageRow(
        label=job.job,
        value=job.conclusion or NONE,
        detail=" · ".join(part for part in parts if part) or None,
        tone=CONCLUSION_TONES.get(job.conclusion, "neutral"),
    )


STALE_REGISTRATION = "offline, stale registration"
STALE_WHY = (
    "GitHub still lists this runner, but its VM is gone (drained, finished or restarted); "
    "the host's supervisor removes it at its next start"
)


def _runner_row(runner: Runner) -> PageRow:
    """One GitHub runner registration; an offline one is a leftover of an ended VM, never a busy runner."""
    labels = " · ".join(part for part in (runner.host, ", ".join(runner.labels)) if part)
    if runner.status != "online":
        busy = " (GitHub still marks it busy)" if runner.busy else ""
        return PageRow(
            label=runner.name,
            value=STALE_REGISTRATION,
            detail=f"{STALE_WHY}{busy}" + (f" · {labels}" if labels else ""),
            tone="warn",
        )
    return PageRow(label=runner.name, value="busy" if runner.busy else "idle", detail=labels or None, tone="ok")


def _host_row(host: Host, latest: str) -> PageRow:
    """One Mac: its availability, how many VMs are up, and why not more (gated, offline, a second VM not fitting)."""
    roles = ", ".join(ROLE_WORDS.get(role, role) for role in host.roles)
    if host.error:
        return PageRow(
            label=host.name, value=HOST_PROBE_UNKNOWN, detail="Host probe failed; capacity unknown", tone="warn"
        )
    state = "offline" if host_offline(host) else host.availability or "online"
    busy = f" {host.busy_slots}/{host.slots}" if state == "busy" and host.busy_slots is not None and host.slots else ""
    full = host.slots is not None and len(host.vms) >= host.slots
    fine = full and state != "gated"
    why = "" if fine or state == "offline" else "; ".join(host.reasons)
    image, behind = host_image(host, latest)
    parts = [
        roles,
        f"{len(host.vms)} of {host.slots} VMs up" if host.slots and state != "offline" else "",
        image,
        "supervisor down" if host.supervisor == "down" else "",
        "" if host.disk_gb is None else f"{host.disk_gb:.0f} GB free",
        why,
        *(host.warnings if state != "offline" else []),
    ]
    tone = AVAILABILITY_TONES.get(state, "neutral")
    return PageRow(
        label=host.name,
        value=state + busy + (" · old image" if behind else ""),
        detail=" · ".join(part for part in parts if part) or None,
        tone="bad" if host.supervisor == "down" else "warn" if behind and tone != "bad" else tone,
    )


def _vm_rows(hosts: list[Host], latest: str) -> list[PageRow]:
    rows: list[PageRow] = []
    for host in hosts:
        if host.error:
            continue
        for number, vm in enumerate(host.vms, 1):
            note, behind = image_note(vm.golden, latest)
            up = f"up {_minutes(vm.age_minutes)}" if vm.age_minutes is not None else ""
            rows.append(
                PageRow(
                    label=f"{host.name} VM {number}",
                    value=vm.job or "idle",
                    detail=" · ".join(part for part in (up, note) if part) or None,
                    tone="warn" if behind else "ok" if vm.job else "neutral",
                )
            )
    return rows


def _registration_rows(runners: list[Runner]) -> list[PageRow]:
    """One line for the runners that are fine; only an offline registration is listed by name."""
    offline = [runner for runner in runners if runner.status != "online"]
    if not runners:
        return []
    online = len(runners) - len(offline)
    busy = sum(runner.busy for runner in runners if runner.status == "online")
    summary = PageRow(label="Registered", value=f"{online} online, {busy} busy", tone="warn" if offline else "ok")
    return [summary, *(_runner_row(runner) for runner in offline)]


def runners_page(value: Runners) -> Page:
    """Runners, VMs per host, the jobs now and of the last 24 hours, waits and the 7-day speed gain."""
    commands = ["sm status --runners"]
    if value.problem is not None:
        return problem_page("Runners", value.problem, commands)
    speed = _speed_rows(value)
    latest = newest_image(value.hosts, value.golden_latest)
    return Page(
        title="Runners",
        headline=f"Registered runners · {_online(value)} · {_runners_line(value)}",
        tone=_runners_tone(value),
        summary=_summary(
            this_host_line(value.this_host),
            f"{value.jobs_failed} of {value.jobs_total} jobs failed in 24 h"
            if value.history_complete and value.jobs_failed
            else None,
        ),
        read_at=value.read_at,
        commands=commands,
        sections=[
            *(
                [PageSection(title="Host details", preview=0, rows=[_host_row(host, latest) for host in value.hosts])]
                if value.hosts
                else []
            ),
            *([PageSection(title="Speed gain, last 7 days", rows=speed)] if speed else []),
            PageSection(
                title="Self-hosted runners",
                rows=_registration_rows(value.runners) if value.registrations_complete else [],
                empty="sm reports no self-hosted runner."
                if value.registrations_complete
                else "Registration data unavailable.",
            ),
            PageSection(title="VMs", rows=_vm_rows(value.hosts, latest), empty="No VMs reported."),
            PageSection(
                title="Active GitHub jobs",
                rows=[
                    PageRow(
                        label=job.job,
                        value=short_repo(job.repo) or NONE,
                        detail=f"since {when(job.started)}" if job.started else None,
                    )
                    for job in value.jobs_now
                ],
                empty="No active jobs in this sample." if value.jobs_complete else "Job data unavailable.",
            ),
            PageSection(
                title="Waiting for a runner",
                rows=[
                    PageRow(
                        label="Hosted macOS",
                        value=NONE if value.macos_queued is None else f"{value.macos_queued} waiting",
                        detail=_summary(
                            f"median {_minutes(value.macos_wait_median)}"
                            if value.macos_wait_median is not None
                            else None,
                            f"longest {_minutes(value.macos_wait_max)}" if value.macos_wait_max is not None else None,
                        ),
                    ),
                    *(
                        [
                            _wait_row("All hosted jobs, 7 days", value.wait_hosted),
                            _wait_row("All self-hosted jobs, 7 days", value.wait_self_hosted),
                        ]
                        if value.wait_hosted or value.wait_self_hosted
                        else []
                    ),
                ],
            ),
            PageSection(
                title="Job history, last 24 hours",
                preview=2,
                rows=[
                    PageRow(
                        label="Jobs",
                        value=str(value.jobs_total) if value.history_complete else "Incomplete",
                        detail=_job_counts(value) if value.history_complete else None,
                        tone="warn" if value.jobs_failed or not value.history_complete else "ok",
                    ),
                    *[_job_row(job) for job in value.recent if job.conclusion != "skipped"][:RECENT_JOBS],
                ],
            ),
        ],
    )


# Activity

ACTIVITY = "Issues"


def _p(value: Activity, priority: str) -> int:
    """Open issues of PRIORITY; 0 when the tracker was not read (every issue line then says unknown)."""
    return 0 if value.tickets_unknown else value.open_by_priority.get(priority, 0)


def _bugs_beyond(value: Activity) -> str | None:
    """Bugs are issues; more bugs than open issues of a priority means the two count different states. Say so."""
    over = [
        f"{urgency(name)} {count}"
        for name, count in sorted(value.open_bugs_by_priority.items())
        if count > value.open_by_priority.get(name, 0)
    ]
    if value.tickets_unknown or not over:
        return None
    return f"Status open only; bugs in progress or blocked count too in Bugs ({', '.join(over)})"


def _tickets_gone(value: Activity) -> str:
    return f"Issues unknown: the list of issues could not be read ({value.tickets_unknown})."


def _urgent_line(value: Activity) -> str | None:
    if value.tickets_unknown:
        return _tickets_gone(value)
    urgent = value.oldest_urgent
    if urgent is None:
        return None
    age = f" · {urgent.age_days:.0f} d" if urgent.age_days is not None else ""
    return f"Oldest issue to do {urgency(f'P{urgent.priority}')}: {urgent.title or urgent.id}{age}"


def _repo_line(row: RepoActivity, *, tickets_read: bool, prs_read: bool) -> str | None:
    """Summarize activity in this repository; a missing source remains visible."""
    prs = [
        f"{n} {name}"
        for n, name in (
            (row.merged_today, "merged since midnight"),
            (row.opened_today, "opened since midnight"),
        )
        if n
    ]
    tickets = [
        f"{n} {name}"
        for n, name in (
            (row.beads_open, "open"),
            (row.beads_opened_today, "opened since midnight"),
            (row.beads_closed_today, "closed since midnight"),
        )
        if n
    ]
    return _summary(
        "PRs: " + ", ".join(prs) if prs_read and prs else None,
        "issues: unknown" if not tickets_read else "issues: " + ", ".join(tickets) if tickets else None,
    )


def _says_something(row: RepoActivity) -> bool:
    """Whether a repository has anything open or merged to show."""
    counts = (
        row.merged_today,
        row.merged_week,
        row.opened_today,
        row.opened_week,
        row.ready,
        row.needs_work,
        row.pending,
        row.held,
        row.beads_open,
        row.beads_opened_today,
        row.beads_closed_today,
    )
    return any(counts)


def _activity_chart(value: Activity) -> Chart | None:
    """The issues closed on each day. What got in stands on Pull requests, where every change is counted once."""
    if not value.trend or value.tickets_unknown:
        return None
    closed = [float(day.beads_closed) for day in value.trend]
    return Chart(
        title=f"Issues closed, the last {len(closed)} days",
        summary=f"{sum(day.beads_closed for day in value.trend)} closed issues",
        labels=[day.date for day in value.trend],
        series=[Series(name="Closed issues", values=closed)],
    )


def _changes(count: int) -> str:
    return f"{count} change{'' if count == 1 else 's'}"


def _done_row(value: Activity) -> PageRow:
    """How much came to the Macs: the one sum every tab names, else the pull requests an older sm reports."""
    if value.done_day is None:
        return PageRow(
            label="Merged", value=f"{value.merged_today} since midnight", week=f"{value.merged_week} in 7 days"
        )
    week = value.done_week
    return PageRow(
        label="Came to your Macs",
        value=f"{_changes(value.done_day)} in 24 hours",
        week="not known yet" if week is None else f"{_changes(week)} in 7 days",
    )


def _waiting_rows(value: Activity) -> list[PageRow]:
    """What waits to get in, in the words of every tab; which ones and why stands on Pull requests."""
    if value.waiting is None:
        return []
    needs = value.waiting.needs
    tone: Tone = "warn" if needs else "ok"
    said = waiting_words(value.waiting)
    return [PageRow(label="Now", value=said[:1].upper() + said[1:], tone=tone, href=ROUTES["pull-requests"])]


def _issue_lines(value: Activity) -> dict[Span, str]:
    """What the Issues tab says itself: how many came and went, and what is to be done at once. It judges nothing."""
    if value.tickets_unknown:
        gone = _tickets_gone(value)
        return {"day": gone, "week": gone}
    p0 = _p(value, "P0")
    urgent = f" {p0} {'is' if p0 == 1 else 'are'} to be done at once, of any kind, not only bugs." if p0 else ""
    day, week = value.beads_opened_today, value.beads_opened_week
    return {
        "day": f"Issues are counted from midnight on: {day} opened, {value.beads_closed_today} closed.{urgent}",
        "week": f"In 7 days {week} issues were opened and {value.beads_closed_week} closed.{urgent}",
    }


def activity_page(value: Activity) -> Page:
    """Per-repository counts, the 14-day trend and the open pull requests to tap through."""
    commands = ["sm status --activity"]
    if value.problem is not None:
        return problem_page(ACTIVITY, value.problem, commands)
    urgent = value.oldest_urgent
    beads = [
        PageRow(
            label="Opened",
            value=f"{value.beads_opened_today} since midnight",
            week=f"{value.beads_opened_week} in 7 days",
        ),
        PageRow(
            label="Closed",
            value=f"{value.beads_closed_today} since midnight",
            week=f"{value.beads_closed_week} in 7 days",
        ),
        PageRow(
            label="Open, by urgency",
            value=" · ".join(f"{urgency(name)} {count}" for name, count in sorted(value.open_by_priority.items()))
            or NONE,
            detail=_bugs_beyond(value),
            tone="warn" if _p(value, "P0") else "neutral",
        ),
        PageRow(
            label="Open by type",
            value=", ".join(
                f"{count} {kind}" for kind, count in sorted(value.open_by_kind.items(), key=lambda i: -i[1])
            )
            or NONE,
        ),
    ]
    if value.tickets_unknown:
        beads = [PageRow(label="Issues", value=UNKNOWN, detail=_tickets_gone(value), tone="warn")]
    elif urgent is not None:
        beads.append(
            PageRow(
                label=f"Oldest issue to do {urgency(f'P{urgent.priority}')}",
                value=urgent.title or urgent.id,
                detail=", ".join([f"{urgent.age_days:.0f} days open"] * (urgent.age_days is not None) + [urgent.id]),
                tone="warn",
            )
        )
    p0 = _p(value, "P0")
    headline = (
        f"Pull requests since midnight: {value.merged_today} merged, {value.opened_today} opened"
        if value.prs_complete
        else "Not every pull request could be read"
    )
    if p0:
        # Issues of every kind, not bugs: the Bugs chart counts only bugs, so its P0 can read 0 beside this
        headline += f" · {p0} open issue{'s' if p0 != 1 else ''} to do at once, of any kind, not only bugs"
    return Page(
        title=ACTIVITY,
        headline=headline,
        tone="warn" if p0 or not value.prs_complete else "ok",
        summary=_urgent_line(value),
        lines=_issue_lines(value),
        read_at=value.read_at,
        commands=commands,
        chart=_activity_chart(value),
        sections=[
            PageSection(
                title="Pull requests",
                rows=[
                    _done_row(value),
                    PageRow(
                        label="Opened",
                        value=f"{value.opened_today} since midnight",
                        week=f"{value.opened_week} in 7 days",
                    ),
                    *_waiting_rows(value),
                ]
                if value.prs_complete
                else [PageRow(label="PR totals", value="Incomplete", tone="warn")],
            ),
            PageSection(title="Issues", rows=beads),
            PageSection(
                title="Per repository",
                preview=0,
                rows=[
                    PageRow(
                        label=short_repo(row.repo),
                        value=f"{row.merged_today} merged since midnight · {row.merged_week} in 7 days"
                        if value.prs_complete
                        else "Partial PR data",
                        detail=_repo_line(row, tickets_read=value.tickets_unknown is None, prs_read=value.prs_complete),
                    )
                    for row in value.repos
                    if _says_something(row)
                ],
                empty="sm reports no repository.",
            ),
        ],
    )


# How old the facts are

JUST_NOW = "under 1 min ago"


def age_words(read_at: datetime, now: datetime) -> str:
    """`under 1 min ago`, `4 min ago` or `3 h ago`: the words of every other age on the page."""
    minutes = max(0, int((now - read_at).total_seconds() // 60))
    if minutes < 1:
        return JUST_NOW
    return f"{minutes} min ago" if minutes < 90 else f"{minutes // 60} h ago"  # noqa: PLR2004


def is_stale(read_at: datetime | None, now: datetime, stale_minutes: int) -> bool:
    """Whether facts read at `read_at` are older than `stale_minutes`."""
    return read_at is not None and (now - read_at).total_seconds() > stale_minutes * 60


def aged_page(page: Page, now: datetime, stale_minutes: int) -> Page:
    """A page whose facts are stale says so above everything else."""
    if not is_stale(page.read_at, now, stale_minutes) or page.read_at is None:
        return page
    words = age_words(page.read_at, now)
    note = f"Stale: these facts are from {words}; the snapshot producer may have stopped."
    summary = f"{note} {page.summary}" if page.summary else note
    lines = {span: f"{note} {line}" for span, line in page.lines.items()}
    return page.model_copy(update={"tone": "warn" if page.tone != "bad" else "bad", "summary": summary, "lines": lines})
