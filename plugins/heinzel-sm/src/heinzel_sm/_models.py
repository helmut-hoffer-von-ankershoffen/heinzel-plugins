"""What the plugin reads from sm and shows: settings, the three subjects and one generic detail page."""

from typing import Literal

from heinzel import ModuleSettings
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

type Tone = Literal["neutral", "ok", "warn", "bad"]
type ProblemKind = Literal[
    "missing", "gh-missing", "signed-out", "busy", "timeout", "failed", "outdated", "unconfigured"
]


class SmSettings(ModuleSettings):
    """Where sm is and what to watch: the `[sm]` table in the hz config, or `HZ_SM__<FIELD>` variables."""

    executable: str | None = Field(
        default=None,
        description="Path to the sm program; empty: `sm` on PATH, else uvx with steuermaschine and its Heinzel plugin.",
    )
    runner_label: str = Field(
        default="mini-pro",
        min_length=1,
        max_length=40,
        description="The self-hosted runner label whose running jobs the Runners page lists.",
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

    read_at: AwareDatetime | None = Field(default=None, description="When sm answered, in UTC.")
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


class Queue(_Frozen):
    """The merge queue: what is in it and why it does not merge."""

    read_at: AwareDatetime | None = Field(default=None, description="When sm answered, in UTC.")
    problem: Problem | None = None
    items: list[QueueItem] = Field(default_factory=list[QueueItem])
    main: MainCi | None = None
    freeze: bool = False
    verdict: str = ""
    advice: list[str] = Field(default_factory=list[str], description="The main-red advice, when there is one.")


class Runner(BaseModel):
    """A self-hosted runner (contract of `sm status --runners`)."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    name: str
    labels: list[str] = Field(default_factory=list[str])
    status: str = "offline"
    busy: bool = False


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


class Runners(_Frozen):
    """Self-hosted runners, the jobs on them and the hosted macOS queue wait."""

    read_at: AwareDatetime | None = Field(default=None, description="When sm answered, in UTC.")
    problem: Problem | None = None
    label: str = Field(default="mini-pro", description="The runner label whose jobs `jobs_now` lists.")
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


class PageRow(_Frozen):
    """One fact on a detail page: a label, its value and an optional quieter line."""

    label: str
    value: str
    detail: str | None = None
    tone: Tone = "neutral"


class PageSection(_Frozen):
    """A titled group of facts; `empty` says what an empty group means."""

    title: str
    rows: list[PageRow] = Field(default_factory=list[PageRow])
    empty: str | None = None


class Page(_Frozen):
    """A detail page as data, drawn by the plugin's one view so every page reads the same on a phone."""

    title: str
    headline: str = Field(description="The one line that matters most.")
    tone: Tone = "neutral"
    summary: str | None = None
    problem: Problem | None = None
    sections: list[PageSection] = Field(default_factory=list[PageSection])
    commands: list[str] = Field(default_factory=list[str], description="The read-only sm commands it came from.")
    read_at: AwareDatetime | None = Field(default=None, description="When sm answered, in UTC.")
