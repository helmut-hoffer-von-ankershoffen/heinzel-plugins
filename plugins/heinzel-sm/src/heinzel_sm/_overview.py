"""The Overview page from the five snapshot files; every figure says what it counts, none is invented.

A fact whose source is stale or failed reads `unknown` (never an old version as if current); a fact with no source yet
reads `not available yet`. Releases and their times come from `sm release` and `sm status --activity` (the published
GitHub releases and the merged pull requests), the release in flight and the queue from `sm why` and
`sm queue list`, hosts from `sm status --runners`.
"""

import re
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from pydantic import ValidationError

from heinzel_sm import (
    _candidates,
    _connections,
    _flow,
    _flow_wire,
    _forecast,
    _handoffs,
    _metrics,
    _pace,
    _rc_eta,
    _rc_phases,
    _rc_status,
    _read,
)
from heinzel_sm._facts import (
    MINUTE,
    Reading,
    dict_of,
    int_of,
    list_of,
    live_rows,
    needs_work,
    proof_gap,
    proof_words,
    release_rows,
    running_version,
    short_repo,
    time_of,
    words,
)
from heinzel_sm._models import (
    Box,
    Cell,
    DeliveryRow,
    Event,
    Host,
    HostSquares,
    HostUsage,
    MemoryPart,
    Overview,
    PageRow,
    PullLine,
    RunnersGlance,
    SlotRow,
    SmSettings,
    SquareState,
    Tone,
    Verdict,
    Wait,
    host_image,
    image_note,
    newest_image,
    runner_host,
)
from heinzel_sm._read import runner_gaps
from heinzel_sm._routes import ROUTES
from heinzel_sm._sm import Answer, SmClient
from heinzel_sm._stage import promotions, was_candidate

NOT_RECORDED = "live version not recorded on this host"
"""sm names a live version only from this Mac's own records: an empty one says nothing about the Mini."""
EVENTS = 40
NEXT_ITEMS = 12
PULLS = 4
STAGE_VERSIONS = 4
"""How many of the newest releases get their stages read for the cut-to-published time."""
PRODUCT_REPOS = {"Core": "heinzel", "sm": "steuermaschine", "Plugins": "heinzel-plugins"}
RELEASE_WORDS = {"ACCEPTED": "accepted"}
IN_FLIGHT = {"ready": "ready", "pending": "in CI"}
"""sm's states of a pull request that waits on nobody, in words."""


def plain_blocker(blocker: str, main_green: bool) -> str:
    """Sm's blocker in words; a held queue beside a green main says both, so neither reads as wrong."""
    # The unscoped legacy freeze file is shared by incident holds and normal release cuts.
    if blocker == "merge freeze (incident)":
        return "merge freeze (owner unconfirmed)"
    found = re.fullmatch(r"main red: pinned failure run (\d+)", blocker)
    if not found:
        return blocker
    if main_green:
        return f"an earlier failure on main (run {found[1]}) still holds it, though main's latest run is green"
    return f"main is red (run {found[1]})"


def _since(live_at: datetime | None, now: datetime) -> str:
    return f"for {words((now - live_at).total_seconds() / MINUTE)}" if live_at is not None else ""


def _recorded(releases: Reading) -> str:
    """The newest version with a recorded health proof."""
    return str(dict_of(releases.data.get("state")).get("live") or releases.data.get("live") or "")


def core_label(version: str) -> str:
    """Identify the channel of historical evidence without implying a current installation."""
    parsed = _flow_wire.version(version)
    return "Core" if not parsed else "Core RC" if "rc" in parsed else "Core stable"


def _live_note(releases: Reading, at: datetime | None, now: datetime) -> str:
    """Since when it is live, or that the version running now has no recorded health proof."""
    gap = proof_gap(releases.data)
    if gap is not None:
        return f"running, {proof_words(gap)}"
    if not running_version(releases.data):
        when = f" {words((now - at).total_seconds() / MINUTE)} ago" if at and at <= now else ""
        return f"last verified{when}"
    return f"live {_since(at, now)}".strip()


def core_live(releases: Reading) -> tuple[str | None, datetime | None]:
    """The version live on the Mini and since when, only from a fresh `sm release`; what runs there now comes first."""
    if not releases.usable:
        return None, None
    version = running_version(releases.data) or _recorded(releases) or None
    at = next((at for row, at in live_rows(release_rows(releases)) if row.version == version), None)
    return version, at


