"""Release candidates in flight, from sm's own answers: `sm release`, `sm why` and `sm status --metrics`.

Nothing here asks GitHub. A stage time is a median sm already measured (`sm status --metrics`, the lead time's
stages); where sm has no sample, the ETA is None and the view says so.
"""

import re
from datetime import datetime
from typing import Any

from heinzel_sm._facts import dict_of, list_of, time_of
from heinzel_sm._flow_wire import version as candidate_version
from heinzel_sm._models import Candidate, RcRate
from heinzel_sm._rc_eta import Forecast
from heinzel_sm._sm import Answer

CUT = "cut"
CI = "release PR CI"
TAIL = "tail running"
ACCEPTED = "accepted"
PUBLISH_STAGES = ("CI", "wait for merge", "merge to published")
"""The stages of the lead time (`request to RC published`), whose medians add up to the time to publish."""
SINCE = re.compile(r"since (?P<month>\d\d)-(?P<day>\d\d) (?P<hour>\d\d):(?P<minute>\d\d)")
"""How sm names the start of a merge freeze held by a release, e.g. `since 12-18 08:48`."""
GROUP = "in the internal group"
TESTFLIGHT_UPLOADED = "TestFlight upload accepted"


def version_key(version: str) -> tuple[int, ...]:
    """The order of PEP 440: X.Y.ZrcN sorts below X.Y.Z and above the release before it."""
    final, _, candidate = version.partition("rc")
    return (*(int(part) for part in final.split(".")), 0 if candidate else 1, int(candidate or 0))


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _metric(metrics: dict[str, Any], key: str) -> dict[str, Any]:
    none: dict[str, Any] = {}
    return next((m for m in map(dict_of, list_of(metrics.get("metrics"))) if m.get("key") == key), none)


def publish_median(metrics: dict[str, Any]) -> float | None:
    """The median minutes from the release PR to the published candidate: the sum of the stage medians, else None."""
    lead = _metric(metrics, "lead")
    stages = {str(s.get("name")): _number(s.get("minutes")) for s in map(dict_of, list_of(lead.get("stages")))}
    parts = [stages.get(name) for name in PUBLISH_STAGES]
    return sum(part for part in parts if part is not None) if all(part is not None for part in parts) else None


def rate(metrics: dict[str, Any]) -> RcRate | None:
    """Metric 5b: the candidates published in the last 24 hours and their target."""
    found = _metric(metrics, "rcs_per_day")
    count = _number(found.get("value"))
    return RcRate(count=count, target=_number(found.get("target"))) if count is not None else None


def testflight(why_release: dict[str, Any], version: str, uploaded: bool) -> str:
    """The TestFlight state of one candidate in words, from the `ios:` line of `sm why`."""
    prefix = f"v{version} "
    for segment in str(why_release.get("ios") or "").split("; ios: "):
        line = segment.removeprefix("ios: ")
        if line.startswith(prefix):
            status = line.removeprefix(prefix)
            if status.startswith("TestFlight build ") and status.endswith(", in the internal group"):
                return GROUP
            if " superseded by " in status:
                return "superseded by " + status.partition(" superseded by ")[2]
            if status.startswith("TestFlight "):
                return status.removeprefix("TestFlight ").replace("_", " ").lower()
            if status.startswith("NOT-CLEAN"):
                return "checks failed"
    return "upload accepted; group not reported" if uploaded else ""


def _since_freeze(holder: str, version: str, now: datetime) -> float | None:
    """Minutes since the freeze that names this candidate began (sm names no other start of an unpublished cut)."""
    found = SINCE.search(holder) if re.search(rf"(?<![\w.])v?{re.escape(version)}(?![\w.])", holder) else None
    if found is None:
        return None
    try:
        start = now.replace(
            month=int(found["month"]), day=int(found["day"]), hour=int(found["hour"]), minute=int(found["minute"]),
            second=0, microsecond=0,
        )  # fmt: skip
    except ValueError:
        return None
    minutes = (now - start).total_seconds() / 60
    return minutes if minutes >= 0 else None


def _eta(stage: str, elapsed: float | None, median: float | None) -> tuple[str, float | None]:
    """The next stage and the minutes to it from the median; None when there is no sample or it is already past."""
    if stage == ACCEPTED:
        return "in the internal TestFlight group", None
    if stage == TAIL:
        return "accepted", None  # sm measures no median of the acceptance tail
    if median is None or elapsed is None:
        return "published", None
    left = median - elapsed
    return "published", left if left > 0 else None


def _done(stage: str, flight: str) -> bool:
    return stage == ACCEPTED and (
        not flight or flight == GROUP or flight.endswith(" · " + GROUP) or flight.startswith("superseded by ")
    )


def newest_version(metrics: Answer) -> str:
    latest = dict_of(dict_of((metrics.data or {}).get("rc")).get("newest"))
    return candidate_version(latest.get("version"))


