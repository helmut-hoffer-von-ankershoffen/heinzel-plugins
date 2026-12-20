"""One factory overview from independently timed, read-only SM reports."""

from datetime import datetime, timedelta
from typing import Any

from heinzel_sm import _flow_wire as wire
from heinzel_sm import _link
from heinzel_sm._facts import Reading, dict_of, int_of, list_of, short_repo, time_of
from heinzel_sm._models import FactoryBacklog, FactoryFlow, FactoryItem, FactoryJob, FactoryStage, SmSettings
from heinzel_sm._pace import observations
from heinzel_sm._read import batch_pr, runner_gaps, tracker_unread
from heinzel_sm._sm import SmClient

_LIMIT = 60
_WEEK_MINUTES = 7 * 24 * 60


def _stage(items: list[FactoryItem], note: str, *, known: bool = True) -> FactoryStage:
    return FactoryStage(count=len(items) if known else None, items=items[:_LIMIT], note=note)


def _sum(value: object) -> int | None:
    numbers = dict_of(value)
    if not numbers or any(int_of(n) is None or n < 0 for n in numbers.values()):
        return None
    return sum(int(n) for n in numbers.values())


def _work(work: Reading, tickets: Reading) -> tuple[FactoryBacklog, FactoryStage, set[str]]:
    data = wire.project(wire.WORK, work.data) if work.usable else {}
    beads = dict_of(tickets.data.get("beads"))
    count = int_of(data.get("open"))
    features = None
    if tickets.usable and not tracker_unread(beads, list_of(tickets.data.get("unknown"))):
        kinds = dict_of(beads.get("open_by_kind"))
        total = _sum(kinds)
        if total is not None:
            features = int_of(kinds.get("feature", 0))
            if count is None:
                count = total
    current: dict[str, FactoryItem] = {}
    trees: list[FactoryItem] = []
    rows = data.get("building")
    known = isinstance(rows, list)
    for row in map(dict_of, list_of(rows)):
        values = wire.fields(row)
        bead = values["bead"]
        if not bead:
            known = False
            continue
        current[bead] = FactoryItem(id=bead, **values)
        tree = wire.safe(row.get("worktree")) or values["branch"]
        if tree:
            trees.append(FactoryItem(id=tree, **values))
    note = "Open beads. Details cover building and review." if count is not None else "Tracker count unavailable."
    scope = "Recorded assignments in building or review." if known else "Worktree assignments unavailable."
    return (
        FactoryBacklog(count=count, items=list(current.values())[:_LIMIT], note=note, features=features),
        _stage(trees, scope, known=known),
        set(current),
    )


def _agents(report: Reading, active: set[str], now: datetime, *, tracked: bool) -> tuple[FactoryStage, FactoryStage]:
    data = report.data if report.usable else {}
    if "routes" not in data:
        data = wire.project(wire.AGENTS, data)
    explicit = isinstance(data.get("agents"), list)
    listed = isinstance(data.get("routes"), list)
    rows = data.get("agents" if explicit else "routes")
    roots: list[FactoryItem] = []
    children: list[FactoryItem] = []
    known = explicit or (listed and tracked)
    for row in map(dict_of, list_of(rows)):
        values = wire.fields(row)
        if not explicit and values["bead"] not in active:
            continue
        agent = values["agent"]
        if not agent or agent == values["parent"]:
            known = False
            continue
        seen = time_of(row.get("seen"))
        if seen and not timedelta() <= now - seen < timedelta(minutes=10):
            continue
        item = FactoryItem(id=agent, seen=seen.isoformat() if seen else "", **values)
        (children if item.parent else roots).append(item)
    if explicit and not roots and not children:
        known = False
    note = "Agent assignments reported by sm." if explicit else "Routes for building or review. Activity unverified."
    agents = _stage(roots, note if known else "Agent assignments unavailable.", known=known)
    child_note = "Reported parent links." if explicit else "No parent links reported."
    return agents, _stage(children, child_note, known=explicit and known)


