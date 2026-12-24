"""The Pull requests tab: what is stuck and who has to move, what goes on by itself, and what merged in a day.

`sm why` and `sm queue list` know the queue, each reason and the expected times; `sm why main` knows main's CI;
`sm status --runners` knows the jobs on the Macs; `sm flow` knows the change behind a pull request and when each one
reached main. Nothing is guessed: a pull request that no single change belongs to has no story, a time sm does not
support is None, and "waits for a Mac" is said only when nothing but Mac tests is left, none of them runs, and no Mac
is free for one.
"""

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Literal, NamedTuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from heinzel_sm import _forecast
from heinzel_sm._facts import short_repo
from heinzel_sm._flow_page import REPOS, FlowDocument, change_of, one_line
from heinzel_sm._models import Host, Job, Page, Problem, Queue, QueueItem, Runners, plugin_version
from heinzel_sm._present import freeze_on, freeze_words, is_idle, plain_reason

type Mover = Literal["builder", "review", "main", "freeze", "mac", "queue", "checks", "unknown"]
"""Who has to move so that a pull request goes on. The queue and running checks move by themselves."""
MOST_WORDS = 300
LOG = re.compile(r" ?\(log: [^)]*\)?")
"""sm names its log file on this Mac; a reader of the page has no use for a path."""
LEFT = re.compile(r"checks pending: (?P<all>.+)$|has not run yet \((?P<some>.+?) still running\)")
HIDDEN = re.compile(r" \(\+(?P<plus>\d+)\)$| and (?P<more>\d+) more$")
BETWEEN_NAMES = re.compile(r", (?![^(]*\))")
"""A comma between two checks, not one inside `Acceptance (ubuntu, browser)`."""
ON_A_MAC = re.compile(r"\bmac(?:os|-)", re.IGNORECASE)
WAITED = re.compile(r"(?P<green>unmerged for|green checks for|waiting) (?P<count>\d+) (?P<unit>min|h|day)")
MINUTES = {"min": 1, "h": 60, "day": 1440}
NOT_GREEN = re.compile(
    r"(?:required checks (?:not green|present but not SUCCESS)|failing checks|checks fail(?:ed|ing)?): (.+)$"
)
REASONS: tuple[tuple[str, Mover, str], ...] = (
    (r"main's latest run is not green|: main is red", "main", "waits until main is green again"),
    (r"main CI evidence is unknown", "main", "nobody can read the checks of main"),
    (r"merge freeze", "freeze", "waits until the merge freeze lifts"),
    (r"unresolved review thread", "review", "a review comment is still open"),
    (r"changed protected paths|reviewed full-PR record", "review", "changes protected files and needs a review"),
    (r"look at reviews, conversations", "review", "all checks are green, a review or an open comment holds it"),
    (r"joins the next batch", "queue", "merges with the next batch"),
    (r"waits for batch (#\d+)", "queue", r"waits for batch \1"),
    (r"(#\d+) (?:is armed; one|went in this tick)", "queue", r"waits for \1, one merges at a time"),
    (r"main's CI run.*has not completed", "queue", "waits for the checks of main"),
    (r"the queue's (?:.* )?pushed a new head", "queue", "the queue has just updated it"),
    (r"the queue's update runs", "queue", "the queue is updating it"),
    (r"waits for the queue's update|the queue updates it once", "queue", "the queue updates it soon"),
    (r"the queue does not update it|the queue's update of .* failed", "builder", "has to be updated by hand"),
    (r"merge conflicts|conflicting", "builder", "conflicts with main"),
    (r"diverged|behind main", "builder", "has to catch up with main"),
    (r"head moved|no guarded head", "builder", "has a new version nobody checked in yet"),
    (r"contexts missing from the PR rollup: ([^;]+)", "builder", r"a required check never ran: \1"),
    (r"checks not settled|no checks reported", "checks", "its checks have no result yet"),
    (r"mergeStateStatus UNKNOWN", "checks", "GitHub has not said yet whether it can merge"),
)
"""sm's reasons: who has to move, and what a reader is told. The first that fits wins."""
SAYS: list[tuple[re.Pattern[str], Mover, str]] = [
    (re.compile(pattern, re.IGNORECASE), who, words) for pattern, who, words in REASONS
]


