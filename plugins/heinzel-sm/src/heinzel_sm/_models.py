"""What the plugin reads from sm and shows: settings, the three subjects and one generic detail page."""

from typing import Literal

from heinzel import ModuleSettings
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

READ_AT = "When sm answered, in UTC."

type Tone = Literal["neutral", "ok", "warn", "bad"]
type ProblemKind = Literal[
    "missing",
    "gh-missing",
    "signed-out",
    "busy",
    "timeout",
    "failed",
    "outdated",
    "unconfigured",
    "no-snapshot",
]


class SmSettings(ModuleSettings):
    """Where sm is and what to watch: the `[sm]` table in the hz config, or `HZ_SM__<FIELD>` variables."""

    executable: str | None = Field(
        default=None,
        description="Path to the sm program; empty: `sm` on PATH, else uvx with steuermaschine and its Heinzel plugin.",
    )
    runner_label: str = Field(
        default="heinzel-mac",
        min_length=1,
        max_length=40,
        description="The self-hosted runner label whose running jobs the Runners page lists.",
    )
    read_from: Literal["auto", "snapshots", "sm"] = Field(
        default="auto",
        description="`snapshots`: read the files the producer writes (`hz sm producer-install`); `sm`: run sm on "
        "every read; `auto`: snapshots once this Mac runs the producer, else sm.",
    )
    snapshot_dir: str = Field(
        default="~/Library/Caches/heinzel-sm",
        description="Where the producer writes its snapshots on this Mac.",
    )
    stale_minutes: int = Field(
        default=5, ge=2, le=120, description="After how many minutes a snapshot is shown as stale."
    )
    cache_seconds: int = Field(
        default=60, ge=15, le=3600, description="How long one sm answer is reused before sm runs again."
    )
    stats_cache_seconds: int = Field(
        default=600,
        ge=60,
        le=7200,
        description="How long the activity statistics are reused; sm searches GitHub across repositories for them.",
    )


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Problem(_Frozen):
    """Why sm gave no usable answer, in words a person can act on."""

    kind: ProblemKind = Field(description="What went wrong, as a stable word.")
    message: str = Field(description="What happened, one sentence.")
    fix: str | None = Field(default=None, description="What to do about it, if anything.")


class Stage(_Frozen):
    """One stage of a release, as `sm why VERSION` reports it."""

    name: str
    result: str = ""
    end: str = ""


class Releases(_Frozen):
    """Where Core's releases stand: the release in flight and the last published, accepted and live versions."""

    stale_minutes: int = Field(default=5, description="After how many minutes these facts count as stale.")
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    problem: Problem | None = None
    active: bool = Field(default=False, description="Whether a release is in flight.")
    version: str | None = Field(default=None, description="The version in flight.")
    phase: str = Field(default="", description="The phase of the release in flight.")
    next: str | None = Field(default=None, description="The next command, or the blocker, of the release.")
    blockers: list[str] = Field(default_factory=list[str])
    notes: list[str] = Field(default_factory=list[str], description="sm's own lines about the release.")
    newest: str | None = Field(default=None, description="The newest version sm knows a release tail of.")
    stages: list[Stage] = Field(default_factory=list[Stage], description="The stages of the newest version.")
    published: str | None = None
    accepted: str | None = None
    live: str | None = None


class QueueItem(_Frozen):
    """One pull request in the merge queue."""

    key: str = Field(description="The queue's name of it, e.g. `1148` or `plugins #155`.")
    state: str = Field(description="Its queue state, e.g. `queued` or `needs work`.")
    reason: str = Field(default="", description="Why it does not merge yet, one line.")


class MainCi(_Frozen):
    """main's latest CI run."""

    state: Literal["green", "red", "running", "unknown"]
    run: int | None = None
    head: str = ""
    failing: list[str] = Field(default_factory=list[str])
    last_completed: Literal["green", "red", "unknown"] = "unknown"


class _Loose(BaseModel):
    """A row of a contract sm is still growing: unknown fields are ignored, missing ones take their defaults."""

    model_config = ConfigDict(frozen=True, extra="ignore")


class ThisHost(_Loose):
    """This Mac's role from `config/hosts.toml` (sm's `this_host`)."""

    name: str = ""
    listed: bool = False
    roles: list[str] = Field(default_factory=list[str])
    is_driver: bool = False
    driver: str = ""


class EtaItem(_Loose):
    """The expected merge of one queued pull request."""

    key: str
    position: int = 0
    minutes: float | None = None
    at: str = ""


