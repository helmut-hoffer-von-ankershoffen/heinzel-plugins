"""Turn sm's JSON answers into the three subjects; no GitHub logic of its own."""

import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal, cast

from pydantic import ValidationError

from heinzel_sm import _candidates, _flow_wire, _forecast
from heinzel_sm._facts import Reading, bug_totals, proof_gap, running_version, time_of
from heinzel_sm._flow_wire import version as candidate_version
from heinzel_sm._models import (
    Activity,
    Candidate,
    Host,
    Job,
    MainCi,
    Problem,
    PrRow,
    Queue,
    QueueEta,
    QueueItem,
    QueueStats,
    Releases,
    Repair,
    RepoActivity,
    Runner,
    Runners,
    Speed,
    Stage,
    ThisHost,
    TrendDay,
    UrgentBead,
    Wait,
    runner_host,
)
from heinzel_sm._rc_eta import Forecast
from heinzel_sm._sm import Answer, SmClient

TAIL = re.compile(r"^(?P<version>[0-9]+\.[0-9]+\.[0-9]+(?:rc[1-9][0-9]*)?) tail: (?P<state>[^,]+)")
"""A line of `sm release`'s `tails`, e.g. `0.9.78 tail: ACCEPTED, acceptance run 48228068951`."""
ITEM = re.compile(r"^item (?P<key>.+?): (?P<reason>.+)$")
"""A line of `sm why`'s queue `stalls`, e.g. `item 1148: green checks and unmerged for 22 min: not armed`."""
ADVICE = "advice: "
OVERRIDE = "OVERRIDE main-red"
PUBLISHED = "tag and release"
LIVE = "Mini follow"
RECENT_RELEASES = 8
DAY_SECONDS = 24 * 60 * 60
IN_QUEUE = ("queued", "needs work")
SHORT = 8
"""So many characters name a commit wherever people write one."""
SAME_LOOK = timedelta(minutes=15)
"""How far apart two answers of sm may be and still speak of the same moment."""
"""Queue-list states still in the queue; the list also keeps every merged entry."""


_key = _candidates.version_key


def _dict(value: object) -> dict[str, Any]:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _list(value: object) -> list[Any]:
    return list(value) if isinstance(value, list) else []  # pyright: ignore[reportUnknownArgumentType]


def _strings(value: object) -> list[str]:
    return [str(item) for item in _list(value) if str(item).strip()]


def read_at(*answers: Answer) -> datetime:
    """When the oldest of the answers was read."""
    return min(answer.read_at for answer in answers)


def tails(data: dict[str, Any]) -> dict[str, str]:
    """Version to tail state (`ACCEPTED`, `NOT ACCEPTED (absorbed by 0.9.35)`, `tail running`)."""
    found: dict[str, str] = {}
    for line in _strings(data.get("tails")):
        if (match := TAIL.match(line)) and candidate_version(match["version"]):
            found[match["version"]] = match["state"].strip()
    return found


def stages(data: dict[str, Any]) -> list[Stage]:
    """The stages of `sm why VERSION`."""
    return [
        Stage(
            name=str(stage.get("name", "")).strip(),  # sm indents the shards under acceptance
            result=str(stage.get("result") or ""),
            start=str(stage.get("start") or ""),
            end=str(stage.get("end") or ""),
        )
        for stage in map(_dict, _list(data.get("stages")))
        if stage.get("name")
    ]


def _result(found: list[Stage], name: str) -> str:
    return next((stage.result for stage in found if stage.name == name), "")


def _proven_live(data: dict[str, Any], staged: str | None) -> tuple[str | None, str | None]:
    """`(live, unproven)`: what runs now is live only with a recorded health proof, else it is named apart."""
    running = running_version(data)
    if not running:
        return staged, None
    gap = proof_gap(data, staged)
    return (running, None) if gap is None else (gap or None, running)


def _release_flight(flight: dict[str, Any], release: dict[str, Any]) -> dict[str, Any]:
    """Use sm's reported candidate when the detailed status has no active release to show."""
    if flight.get("version") and not candidate_version(flight["version"]):
        flight = {}
    candidate = candidate_version(release.get("candidate"))
    if (not flight.get("active") or not flight.get("version")) and candidate:
        return {"active": True, "version": candidate}
    return flight