def with_receipt(metrics: Answer, receipt: Answer | None) -> Answer:
    """A newer receipt may settle this publication. It cannot freshen the aggregate clocks."""
    if not receipt or receipt.problem or metrics.problem or receipt.read_at <= metrics.read_at:
        return metrics
    data = metrics.data or {}
    rc = dict_of(data.get("rc"))
    latest = dict_of(rc.get("newest"))
    version = newest_version(metrics)
    proof = dict_of((receipt.data or {}).get("newest"))
    at = time_of(latest.get("published_at"))
    if (
        "rc" not in version
        or proof.get("version") != version
        or proof.get("tag") != f"v{version}"
        or latest.get("tag") != proof.get("tag")
        or latest.get("published") is not True
        or proof.get("published") is not True
        or not at
        or at > metrics.read_at
        or at != time_of(proof.get("published_at"))
        or not isinstance(proof.get("accepted"), bool)
        or not isinstance(proof.get("rejected"), bool)
    ):
        return metrics
    updates = {k: proof[k] for k in ("accepted", "rejected", "stages", "upload_accepted") if k in proof}
    return Answer({**data, "rc": {**rc, "newest": {**latest, **updates}}}, None, metrics.read_at)


def accepted_rc(metrics: dict[str, Any], final: str | None) -> str | None:
    """Keep the latest accepted build visible after it leaves the list of active candidates."""
    latest = dict_of(dict_of(metrics.get("rc")).get("newest"))
    version = candidate_version(latest.get("version"))
    if (
        "rc" not in version
        or latest.get("published") is not True
        or latest.get("accepted") is not True
        or latest.get("rejected") is True
    ):
        return None
    return version if final is None or version_key(version) > version_key(final) else None


def build_testflight(build: dict[str, Any], why: dict[str, Any]) -> str:
    """Match the iOS observation or a completed milestone to this exact RC, including the build number if recorded."""
    version = candidate_version(build.get("version"))
    if not version:
        return ""
    status = testflight(why, version, uploaded=False)
    if status and status != GROUP:
        return status
    done = [stage for stage in map(dict_of, list_of(build.get("stages"))) if stage.get("done") is True]
    for stage in done:
        if stage.get("name") != "TestFlight build in internal group":
            continue
        detail = str(stage.get("detail") or "")
        if not detail:
            return GROUP
        if found := re.fullmatch(rf"{re.escape(version)} = TestFlight [0-9.]+ \(([0-9]+)\)", detail):
            return f"build {found[1]} · {GROUP}"
    uploaded = any(stage.get("name") == TESTFLIGHT_UPLOADED for stage in done) or time_of(build.get("upload_accepted"))
    return status or ("upload accepted; group not reported" if uploaded else "")


def _published_candidate(version: str, newest: dict[str, Any], why: dict[str, Any], now: datetime) -> Candidate | None:
    request = time_of(newest.get("start")) if newest.get("start_kind") == "request" else None
    published = time_of(newest.get("published_at"))
    if request and published and request > published:
        request = None
    start = request or time_of(newest.get("created_at"))
    elapsed = (now - start).total_seconds() / 60 if start is not None and start <= now else None
    flight = build_testflight(newest, why)
    if newest.get("rejected") is True:
        stage, step = "rejected", ""
    elif newest.get("accepted") is True:
        stage = ACCEPTED
        step = "in the internal TestFlight group" if flight and flight != "upload accepted; group not reported" else ""
    elif newest.get("accepted") is False:
        stage, step = TAIL, "accepted"
    else:
        stage, step = "published", ""
    if _done(stage, flight):
        return None
    return Candidate(
        version=version,
        stage=stage,
        elapsed_minutes=elapsed,
        elapsed_from="request" if request else "release creation",
        testflight=flight,
        next_stage=step,
    )


def build(  # noqa: PLR0913 - the answers of three sm commands and the clock, by name
    *,
    final: str | None,
    release: dict[str, Any],
    why: dict[str, Any],
    queue: dict[str, Any],
    metrics: dict[str, Any],
    now: datetime,
    metrics_at: datetime | None = None,
    forecast: Forecast | None = None,
) -> list[Candidate]:
    """The candidates newer than the newest final that are not done, newest first."""
    median = publish_median(metrics)

    def newer(version: str) -> bool:
        return final is None or version_key(version) > version_key(final)

    found: list[Candidate] = []
    cut = candidate_version(release.get("candidate"))
    newest = dict_of(dict_of(metrics.get("rc")).get("newest"))
    version = candidate_version(newest.get("version"))
    published = newest.get("published") is True
    clock = forecast if forecast and forecast.version == cut else None
    if clock and clock.reason == "Already published":
        cut = ""
    if "rc" in cut and newer(cut) and not (cut == version and published):
        owner = why if not why.get("version") or why.get("version") == cut else {}
        elapsed = _number(owner.get("age_minutes"))
        if elapsed is None:
            elapsed = _since_freeze(str(queue.get("freeze_holder") or ""), cut, now)
        stage = CI if owner.get("candidate_ci") or owner.get("checks") else CUT
        if clock:
            elapsed = (now - clock.requested).total_seconds() / 60 if clock.requested else None
            median = clock.median
            if stage == CUT and release.get("candidate_pr"):
                stage = "PR recorded"
        step, eta = _eta(stage, elapsed, median)
        found.append(
            Candidate(
                version=cut,
                stage=stage,
                elapsed_minutes=elapsed,
                elapsed_from="request" if clock else "the cut",
                testflight=testflight(why, cut, uploaded=False),
                next_stage=step,
                eta_minutes=eta,
                median_minutes=median,
            )
        )
    if (
        "rc" in version
        and newer(version)
        and published
        and (candidate := _published_candidate(version, newest, why, metrics_at or now))
    ):
        found.append(candidate)
    return sorted(found, key=lambda c: version_key(c.version), reverse=True)