def _published(releases: Reading) -> str:
    return str(dict_of(releases.data.get("state")).get("published") or releases.data.get("published") or "")


def published_version(releases: Reading) -> str:
    """The newest published Core version, as `sm release` says it."""
    return _published(releases)


def core_next(why: Reading, releases: Reading | None = None) -> tuple[str, str, Tone]:
    """What is expected next for Core: `(headline, detail, tone)`, from `sm why`."""
    if not why.usable:
        return "unknown", f"The release state: {why.why_not}.", "neutral"
    flight = dict_of(why.data.get("release"))
    version = _flow_wire.version(flight.get("version"))
    if flight.get("active") and version:
        phase = str(flight.get("phase") or "").strip()
        return f"{version}{f', {phase}' if phase else ''}", "", "ok"
    if releases and releases.usable and (cut := _flow_wire.version(releases.data.get("candidate"))):
        return f"{cut} in flight", "Stage not reported", "neutral"
    return "none in flight", "", "neutral"


def queue_words(queue: Reading) -> str | None:
    """The merge queue in a clause, or None when it cannot be told."""
    if not queue.usable:
        return None
    stats = dict_of(queue.data.get("stats"))
    queued = int_of(stats.get("queued"))
    if not queued:
        return None
    return f"{queued} pull request{'s' if queued != 1 else ''} queued"


def _verdict(releases: Reading, why: Reading, queue: Reading, main: Answer, now: datetime) -> Verdict:
    version, at = core_live(releases)
    details: list[str] = []
    tone: Tone = "ok"
    if version:
        name = core_label(version) if not running_version(releases.data) else "Core"
        use = f"{name} {version} {_live_note(releases, at, now)}."
        if proof_gap(releases.data) is not None:
            tone = "warn"
        elif not running_version(releases.data):
            tone = "neutral"
    elif releases.usable:
        published = _published(releases)
        use = f"{f'Core {published} is released; ' if published else ''}{NOT_RECORDED}."
        use, tone = use[:1].upper() + use[1:], "neutral"
    else:
        use, tone = f"Live version unknown: {releases.why_not}.", "warn"
        last = str(dict_of(releases.data.get("state")).get("live") or "")
        if last:
            details.append(f"Last known live: Core {last}, as of {releases.source.age.removesuffix(' old')} ago.")
    headline, _, _ = core_next(why)
    if headline == "unknown":
        following = f"Release state unknown: {why.why_not}."
        tone = "warn"
    elif headline == "none in flight" and (
        cut := _flow_wire.version(releases.data.get("candidate")) if releases.usable else ""
    ):
        following = f"Core {cut} release candidate in flight."
    elif headline == "none in flight":
        clause = queue_words(queue)
        following = f"{clause}." if clause else ""
    else:
        following = f"Releasing Core {headline}."
    stats = dict_of(queue.data.get("stats")) if queue.usable else {}
    blockers = [str(item) for item in list_of(stats.get("blockers"))]
    if blockers:
        details.append(f"Merging is blocked: {plain_blocker(blockers[0], main_green(main))}.")
        tone = "warn" if tone in ("ok", "neutral") else tone
    return Verdict(tone=tone, sentence=f"{use} {following}".rstrip(), details=details)


def main_green(main: Answer) -> bool:
    """Whether main's latest completed run succeeded, from `sm why main`."""
    runs = [dict_of(run) for run in list_of((main.data or {}).get("runs"))]
    done = next((run for run in runs if run.get("status") == "completed"), None)
    return done is not None and done.get("conclusion") == "success"


def _open_prs(activity: Reading, repo: str) -> list[dict[str, Any]] | None:
    """The open pull requests of a repository, when sm lists them."""
    if not activity.usable:
        return None
    return [
        row
        for row in map(dict_of, list_of(dict_of(activity.data.get("prs")).get("open_list")))
        if str(row.get("repo", "")).endswith(f"/{repo}")
    ]


def _merged_week(activity: Reading, repo: str) -> int | None:
    """Pull requests a repository merged in the last 7 days, when sm counts them."""
    if not activity.usable:
        return None
    for row in list_of(dict_of(activity.data.get("prs")).get("repos")):
        if str(dict_of(row).get("repo", "")).endswith(f"/{repo}"):
            return int_of(dict_of(row).get("merged_week"))
    return None


