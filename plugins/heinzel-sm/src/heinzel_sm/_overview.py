"""The Overview page from the five snapshot files; every figure says what it counts, none is invented.

A fact whose source is stale or failed reads `unknown` (never an old version as if current); a fact with no source yet
reads `not available yet`. Releases and their times come from `sm release`, the release in flight and the queue from
`sm why` and `sm queue list`, tickets and pull requests from `sm status --activity`, hosts from `sm status --runners`.
"""

import itertools
import re
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Any, cast

from pydantic import ValidationError

from heinzel_sm._models import (
    Box,
    Cell,
    DeliveryRow,
    Event,
    Fact,
    Freshness,
    Host,
    HostSquares,
    Overview,
    PageRow,
    RunnersGlance,
    SmSettings,
    Source,
    SquareState,
    TailRow,
    Tile,
    TileView,
    Tone,
    Verdict,
    host_image,
    newest_image,
)
from heinzel_sm._sm import Answer, SmClient

NOT_YET = "not available yet"
NOT_RECORDED = "live version not recorded on this Mac"
"""sm names a live version only from this Mac's own records: an empty one says nothing about the Mini."""
RANGES = ((7, "7 d"), (30, "30 d"), (90, "90 d"))
LEAD_TARGET_MINUTES = 60
"""The owner's target for merge to live."""
RECENT_VERSIONS = 4
"""How many of the newest releases get their stages read for the cut-to-live time."""
ACCEPTED_WINDOW = 30
EVENTS = 30
NEXT_ITEMS = 3
MINUTE = 60
HOUR = 60
DAY = 24
HOST_SIZES: dict[str, tuple[int, int]] = {"mini": (10, 24), "pro": (12, 36), "air": (8, 16)}
"""Static `(cores, GB)` per host, labelled `from config`: sm does not report sizes yet (the concept's M12)."""
VM_CORES = 4
VM_GB = 6
GB_PER_SQUARE = 2
PRODUCT_REPOS = {"sm": "steuermaschine", "plugins": "heinzel-plugins"}
RELEASE_WORDS = {"ACCEPTED": "accepted"}


def _dict(value: object) -> dict[str, Any]:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _list(value: object) -> list[Any]:
    return list(value) if isinstance(value, list) else []  # pyright: ignore[reportUnknownArgumentType]


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _time(text: object) -> datetime | None:
    try:
        found = datetime.fromisoformat(str(text)) if text else None
    except ValueError:
        return None
    return found.astimezone(UTC) if found is not None and found.tzinfo is not None else None


def words(minutes: float) -> str:
    """A duration in words: `47 min`, `1 h 16 min`, `5 h`, `2 d 3 h`."""
    total = round(minutes)
    if total < 1:
        return "under 1 min"
    if total < HOUR:
        return f"{total} min"
    hours, rest = divmod(total, HOUR)
    if hours < DAY:
        return f"{hours} h {rest} min" if rest else f"{hours} h"
    days, hours = divmod(hours, DAY)
    return f"{days} d {hours} h" if hours else f"{days} d"


PRODUCTS = {"heinzel": "Core", "steuermaschine": "sm", "heinzel-plugins": "Plugins"}


def short_repo(repo: str) -> str:
    """`owner/heinzel` as `Core`, the two other products by name, else the repository without its owner."""
    name = repo.rsplit("/", 1)[-1]
    return PRODUCTS.get(name, name)


def plain_blocker(blocker: str, main_green: bool) -> str:
    """Sm's blocker in words; a held queue beside a green main says both, so neither reads as wrong."""
    found = re.fullmatch(r"main red: pinned failure run (\d+)", blocker)
    if not found:
        return blocker
    if main_green:
        return f"an earlier failure on main (run {found[1]}) still holds it, though main's latest run is green"
    return f"main is red (run {found[1]})"


def _age(read_at: datetime, now: datetime) -> str:
    return f"{words(max(0.0, (now - read_at).total_seconds() / MINUTE))} old"