def _action(reason: object, repo: str, pr: int) -> tuple[str, str]:
    """Only show known, read-only diagnostics. Never forward a free-form reason as a command."""
    if not isinstance(reason, str) or not repo[0].isalnum():
        return "", ""
    if reason.startswith("CI red:"):
        return "Fix failing checks", f"gh pr checks {pr} -R {repo}"
    label = {"merge state DIRTY": "Resolve conflicts", "merge state BEHIND": "Update branch"}.get(reason)
    return (label, f"gh pr view {pr} -R {repo}") if label else ("", "")


def _prs(tickets: Reading, queue: Reading) -> FactoryStage:
    data = tickets.data if tickets.usable else {}
    prs = dict_of(data.get("prs"))
    rows = prs.get("open_list")
    if not isinstance(rows, list):
        return FactoryStage(note="Open pull requests unavailable.")
    entries = list_of(queue.data.get("entries")) if queue.usable else []
    links = {(wire.fields(e)["repo"], wire.number(e.get("pr"))): e for e in map(dict_of, entries)}
    items: list[FactoryItem] = []
    known = all(str(reason).startswith(("beads:", "releases of ")) for reason in list_of(data.get("unknown")))
    for row in map(dict_of, list_of(prs.get("open_list"))):
        pr, repo = wire.number(row.get("number")), wire.fields(row)["repo"]
        if not pr or not repo:
            known = False
            continue
        entry = links.get((repo, pr), {})
        values = wire.fields({**entry, **row, "pr": pr})
        if batch := batch_pr(entry):
            values["state"] = f"In batch #{batch}"
            action, inspect = "", ""
        else:
            action, inspect = _action(row.get("why"), repo, pr)
        items.append(FactoryItem(id=f"#{pr}", action=action, inspect_command=inspect, **values))
    count = _sum(prs.get("open"))
    if count is None:
        count = len(items)
    known = known and count >= len(items)
    return FactoryStage(
        count=count if known else None,
        items=items[:_LIMIT],
        note="Open across repositories, including drafts." if known else "Partial pull request data.",
    )


def _history(tickets: Reading, now: datetime) -> tuple[list[str], bool]:
    end = min(tickets.answer.read_at, now)
    start = end - timedelta(days=1)
    seen, boundary = observations(tickets, end)
    known = boundary is not None and boundary <= start
    return [v for v in sorted(seen, key=seen.__getitem__, reverse=True) if seen[v] > start], known


def _running(
    tickets: Reading, runners: Reading | None, version: str, prs: FactoryStage
) -> tuple[FactoryItem | None, list[FactoryJob]]:
    """Cross-check a running job against both the Core publication history and an open PR."""
    if not runners or not runners.usable or runner_gaps(runners.data)[1] or not tickets.usable:
        return None, []
    repos = {wire.fields(dict_of(row))["repo"] for row in list_of(tickets.data.get("releases"))}
    core = [repo for repo in repos if repo.endswith("/heinzel")]
    if len(core) != 1:
        return None, []
    branch = f"release/v{version}"
    rows = [
        row
        for row in map(dict_of, list_of(runners.data.get("jobs_now")))
        if row.get("repo") == core[0] and row.get("branch") == branch
    ]
    ids = {wire.number(row.get("pr")) for row in rows}
    matches = [item for item in prs.items if item.repo == core[0] and item.pr in ids and item.branch in ("", branch)]
    if len(ids) != 1 or len(matches) != 1:
        return None, []
    jobs: list[FactoryJob] = []
    for row in rows[:_LIMIT]:
        minutes = row.get("elapsed_minutes")
        elapsed = (
            float(minutes)
            if isinstance(minutes, int | float) and not isinstance(minutes, bool) and 0 <= minutes < _WEEK_MINUTES
            else None
        )
        name = wire.fields({"title": row.get("job")})["title"] or "CI job"
        jobs.append(FactoryJob(name=name, minutes=elapsed))
    return matches[0].model_copy(update={"branch": branch}), jobs