def _pr_sub(activity: Reading, repo: str) -> str:
    rows = _open_prs(activity, repo)
    if rows is None:
        return f"PRs: unknown ({activity.why_not})"
    needs = sum(row.get("state") == "needs work" for row in rows)
    merged = _merged_week(activity, repo)
    pending = sum(row.get("state") == "pending" for row in rows)
    text = "1 PR open" if len(rows) == 1 else f"{len(rows)} PRs open"
    text += f", {needs_work(needs)}" if needs else ""
    text += f", {pending} in CI" if pending else ""
    return text + (f", {merged} merged in 7 d" if merged is not None else "")


def _pulls(activity: Reading, queue: Reading, repo: str) -> list[PullLine]:
    """A repository's pull requests on their way: the queued ones first, then those ready or in CI."""
    if not activity.usable:
        return []
    rows = _open_prs(activity, repo) or []
    queued: set[int] = set()
    if queue.usable:
        for entry in map(dict_of, list_of(queue.data.get("entries"))):
            if entry.get("status") == "queued" and str(entry.get("repo", "")).endswith(f"/{repo}"):
                pr = str(entry.get("pr") or "")
                if pr.isdecimal():
                    queued.add(int(pr))
    found: list[PullLine] = []
    listed: set[int] = set()
    for row in sorted(rows, key=lambda row: row.get("number") not in queued):
        found_number = int_of(row.get("number"))
        if found_number is None or (found_number not in queued and row.get("state") not in IN_FLIGHT):
            continue
        number = found_number
        listed.add(number)
        url = str(row.get("url") or "")
        found.append(
            PullLine(
                label=f"#{number} {row.get('title') or ''}".strip(),
                state="queued" if number in queued else IN_FLIGHT[str(row.get("state"))],
                href=url if url.startswith("https://") else None,
            )
        )
    found += [PullLine(label=f"#{number}", state="queued") for number in sorted(queued - listed)]
    return sorted(found, key=lambda line: line.state != "queued")


def _delivery(releases: Reading, why: Reading, queue: Reading, activity: Reading, now: datetime) -> list[DeliveryRow]:
    """One row per product: the next release, what is live, and the pull requests on their way."""
    version, at = core_live(releases)
    if version:
        unproven = proof_gap(releases.data) is not None
        observed = running_version(releases.data)
        note = _live_note(releases, at, now)
        live = Cell(
            text=version,
            detail=note if observed else note.removeprefix("last verified").strip(),
            tone="warn" if unproven else "ok" if observed else "neutral",
            heading="Running" if unproven else "" if observed else "Last verified",
        )
    elif releases.usable:
        live = Cell(text="not recorded", state="unknown", detail=NOT_RECORDED)
    else:
        live = Cell(text="unknown", state="unknown", detail=releases.why_not)
    rows: list[DeliveryRow] = []
    for product, repo in PRODUCT_REPOS.items():
        pulls = _pulls(activity, queue, repo)
        coming = f"{len(pulls)} PR{'s' if len(pulls) != 1 else ''} in flight" if activity.usable else ""
        next_cell = None
        if product == "Core":
            headline, _, tone = core_next(why, releases)
            if headline == "none in flight":
                next_cell = Cell(text="not started", detail=coming)
            else:
                next_cell = Cell(
                    text=headline, state="unknown" if headline == "unknown" else "known", detail=coming, tone=tone
                )
        rows.append(
            DeliveryRow(
                product=product,
                sub=_pr_sub(activity, repo),
                next=next_cell,
                live=live if product == "Core" else None,
                pulls=pulls[:PULLS],
                more=max(0, len(pulls) - PULLS),
            )
        )
    return rows


def _failed_jobs(runners: Reading) -> list[Event]:
    """Self-hosted jobs of the last 24 hours that failed, at the time they ended."""
    if not runners.usable:
        return []
    found: list[Event] = []
    for job in map(dict_of, list_of(dict_of(runners.data.get("jobs_24h")).get("jobs"))):
        start = time_of(job.get("started"))
        if job.get("conclusion") != "failure" or job.get("hosted") or start is None:
            continue
        minutes = job.get("minutes")
        end = start + timedelta(minutes=float(minutes)) if isinstance(minutes, int | float) else start
        where = f" on {job['host']}" if job.get("host") else ""
        text = f"{job.get('job', 'A job')} failed{where}"
        found.append(Event(at=end, text=text, kind="failure", tone="bad", href=ROUTES["machines"]))
    return found


