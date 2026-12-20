"""Release candidates in flight, from sm's own answers: `sm release`, `sm why` and `sm status --metrics`.

Nothing here asks GitHub. A stage time is a median sm already measured (`sm status --metrics`, the lead time's
stages); where sm has no sample, the ETA is None and the view says so.
"""

import re
from datetime import datetime
from typing import Any

from heinzel_sm._facts import dict_of, list_of
from heinzel_sm._flow_wire import version as candidate_version
from heinzel_sm._models import Candidate, RcRate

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
    segments = [part for part in str(why_release.get("ios") or "").split("; ios: ") if f"v{version} " in part]
    if segments:
        return "in the internal group" if GROUP in segments[0] else "uploaded, not in the internal group"
    return "uploaded, not in the internal group" if uploaded else "not uploaded yet"


def _since_freeze(holder: str, version: str, now: datetime) -> float | None:
    """Minutes since the freeze that names this candidate began (sm names no other start of an unpublished cut)."""
    found = SINCE.search(holder) if version in holder else None
    if found is None:
        return None
    start = now.replace(
        month=int(found["month"]), day=int(found["day"]), hour=int(found["hour"]), minute=int(found["minute"]),
        second=0, microsecond=0,
    )  # fmt: skip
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
    return stage == ACCEPTED and flight == "in the internal group"


def accepted_rc(metrics: dict[str, Any], final: str | None) -> str | None:
    """Keep the latest accepted build visible after it leaves the list of active candidates."""
    latest = dict_of(dict_of(metrics.get("rc")).get("newest"))
    version = candidate_version(latest.get("version"))
    if "rc" not in version or latest.get("published") is not True or latest.get("accepted") is not True:
        return None
    return version if final is None or version_key(version) > version_key(final) else None


def build(  # noqa: PLR0913 - the answers of three sm commands and the clock, by name
    *,
    final: str | None,
    release: dict[str, Any],
    why: dict[str, Any],
    queue: dict[str, Any],
    metrics: dict[str, Any],
    now: datetime,
) -> list[Candidate]:
    """The candidates newer than the newest final that are not done, newest first."""
    median = publish_median(metrics)

    def newer(version: str) -> bool:
        return final is None or version_key(version) > version_key(final)

    found: list[Candidate] = []
    cut = candidate_version(release.get("candidate"))
    if cut and "rc" in cut and newer(cut):
        elapsed = _number(why.get("age_minutes")) or _since_freeze(str(queue.get("freeze_holder") or ""), cut, now)
        stage = CI if why.get("candidate_ci") or why.get("checks") else CUT
        step, eta = _eta(stage, elapsed, median)
        found.append(
            Candidate(
                version=cut,
                stage=stage,
                elapsed_minutes=elapsed,
                testflight=testflight(why, cut, uploaded=False),
                next_stage=step,
                eta_minutes=eta,
                median_minutes=median,
            )
        )
    newest = dict_of(dict_of(metrics.get("rc")).get("newest"))
    version = candidate_version(newest.get("version"))
    if version and version != cut and "rc" in version and newer(version) and newest.get("published"):
        start = newest.get("created_at")
        try:
            elapsed = (now - datetime.fromisoformat(str(start))).total_seconds() / 60
        except ValueError:
            elapsed = None
        uploaded = any(
            s.get("name") == TESTFLIGHT_UPLOADED and s.get("done") for s in map(dict_of, list_of(newest.get("stages")))
        )
        stage = ACCEPTED if newest.get("accepted") else TAIL
        flight = testflight(why, version, uploaded)
        if not _done(stage, flight):
            step, eta = _eta(stage, elapsed, median)
            found.append(
                Candidate(
                    version=version,
                    stage=stage,
                    elapsed_minutes=elapsed,
                    testflight=flight,
                    next_stage=step,
                    eta_minutes=eta,
                    median_minutes=median,
                )
            )
    return sorted(found, key=lambda c: version_key(c.version), reverse=True)