class QueueEta(_Loose):
    """The expected time until the queue is merged (`eta` of `sm queue list`)."""

    estimate: bool = True
    basis: str = ""
    total_minutes: float | None = None
    done_at: str = ""
    after_blockers: bool = False
    items: list[EtaItem] = Field(default_factory=list[EtaItem])


class QueueStats(_Loose):
    """The queue's counts and its median queued-to-merged time (`stats` of `sm queue list`)."""

    queued: int = 0
    needs_work: int = 0
    merged_24h: int = 0
    merged_7d: int = 0
    queued_to_merged_median_minutes: float | None = None
    blockers: list[str] = Field(default_factory=list[str])


class Queue(_Frozen):
    """The merge queue: what is in it and why it does not merge."""

    stale_minutes: int = Field(default=5, description="After how many minutes these facts count as stale.")
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    problem: Problem | None = None
    items: list[QueueItem] = Field(default_factory=list[QueueItem])
    main: MainCi | None = None
    freeze: bool = False
    verdict: str = ""
    advice: list[str] = Field(default_factory=list[str], description="The main-red advice, when there is one.")
    eta: QueueEta | None = None
    stats: QueueStats | None = None
    this_host: ThisHost | None = None


class Runner(BaseModel):
    """A self-hosted runner (contract of `sm status --runners`)."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    name: str
    labels: list[str] = Field(default_factory=list[str])
    status: str = "offline"
    busy: bool = False
    host: str = ""


class Job(BaseModel):
    """A CI job, running now or in the last 24 hours (contract of `sm status --runners`)."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    job: str
    repo: str = ""
    label: str = ""
    run: int | None = None
    started: str = ""
    conclusion: str = ""
    minutes: float | None = None
    wait_minutes: float | None = None
    runner: str = ""
    host: str = ""
    hosted: bool | None = None


class Runners(_Frozen):
    """Self-hosted runners, the jobs on them and the hosted macOS queue wait."""

    stale_minutes: int = Field(default=5, description="After how many minutes these facts count as stale.")
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    problem: Problem | None = None
    label: str = Field(default="heinzel-mac", description="The runner label whose jobs `jobs_now` lists.")
    runners: list[Runner] = Field(default_factory=list[Runner])
    jobs_now: list[Job] = Field(default_factory=list[Job], description="Jobs running now on `label`.")
    jobs_total: int = 0
    jobs_succeeded: int = 0
    jobs_failed: int = 0
    jobs_cancelled: int = 0
    recent: list[Job] = Field(default_factory=list[Job], description="Jobs of the last 24 hours, newest first.")
    macos_queued: int | None = None
    macos_wait_median: float | None = None
    macos_wait_max: float | None = None
    hosts: list["Host"] = Field(default_factory=list["Host"], description="Self-hosted hosts and their VMs.")
    this_host: ThisHost | None = None
    wait_hosted: "Wait | None" = None
    wait_self_hosted: "Wait | None" = None
    speed_hosted: "Speed | None" = None
    speed_self_hosted: "Speed | None" = None


class PageRow(_Frozen):
    """One fact on a detail page: a label, its value and an optional quieter line."""

    label: str
    value: str
    detail: str | None = None
    tone: Tone = "neutral"
    href: str | None = Field(default=None, description="Where a tap goes: an https link or an in-app path.")


class PageSection(_Frozen):
    """A titled group of facts; `empty` says what an empty group means."""

    title: str
    rows: list[PageRow] = Field(default_factory=list[PageRow])
    empty: str | None = None


class Series(_Frozen):
    """One series of a page chart: a name and one value per day."""

    name: str
    values: list[float]


class Chart(_Frozen):
    """A small bar chart of days; `summary` says it in words."""

    title: str
    summary: str
    labels: list[str]
    series: list[Series]


class Page(_Frozen):
    """A detail page as data, drawn by the plugin's one view so every page reads the same on a phone."""

    title: str
    headline: str = Field(description="The one line that matters most.")
    tone: Tone = "neutral"
    summary: str | None = None
    problem: Problem | None = None
    sections: list[PageSection] = Field(default_factory=list[PageSection])
    chart: Chart | None = None
    commands: list[str] = Field(default_factory=list[str], description="The read-only sm commands it came from.")
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)


class Vm(_Loose):
    """A runner VM on a self-hosted host."""

    name: str
    age_minutes: float | None = None
    job: str = ""