def _releases_out(releases: Reading, activity: Reading) -> list[Event]:
    """Published releases; a Core version this Mac saw going live says so at that time instead.

    A plain candidate comes to Beta first and is released by its promotion.
    """
    live = live_rows(release_rows(releases)) if releases.usable else []
    went = {f"v{row.version}": at for row, at in live}
    events = [Event(at=at, text=f"Core {row.version} live", tone="ok", href=ROUTES["releases"]) for row, at in live]
    found = _metrics.published(activity) if activity.usable else []
    plain = promotions(activity.data) if activity.usable else {}
    for product, tag, at in found:
        version = tag.removeprefix("v")
        released: datetime | None = at
        if product == "Core" and version in plain:
            events.append(Event(at=at, text=f"Core {tag} on Beta", tone="ok", href=ROUTES["releases"]))
            released = plain[version]
        if released is not None and not (product == "Core" and tag in went):
            events.append(Event(at=released, text=f"{product} {tag} released", tone="ok", href=ROUTES["releases"]))
    return events


def _merges(activity: Reading) -> list[Event]:
    if not activity.usable:
        return []
    found: list[Event] = []
    for row in map(dict_of, list_of(dict_of(activity.data.get("prs")).get("merged_list"))):
        at = time_of(row.get("merged_at"))
        if at is None:
            continue
        url = str(row.get("url") or "")
        text = f"Merged {short_repo(str(row.get('repo', '')))} #{row.get('number')}: {row.get('title') or ''}"
        href = url if url.startswith("https://") else None
        found.append(Event(at=at, text=text.rstrip(": "), kind="merge", tone="ok", href=href))
    return found


def _green_runs(main: Answer) -> list[Event]:
    found: list[Event] = []
    for run in map(dict_of, list_of((main.data or {}).get("runs"))):
        end = time_of(run.get("completed_at") or run.get("completedAt") or run.get("completed"))
        at = end or time_of(run.get("created"))
        if at is not None and run.get("conclusion") == "success":
            text = "main CI passed" if end else "main CI started · later passed"
            found.append(Event(at=at, text=text, kind="run", tone="ok"))
    return found


def _events(releases: Reading, runners: Reading, activity: Reading, main: Answer, now: datetime) -> list[Event]:
    """What happened, good and bad, newest first: releases, merges, green runs of main and failed jobs."""
    found = _releases_out(releases, activity) + _merges(activity) + _green_runs(main) + _failed_jobs(runners)
    return sorted((event for event in found if event.at <= now), key=lambda event: event.at, reverse=True)[:EVENTS]


# What is next, with its ETA


def _cut_median(releases: Reading, activity: Reading, stages: dict[str, Answer]) -> float | None:
    """The median minutes from a release's first stage to its publish, over the releases whose stages were read."""
    out = {tag.removeprefix("v"): at for product, tag, at in _metrics.published(activity) if product == "Core"}
    if releases.usable:
        for row, at in live_rows(release_rows(releases)):
            out.setdefault(row.version, at)
    found = [m for version, read in stages.items() if (m := _metrics.cut_minutes(read, out.get(version))) is not None]
    return median(found) if found else None


def _held(queue: Reading, main: Answer) -> str:
    """Why merging is held, in words; empty when it is not."""
    blockers = list_of(dict_of(queue.data.get("stats")).get("blockers")) if queue.usable else []
    return plain_blocker(str(blockers[0]), main_green(main)) if blockers else ""


def _release_next(why: Reading, cut: float | None, held: str, now: datetime) -> PageRow:
    """The release in flight with its ETA; one that has not started has no time, as nothing says when it is cut."""
    headline, _, tone = core_next(why)
    value = "not started" if headline == "none in flight" else headline
    eta: datetime | None = None
    parts: list[str] = []
    if cut is None:
        parts.append("No estimate: no release stages were read.")
    elif headline == "none in flight":
        parts.append(f"Once cut, a release takes about {words(cut)}.")
    elif headline != "unknown":
        age = dict_of(why.data.get("release")).get("age_minutes")
        if not isinstance(age, int | float) or isinstance(age, bool) or age < 0:
            return PageRow(
                label="Core release", value=value, tone=tone, detail="Start time unknown.", href=ROUTES["releases"]
            )
        left = cut - float(age)
        expected = why.answer.read_at + timedelta(minutes=left)
        if expected > now:
            eta = expected
            parts.append(f"A release takes about {words(cut)} from its start.")
        else:
            parts.append(f"Running longer than the usual {words(cut)}.")
    if held and headline == "none in flight":
        parts.append(f"Held: {held}.")
    return PageRow(
        label="Core release",
        value=value,
        detail=" ".join(parts) or None,
        eta=eta,
        tone=tone,
        href=ROUTES["releases"],
    )