PREFIX = re.compile(r"^[a-z]+(?:\([^)]*\))?!?: +(?=\S)")
"""`fix(web): ` of a title: the mark of a change already says what kind it is."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Pull(_Frozen):
    """A pull request in the merge queue, or one that somebody has to work on before it can go on."""

    key: str
    name: str = Field(description="`Core #2041`, or sm's own name while the repository is unknown.")
    title: str = ""
    url: str = ""
    place: Literal["work", "queue"]
    who: Mover = Field(description="Who has to move.")
    says: str = Field(description="Why it is not merged yet, in a few words; empty when sm names no reason.")
    waited_minutes: int | None = Field(default=None, description="How long it waits, or how long it has been green.")
    is_green: bool = Field(default=False, description="Its own checks have been green for `waited_minutes`.")
    checks: list[str] = Field(default_factory=list[str], description="The checks it still waits for, as sm names them.")
    before: int | None = Field(default=None, description="Jobs that wait for a Mac before its own; None: unknown.")
    expected: AwareDatetime | None = Field(default=None, description="When sm expects the merge.")
    is_idle: bool = Field(default=False, description="It needs work and was queued days ago.")
    queued_days: int | None = Field(default=None, description="Whole days since it was queued.")
    item: str | None = Field(default=None, description="The key of its change in the flow.")


class Main(_Frozen):
    """main's CI and whether anything holds the merges."""

    state: Literal["green", "red", "running", "unknown"]
    before: Literal["green", "red", "unknown"] = Field(default="unknown", description="The last finished run.")
    failing: list[str] = Field(default_factory=list[str])
    commit: str = ""
    url: str | None = None
    held: str = Field(default="", description="What holds every merge, e.g. a merge freeze; empty: nothing.")


class PullsPage(_Frozen):
    """The Pull requests tab as data."""

    title: str = "Pull requests"
    read_at: AwareDatetime | None = Field(default=None, description="When sm looked at the queue.")
    age_minutes: float = 0
    is_stale: bool = False
    problem: Problem | None = None
    pulls: list[Pull] = Field(default_factory=list[Pull], description="First what needs work, then the queue in order.")
    main: Main | None = None
    macs_do: list[str] = Field(default_factory=list[str], description="What the Macs work for now, e.g. `a release`.")
    merged_day: int | None = None
    merged_week: int | None = None
    usual_minutes: float | None = Field(default=None, description="From the queue to main, the median.")
    advice: list[str] = Field(default_factory=list[str], description="What sm advises while main is red.")
    flow: FlowDocument | None = Field(default=None, description="For the stories of the changes.")
    more: Page = Field(description="Every row with sm's own words: what stands behind the folds.")
    plugin_version: str = Field(default_factory=plugin_version)


class _Macs(NamedTuple):
    """The jobs on the Macs; `waiting` is None with an sm that does not list the jobs that wait."""

    running: Sequence[Job]
    waiting: Sequence[Job] | None
    is_full: bool
    """Whether no Mac can take one more job now; a Mac that did not answer may have a place."""


class _Why(NamedTuple):
    who: Mover
    says: str
    checks: Sequence[str] = ()
    before: int | None = None


def _is_full(host: Host) -> bool:
    if host.availability == "busy":
        return host.slots is not None and host.busy_slots is not None and host.busy_slots >= host.slots
    return host.availability in {"gated", "offline"}


def _macs(value: Runners, now: datetime) -> _Macs | None:
    """The jobs on the Macs, or None when nobody can say: no answer, an incomplete one, or an old one."""
    if value.problem or not value.jobs_complete or value.read_at is None:
        return None
    if now - value.read_at > timedelta(minutes=value.stale_minutes):
        return None
    return _Macs(value.jobs_now, value.jobs_waiting, bool(value.hosts) and all(map(_is_full, value.hosts)))


def _is_of(job: Job, item: QueueItem) -> bool:
    return job.pr is not None and job.pr == item.number and job.repo.lower() == item.repo.lower()


def _left(text: str) -> tuple[list[str], int]:
    """The checks sm says are still open, and how many more it only counted."""
    found = LEFT.search(text)
    if found is None:
        return [], 0
    names, hidden = found["all"] or found["some"], 0
    if cut := HIDDEN.search(names):
        names, hidden = names[: cut.start()], int(cut["plus"] or cut["more"])
    return [one_line(name) for name in BETWEEN_NAMES.split(names)], hidden


def _checks(item: QueueItem, names: list[str], hidden: int, macs: _Macs | None) -> _Why:
    """Checks are still open. It waits for a Mac when only Mac tests are left, none runs, and none could begin now."""
    count = len(names) + hidden
    if hidden or not all(ON_A_MAC.search(name) for name in names):
        return _Why("checks", f"{count} check{' is' if count == 1 else 's are'} still running", names)
    if macs is None:
        return _Why("checks", "only its Mac tests are left", names)
    if any(_is_of(job, item) for job in macs.running):
        return _Why("checks", "only its Mac tests are left, and they run", names)
    own = [place for place, job in enumerate(macs.waiting or ()) if _is_of(job, item)]
    if own or macs.is_full:
        return _Why("mac", "waits for a Mac", names, own[0] if own else None)
    return _Why("checks", "only its Mac tests are left, none runs yet", names)


