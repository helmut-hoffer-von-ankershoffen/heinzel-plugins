"""One fixed UTC deadline from matched request to publication intervals, shared by the factory and releases."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from heinzel_sm import _flow_wire as wire
from heinzel_sm._facts import Reading, dict_of, list_of, short_repo, time_of, words
from heinzel_sm._models import FactoryTiming, PageRow
from heinzel_sm._routes import ROUTES

_MIN_SAMPLES = 3


@dataclass(frozen=True)
class Forecast:
    version: str
    requested: datetime | None = None
    median: float | None = None
    count: int = 0
    reason: str = ""

    def expected(self) -> datetime | None:
        if self.requested and self.median is not None:
            return self.requested + timedelta(minutes=self.median)
        return None

    def row(self, now: datetime) -> PageRow:
        deadline = self.expected()
        start = f"Requested {self.requested:%d %b %H:%M UTC}" if self.requested else ""
        basis = f"{words(self.median)} median over {self.count} RCs" if self.median is not None else self.reason
        if deadline and deadline <= now:
            basis = f"{words((now - deadline).total_seconds() / 60)} past the {basis}"
            deadline = None
        return PageRow(
            label="Core release",
            value=f"{self.version}, in flight",
            eta=deadline,
            detail=" · ".join(filter(None, (start, basis))),
            href=ROUTES["releases"],
        )


def _held(activity: Reading, why: Reading, version: str, pr: int | None) -> str:
    flight = dict_of(why.data.get("release"))
    if not why.usable or not activity.usable:
        return "Awaiting fresh release data"
    if flight.get("active") and flight.get("version") != version:
        return "Release reports disagree"
    if flight.get("version") == version:
        checks = dict_of(flight.get("checks"))
        if flight.get("blockers") or checks.get("failed") or checks.get("failing"):
            return "Release blocked"
        if pr and (other := wire.number(flight.get("pull_request"))) and pr != other:
            return "Release PR changed"
    for row in map(dict_of, list_of(dict_of(activity.data.get("prs")).get("open_list"))):
        if (
            pr
            and wire.number(row.get("number")) == pr
            and short_repo(str(row.get("repo"))) == "Core"
            and str(row.get("why")).startswith(("CI red:", "merge state DIRTY", "merge state BEHIND"))
        ):
            return f"PR #{pr} needs attention"
    return ""


def forecast(release: Reading, why: Reading, activity: Reading, history: FactoryTiming) -> Forecast | None:
    """Do not mix the request clock with PR-stage medians, or extrapolate from stale or conflicting evidence."""
    data = release.data
    version = wire.version(data.get("candidate"))
    if (
        not release.usable
        or "rc" not in version
        or not (data.get("candidate_requested_at") or data.get("candidate_pr"))
    ):
        return None
    if data.get("published") == version or any(
        row.get("tag") == f"v{version}" and short_repo(str(row.get("repo"))) == "Core"
        for row in map(dict_of, list_of(activity.data.get("releases")))
    ):
        return Forecast(version, reason="Already published")
    start = time_of(data.get("candidate_requested_at"))
    pr = wire.number(data.get("candidate_pr"))
    opened = time_of(data.get("candidate_pr_opened_at"))
    if not start or start > release.cutoff or (pr and (not opened or not start <= opened <= release.cutoff)):
        return Forecast(version, reason="Request time unconfirmed")
    if reason := _held(activity, why, version, pr):
        return Forecast(version, start, reason=reason)
    if len(history.samples) < _MIN_SAMPLES or not history.median_minutes:
        return Forecast(version, start, reason="Waiting for three measured RCs")
    return Forecast(version, start, history.median_minutes, len(history.samples))