class Host(_Loose):
    """A self-hosted runner host and its VMs (`sm status --runners --host`)."""

    name: str = "this Mac"
    supervisor: str = ""
    disk_gb: float | None = None
    vms: list[Vm] = Field(default_factory=list[Vm])
    error: str = Field(default="", description="Why sm could not read the host, else empty.")
    label: str = ""
    roles: list[str] = Field(default_factory=list[str])
    slots: int | None = None
    availability: str = Field(default="", description="offline, gated, busy, idle or online (gates unknown).")
    reasons: list[str] = Field(default_factory=list[str], description="Why it is offline or gated.")
    warnings: list[str] = Field(default_factory=list[str])
    busy_slots: int | None = None
    runners_online: int | None = None
    jobs_24h: int | None = None
    failed_24h: int | None = None


class Wait(_Loose):
    """How long jobs waited for a runner, or how long runs took."""

    median_minutes: float | None = None
    p90_minutes: float | None = None
    jobs: int | None = None


class Speed(_Loose):
    """One side of the 7-day speed comparison."""

    wait_median_minutes: float | None = None
    run_median_minutes: float | None = None
    runs: int | None = None


class PrRow(_Loose):
    """An open pull request in the activity statistics."""

    repo: str
    number: int
    title: str = ""
    state: str = ""
    url: str = ""
    age_hours: float | None = None
    why: str = ""


class RepoActivity(_Loose):
    """One repository's pull request and bead counts."""

    repo: str
    merged_today: int = 0
    merged_week: int = 0
    opened_today: int = 0
    opened_week: int = 0
    ready: int = 0
    needs_work: int = 0
    held: int = 0
    beads_open: int = 0
    beads_opened_today: int = 0
    beads_closed_today: int = 0


class TrendDay(_Loose):
    """One day of the 14-day trend."""

    date: str
    merged: int = 0
    beads_closed: int = 0


class UrgentBead(_Loose):
    """The oldest open P0 or P1 bead."""

    id: str
    priority: int = 1
    title: str = ""
    age_days: float | None = None


class Activity(_Frozen):
    """Pull request and bead statistics (`sm status --activity`)."""

    stale_minutes: int = Field(default=5, description="After how many minutes these facts count as stale.")
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    problem: Problem | None = None
    merged_today: int = 0
    merged_week: int = 0
    opened_today: int = 0
    opened_week: int = 0
    ready: int = 0
    needs_work: int = 0
    held: int = 0
    beads_opened_today: int = 0
    beads_closed_today: int = 0
    beads_opened_week: int = 0
    beads_closed_week: int = 0
    open_by_priority: dict[str, int] = Field(default_factory=dict[str, int])
    open_by_kind: dict[str, int] = Field(default_factory=dict[str, int])
    oldest_urgent: UrgentBead | None = None
    repos: list[RepoActivity] = Field(default_factory=list[RepoActivity])
    open_prs: list[PrRow] = Field(default_factory=list[PrRow])
    trend: list[TrendDay] = Field(default_factory=list[TrendDay])


class Note(_Loose):
    """A dated note of a bead."""

    at: str = ""
    text: str


class Bead(_Loose):
    """One bead, as `sm work list all` reports it; fields an older sm leaves out stay empty."""

    bead: str
    title: str
    priority: int = 2
    assignee: str = ""
    due: str = ""
    kind: str = ""
    status: str = ""
    phase: str = ""
    repo: list[str] = Field(default_factory=list[str])
    area: list[str] = Field(default_factory=list[str])
    created: str = ""
    updated: str = ""
    description: str = ""
    notes: list[Note] = Field(default_factory=list[Note])


class Choice(_Frozen):
    """An option of a form field: the value sm takes and its label."""

    value: str
    label: str


class Beads(_Frozen):
    """The bead list for the Beads tab, and what its filters and form may offer."""

    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    problem: Problem | None = None
    beads: list[Bead] = Field(default_factory=list[Bead])
    complete: bool = Field(
        default=False, description="Whether sm's list carries kind, repo, state and description, so filters work."
    )
    note: str | None = Field(default=None, description="What an older sm leaves out, in words.")
    kinds: list[Choice] = Field(default_factory=list[Choice])
    sizes: list[Choice] = Field(default_factory=list[Choice])
    repos: list[Choice] = Field(default_factory=list[Choice])
    severities: list[Choice] = Field(default_factory=list[Choice])


class WriteResult(_Frozen):
    """What a bead write did: sm's answer in words, or why it failed."""

    ok: bool
    message: str
    bead: str | None = None


Runners.model_rebuild()