class Reading:
    """One answer, judged: usable only while fresh."""

    def __init__(self, name: str, command: str, answer: Answer, now: datetime, budget_minutes: float) -> None:
        self.answer = answer
        self.data: dict[str, Any] = {}
        minutes = (now - answer.read_at).total_seconds() / MINUTE
        state: Freshness
        problem: str | None
        if answer.problem is not None or answer.data is None:
            state, problem = "missing", (answer.problem.message if answer.problem else "No answer.")
        elif minutes > budget_minutes:
            state, problem = "stale", None
        else:
            state, problem = "fresh", None
        if answer.data is not None:
            self.data = answer.data
        self.source = Source(
            name=name,
            command=command,
            state=state,
            read_at=answer.read_at,
            age=_age(answer.read_at, now),
            problem=problem,
        )

    @property
    def usable(self) -> bool:
        return self.source.state == "fresh"

    @property
    def why_not(self) -> str:
        """Why its facts are unknown, in a few words."""
        if self.source.state == "missing":
            return f"{self.source.name.lower()} could not be read"
        return f"{self.source.name.lower()} are {self.source.age}"


def _release_rows(reading: Reading) -> list[TailRow]:
    rows: list[TailRow] = []
    for row in _list(reading.data.get("tail_rows")):
        try:
            rows.append(TailRow.model_validate(row))
        except ValidationError:
            continue
    return rows


def _live_rows(rows: Sequence[TailRow]) -> list[tuple[TailRow, datetime]]:
    found = [(row, at) for row in rows if (at := _time(row.live_at)) is not None]
    return sorted(found, key=lambda pair: pair[1])


def _span_start(live: Sequence[tuple[TailRow, datetime]], now: datetime, days: int) -> tuple[datetime, bool]:
    """The window's start and whether history, not the range, set it."""
    wanted = now - timedelta(days=days)
    first = live[0][1] if live else wanted
    return (first, True) if first > wanted else (wanted, False)