def _release_notes(displayed: dict[str, Any], flight: dict[str, Any]) -> list[str]:
    notes = _strings(displayed.get("lines"))
    ios = flight.get("ios")
    if isinstance(ios, str) and ios and not any(note.startswith("ios: ") for note in notes):
        notes.append(ios)
    return notes


def _tag_link(build: dict[str, Any], links: dict[str, str]) -> None:
    version = candidate_version(build.get("version"))
    url = f"https://github.com/helmut-hoffer-von-ankershoffen/heinzel/releases/tag/v{version}"
    if version and build.get("published") is True and build.get("url") == url:
        links[version] = url


def _last_accepted_rc(
    receipt: Callable[[str], Answer],
    metrics: dict[str, Any],
    final: str | None,
    versions: Sequence[str],
    since: datetime | None,
) -> dict[str, Any]:
    newest = _dict(_dict(metrics.get("rc")).get("newest"))
    accepted = _candidates.accepted_rc(metrics, final)
    latest = candidate_version(newest.get("version"))
    if accepted:
        return newest
    if not latest:
        return {}
    # The producer already collects these versioned receipts. A newly published build can still be awaiting acceptance.
    for version in reversed(versions):
        if not candidate_version(version) or _key(version) >= _key(latest):
            continue
        if final and _key(version) <= _key(final):
            continue
        answer = receipt(version)
        if answer.problem or answer.data is None or (since and answer.read_at < since):
            continue
        if _candidates.accepted_rc({"rc": answer.data}, final) == version:
            return _dict(answer.data["newest"])
    return {}


def _release_metrics(
    metrics: Answer, metrics_since: datetime | None, recent_versions: Sequence[str], receipt: Callable[[str], Answer]
) -> tuple[Answer, dict[str, Any] | None]:
    fresh = metrics_since is None or metrics.read_at >= metrics_since
    latest = _candidates.newest_version(metrics)
    if fresh and latest and latest in recent_versions:
        metrics = _candidates.with_receipt(metrics, receipt(latest))
    return metrics, metrics.data if fresh else None


@dataclass(frozen=True)
class _StageProof:
    answers: list[Answer]
    stages: list[Stage]
    published: str | None
    live: str | None
    live_at: datetime | None
    unread: str | None


def _stage_proof(candidates: list[str], receipt: Callable[[str], Answer]) -> _StageProof:
    answers: list[Answer] = []
    newest_stages: list[Stage] = []
    published: str | None = None
    live: str | None = None
    verified_at: datetime | None = None
    unread: str | None = None
    for candidate in reversed(candidates[-2:]):  # the newest, else the one before it
        answer = receipt(candidate)
        answers.append(answer)
        if answer.problem is not None:  # never fall back to an older version: what is not known stays unknown
            unread = f"sm why {candidate}: {answer.problem.message}"
            break
        found = stages(answer.data or {})
        if candidate == candidates[-1]:
            newest_stages = found
        if published is None and _result(found, PUBLISHED) == "published":
            published = candidate
        if live is None and _result(found, LIVE).startswith("LIVE-OK"):
            live = candidate
            verified_at = next((time_of(stage.end) for stage in found if stage.name == LIVE), None)
        if published and live:
            break
    return _StageProof(answers, newest_stages, published, live, verified_at, unread)


@dataclass(frozen=True)
class ReleaseSources:
    """Quick observations for a release view; a glance only reads already collected versioned receipts."""

    state: Reading
    current: Reading
    glance: bool = False

    def receipt(self, client: SmClient, name: str) -> Answer:
        """Look up one exact version under this view's freshness budget."""
        if not self.glance:
            return client.read("why", name)
        answer = client.saved("why", name)
        if answer and answer.data is not None and not answer.problem and answer.read_at >= self.current.fresh_after:
            return answer
        return Answer(None, None, self.current.observed_at)