def _flight(
    releases: Reading, why: Reading, prs: FactoryStage, tickets: Reading, runners: Reading | None
) -> FactoryItem | None:
    candidate = wire.version(releases.data.get("candidate")) if releases.usable else ""
    flight = dict_of(why.data.get("release")) if why.usable else {}
    if not candidate:
        return None
    if flight.get("version") != candidate:
        flight = {}
    pinned = wire.number(releases.data.get("candidate_pr"))
    reported = wire.number(flight.get("pull_request"))
    if pinned and reported and pinned != reported:
        return FactoryItem(id=candidate, target=candidate, state="release PR changed")
    pr = pinned or reported
    publishers = {wire.fields(dict_of(row))["repo"] for row in list_of(tickets.data.get("releases"))}
    core = {repo for repo in publishers if repo.endswith("/heinzel")}
    match = [
        row
        for row in prs.items
        if pr and row.pr == pr and short_repo(row.repo) == "Core" and (not core or core == {row.repo})
    ]
    item = match[0] if len(match) == 1 else FactoryItem(id=candidate, pr=pr)
    running, jobs = _running(tickets, runners, candidate, prs)
    if running and (not pr or pr == running.pr):
        item = running.model_copy(update={"jobs": jobs})
    state = "release PR CI" if item.jobs or flight.get("candidate_ci") or flight.get("checks") else "cut"
    if pinned and state == "cut":
        state = "PR recorded"
    return item.model_copy(update={"id": candidate, "target": candidate, "state": state})


def _verdict(latest: dict[str, Any], state: str) -> str:
    if latest.get("rejected") is True:
        return "rejected"
    if latest.get("accepted") is True:
        return "accepted"
    if latest.get("published") is True and latest.get("accepted") is False and latest.get("rejected") is False:
        return "published, awaiting acceptance"
    return state


def _versions(
    tickets: Reading, releases: Reading, goals: Reading | None, now: datetime, flight: FactoryItem | None
) -> tuple[FactoryStage, FactoryStage]:
    history, known = _history(tickets, now)
    rows: dict[str, FactoryItem] = {}
    finals: dict[str, FactoryItem] = {}
    if flight:
        (rows if "rc" in flight.id else finals)[flight.id] = flight
    published = _link.publications(tickets, goals)
    for version in history:
        group = rows if "rc" in version else finals
        repo, pr = published.get(version, ("", None))
        group.setdefault(version, FactoryItem(id=version, target=version, state="published", repo=repo, pr=pr))
    if goals and goals.usable:
        latest = dict_of(dict_of(goals.data.get("rc")).get("newest"))
        version = wire.version(latest.get("version"))
        if version in rows:
            rows[version] = rows[version].model_copy(update={"state": _verdict(latest, rows[version].state)})
    measured = known and releases.usable
    return _stage(
        list(rows.values()),
        "Core RCs in flight and published in 24 h." if measured else "Incomplete Core candidate data.",
        known=measured,
    ), _stage(
        list(finals.values()),
        "Core finals in flight and published in 24 h." if measured else "Incomplete Core final data.",
        known=measured,
    )


def work_report(client: SmClient, settings: SmSettings, now: datetime) -> Reading:
    """One work report supplies both current counts and historical assignments."""
    return Reading("Work", "sm work stats --by worktree", client.read(*wire.WORK), now, settings.stale_minutes)


def build(  # noqa: PLR0913 - the overview reports and its read-only client
    tickets: Reading,
    releases: Reading,
    why: Reading,
    queue: Reading,
    now: datetime,
    *,
    client: SmClient,
    settings: SmSettings,
    goals: Reading | None = None,
    runners: Reading | None = None,
    work: Reading | None = None,
) -> FactoryFlow:
    """Derive each stage independently. A missing source never counts as an empty result."""
    work = work or work_report(client, settings, now)
    routes = Reading("Agents", "sm work agents list", client.read(*wire.AGENTS), now, settings.stale_minutes)
    beads, worktrees, active = _work(work, tickets)
    agents, subagents = _agents(routes, active, now, tracked=worktrees.count is not None)
    prs = _link.branches(_prs(tickets, queue), runners, worktrees)
    rcs, finals = _versions(tickets, releases, goals, now, _flight(releases, why, prs, tickets, runners))
    return FactoryFlow(
        beads=_link.merged(beads, queue, prs),
        worktrees=worktrees,
        agents=agents,
        subagents=subagents,
        prs=_link.targets(prs, [*rcs.items, *finals.items]),
        rcs=rcs,
        releases=finals,
    )