def _next_rows(
    why: Reading, queue: Reading, main: Reading, cut: float | None, now: datetime
) -> tuple[list[PageRow], dict[tuple[str, int], PageRow]]:
    """One forecast per repository and PR, also used by the interactive workflow."""
    held = _held(queue, main.answer)
    rows = [_release_next(why, cut, held, now)]
    by_pr: dict[tuple[str, int], PageRow] = {}
    if not queue.usable:
        return rows, by_pr
    value = _read.queue_snapshot(why.answer, queue.answer, main.answer, {})
    value = _forecast.project(value, queue.answer.read_at, now)
    for item in value.items:
        if item.state != "queued":
            continue
        eta = _forecast.deadline(value, item, now) if main.usable and why.usable else None
        detail = None if eta else "No estimate yet."
        if item.batch_pr:
            detail = f"In batch #{item.batch_pr}"
        elif held:
            detail = f"Held: {held}."
        elif item.unarmed or "not armed" in item.reason:
            detail = "Auto-merge off"
        row = PageRow(
            label=f"{short_repo(item.repo)} #{item.number}"
            if item.repo and item.number
            else f"Pull request {item.key}",
            value="merge",
            detail=detail,
            eta=eta,
            tone="warn" if held else "neutral",
            href=ROUTES["pull-requests"],
        )
        rows.append(row)
        if item.repo and item.number:
            by_pr[item.repo, item.number] = row
    return rows[:NEXT_ITEMS], by_pr


# Runners


def _state(host: Host, index: int) -> tuple[SquareState, str]:
    """The state of VM slot `index` of a host, and why."""
    vm = host.vms[index] if index < len(host.vms) else None
    reason = host.error or (host.reasons[0] if host.reasons else "")
    if host.availability == "offline" or host.error:
        return "unknown", "host not read" if host.error else "offline"
    if vm is not None:
        return ("busy", vm.job) if vm.job else ("idle", "VM up, no job")
    if host.reasons or host.availability == "gated":
        return "held", reason
    return "free", "free"


def _gb(value: float) -> str:
    return f"{value:.0f} GB" if value == round(value) else f"{value:.1f} GB"


def _reasons(host: Host) -> list[str]:
    """Why a host takes no more; that another VM would not fit says nothing once every VM it may run is up."""
    full = host.slots is not None and len(host.vms) >= host.slots
    return [reason for reason in host.reasons if not (full and reason.startswith("memory:"))]


def _cores(host: Host, slots: int) -> list[Box]:
    """One square per core: each VM slot's share, then the host's own."""
    if not host.cores or not host.vm_cpu:
        return []
    boxes: list[Box] = []
    for index in range(slots):
        state, caption = _state(host, index)
        boxes.append(Box(name=f"VM {index + 1}", state=state, squares=host.vm_cpu, caption=caption))
    rest = host.cores - slots * host.vm_cpu
    if rest > 0:
        boxes.append(Box(name="host", state="host", squares=rest))
    return boxes


def _memory(host: Host, slots: int) -> tuple[list[MemoryPart], str]:
    """Each VM slot's memory and what is left, in GB, with the sum that VMs up reserve."""
    if not host.mem_gb or not host.vm_mem_gb:
        return [], ""
    parts = [MemoryPart(name=f"VM {i + 1}", gb=host.vm_mem_gb, state=_state(host, i)[0]) for i in range(slots)]
    reserved = sum(part.gb for part in parts if part.state in ("busy", "idle"))
    rest = host.mem_gb - slots * host.vm_mem_gb
    if rest > 0:
        parts.append(MemoryPart(name="macOS", gb=rest, state="host"))
    return parts, f"{_gb(reserved)} of {_gb(host.mem_gb)} reserved by VMs"