def releases(
    client: SmClient,
    *,
    metrics_since: datetime | None = None,
    recent_versions: Sequence[str] = (),
    forecast: Forecast | None = None,
    sources: ReleaseSources | None = None,
) -> Releases:
    """The release in flight (`sm why`), the tails (`sm release`) and the newest version's stages (`sm why X.Y.Z`)."""
    why, release = (
        (sources.state.answer, sources.current.answer) if sources else (client.read("why"), client.read("release"))
    )
    problem = why.problem or release.problem
    if problem is not None or why.data is None or release.data is None:
        return Releases(problem=problem, read_at=read_at(why, release))

    def receipt(name: str) -> Answer:
        return sources.receipt(client, name) if sources else client.read("why", name)

    flight = _dict(why.data.get("release"))
    version = candidate_version(flight.get("version")) or None
    known = tails(release.data)
    accepted = max((v for v, state in known.items() if state.startswith("ACCEPTED")), key=_key, default=None)
    versions: set[str] = set(known)
    if sources and sources.glance and (pointer := candidate_version(release.data.get("candidate"))):
        versions.add(pointer)
    if version:
        versions.add(version)
    candidates: list[str] = sorted(versions, key=_key)
    proof = _stage_proof(candidates, receipt)
    published, live, unread = proof.published, proof.live, proof.unread
    live, unproven = _proven_live(release.data, live)
    metrics = (
        client.read("status", "--metrics", wait=False)
        if sources and sources.glance
        else client.read("status", "--metrics")
    )
    metrics, metrics_data = _release_metrics(metrics, metrics_since, recent_versions, receipt)
    recorded = [
        at
        for row in map(_dict, _list(release.data.get("tail_rows")))
        if live and row.get("version") == live and (at := time_of(row.get("live_at"))) and at <= release.read_at
    ]
    live_at = max(recorded, default=proof.live_at if live == proof.live else None)
    stable = candidate_version(release.data.get("published")) or None  # Core's Latest on GitHub, never a candidate
    finals = [v for v in (published, accepted, live, stable) if v and "rc" not in v]
    final = max(finals, key=_key, default=None)
    displayed = _release_flight(flight, release.data)
    age = displayed.get("age_minutes")
    blockers = _strings(displayed.get("blockers"))
    notes = _release_notes(displayed, flight)
    accepted_build = _last_accepted_rc(receipt, metrics_data or {}, final, recent_versions, metrics_since)
    links: dict[str, str] = {}
    _tag_link(_dict(_dict((metrics_data or {}).get("rc")).get("newest")), links)
    _tag_link(accepted_build, links)
    result = Releases(
        candidates=_candidates.build(
            final=final,
            release=release.data,
            why=flight,
            queue=_dict(why.data.get("queue")),
            metrics=metrics_data or {},
            now=(sources.state.observed_at if sources and forecast else read_at(why, release)).astimezone(),
            forecast=forecast,
            metrics_at=metrics.read_at,
        ),
        accepted_rc=candidate_version(accepted_build.get("version")) or None,
        accepted_rc_testflight=_candidates.build_testflight(accepted_build, flight),
        release_links=links,
        metrics_at=metrics.read_at if metrics.data is not None else None,
        metrics_complete=bool(
            metrics_data
            and _candidates.newest_version(metrics)
            and isinstance(_dict(_dict(metrics_data.get("rc")).get("newest")).get("published"), bool)
        ),
        live_at=live_at,
        rc_rate=_candidates.rate(metrics_data or {}),
        read_at=read_at(why, release, *proof.answers),
        activity_at=read_at(why, release) if isinstance(displayed.get("active"), bool) else None,
        active=bool(displayed.get("active")),
        flight_age_minutes=float(age) if isinstance(age, int | float) and not isinstance(age, bool) else None,
        flight_testflight=_candidates.testflight(flight, displayed.get("version") or "", uploaded=False),
        version=str(displayed.get("version") or "") or None,
        phase=str(displayed.get("phase") or ""),
        next=str(displayed.get("next") or "") or (blockers[0] if blockers else None),
        blockers=blockers,
        notes=notes,
        newest=candidates[-1] if candidates else None,
        recent=[(v, known[v]) for v in reversed(candidates) if v in known][:RECENT_RELEASES],
        stages=proof.stages,
        published=published,
        accepted=accepted,
        live=live,
        running=running_version(release.data) or None,
        unproven=unproven,
        unread=unread,
    )

    if sources and sources.glance:
        return _glance_outcomes(result, known, stable, metrics, forecast)
    return result