def _throughput(releases: Reading, live: Sequence[tuple[TailRow, datetime]], now: datetime) -> Tile:
    definition = "Releases that went live on the Mini, per day with history."
    views: list[TileView] = []
    for days, label in RANGES:
        if not releases.usable:
            views.append(TileView(label=label, value="unknown", state="unknown", lines=[releases.why_not]))
            continue
        if not live:
            views.append(
                TileView(label=label, value=NOT_YET, state="placeholder", lines=["No release has a live time."])
            )
            continue
        start, clipped = _span_start(live, now, days)
        span = max(1.0, (now - start).total_seconds() / (DAY * HOUR * MINUTE))
        inside = [at for _, at in live if at >= start]
        buckets = [0.0] * max(1, round(span + 0.49))
        for at in inside:
            buckets[min(len(buckets) - 1, int((at - start).total_seconds() // (DAY * HOUR * MINUTE)))] += 1
        lines = [
            f"{len(inside)} live in {span:.0f} days"
            + (f", history starts {start.astimezone():%-d %b}" if clipped else "")
        ]
        views.append(
            TileView(
                label=label,
                value=f"{len(inside) / span:.1f} releases/day",
                lines=lines,
                bars=buckets,
                bar_labels=[f"{start.astimezone():%-d %b}", f"{now.astimezone():%-d %b}"],
            )
        )
    return Tile(key="throughput", title="Throughput", definition=definition, views=views)


def _cut_minutes(read: Answer, live_at: datetime) -> float | None:
    """Minutes from the first stage's start to going live, for a release whose stages were read."""
    if read.data is None or read.problem is not None:
        return None
    starts = [t for stage in _list(read.data.get("stages")) if (t := _time(_dict(stage).get("start"))) is not None]
    return (live_at - min(starts)).total_seconds() / MINUTE if starts and live_at > min(starts) else None


def _lead(
    releases: Reading, live: Sequence[tuple[TailRow, datetime]], stages: dict[str, Answer], now: datetime
) -> Tile:
    definition = (
        f"Merge to live, target {words(LEAD_TARGET_MINUTES)}: the wait for the cut, then the cut to live. "
        "It starts at the merge, whatever the ticket. The wait is half the median gap between releases; "
        "merge times are not measured yet, so no sum is shown."
    )
    views: list[TileView] = []
    for days, label in RANGES:
        if not releases.usable:
            views.append(TileView(label=label, value="unknown", state="unknown", lines=[releases.why_not]))
            continue
        start, _ = _span_start(live, now, days)
        inside = [(row, at) for row, at in live if at >= start]
        cuts = [
            minutes
            for row, at in inside
            if row.version in stages and (minutes := _cut_minutes(stages[row.version], at)) is not None
        ]
        gaps = [(b[1] - a[1]).total_seconds() / MINUTE for a, b in itertools.pairwise(inside)]
        lines: list[str] = []
        if gaps:
            lines.append(f"Wait for the cut: about {words(median(gaps) / 2)} (estimate).")
        if cuts:
            lines.append(f"Cut to live: median of {len(cuts)} releases.")
        if cuts:
            views.append(TileView(label=label, value=f"{words(median(cuts))} cut to live", lines=lines))
        else:
            views.append(TileView(label=label, value=NOT_YET, state="placeholder", lines=lines))
    return Tile(key="lead", title="Lead time", definition=definition, views=views)


def _quality(releases: Reading, tickets: Reading, rows: Sequence[TailRow]) -> Tile:
    definition = "Open bugs, counted as open tickets of type bug with no list limit; and releases accepted."
    lines: list[str] = []
    value: str = "unknown"
    state: Fact = "unknown"
    if tickets.usable:
        tickets_data = _dict(tickets.data.get("beads"))
        by_kind, by_priority = _dict(tickets_data.get("open_by_kind")), _dict(tickets_data.get("open_by_priority"))
        bugs = _int(by_kind.get("bug"))
        p0, p1 = _int(by_priority.get("P0")), _int(by_priority.get("P1"))
        if bugs is None:
            value, state = NOT_YET, "placeholder"
        else:
            value, state = f"{bugs} open bugs", "known"
        if p0 is not None and p1 is not None:
            lines.append(f"Open tickets: {p0} P0, {p1} P1.")
    else:
        lines.append(f"Bugs: {tickets.why_not}.")
    if releases.usable:
        window = rows[-ACCEPTED_WINDOW:]
        decided = [row for row in window if row.state == "ACCEPTED" or row.state.startswith("NOT ACCEPTED")]
        accepted = sum(row.state == "ACCEPTED" for row in decided)
        lines.append(f"Releases accepted: {accepted} of {len(decided)} (the last {len(window)}).")
    else:
        lines.append(f"Releases accepted: {releases.why_not}.")
    view = TileView(label="", value=value, state=state, lines=lines)
    return Tile(key="quality", title="Quality", definition=definition, views=[view])


def _since(live_at: datetime | None, now: datetime) -> str:
    return f"for {words((now - live_at).total_seconds() / MINUTE)}" if live_at is not None else ""


def core_live(releases: Reading) -> tuple[str | None, datetime | None]:
    """The version live on the Mini and since when, only from a fresh `sm release`."""
    if not releases.usable:
        return None, None
    version = str(_dict(releases.data.get("state")).get("live") or releases.data.get("live") or "") or None
    at = next((at for row, at in _live_rows(_release_rows(releases)) if row.version == version), None)
    return version, at


def _published(releases: Reading) -> str:
    return str(_dict(releases.data.get("state")).get("published") or releases.data.get("published") or "")


def core_next(why: Reading) -> tuple[str, str, Tone]:
    """What is expected next for Core: `(headline, detail, tone)`, from `sm why`."""
    if not why.usable:
        return "unknown", f"The release state: {why.why_not}.", "neutral"
    flight = _dict(why.data.get("release"))
    version = str(flight.get("version") or "")
    if flight.get("active") and version:
        phase = str(flight.get("phase") or "").strip()
        return f"{version}{f', {phase}' if phase else ''}", "", "ok"
    return "none in flight", "", "neutral"


def queue_words(queue: Reading) -> str | None:
    """The merge queue in a clause, or None when it cannot be told."""
    if not queue.usable:
        return None
    stats = _dict(queue.data.get("stats"))
    eta = _dict(queue.data.get("eta"))
    queued = _int(stats.get("queued"))
    if not queued:
        return None
    total = eta.get("total_minutes")
    after = " once merging resumes" if eta.get("after_blockers") else ""
    ahead = f", all merged in about {words(float(total))}{after}" if isinstance(total, int | float) else ""
    return f"{queued} pull request{'s' if queued != 1 else ''} queued{ahead}"


def _verdict(releases: Reading, why: Reading, queue: Reading, main: Answer, now: datetime) -> Verdict:
    version, at = core_live(releases)
    details: list[str] = []
    tone: Tone = "ok"
    if version:
        use = f"Core {version} live {_since(at, now)}.".replace("live .", "live.")
    elif releases.usable:
        published = _published(releases)
        use = f"{f'Core {published} is released; ' if published else ''}{NOT_RECORDED}."
        use, tone = use[:1].upper() + use[1:], "neutral"
    else:
        use, tone = f"Live version unknown: {releases.why_not}.", "warn"
        last = str(_dict(releases.data.get("state")).get("live") or "")
        if last:
            details.append(f"Last known live: Core {last}, as of {releases.source.age.removesuffix(' old')} ago.")
    headline, _, _ = core_next(why)
    if headline == "unknown":
        following = f"Release state unknown: {why.why_not}."
        tone = "warn"
    elif headline == "none in flight":
        clause = queue_words(queue)
        following = f"No release in flight{f'; {clause}' if clause else ''}."
    else:
        following = f"Core {headline} releasing."
    stats = _dict(queue.data.get("stats")) if queue.usable else {}
    blockers = [str(item) for item in _list(stats.get("blockers"))]
    if blockers:
        details.append(f"Merging is blocked: {plain_blocker(blockers[0], main_green(main))}.")
        tone = "warn" if tone in ("ok", "neutral") else tone
    return Verdict(tone=tone, sentence=f"{use} {following}", details=details)


def main_green(main: Answer) -> bool:
    """Whether main's latest completed run succeeded, from `sm why main`."""
    runs = [_dict(run) for run in _list((main.data or {}).get("runs"))]
    done = next((run for run in runs if run.get("status") == "completed"), None)
    return done is not None and done.get("conclusion") == "success"


def _open_prs(activity: Reading, repo: str) -> tuple[int, int] | None:
    """Open pull requests of a repository, and how many of them need work."""
    if not activity.usable:
        return None
    rows = [
        _dict(row)
        for row in _list(_dict(activity.data.get("prs")).get("open_list"))
        if str(_dict(row).get("repo", "")).endswith(f"/{repo}")
    ]
    return len(rows), sum(row.get("state") == "needs work" for row in rows)


def _merged_week(activity: Reading, repo: str) -> int | None:
    """Pull requests a repository merged in the last 7 days, when sm counts them."""
    if not activity.usable:
        return None
    for row in _list(_dict(activity.data.get("prs")).get("repos")):
        if str(_dict(row).get("repo", "")).endswith(f"/{repo}"):
            return _int(_dict(row).get("merged_week"))
    return None


def _pr_sub(activity: Reading, repo: str) -> str:
    counts = _open_prs(activity, repo)
    if counts is None:
        return f"PRs: unknown ({activity.why_not})"
    total, needs = counts
    merged = _merged_week(activity, repo)
    text = f"{total} PRs open" + (f", {needs} need work" if needs else "")
    return text + (f", {merged} merged in 7 d" if merged is not None else "")


def _delivery(releases: Reading, why: Reading, activity: Reading, now: datetime) -> list[DeliveryRow]:
    """One row per product; a cell exists only where sm has a source for it."""
    version, at = core_live(releases)
    if version:
        live = Cell(text=version, detail=f"live {_since(at, now)}".strip(), tone="ok")
    elif releases.usable:
        live = Cell(text="not recorded", state="unknown", detail=NOT_RECORDED)
    else:
        live = Cell(text="unknown", state="unknown", detail=releases.why_not)
    headline, detail, tone = core_next(why)
    next_cell = Cell(text=headline, state="unknown" if headline == "unknown" else "known", detail=detail, tone=tone)
    rows = [DeliveryRow(product="Core", sub=_pr_sub(activity, "heinzel"), next=next_cell, live=live)]
    rows.extend(
        DeliveryRow(product=label, sub=_pr_sub(activity, PRODUCT_REPOS[product]))
        for product, label in (("sm", "sm"), ("plugins", "Plugins"))
    )
    return rows


def _failed_jobs(runners: Reading) -> list[Event]:
    """Self-hosted jobs of the last 24 hours that failed, at the time they ended."""
    if not runners.usable:
        return []
    found: list[Event] = []
    for job in map(_dict, _list(_dict(runners.data.get("jobs_24h")).get("jobs"))):
        start = _time(job.get("started"))
        if job.get("conclusion") != "failure" or job.get("hosted") or start is None:
            continue
        minutes = job.get("minutes")
        end = start + timedelta(minutes=float(minutes)) if isinstance(minutes, int | float) else start
        where = f" on {job['host']}" if job.get("host") else ""
        found.append(
            Event(at=end, text=f"{job.get('job', 'A job')} failed{where}", tone="bad", href="/plugins/sm/runners")
        )
    return found


def _events(releases: Reading, runners: Reading, now: datetime) -> list[Event]:
    """Releases that went live and failed runner jobs, newest first."""
    live = _live_rows(_release_rows(releases)) if releases.usable else []
    found = [
        Event(at=at, text=f"Core {row.version} live", tone="ok", href="/plugins/sm/releases") for row, at in live
    ] + _failed_jobs(runners)
    return sorted((event for event in found if event.at <= now), key=lambda event: event.at, reverse=True)[:EVENTS]


def _next_rows(why: Reading, queue: Reading) -> list[PageRow]:
    headline, detail, tone = core_next(why)
    rows = [PageRow(label="Core release", value=headline, detail=detail, tone=tone, href="/plugins/sm/releases")]
    if queue.usable:
        eta = _dict(queue.data.get("eta"))
        late = " once merging resumes" if eta.get("after_blockers") else ""
        for item in _list(eta.get("items"))[:NEXT_ITEMS]:
            row = _dict(item)
            minutes = row.get("minutes")
            if isinstance(minutes, int | float):
                rows.append(
                    PageRow(
                        label=f"Pull request {row.get('key', '')}",
                        value=f"merged in about {words(float(minutes))}{late}",
                        href="/plugins/sm/queue",
                    )
                )
    return rows


# Runners as squares


def _boxes(host: Host, kind: str, shape: tuple[int, int], rest: int | None) -> list[Box]:
    """The VM boxes of one host for one row (cores or memory), then the host's own share."""
    count, squares = shape
    offline = host.availability == "offline" or bool(host.error)
    reason = host.error or (host.reasons[0] if host.reasons else "")
    boxes: list[Box] = []
    for index in range(count):
        vm = host.vms[index] if index < len(host.vms) else None
        state: SquareState
        caption = ""
        if offline:
            state, caption = "unknown", "host not read" if host.error else "offline"
        elif vm is not None:
            state, caption = ("busy", vm.job) if vm.job else ("idle", "VM up, no job")
        elif host.reasons or host.availability == "gated":
            state, caption = "held", reason
        else:
            state, caption = "free", "free"
        boxes.append(
            Box(name=f"VM {index + 1}", state=state, squares=squares, caption=caption if kind == "cores" else "")
        )
    if rest is not None and rest > 0:
        boxes.append(Box(name="host" if kind == "cores" else "macOS", state="host", squares=rest))
    return boxes


def _host_squares(host: Host, latest: str) -> HostSquares:
    slots = max(host.slots or 0, len(host.vms))
    size = HOST_SIZES.get(host.name)
    sized = size is not None
    cores, gigabytes = size or (0, 0)
    offline = host.availability == "offline" or bool(host.error)
    tone: Tone = "bad" if offline else "warn" if host.availability == "gated" else "ok"
    vm_squares = VM_GB // GB_PER_SQUARE
    cores_row = _boxes(host, "cores", (slots, VM_CORES), cores - slots * VM_CORES if sized else None)
    rest_gb = (gigabytes - slots * VM_GB) // GB_PER_SQUARE if sized else None
    memory_row = _boxes(host, "memory", (slots, vm_squares), rest_gb)
    busy = sum(box.squares for box in cores_row if box.state == "busy")
    held = sum(box.squares for box in cores_row if box.state == "held")
    summary = f"{host.name}: {host.availability or 'unknown'}, {busy} of {cores or slots * VM_CORES} cores in a job"
    if held:
        summary += f", {held} held"
    image, behind = host_image(host, latest)
    if image:
        summary += f", {image}"
    return HostSquares(
        name=host.name,
        role=" · ".join(
            "CI" if role == "runner-ci" else "release" if role == "runner-release" else role for role in host.roles
        ),
        word=host.availability or "unknown",
        tone=tone,
        reason="; ".join(host.reasons) or host.error,
        cores=cores_row,
        memory=memory_row,
        sizes="config" if sized else "unknown",
        summary=summary,
        image=image,
        behind=behind,
    )


def _runners(runners: Reading) -> RunnersGlance:
    caption = "Squares show what VMs reserve, not measured load. Sizes are from config until sm reports them."
    if not runners.usable:
        return RunnersGlance(line=f"Runners unknown: {runners.why_not}.", caption=caption, state="unknown")
    raw = [_dict(item) for item in _list(runners.data.get("hosts"))] or (
        [_dict(runners.data["host"])] if runners.data.get("host") else []
    )
    try:
        hosts = [Host.model_validate(item) for item in raw]
    except ValidationError:
        return RunnersGlance(line="Runners: sm answered in an unknown shape.", caption=caption, state="unknown")
    latest = newest_image(hosts, str(runners.data.get("golden_latest") or ""))
    drawn = [_host_squares(host, latest) for host in hosts]
    cores = [box for host in drawn for box in host.cores if box.state != "host"]
    total = sum(HOST_SIZES[host.name][0] for host in hosts if host.name in HOST_SIZES)

    def count(state: str) -> int:
        return sum(box.squares for box in cores if box.state == state)

    line = (
        f"{total} cores: {count('busy')} in a job, {count('idle')} in idle VMs, {count('held')} held, "
        f"{count('free')} free to start a VM."
        if total
        else ""
    )
    return RunnersGlance(line=line, caption=caption, hosts=drawn)


# The page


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
    queue = Reading("Queue", "sm queue list", got[("queue", "list")], now, fresh)
    tickets = Reading("Tickets and PRs", "sm status --activity", got[("status", "--activity")], now, slow)
    runners = Reading("Runners", "sm status --runners", got[("status", "--runners")], now, fresh)
    return releases, why, queue, tickets, runners


def build(client: SmClient, settings: SmSettings, now: datetime) -> Overview:
    """The Overview from the five read-only answers, aged against `now`."""
    releases, why, queue, tickets, runners = read_sources(client, settings, now)
    rows = _release_rows(releases) if releases.usable else []
    live = _live_rows(rows)
    recent = [row.version for row, _ in live[-RECENT_VERSIONS:]]
    stages = _fetch_stages(client, recent) if releases.usable and recent else {}
    readings = (releases, why, queue, tickets, runners)
    return Overview(
        verdict=_verdict(releases, why, queue, client.read("why", "main"), now),
        sources=[reading.source for reading in readings],
        tiles=[_throughput(releases, live, now), _lead(releases, live, stages, now), _quality(releases, tickets, rows)],
        delivery=_delivery(releases, why, tickets, now),
        runners=_runners(runners),
        next=_next_rows(why, queue),
        events=_events(releases, runners, now),
        read_at=min(reading.answer.read_at for reading in readings),
    )


def _fetch_stages(client: SmClient, versions: Sequence[str]) -> dict[str, Answer]:
    commands = tuple(("why", version) for version in versions)
    return {command[1]: answer for command, answer in _fetch(client, commands).items()}