def _slots(host: Host, slots: int, latest: str) -> list[SlotRow]:
    rows: list[SlotRow] = []
    for index in range(slots):
        state, caption = _state(host, index)
        vm = host.vms[index] if index < len(host.vms) else None
        if vm is None:
            rows.append(
                SlotRow(name=f"VM {index + 1}", state=state, text="no VM", detail="" if caption == "free" else caption)
            )
            continue
        note, _ = image_note(vm.golden, latest)
        up = f"up {words(vm.age_minutes)}" if vm.age_minutes is not None else ""
        rows.append(
            SlotRow(
                name=f"VM {index + 1}",
                state=state,
                text=vm.job or "waiting for a job",
                detail=" · ".join(part for part in (up, note) if part),
            )
        )
    return rows


SIZING_HINT = (
    "How to read: dark bars while the CPU line runs near the top or the pressure strip is amber or red mean the VMs "
    "are too big or this host is overloaded; few dark bars and a low CPU line mean capacity is unused."
)


def _percent(share: float | None) -> str:
    return f"{round((share or 0) * 100)} %"


def load_line(usage: HostUsage | None) -> str:
    """The host's CPU busy (mean, p95) and memory pressure shares over 24 h, as sm reports them; empty without them."""
    if usage is None:
        return ""
    parts: list[str] = []
    if usage.cpu_busy_avg is not None and usage.cpu_busy_p95 is not None:
        source = {"load": " (from load)", "mixed": " (partly from load)"}.get(usage.cpu_from, "")
        parts.append(f"Host CPU busy{source}: {usage.cpu_busy_avg:.0f} % on average, p95 {usage.cpu_busy_p95:.0f} %")
    if usage.pressure_normal is not None:
        parts.append(
            f"memory pressure normal {_percent(usage.pressure_normal)}, warn {_percent(usage.pressure_warn)}, "
            f"critical {_percent(usage.pressure_critical)} of the samples"
        )
    return "; ".join(parts) + "." if parts else ""


def _host_squares(host: Host, latest: str) -> HostSquares:
    role = " · ".join(
        "CI" if role == "runner-ci" else "release" if role == "runner-release" else role for role in host.roles
    )
    if host.error or host.availability == "offline":
        word = "status unknown" if host.error else "offline"
        reason = "Supervisor down" if host.supervisor == "down" else ""
        return HostSquares(
            name=host.name,
            role=role,
            word=word,
            tone="warn" if host.error else "bad",
            reason="Host probe failed; capacity unknown" if host.error else reason,
            sizes="unknown",
            summary=f"{host.name}: {word}",
        )
    slots = max(host.slots or 0, len(host.vms))
    tone: Tone = "warn" if host.availability == "gated" else "ok"
    cores_row = _cores(host, slots)
    memory_row, memory_total = _memory(host, slots)
    busy = sum(box.squares for box in cores_row if box.state == "busy")
    summary = f"{host.name}: {host.availability or 'unknown'}"
    if host.cores:
        summary += f", {busy} of {host.cores} cores in a job"
    if memory_total:
        summary += f", memory {memory_total}"
    image, behind = host_image(host, latest)
    if image:
        summary += f", {image}"
    return HostSquares(
        name=host.name,
        role=role,
        word=host.availability or "unknown",
        tone=tone,
        reason="; ".join(_reasons(host)),
        cores=cores_row,
        memory=memory_row,
        memory_total=memory_total,
        vms=_slots(host, slots, latest),
        history=host.history,
        load=load_line(host.usage),
        hint=SIZING_HINT
        if host.usage and (host.usage.cpu_busy_avg is not None or host.usage.pressure_normal is not None)
        else "",
        sizes="host" if cores_row else "unknown",
        summary=summary,
        image=image,
        behind=behind,
    )


def glance(hosts: list[Host], named: str) -> RunnersGlance:
    """Every host as squares and bars, in its own reported sizes."""
    projected = [runner_host(host) for host in hosts]
    latest = newest_image(projected, named)
    drawn = [_host_squares(host, latest) for host in projected]
    hinted = next((index for index, host in enumerate(drawn) if host.hint), None)
    drawn = [
        host.model_copy(update={"hint": ""}) if host.hint and index != hinted else host
        for index, host in enumerate(drawn)
    ]
    cores = [box for host in drawn for box in host.cores]
    total = sum(box.squares for box in cores)

    def count(state: str) -> int:
        return sum(box.squares for box in cores if box.state == state)

    unknown = f", {count('unknown')} not known" if count("unknown") else ""
    line = (
        f"{total} cores: {count('busy')} in a job, {count('idle')} in idle VMs, {count('held')} held, "
        f"{count('free')} free to start a VM, {count('host')} kept by the hosts{unknown}."
        if total
        else ""
    )
    caption = "Squares and bars show what VMs reserve, not measured load. Sizes are read from each host."
    if drawn and not total:
        caption += " Host sizes are unavailable."
    return RunnersGlance(line=line, caption=caption, hosts=drawn)