def _why(item: QueueItem, macs: _Macs | None) -> _Why:
    """Who has to move, and the reason in a few words."""
    if item.batch_pr:
        return _Why("queue", f"merges with batch #{item.batch_pr}")
    text = LOG.sub("", item.reason)
    names, hidden = _left(text)
    if names:
        return _checks(item, names, hidden, macs)
    for pattern, who, words in SAYS:
        if found := pattern.search(text):
            return _Why(who, one_line(found.expand(words))[:MOST_WORDS])
    return _other(item, text)


def _other(item: QueueItem, text: str) -> _Why:
    """A reason in sm's own words: one that needs work waits for a builder, of a queued one nobody can say."""
    needs_work = item.state != "queued"
    if found := NOT_GREEN.search(text):
        words = one_line(f"a check failed: {found[1]}" if needs_work else f"waits for {found[1]}")[:MOST_WORDS]
        return _Why("builder" if needs_work else "checks", words)
    said = one_line(plain_reason(text).removeprefix("auto-merge not set: "))[:MOST_WORDS]
    if needs_work:
        return _Why("builder", said if said and said != item.state else "needs work")
    return _Why("unknown", said or ("auto-merge is off" if item.unarmed else ""))


def _title(text: str) -> str:
    words = PREFIX.sub("", one_line(text))[:MOST_WORDS]
    return words[:1].upper() + words[1:]


def _pull(value: Queue, item: QueueItem, macs: _Macs | None, flow: FlowDocument | None, now: datetime) -> Pull:
    why, waited = _why(item, macs), WAITED.search(item.reason)
    repo = REPOS.get(item.repo.rsplit("/", 1)[-1])
    return Pull(
        key=item.key,
        name=f"{short_repo(item.repo)} #{item.number}" if item.repo and item.number else item.key,
        title=_title(item.title),
        url=item.url if item.url.startswith("https://github.com/") else "",
        place="work" if item.state != "queued" or why.who in {"builder", "review"} else "queue",
        who=why.who,
        says=why.says,
        waited_minutes=int(waited["count"]) * MINUTES[waited["unit"]] if waited else None,
        is_green=waited is not None and waited["green"] != "waiting" and why.who != "checks",
        checks=list(why.checks),
        before=why.before,
        expected=_forecast.deadline(value, item, now),
        is_idle=is_idle(item),
        queued_days=item.idle_days,
        item=change_of(flow, repo, item.number) if repo else None,
    )


def _doing(job: Job) -> str:
    """Whom a job on a Mac works for."""
    if job.label.endswith("-release"):
        return "a release"
    if job.pr:
        return f"{short_repo(job.repo)} #{job.pr}"
    return "main" if job.branch in {"main", "master"} else one_line(job.branch or "")[:MOST_WORDS]


def _main(value: Queue) -> Main | None:
    if value.main is None:
        return None
    repo = next((item.repo for item in value.items if item.repo.endswith("/heinzel")), "")
    return Main(
        state=value.main.state,
        before=value.main.last_completed,
        failing=[one_line(name)[:MOST_WORDS] for name in value.main.failing],
        commit=value.main.head[:8],
        url=f"https://github.com/{repo}/actions/runs/{value.main.run}" if repo and value.main.run else None,
        held=freeze_words(value).removeprefix("Merge freeze: ") if freeze_on(value) else "",
    )


def build(value: Queue, page: Page, runners: Runners, flow: FlowDocument | None, now: datetime) -> PullsPage:
    """The whole tab; `page` is the older page of the queue, whose rows are kept behind folds."""
    age = max(0.0, (now - value.read_at) / timedelta(minutes=1)) if value.read_at else 0.0
    macs = _macs(runners, now)
    pulls = [] if value.problem else [_pull(value, item, macs, flow, now) for item in value.items]
    stats = value.stats
    return PullsPage(
        read_at=value.read_at,
        age_minutes=round(age, 1),
        is_stale=age > value.stale_minutes,
        problem=value.problem,
        pulls=sorted(pulls, key=lambda pull: (pull.place == "queue", pull.is_idle)),
        main=None if value.problem else _main(value),
        macs_do=list(dict.fromkeys(filter(None, map(_doing, macs.running)))) if macs else [],
        merged_day=stats.merged_24h if stats else None,
        merged_week=stats.merged_7d if stats else None,
        usual_minutes=stats.queued_to_merged_median_minutes if stats else None,
        advice=[one_line(line)[:MOST_WORDS] for line in value.advice],
        flow=flow,
        more=page,
    )