def _glance_outcomes(
    result: Releases, known: dict[str, str], stable: str | None, metrics: Answer, forecast: Forecast | None
) -> Releases:
    """A pointer can outlive its cut. Publication ends that cut; acceptance ends its separate tail."""
    unread = result.unread
    newest = _dict(_dict((metrics.data or {}).get("rc")).get("newest"))
    settled = {v for v, state in known.items() if state.startswith(("ACCEPTED", "NOT ACCEPTED"))}
    if result.accepted_rc:
        settled.add(result.accepted_rc)
    after_cut = {result.published, stable, *settled}
    if forecast and forecast.reason == "Already published":
        after_cut.add(forecast.version)
    if newest.get("published") is True:
        after_cut.add(candidate_version(newest.get("version")))
    active = result.active and result.version not in after_cut
    candidates_left = [
        c
        for c in result.candidates
        if c.version not in settled
        and (c.version not in after_cut or c.stage in {"published", "tail running", "rejected"})
    ]
    if (
        result.active
        and not active
        and result.version not in settled
        and not any(c.version == result.version for c in candidates_left)
    ):
        unread = "Acceptance not reported"
    rejected = {v for v, state in known.items() if state.startswith("NOT ACCEPTED")}
    candidates_left.extend(Candidate(version=v, stage="rejected") for v in sorted(rejected, key=_key, reverse=True))
    return result.model_copy(
        update={
            "active": active,
            "candidates": candidates_left,
            "unread": unread,
            "past_cut": sorted(v for v in after_cut if v),
            "accepted_rc": None if result.accepted_rc in rejected else result.accepted_rc,
        }
    )


ENDED: dict[str, Literal["green", "red"]] = {"success": "green", "failure": "red", "timed_out": "red"}
"""The ends of a run that say something about the program; a cancelled or skipped one judged nothing."""


def _judged(data: dict[str, Any], runs: list[dict[str, Any]]) -> Literal["green", "red", "unknown"]:
    """How the newest finished run that judged something ended, unless sm itself says otherwise.

    The merge queue also holds as for red while nothing has judged main's newest commit (`not_judged`), and lets a red
    pass that is no fault of the program (`queue_state`): neither is a program that fails its tests.
    """
    ended: Literal["green", "red", "unknown"] = "unknown"
    for run in runs:
        if run.get("status") == "completed" and (end := ENDED.get(str(run.get("conclusion")))):
            ended = end
            break
    if data.get("not_judged"):
        return "unknown"
    if ended == "red" and data.get("queue_state") in {"green", "unknown"}:
        return "green" if data["queue_state"] == "green" else "unknown"
    return ended


def _red_since(runs: list[dict[str, Any]]) -> datetime | None:
    """When the first of the failed runs began that no good one followed."""
    since: datetime | None = None
    for run in runs:
        end = ENDED.get(str(run.get("conclusion"))) if run.get("status") == "completed" else None
        if end == "green":
            break
        if end == "red":
            since = time_of(run.get("created")) or since
    return since


def _repair(state: dict[str, Any], entries: list[dict[str, Any]]) -> Repair:
    """How far the repair of a red main is in the queue: sm marks a pull request that mends it."""
    if _dict(state.get("red_main")).get("fixed_by"):
        return "in"
    found = {
        str(entry.get("status")) for entry in entries if entry.get("fixes_main") and entry.get("status") != "merged"
    }
    return "tested" if "queued" in found else "failing" if "needs work" in found else ""


def _taken(work: Answer, beads: set[str], since: datetime | None) -> datetime | None:
    """Since when somebody is on a red main: when the first of these issues was assigned after it broke.

    One taken before had another reason then, and an issue sm has no such time for leaves it unknown.
    """
    rows = [_dict(row) for row in _list((work.data or {}).get("assignments"))]
    told = [time_of(row.get("assigned_at")) for row in rows if row.get("bead") in beads]
    return min((at for at in told if at and (since is None or at >= since)), default=None)


def _claimed(claims: Answer, main: MainCi, asked: datetime) -> tuple[Repair, set[str]]:
    """Whether an issue somebody has taken is about the red main, and which: it says so, or names the run or its commit.

    An answer that is much older than main's own knows nothing of this fault: then nobody can say.
    """
    rows = (claims.data or {}).get("claims")
    if claims.problem is not None or not isinstance(rows, list) or abs(asked - claims.read_at) > SAME_LOOK:
        return "unknown", set()

    def is_about(row: dict[str, Any]) -> bool:
        names, head = _strings(row.get("names")), main.head[:SHORT]
        is_named = str(main.run) in names or any(head and name.startswith(head) for name in names)
        return bool(row.get("is_taken") and ((row.get("is_core") and row.get("is_red")) or is_named))

    found = [row for row in map(_dict, cast("list[object]", rows)) if is_about(row)]
    return "agent" if found else "nobody", {str(row["bead"]) for row in found if row.get("bead")}