def _runners(runners: Reading) -> RunnersGlance:
    if not runners.usable:
        reason = "the last refresh failed" if runners.data.get("_refresh_failed") is True else runners.why_not
        return RunnersGlance(line=f"Runners unknown: {reason}.", state="unknown")
    raw = [dict_of(item) for item in list_of(runners.data.get("hosts"))] or (
        [dict_of(runners.data["host"])] if runners.data.get("host") else []
    )
    try:
        hosts = [Host.model_validate(item) for item in raw]
    except ValidationError:
        return RunnersGlance(line="Runners: sm answered in an unknown shape.", state="unknown")
    return glance(hosts, str(runners.data.get("golden_latest") or ""))


# The page


def recent_versions(activity: dict[str, Any]) -> list[str]:
    """The newest published Core versions, oldest first: the ones whose stages are read."""
    found = [tag.removeprefix("v") for product, tag, _ in _metrics.published_in(activity) if product == "Core"]
    return found[-STAGE_VERSIONS:]


def published_stage(answer: Answer, version: str, published: datetime, now: datetime) -> bool:
    """Whether a retained stable receipt has finished publication, distribution and verification."""
    if answer.problem or answer.read_at.tzinfo is None or not published <= answer.read_at <= now:
        return False
    why = answer.data or {}
    if why.get("version") != version:
        return False
    stages = list(map(dict_of, list_of(why.get("stages"))))
    required = {"tag and release": "published", "PyPI": "success", "acceptance": "success", "Mini follow": "LIVE-OK"}
    if any(stage.get("name") == "on Beta" for stage in stages):  # a promoted candidate: cut without a pull request
        required = {"acceptance": "success", "on Beta": "promoted", "Mini follow": "LIVE-OK"}
    for name, result in required.items():
        rows = [stage for stage in stages if stage.get("name") == name]
        if len(rows) != 1 or not str(rows[0].get("result", "")).startswith(result):
            return False
        at = time_of(rows[0].get("end"))
        if at is None or not published <= at <= answer.read_at or (name == "tag and release" and at != published):
            return False
    return True


def _fetch(client: SmClient, commands: Sequence[tuple[str, ...]]) -> dict[tuple[str, ...], Answer]:
    with ThreadPoolExecutor(max_workers=len(commands)) as pool:
        futures = {command: pool.submit(client.read, *command) for command in commands}
        return {command: future.result() for command, future in futures.items()}


def read_sources(
    client: SmClient, settings: SmSettings, now: datetime
) -> tuple[Reading, Reading, Reading, Reading, Reading]:
    """The five read-only answers, each judged against `now`: releases, why, queue, tickets and runners."""
    commands = (("release",), ("why",), ("queue", "list"), ("status", "--activity"), ("status", "--runners"))
    got = _fetch(client, commands)
    fresh = settings.stale_minutes
    slow = settings.stats_cache_seconds / MINUTE + fresh
    releases = Reading("Releases", "sm release", got[("release",)], now, fresh)
    why = Reading("Release state", "sm why", got[("why",)], now, fresh)
    queue = Reading("Merge queue", "sm queue list", got[("queue", "list")], now, fresh)
    tickets = Reading("Issues and pull requests", "sm status --activity", got[("status", "--activity")], now, slow)
    runners = Reading("Runners", "sm status --runners", got[("status", "--runners")], now, fresh)
    if runners.usable and runners.data.get("_refresh_failed") is True:
        runners.source = runners.source.model_copy(update={"state": "stale", "problem": "The last refresh failed."})
    return releases, why, queue, tickets, runners