def _mended(main: MainCi, data: dict[str, Any], eta: QueueEta | None, repair: Repair) -> MainCi:
    """A red main with what the queue knows of its repair, and when the run that judges it again usually ends."""
    began = (
        time_of(_dict(next(iter(_list(data.get("runs"))), None)).get("created")) if main.state == "running" else None
    )
    usual = eta.main_ci_minutes if eta else None
    due = began + timedelta(minutes=usual) if began and usual else None
    return main.model_copy(update={"repair": repair, "due": due})


def main_ci(data: dict[str, Any]) -> MainCi:
    """Main's latest run from `sm why main`, and how the latest one that judged something ended."""
    runs = [_dict(run) for run in _list(data.get("runs"))]
    if not runs:
        return MainCi(state="unknown")
    latest = runs[0]
    last = _judged(data, runs)
    state: Literal["green", "red", "running", "unknown"] = "running" if latest.get("status") != "completed" else last
    run = latest.get("run")
    return MainCi(
        state=state,
        run=run if isinstance(run, int) else None,
        head=str(latest.get("head") or "")[:12],
        failing=_strings(latest.get("failing")),
        last_completed=last,
        since=_red_since(runs) if last == "red" else None,
    )


def _titles(client: SmClient) -> dict[tuple[str, int], tuple[str, str]]:
    """Open pull requests' titles and links from the activity statistics; none when sm cannot count them."""
    data = client.read("status", "--activity").data or {}
    found: dict[tuple[str, int], tuple[str, str]] = {}
    for row in map(_dict, _list(_dict(data.get("prs")).get("open_list"))):
        number = row.get("number")
        if isinstance(number, int):
            found[str(row.get("repo")), number] = (str(row.get("title") or ""), str(row.get("url") or ""))
    return found


def batch_pr(entry: dict[str, Any]) -> int | None:
    """Only SM's current membership marker counts. Waiting for the next batch is a different state."""
    detail = entry.get("detail")
    if entry.get("status") != "queued" or not isinstance(detail, str):
        return None
    member = re.fullmatch(r"in batch #([1-9][0-9]{0,8})", detail)
    return int(member[1]) if member and member[1] != str(entry.get("pr")) else None


def _reason(entry: dict[str, Any]) -> str:
    """Why an entry waits; one that needs work names its failure, not the wait sm noted before it failed."""
    order = ("detail", "wait_reason") if entry.get("status") == "needs work" else ("wait_reason", "detail")
    return next((text for name in order if (text := str(entry.get(name) or ""))), "")