def build(
    client: SmClient, settings: SmSettings, now: datetime, *, observed_at: Callable[[], datetime] | None = None
) -> Overview:
    """The Overview from the five read-only answers, aged against `now`."""
    releases, why, queue, tickets, runners = read_sources(client, settings, now)
    rows = release_rows(releases) if releases.usable else []
    recent = recent_versions(tickets.data) if tickets.usable else []
    recent = recent or [row.version for row, _ in live_rows(rows)[-STAGE_VERSIONS:]]
    stages = _fetch_stages(client, recent) if recent else {}
    # A direct CLI read of a version finishes after the first activity read. Use the actual finish time
    # to validate its timestamp. A future timestamp from a snapshot still cannot advance this clock.
    if observed_at:
        observed = observed_at()
        budget = settings.stats_cache_seconds / MINUTE + settings.stale_minutes
        tickets = Reading("Issues and pull requests", "sm status --activity", tickets.answer, observed, budget)
    readings = (releases, why, queue, tickets, runners)
    main = client.read("why", "main")
    metrics = client.read("status", "--metrics")
    goals = Reading(
        "Goals and metrics",
        "sm status --metrics",
        _candidates.with_receipt(metrics, stages.get(_candidates.newest_version(metrics))),
        now,
        settings.stats_cache_seconds / MINUTE + settings.stale_minutes,
    )
    cut = _cut_median(releases, tickets, stages)
    work = _flow.work_report(client, settings, now)
    flow = _flow.build(
        tickets, releases, why, queue, now, client=client, settings=settings, goals=goals, runners=runners, work=work
    )
    ci = Reading("Main CI", "sm why main", main, now, settings.stale_minutes)
    next_rows, by_pr = _next_rows(why, queue, ci, cut, now)
    retained = retained_rcs(client, tickets)
    spans = _handoffs.intervals(work, tickets, queue)
    flow = flow.model_copy(update={"prs": _handoffs.related_prs(flow.prs, flow.worktrees, spans[1])})
    connections = _connections.build(flow, tickets, queue, goals, stages, work=work, retained=retained, spans=spans)
    connections = _rc_phases.attach(connections, flow, releases, tickets)
    # The flow table's RC clock is the ETA's population: one set of samples, one median.
    history = next(edge for edge in connections if edge.destination == "rcs")
    if clock := _rc_eta.forecast(releases, why, tickets, history):
        next_rows[0] = clock.row(now)
    elif (
        releases.usable
        and (candidate := _flow_wire.version(releases.data.get("candidate")))
        and next_rows[0].value == "not started"
    ):
        detail = "The release stage has not been reported yet."
        for item in [*flow.rcs.items, *flow.releases.items]:
            if item.id == candidate and item.jobs:
                detail = f"PR #{item.pr} · " + ", ".join(job.name for job in item.jobs[:3])
        next_rows[0] = next_rows[0].model_copy(update={"value": f"{candidate} in flight", "detail": detail})
    next_rows[0] = _rc_status.next_release(next_rows[0], releases)
    waits: dict[str, Wait] = {}
    if runners.usable and not runner_gaps(runners.data)[1]:
        for location in ("hosted", "self_hosted"):
            row = dict_of(dict_of(runners.data.get("waits")).get(location))
            if row:
                try:
                    waits[location] = Wait.model_validate(row)
                except ValidationError:
                    continue
    return Overview(
        runner_waits=waits,
        trends=_pace.trends(tickets),
        flow=_connections.timed(flow, queue, next_rows[0], by_pr),
        connections=connections,
        verdict=_verdict(releases, why, queue, main, now),
        sources=[reading.source for reading in readings],
        tiles=[
            _metrics.throughput(tickets, now, goals),
            _metrics.lead(tickets, stages, now, goals),
            _metrics.quality(releases, tickets, rows),
            _metrics.acceleration(goals),
        ],
        delivery=_delivery(releases, why, queue, tickets, now),
        runners=_runners(runners),
        next=next_rows,
        events=_events(releases, runners, tickets, main, now),
        read_at=min(reading.answer.read_at for reading in readings),
    )


def _fetch_stages(client: SmClient, versions: Sequence[str]) -> dict[str, Answer]:
    commands = tuple(("why", version) for version in versions)
    return {command[1]: answer for command, answer in _fetch(client, commands).items()}


def retained_rcs(client: SmClient, activity: Reading) -> dict[str, Answer]:
    """Match local receipts to known publications without widening the normal stage reads."""
    retained = getattr(client, "retained", None)
    if retained is None:
        return {}
    plain = promotions(activity.data)
    candidates = [(v, at) for v, at in _connections.core_versions(activity).items() if was_candidate(v, plain)]
    return {
        version: answer
        for version, published in candidates[-_connections.HISTORY_LIMIT :]
        if (answer := retained(version))
        and _connections.matching_rc(answer, version, published, activity.observed_at).get("published") is True
    }