def _queue_stalls(state: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    """Preserve both the common hold and the PR-specific action SM reports."""
    reasons: dict[str, str] = {}
    advice: list[str] = []
    for line in _strings(state.get("stalls")):
        match = ITEM.match(line)
        reason = match["reason"] if match else line
        if reason.startswith(ADVICE):
            advice.append(reason.removeprefix(ADVICE))
        elif reason.startswith(OVERRIDE):
            advice.append(reason)
        elif match:
            key = match["key"]
            first = reasons.setdefault(key, reason)
            # SM can report both a shared arming wait and a branch-specific merge rule.
            if "is diverged against main" in reason and "main's CI run" in first and reason not in first:
                reasons[key] = f"{first}; {reason}"
    return reasons, advice


def _queue_forecast(listed: dict[str, Any], state: dict[str, Any], items: Sequence[QueueItem] = ()) -> QueueEta | None:
    forecast = _dict(listed.get("eta"))
    if not forecast:
        return None
    eta = QueueEta.model_validate(forecast)
    # SM's serial forecast counts batch members separately. Only the batch PR merges independently.
    members = {item.key for item in items if item.batch_pr is not None}
    if members:
        separate = [row for row in eta.items if row.key not in members]
        if not separate:
            return None
        eta = eta.model_copy(update={"items": separate, "total_minutes": None, "done_at": ""})
    held = state.get("blocked") or state.get("held") or listed.get("blocked")
    if forecast.get("estimate") is not True or held:
        return eta.model_copy(update={"estimate": False})
    return eta


def queue(client: SmClient, *, as_of: datetime | None = None) -> Queue:
    """The queue and its reasons (`sm why`), each entry's state (`sm queue list`) and main's CI (`sm why main`)."""
    why, listed, main = client.read("why"), client.read("queue", "list"), client.read("why", "main")
    problem = why.problem or listed.problem or main.problem
    if problem is not None or why.data is None or listed.data is None or main.data is None:
        return Queue(problem=problem, read_at=read_at(why, listed, main))
    result = queue_snapshot(why, listed, main, _titles(client))
    if result.main and result.main.state == "red" and not result.main.repair:
        repair, beads = _claimed(client.read(*_flow_wire.CLAIMS), result.main, main.read_at)
        helped = _taken(client.read(*_flow_wire.WORK), beads, result.main.since) if beads else None
        said = {"repair": repair, "helped": helped}
        result = result.model_copy(update={"main": result.main.model_copy(update=said)})
    return _forecast.project(result, listed.read_at, as_of) if as_of else result


def queue_snapshot(why: Answer, listed: Answer, main: Answer, titles: dict[tuple[str, int], tuple[str, str]]) -> Queue:
    """Project the same captured answers for the queue and factory, without further reads."""
    if listed.data is None:
        return Queue(problem=listed.problem)
    state = _dict((why.data or {}).get("queue"))
    reasons, advice = _queue_stalls(state)
    entries = {str(entry.get("key")): entry for entry in map(_dict, _list(listed.data.get("entries")))}
    keys = _strings(state.get("queued"))
    keys += [key for key, entry in entries.items() if entry.get("status") in IN_QUEUE and key not in keys]
    items: list[QueueItem] = []
    seen: set[tuple[str, str]] = set()
    for key in keys:
        entry = entries.get(key, {})
        repo, pr = str(entry.get("repo") or ""), str(entry.get("pr") or "")
        if pr and (repo, pr) in seen:  # sm can hold one pull request under two keys, e.g. `1179` and `core #1179`
            continue
        seen.add((repo, pr))
        number = int(pr) if pr.isdecimal() else None
        title, url = titles.get((repo, number or 0), ("", ""))
        added = _number(entry.get("added"))
        if not url and repo and number:
            url = f"https://github.com/{repo}/pull/{number}"
        batch = batch_pr(entry)
        items.append(
            QueueItem(
                key=key,
                state=str(entry.get("status") or "queued"),
                batch_pr=batch,
                reason=f"in batch #{batch}" if batch else reasons.get(key) or _reason(entry),
                unarmed=any("not armed" in str(entry.get(field)) for field in ("detail", "wait_reason")),
                repo=repo,
                number=number,
                title=title,
                url=url,
                idle_days=int((time.time() - added) // DAY_SECONDS) if added else None,
            )
        )
    found = main_ci(main.data or {})
    is_red = found.last_completed == "red"
    try:
        eta = _queue_forecast(listed.data, state, items)
        stats = QueueStats.model_validate(listed.data["stats"]) if isinstance(listed.data.get("stats"), dict) else None
        this = (
            ThisHost.model_validate(listed.data["this_host"])
            if isinstance(listed.data.get("this_host"), dict)
            else None
        )
    except ValidationError as error:
        problem = Problem(kind="failed", message=f"sm queue list answered in an unknown shape: {error.title}.")
        return Queue(problem=problem, read_at=read_at(why, listed, main))
    return Queue(
        read_at=read_at(why, listed, main),
        eta=eta,
        stats=stats,
        this_host=this,
        items=items,
        main=_mended(found, main.data or {}, eta, _repair(state, list(entries.values()))) if is_red else found,
        freeze=bool(state.get("merge_freeze")),
        freeze_note=str(state.get("freeze_holder") or ""),
        verdict=str(state.get("verdict") or ""),
        advice=advice,
    )


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _this_host(data: dict[str, Any]) -> ThisHost | None:
    found = data.get("this_host")
    try:
        return ThisHost.model_validate(found) if isinstance(found, dict) else None
    except ValidationError:
        return None


def runner_gaps(data: dict[str, Any]) -> tuple[bool, bool]:
    """Registration and job reads fail independently. Never forward raw diagnostic text."""
    unread = data.get("unread", [])
    if data.get("_refresh_failed") or not isinstance(unread, list):
        return True, True
    registrations = jobs = False
    for reason in cast("list[object]", unread):
        if not isinstance(reason, str):
            return True, True
        if reason.startswith("runners:"):
            registrations = True
        elif reason.startswith(("workflow runs:", "jobs of ", "jobs:")):
            jobs = True
        elif not re.match(r"[A-Z_][A-Z_0-9]*:", reason):  # An unread gate variable is a separate signal.
            return True, True
    return registrations, jobs


def runners(client: SmClient, label: str) -> Runners:
    """Self-hosted runners, jobs, hosts with their availability and waits from the local `sm status --runners`."""
    answer = client.read("status", "--runners")
    if answer.problem is not None or answer.data is None:
        return Runners(problem=answer.problem, label=label, read_at=answer.read_at)
    data = answer.data
    try:
        machines = [Runner.model_validate(runner) for runner in _list(data.get("runners"))]
        now = [Job.model_validate(job) for job in _list(data.get("jobs_now"))]
        waiting = [Job.model_validate(job) for job in _list(data.get("jobs_waiting"))]
        day = _dict(data.get("jobs_24h"))
        recent = [Job.model_validate(job) for job in _list(day.get("jobs"))]
        vm_hosts = [Host.model_validate(host) for host in _list(data.get("hosts"))]
        if not vm_hosts and data.get("host"):
            vm_hosts = [Host.model_validate(data["host"])]
        waits, speed = _dict(data.get("waits")), _dict(data.get("speed_7d"))
        wait_hosted = Wait.model_validate(waits["hosted"]) if waits.get("hosted") else None
        wait_self = Wait.model_validate(waits["self_hosted"]) if waits.get("self_hosted") else None
        speed_hosted = Speed.model_validate(speed["hosted"]) if speed.get("hosted") else None
        speed_self = Speed.model_validate(speed["self_hosted"]) if speed.get("self_hosted") else None
    except ValidationError as error:
        problem = Problem(kind="failed", message=f"sm status --runners answered in an unknown shape: {error.title}.")
        return Runners(problem=problem, label=label, read_at=answer.read_at)
    registrations_gap, jobs_gap = runner_gaps(data)
    total = _number(day.get("total"))
    hosted = {} if jobs_gap else _dict(data.get("hosted_macos"))
    if data.get("_refresh_failed"):
        vm_hosts = []
        now = []
        machines = []
    queued = _number(hosted.get("queued"))
    # A job that was cancelled before a Mac took it ran nowhere: with it, the Macs would never add up to the total.
    dropped = sum(not job.host and not job.runner and job.conclusion == "cancelled" for job in recent)
    labels = (label, f"{label}-ci", f"{label}-release")
    return Runners(
        read_at=answer.read_at,
        label=label,
        runners=machines,
        registrations_complete=not registrations_gap
        and isinstance(data.get("runners"), list)
        and all(
            r.status in ("online", "offline") and "busy" in r.model_fields_set and "status" in r.model_fields_set
            for r in machines
        ),
        jobs_complete=not jobs_gap and isinstance(data.get("jobs_now"), list) and all(j.label for j in now),
        history_complete=not jobs_gap
        and all(_number(day.get(key)) is not None for key in ("total", "failed", "cancelled", "succeeded")),
        jobs_now=[job for job in now if job.label in labels],
        jobs_waiting=[job for job in waiting if job.label in labels]
        if isinstance(data.get("jobs_waiting"), list) and not jobs_gap
        else None,
        this_host=_this_host(data) or _this_host(client.read("queue", "list").data or {}),
        jobs_total=(int(total) if total is not None else len(recent)) - dropped,
        jobs_succeeded=int(_number(day.get("succeeded")) or 0),
        jobs_failed=int(_number(day.get("failed")) or 0),
        jobs_cancelled=max(0, int(_number(day.get("cancelled")) or 0) - dropped),
        jobs_dropped=dropped,
        recent=sorted(recent, key=lambda job: job.started, reverse=True),
        macos_queued=int(queued) if queued is not None else None,
        macos_wait_median=_number(hosted.get("wait_minutes_median")),
        macos_wait_max=_number(hosted.get("wait_minutes_max")),
        hosts=[runner_host(host) for host in vm_hosts],
        golden_latest=str(data.get("golden_latest") or ""),
        wait_hosted=wait_hosted if not jobs_gap else None,
        wait_self_hosted=wait_self if not jobs_gap else None,
        speed_hosted=speed_hosted if not jobs_gap else None,
        speed_self_hosted=speed_self if not jobs_gap else None,
    )


def _ints(value: object) -> dict[str, int]:
    return {str(key): int(number) for key, number in _dict(value).items() if _number(number) is not None}


def tracker_unread(beads: dict[str, Any], unknown: list[Any]) -> str | None:
    """Why sm could not read the ticket tracker (`beads.read` false, or a `beads: ` line in `unknown`), or None.

    Unread, sm's ticket figures are zeros that count nothing; every view says unknown instead.
    """
    said = [str(why).removeprefix("beads: ") for why in unknown if str(why).startswith("beads: ")]
    if beads.get("read") is False or said:
        return said[0] if said else "sm could not read it"
    return None


def activity(client: SmClient) -> Activity:
    """Pull request and bead statistics, per repository, and the 14-day trend (`sm status --activity`)."""
    answer = client.read("status", "--activity")
    if answer.problem is not None or answer.data is None:
        return Activity(problem=answer.problem, read_at=answer.read_at)
    prs, beads = _dict(answer.data.get("prs")), _dict(answer.data.get("beads"))
    unread = tracker_unread(beads, _list(answer.data.get("unknown")))
    state = _ints(prs.get("open"))
    try:
        repos = {row.repo: row for row in map(RepoActivity.model_validate, _list(prs.get("repos")))}
        for row in _list(beads.get("repos")):
            counts = _dict(row)
            name = str(counts.get("repo", ""))
            merged = repos.get(name, RepoActivity(repo=name))
            repos[name] = merged.model_copy(
                update={
                    "beads_open": int(_number(counts.get("open")) or 0),
                    "beads_opened_today": int(_number(counts.get("opened_today")) or 0),
                    "beads_closed_today": int(_number(counts.get("closed_today")) or 0),
                }
            )
        urgent = _dict(beads.get("oldest_urgent"))
        bugs = {} if unread else bug_totals(beads)
        gaps = _list(answer.data.get("unknown"))
        return Activity(
            read_at=answer.read_at,
            drafts=state.get("draft", 0),
            prs_complete=bool(state) and all(str(gap).startswith(("beads:", "releases of ")) for gap in gaps),
            merged_today=int(_number(prs.get("merged_today")) or 0),
            merged_week=int(_number(prs.get("merged_week")) or 0),
            opened_today=int(_number(prs.get("opened_today")) or 0),
            opened_week=int(_number(prs.get("opened_week")) or 0),
            ready=state.get("ready", 0),
            needs_work=state.get("needs_work", 0),
            pending=state.get("pending", 0),
            held=state.get("held", 0),
            beads_opened_today=int(_number(beads.get("opened_today")) or 0),
            beads_closed_today=int(_number(beads.get("closed_today")) or 0),
            beads_opened_week=int(_number(beads.get("opened_week")) or 0),
            beads_closed_week=int(_number(beads.get("closed_week")) or 0),
            open_by_priority=_ints(beads.get("open_by_priority")),
            open_bugs_by_priority=_ints(beads.get("open_bugs_by_priority")),
            open_by_kind=_ints(beads.get("open_by_kind")),
            oldest_urgent=UrgentBead.model_validate(urgent) if urgent.get("id") else None,
            repos=sorted(repos.values(), key=lambda row: row.repo),
            open_prs=[PrRow.model_validate(row) for row in _list(prs.get("open_list"))],
            trend=[
                day.model_copy(update={"open_bugs": bugs.get(day.date)})
                for day in map(TrendDay.model_validate, _list(answer.data.get("trend"))[-14:])
            ],
            tickets_unknown=unread,
        )
    except ValidationError as error:
        problem = Problem(kind="failed", message=f"sm status --activity answered in an unknown shape: {error.title}.")
        return Activity(problem=problem, read_at=answer.read_at)
