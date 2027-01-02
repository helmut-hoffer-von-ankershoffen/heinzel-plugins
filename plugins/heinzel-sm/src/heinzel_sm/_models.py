"""What the plugin reads from sm and shows: settings, the three subjects and one generic detail page."""

import datetime as dt
import re
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, Annotated, ClassVar, Literal, cast

from heinzel import ModuleSettings
from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

if TYPE_CHECKING:
    from collections.abc import Sequence

READ_AT = "When sm answered, in UTC."

type Tone = Literal["neutral", "ok", "warn", "bad"]
type Trend = Literal["better", "worse", "flat", "unknown"]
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

    release_notices: bool = Field(default=False, description="Notify when a Core release is verified live on the Mini.")
    executable: str | None = Field(
        default=None,
        description="Path to the sm program; empty: `sm` on PATH, else uvx with steuermaschine and its Heinzel plugin.",
    )
    runner_label: str = Field(
        default="heinzel-mac",
        min_length=1,
        max_length=40,
        description="Base runner label. Includes the corresponding -ci and -release job labels.",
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
    snapshot_host: str = Field(
        default="",
        pattern=r"^([A-Za-z0-9_][A-Za-z0-9._@-]*)?$",
        description="SSH name of the Mac whose producer's snapshots this Mac reads; empty: this Mac's own.",
    )
    stale_minutes: int = Field(
        default=15, ge=2, le=120, description="After how many minutes a snapshot is shown as stale."
    )
    cache_seconds: int = Field(
        default=300, ge=15, le=3600, description="How long one sm answer is reused before sm runs again."
    )
    stats_cache_seconds: int = Field(
        default=600,
        ge=60,
        le=7200,
        description="How long the activity statistics are reused; sm searches GitHub across repositories for them.",
    )

    allowed_in_project: ClassVar[frozenset[str]] = frozenset({"runner_label"})
    ignored_in_project: ClassVar[frozenset[str]] = frozenset(
        {"executable", "read_from", "snapshot_dir", "snapshot_host"}
    )
    """A project's hz.toml must not choose the program that runs, nor the Mac and folder the facts come from."""


def plugin_version() -> str:
    """The installed version of this plugin, shown in the page header."""
    try:
        return version("heinzel-sm")
    except PackageNotFoundError:
        return ""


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
    start: str = ""
    end: str = ""


class Candidate(_Frozen):
    """One release candidate that is not yet fully done: where it stands and what comes next."""

    version: str
    stage: str = Field(description="cut, release PR CI, tail running or accepted.")
    elapsed_minutes: float | None = Field(default=None, description="Since elapsed_from, when measured.")
    elapsed_from: Literal["the cut", "request", "release creation"] = "the cut"
    testflight: str = Field(default="", description="Its TestFlight state in words; empty when sm says nothing.")
    next_stage: str = Field(default="", description="The next stage, in words.")
    eta_minutes: float | None = Field(default=None, description="Minutes to the next stage from a median; None: none.")
    median_minutes: float | None = Field(default=None, description="The median that ETA came from; None: no sample.")


class RcRate(_Frozen):
    """Metric 5b: release candidates published in the last 24 hours against the target."""

    count: float
    target: float | None = None


class Releases(_Frozen):
    """Where Core's releases stand: the release in flight and the last published, accepted and live versions."""

    stale_minutes: int = Field(default=5, description="After how many minutes these facts count as stale.")
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    problem: Problem | None = None
    activity_at: AwareDatetime | None = Field(default=None, description="When sm why and sm release were read.")
    active: bool = Field(default=False, description="Whether a release is in flight.")
    flight_age_minutes: float | None = Field(default=None, description="Time in flight, as sm why reported it.")
    flight_testflight: str = Field(default="", description="TestFlight observation matching the release in flight.")
    version: str | None = Field(default=None, description="The version in flight.")
    phase: str = Field(default="", description="The phase of the release in flight.")
    next: str | None = Field(default=None, description="The next command, or the blocker, of the release.")
    blockers: list[str] = Field(default_factory=list[str])
    notes: list[str] = Field(default_factory=list[str], description="sm's own lines about the release.")
    newest: str | None = Field(default=None, description="The newest version sm knows a release tail of.")
    recent: list[tuple[str, str]] = Field(
        default_factory=list[tuple[str, str]], description="The newest releases and their tail states, newest first."
    )
    stages: list[Stage] = Field(default_factory=list[Stage], description="The stages of the newest version.")
    published: str | None = None
    accepted: str | None = None
    live: str | None = Field(default=None, description="Last version with a health check on record.")
    running: str | None = Field(default=None, description="Current service version, only when reported by sm.")
    candidates: list[Candidate] = Field(
        default_factory=list[Candidate], description="Release candidates newer than the newest final, not yet done."
    )
    past_cut: list[str] = Field(default_factory=list[str], description="Versions with evidence that the cut has ended.")
    release_links: dict[str, str] = Field(default_factory=dict[str, str])
    metrics_at: AwareDatetime | None = Field(default=None, description="Time of the independent RC metrics sample.")
    metrics_complete: bool = Field(default=False, description="Whether metrics include a candidate status report.")
    live_at: AwareDatetime | None = Field(
        default=None, description="Time of the health check for the verified version."
    )
    accepted_rc: str | None = Field(default=None, description="Latest published, accepted RC newer than stable.")
    accepted_rc_testflight: str = ""
    rc_rate: RcRate | None = None
    pace: str = ""
    unproven: str | None = Field(
        default=None, description="The version running on the Mini when it has no recorded health proof; never `live`."
    )
    unread: str | None = Field(
        default=None,
        description="Why the newest version's stages could not be read; published and live not found are unknown.",
    )
    measures: "ReleaseMeasures | None" = Field(
        default=None, description="Builds, release candidates and releases measured by sm; its numbers and words."
    )


class ReleaseGlance(_Frozen):
    """The release activity shown on Today and in the footer detail."""

    lines: list[str] = Field(default_factory=list[str])
    tone: Tone = "neutral"


class QueueItem(_Frozen):
    """One pull request in the merge queue."""

    key: str = Field(description="The queue's name of it, e.g. `1148` or `plugins #155`.")
    state: str = Field(description="Its queue state, e.g. `queued` or `needs work`.")
    reason: str = Field(default="", description="Why it does not merge yet, one line.")
    repo: str = Field(default="", description="`owner/name` of its repository.")
    number: int | None = None
    title: str = ""
    url: str = ""
    unarmed: bool = Field(
        default=False, description="Auto-merge explicitly off, even if a different wait takes priority."
    )
    batch_pr: int | None = Field(default=None, description="The batch PR merging this member in the same repository.")
    idle_days: int | None = Field(default=None, description="Whole days since it entered the queue, when sm says when.")


type Repair = Literal["", "in", "tested", "failing", "agent", "nobody", "unknown"]
"""How far the repair of a red main is: it got in, it is tested, it fails itself, somebody took it, nobody did."""


class MainCi(_Frozen):
    """main's latest CI run."""

    state: Literal["green", "red", "running", "unknown"]
    run: int | None = None
    head: str = ""
    failing: list[str] = Field(default_factory=list[str])
    last_completed: Literal["green", "red", "unknown"] = "unknown"
    since: AwareDatetime | None = Field(default=None, description="When the first of the failed runs began.")
    repair: Repair = Field(default="", description="Who mends a red main, as far as sm knows; empty: main is not red.")
    helped: AwareDatetime | None = Field(default=None, description="Since when somebody is on it, where sm knows it.")
    due: AwareDatetime | None = Field(default=None, description="When the run that judges it again usually ends.")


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
    main_ci_minutes: float | None = Field(default=None, gt=0, description="How long main's own tests usually run.")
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


class Waiting(_Frozen):
    """The changes that are finished and wait to get in."""

    all: int = Field(description="Every one of them, a combined pull request never counted beside its parts.")
    needs: int = Field(description="Those that go on only when somebody does something, without the left ones.")
    left: int = Field(
        default=0, description="Those that needed it days ago and that nobody took up: no news, no alarm."
    )


class Queue(_Frozen):
    """The merge queue: what is in it and why it does not merge."""

    stale_minutes: int = Field(default=5, description="After how many minutes these facts count as stale.")
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    problem: Problem | None = None
    items: list[QueueItem] = Field(default_factory=list[QueueItem])
    main: MainCi | None = None
    freeze: bool = False
    freeze_note: str = Field(default="", description="sm's words on who holds the merge freeze and since when.")
    verdict: str = ""
    advice: list[str] = Field(default_factory=list[str], description="The main-red advice, when there is one.")
    eta: QueueEta | None = None
    stats: QueueStats | None = None
    waiting: Waiting | None = Field(default=None, description="The changes that wait to get in, as every tab counts.")
    next_minutes: float | None = Field(
        default=None, description="Until the next pull request gets in, one that carries several changes included."
    )
    this_host: ThisHost | None = None


class Slowest(_Frozen):
    """The step on which a change spends the most time."""

    station: str
    title: str
    minutes: float
    share: float = Field(ge=0, le=1, description="Its part of the usual time of the whole way.")


type Mood = Literal["good", "mixed", "bad", "unknown"]
type Span = Literal["day", "week"]
"""The time a reader chose at the top: the last 24 hours or the last 7 days."""


class First(_Frozen):
    """The first sentence of every tab: how it goes and why."""

    mood: Mood = "unknown"
    lead: str = Field(description="The judgement in a few words; what is wrong comes before anything else.")
    what: str = Field(default="", description="What is stuck, to stand after `lead` and `since`; else empty.")
    mends: str = Field(default="", description="Whether somebody mends what is stuck, as far as sm knows.")
    is_alone: bool = Field(default=False, description="Whether nobody is on it: `mends` is then an alarm of its own.")
    helped: AwareDatetime | None = Field(default=None, description="Since when somebody is on it, to end `mends`.")
    due: AwareDatetime | None = Field(default=None, description="When its tests are usually through; else `when`.")
    when: str = Field(default="", description="That nobody knows yet when it is mended; empty: `due`, or not stuck.")
    but: str = Field(default="", description="What got worse all the same, the two worst things at most; else empty.")
    since: AwareDatetime | None = Field(default=None, description="Since when that is so, where it is known.")
    rest: str = Field(
        default="", description="One sentence more about it, what came to the Macs, and whether the owner is needed."
    )


class Next(_Frozen):
    """The test version that comes next."""

    version: str = Field(default="", description="Empty while nobody has begun it.")
    began: AwareDatetime | None = None
    due: AwareDatetime | None = Field(default=None, description="When it is usually through its tests.")
    changes: int | None = Field(default=None, description="How many changes it holds, or how many wait for it.")
    usual_minutes: float | None = Field(default=None, description="How long one usually takes, tests included.")


class DayDone(_Frozen):
    """What one day brought, for the pictures of 7 days."""

    day: dt.date = Field(description="The day in Berlin; the first and the last are not whole.")
    merged: int | None = Field(default=None, description="Changes that got in; None: nobody counted.")
    passed: int = Field(default=0, description="Test versions that passed their tests on this day.")
    failed: int = Field(default=0, description="Test versions that failed them.")


class Truth(_Frozen):
    """Every number that stands on more than one page; `_truth.agree` makes it, and the views print nothing else."""

    waiting: Waiting | None = None
    slowest: Slowest | None = None
    to_main_minutes: float | None = Field(
        default=None, description="How long a change whose tests are green usually waits until it is in."
    )
    first: dict[Span, First] = Field(
        default_factory=dict[Span, First], description="The first sentence, for each time."
    )
    next: Next | None = Field(
        default=None, description="The test version that comes next; None: nothing waits for one."
    )
    stay: str = Field(default="", description="The version the Macs stay on because a newer one failed its tests.")
    done: dict[Span, int | None] = Field(
        default_factory=dict[Span, int | None],
        description="The one sum of a day and of a week: the changes that came to the owner's Macs. None: not counted.",
    )
    merged_day: int | None = Field(default=None, description="Changes that got in within 24 hours.")
    changes_week: int | None = Field(default=None, description="Changes that got in within 7 days.")
    days: list[DayDone] = Field(
        default_factory=list[DayDone], description="The last 7 days one by one; together they are `changes_week`."
    )
    merged_week: int | None = Field(
        default=None, description="Pull requests merged in 7 days; one can carry several changes."
    )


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
    branch: str | None = None
    pr: int | None = None
    elapsed_minutes: float | None = None


class Runners(_Frozen):
    """Self-hosted runners, the jobs on them and the hosted macOS queue wait."""

    stale_minutes: int = Field(default=5, description="After how many minutes these facts count as stale.")
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    problem: Problem | None = None
    label: str = Field(default="heinzel-mac", description="Base label of the selected runner family.")
    runners: list[Runner] = Field(default_factory=list[Runner])
    registrations_complete: bool = Field(default=True, description="Runner registration and busy data was read.")
    jobs_complete: bool = Field(default=True, description="Running jobs were read without a reported gap.")
    history_complete: bool = Field(default=True, description="The 24-hour job totals were read without a reported gap.")
    jobs_now: list[Job] = Field(
        default_factory=list[Job], description="Observed jobs on the base, CI and release labels."
    )
    jobs_waiting: list[Job] | None = Field(
        default=None, description="Jobs that wait for one of these runners, the oldest first; None: sm does not say."
    )
    jobs_total: int = 0
    jobs_succeeded: int = 0
    jobs_failed: int = 0
    jobs_cancelled: int = 0
    jobs_dropped: int = Field(default=0, description="Cancelled before a Mac took them; in none of the counts above.")
    recent: list[Job] = Field(default_factory=list[Job], description="Jobs of the last 24 hours, newest first.")
    macos_queued: int | None = None
    macos_wait_median: float | None = None
    macos_wait_max: float | None = None
    hosts: list["Host"] = Field(default_factory=list["Host"], description="Self-hosted hosts and their VMs.")
    this_host: ThisHost | None = None
    golden_latest: str = Field(default="", description="The newest golden image there is.")
    wait_hosted: "Wait | None" = None
    wait_self_hosted: "Wait | None" = None
    speed_hosted: "Speed | None" = None
    speed_self_hosted: "Speed | None" = None


class PageRow(_Frozen):
    """One fact on a detail page: a label, its value and an optional quieter line."""

    label: str
    value: str
    eta: AwareDatetime | None = Field(default=None, description="When it is expected; None: no estimate.")
    week: str | None = Field(default=None, description="The value of 7 days; None: it is the same for every time.")
    detail: str | None = None
    tone: Tone = "neutral"
    href: str | None = Field(default=None, description="Where a tap goes: an https link or an in-app path.")


class PageSection(_Frozen):
    """A titled group of facts; `empty` says what an empty group means."""

    title: str
    rows: list[PageRow] = Field(default_factory=list[PageRow])
    empty: str | None = None
    preview: int = Field(default=5, ge=0, description="Rows before the disclosure. Zero folds the section.")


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
    truth: Truth = Field(default_factory=Truth, description="The numbers that stand on other tabs too.")
    lines: dict[Span, str] = Field(
        default_factory=dict[Span, str], description="This tab's own sentence for each time, without a judgement."
    )
    headline: str = Field(description="The one line that matters most.")
    tone: Tone = "neutral"
    summary: str | None = None
    problem: Problem | None = None
    sections: list[PageSection] = Field(default_factory=list[PageSection])
    chart: Chart | None = None
    commands: list[str] = Field(default_factory=list[str], description="The read-only sm commands it came from.")
    tiles: "list[Tile]" = Field(default_factory=list["Tile"], description="The Overview's galleries this tab shows.")
    measures: "ReleaseMeasures | None" = Field(
        default=None, description="The results and levers the Releases tab draws."
    )
    delivery: "list[DeliveryRow]" = Field(default_factory=list["DeliveryRow"])
    runners: "RunnersGlance | None" = None
    next: list[PageRow] = Field(default_factory=list[PageRow], description="What is expected next, with its ETA.")
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    plugin_version: str = Field(default_factory=plugin_version, description="This plugin's version, for the header.")


def _image_name(value: object) -> str:
    return "" if value is None else str(value)


Image = Annotated[str, BeforeValidator(_image_name)]
"""A golden VM image such as `hz-golden-v7`; empty while sm does not report it."""


def image_number(image: str) -> int | None:
    """The N of `hz-golden-vN` (or a bare N), or None when the name ends in no number."""
    found = re.search(r"(\d+)$", image)
    return int(found.group(1)) if found else None


def newest_image(hosts: "Sequence[Host]", named: str = "") -> str:
    """The newest image: what sm calls `golden_latest`, else the newest one any host or VM reports."""
    if image_number(named) is not None:
        return named
    seen = [image for host in hosts for image in (host.golden, *(vm.golden for vm in host.vms))]
    numbered = [image for image in seen if image_number(image) is not None]
    return max(numbered, key=lambda image: image_number(image) or 0, default="")


def image_note(image: str, latest: str) -> tuple[str, bool]:
    """An image in words and whether it is behind the newest; `("", False)` when sm names none."""
    if not image:
        return "", False
    own, newest = image_number(image), image_number(latest)
    if own is not None and newest is not None and own < newest:
        return f"image {image}, behind {latest}", True
    return f"image {image}", False


def host_image(host: "Host", latest: str) -> tuple[str, bool]:
    """A host's image and those of its VMs that differ, in words, and whether any of them is behind."""
    note, behind = image_note(host.golden, latest)
    notes = [note] if note else []
    for image in sorted({vm.golden for vm in host.vms if vm.golden and vm.golden != host.golden}):
        note, old = image_note(image, latest)
        notes.append(f"a VM on {note}")
        behind = behind or old
    return " · ".join(notes), behind


# sm separates the parts of a job with two spaces.
VM_JOB = re.compile(
    r"^(?P<job>.+?)\s+(?:pull_request|push|workflow_dispatch)\s+(?P<branch>\S+)\s+by\s+\S+\s+run\s+(?P<run>\d+)$"
)


class Vm(_Loose):
    """A runner VM on a self-hosted host."""

    name: str
    age_minutes: float | None = None
    job: str = Field(default="", description="Its job as name and branch, short enough for a phone.")
    name_of_job: str = Field(default="", description="The job's name alone.")
    ref: str = Field(default="", description="The Git ref it runs for, when sm says.")
    run: int | None = None
    golden: Image = Field(default="", description="The golden image this VM was cloned from.")

    @model_validator(mode="before")
    @classmethod
    def _parts(cls, value: object) -> object:
        """Take sm's one line apart; the event and the person say nothing here."""
        if not isinstance(value, dict):
            return value
        row = cast("dict[str, object]", value)
        job = str(row.get("job") or "")
        if not (found := VM_JOB.match(job)):
            return {"name_of_job": job} | row | {"job": job}
        words = f"{found['job']} on {found['branch']}"
        return row | {"job": words, "name_of_job": found["job"], "ref": found["branch"], "run": int(found["run"])}


class HostPoint(_Loose):
    """A quarter hour of a host's VM slots (`hosts[].history`), with its CPU and memory pressure."""

    at: str
    slots: float = 0.0
    available: float = 0.0
    used: float = 0.0
    busy: float = 0.0
    cpu_busy: float | None = Field(default=None, description="The host's CPU busy %, 0 to 100; None: not recorded.")
    cpu_from: str = Field(default="", description="idle (measured), load (load per core, older samples) or mixed.")
    pressure_warn: float | None = Field(
        default=None, description="Share 0 to 1 of the samples at memory pressure warn."
    )
    pressure_critical: float | None = Field(default=None, description="Share 0 to 1 at critical; the rest is normal.")


class HostUsage(_Loose):
    """The host over its 24 h history in numbers (`hosts[].usage`), from every sample sm read."""

    samples: int = 0
    slots_open: float | None = None
    vms_up: float = 0.0
    vms_busy: float | None = None
    cpu_busy_avg: float | None = None
    cpu_busy_p95: float | None = None
    cpu_from: str = ""
    pressure_normal: float | None = None
    pressure_warn: float | None = None
    pressure_critical: float | None = None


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
    golden: Image = Field(default="", description="The golden image the host clones new VMs from.")
    cores: int | None = None
    mem_gb: float | None = None
    vm_cpu: int | None = None
    vm_mem_gb: float | None = None
    history: list[HostPoint] = Field(default_factory=list[HostPoint])
    usage: HostUsage | None = None


def runner_host(host: Host) -> Host:
    """Keep only configuration and verified availability when a host cannot run VMs."""
    if host.error:
        return Host(name=host.name, roles=host.roles, slots=host.slots, error="Host probe failed")
    if host.supervisor == "down" or host.availability == "offline":
        return Host(
            name=host.name, roles=host.roles, slots=host.slots, supervisor=host.supervisor, availability="offline"
        )
    return host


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
    pending: int = 0
    held: int = 0
    beads_open: int = 0
    beads_opened_today: int = 0
    beads_closed_today: int = 0


class TrendDay(_Loose):
    """One day of the 14-day trend."""

    date: str
    merged: int = 0
    beads_closed: int = 0
    open_bugs: int | None = None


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
    pending: int = 0
    held: int = 0
    drafts: int = 0
    waiting: Waiting | None = Field(default=None, description="The changes that wait to get in, as every tab counts.")
    done_day: int | None = Field(default=None, description="Changes that came to the Macs within 24 hours.")
    done_week: int | None = Field(default=None, description="Changes that came to the Macs within 7 days.")
    prs_complete: bool = True
    beads_opened_today: int = 0
    beads_closed_today: int = 0
    beads_opened_week: int = 0
    beads_closed_week: int = 0
    open_by_priority: dict[str, int] = Field(default_factory=dict[str, int])
    open_bugs_by_priority: dict[str, int] = Field(
        default_factory=dict[str, int], description="Bugs not closed (open, in progress, blocked) by priority."
    )
    open_by_kind: dict[str, int] = Field(default_factory=dict[str, int])
    oldest_urgent: UrgentBead | None = None
    repos: list[RepoActivity] = Field(default_factory=list[RepoActivity])
    open_prs: list[PrRow] = Field(default_factory=list[PrRow])
    trend: list[TrendDay] = Field(default_factory=list[TrendDay])
    tickets_unknown: str | None = Field(
        default=None,
        description="Why sm could not read the issue tracker; set, every issue figure is unknown, never 0.",
    )


# The Overview page: what the owner can use, three numbers, the delivery matrix and the runner squares

type Freshness = Literal["fresh", "stale", "missing"]
type Fact = Literal["known", "unknown", "placeholder"]
"""`known`: read from a fresh snapshot; `unknown`: its source is stale or failed; `placeholder`: no source yet."""
type SquareState = Literal["busy", "idle", "free", "held", "unknown", "host"]


class TailRow(_Loose):
    """One release of `sm release`'s `tail_rows`: its acceptance and when it went live on the Mini."""

    version: str
    state: str = ""
    live_at: str = ""
    absorbed_by: str = ""


class Source(_Frozen):
    """One snapshot file the Overview reads, and how old it is."""

    name: str = Field(
        description="What it holds, in words: `Releases`, `Merge queue`, `Runners`, `Issues and pull requests`."
    )
    command: str = Field(description="The read-only sm command it comes from.")
    state: Freshness
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)
    age: str = Field(default="", description="How old it is, in words.")
    problem: str | None = None


class Verdict(_Frozen):
    """The one sentence about releases, with what it rests on."""

    tone: Tone
    sentence: str
    details: list[str] = Field(default_factory=list[str])


class Meter(_Frozen):
    """One horizontal bar: a named quantity; `value` None is not measured."""

    label: str
    value: float | None = None
    text: str = ""
    tone: Tone = "neutral"
    target: float | None = Field(default=None, description="Drawn as a tick on the bar, in the bar's unit.")
    stretch: float | None = Field(default=None, description="A second, stricter tick.")


class Layer(_Frozen):
    """One series of a stacked bar chart: a value per bar, bottom first."""

    label: str
    values: list[float]
    tone: Tone = "neutral"


class Mark(_Frozen):
    """One square of a calendar or release strip: `level` 0 is none, 3 is the most."""

    title: str
    level: int = 0
    tone: Tone = "neutral"


class Slide(_Frozen):
    """One view of a gallery: a value, the sentences that qualify it, and at most one picture."""

    name: str
    value: str
    state: Fact = "known"
    lines: list[str] = Field(default_factory=list[str])
    bars: list[float] = Field(default_factory=list[float])
    bar_labels: list[str] = Field(default_factory=list[str], description="First and last label of the bars.")
    bar_top: float | None = Field(default=None, description="The value of a full-height bar; the tallest bar if unset.")
    bar_titles: list[str] = Field(
        default_factory=list[str], description="One sentence per bar (or stacked bar), shown on hover, focus and tap."
    )
    layers: list[Layer] = Field(
        default_factory=list[Layer],
        description="Stacked bars: the series, bottom first; `bars` is then each bar's total.",
    )
    meters: list[Meter] = Field(default_factory=list[Meter])
    marks: list[Mark] = Field(default_factory=list[Mark])
    details: list[str] = Field(
        default_factory=list[str],
        description="How the figures are counted, in plain sentences; shown in a closed disclosure below the slide.",
    )


class TileView(_Frozen):
    """One tile at one range: the views to page through."""

    label: str = Field(description="The range, e.g. `7 d`; empty for a tile without ranges.")
    slides: list[Slide]


class Tile(_Frozen):
    """One of the three headline galleries; `definition` says exactly what is counted."""

    key: Literal["throughput", "lead", "quality", "acceleration"]
    title: str
    definition: str
    views: list[TileView]


class Cell(_Frozen):
    """One cell of the delivery matrix."""

    text: str
    state: Fact = "known"
    tone: Tone = "neutral"
    detail: str = ""
    heading: str = Field(default="", description="The column's name when its usual one would claim too much.")


class PullLine(_Frozen):
    """One pull request on its way: queued, ready or in CI."""

    label: str
    state: str
    href: str | None = None


class DeliveryRow(_Frozen):
    """One product's line: what is next and what is live, only where sm has a source for it."""

    product: str
    sub: str = ""
    next: Cell | None = None
    live: Cell | None = None
    pulls: list[PullLine] = Field(default_factory=list[PullLine], description="Queued, ready or in CI.")
    more: int = Field(default=0, description="How many more than `pulls` there are.")


class Box(_Frozen):
    """One group of squares: a VM, or the host's own share."""

    name: str
    state: SquareState
    squares: int
    caption: str = ""


class MemoryPart(_Frozen):
    """One share of a host's memory: a VM slot's reservation, or what is left to macOS."""

    name: str
    gb: float
    state: SquareState


class SlotRow(_Frozen):
    """One VM slot of a host: the VM in it, or why there is none."""

    name: str
    state: SquareState
    text: str
    detail: str = ""


class HostSquares(_Frozen):
    """One host drawn as squares: cores, then memory, grouped per VM."""

    name: str
    role: str = ""
    word: str = Field(description="Its availability in a word: idle, busy, gated, offline.")
    tone: Tone = "neutral"
    reason: str = ""
    cores: list[Box] = Field(default_factory=list[Box])
    memory: list[MemoryPart] = Field(default_factory=list[MemoryPart])
    memory_total: str = Field(default="", description="E.g. `14 of 48 GB reserved by VMs`.")
    vms: list[SlotRow] = Field(default_factory=list[SlotRow])
    history: "list[HostPoint]" = Field(default_factory=list["HostPoint"], description="VM slots over 24 h.")
    load: str = Field(
        default="", description="The host's CPU busy and memory pressure over 24 h in words; empty: not reported."
    )
    hint: str = Field(default="", description="How to read the chart for VM sizing; empty without CPU or pressure.")
    sizes: Literal["host", "unknown"] = "host"
    image: str = Field(default="", description="The golden image(s) in words; empty while sm reports none.")
    behind: bool = Field(default=False, description="The host or one of its VMs is behind the newest image.")
    summary: str = Field(default="", description="One sentence for screen readers.")


class RunnersGlance(_Frozen):
    """The fleet: cores as squares and memory as bars, in the sizes each host reports."""

    line: str = ""
    caption: str = ""
    hosts: list[HostSquares] = Field(default_factory=list[HostSquares])
    state: Fact = "known"


class Event(_Frozen):
    """Something that happened, newest first."""

    at: AwareDatetime
    text: str
    kind: Literal["release", "merge", "run", "failure"] = "release"
    tone: Tone = "neutral"
    href: str | None = None


class FactoryTrend(_Frozen):
    """Samples in chronological order. None marks a gap in the observations."""

    key: str
    label: str
    unit: str
    values: list[int | None]
    labels: list[str]
    note: str = ""
    target: int | None = None


class FactoryMeasurement(_Frozen):
    """Clock endpoints of the same completed observation. The end time and label identify it."""

    started_at: AwareDatetime | None = None

    label: str
    at: AwareDatetime
    minutes: float = Field(ge=0, allow_inf_nan=False)
    bead: str = ""
    repo: str = ""
    pr: int | None = None


class FactoryTiming(_Frozen):
    """One clock with its own median and at most 24 matched observations."""

    label: str
    note: str
    samples: list[FactoryMeasurement] = Field(default_factory=list[FactoryMeasurement])
    median_minutes: float | None = None
    read_at: AwareDatetime | None = None


class FactoryConnection(FactoryTiming):
    """A stage transition, optionally with a second independently observed interval."""

    source: str
    destination: str
    facts: list[PageRow] = Field(default_factory=list[PageRow])
    secondary: FactoryTiming | None = None
    intervals: list[FactoryTiming] = Field(default_factory=list[FactoryTiming])


class FactoryJob(_Frozen):
    """A running check observed on this exact release branch and repository."""

    name: str
    minutes: float | None = None


class FactoryItem(_Frozen):
    """One observed work item, with only the associations reported by the source."""

    id: str
    state: str = ""
    repo: str = ""
    bead: str = ""
    branch: str = ""
    pr: int | None = None
    title: str = ""
    parent: str = ""
    agent: str = ""
    target: str = ""
    seen: str = ""
    action: str = ""
    inspect_command: str = ""
    queued_at: AwareDatetime | None = None
    eta: AwareDatetime | None = Field(default=None, description="Estimated next milestone, anchored to the sample.")
    timing: str = Field(default="", description="Milestone or reason an estimate is unavailable.")
    timing_detail: str = Field(default="", description="Request time and evidence for the publication estimate.")
    jobs: list[FactoryJob] = Field(default_factory=list[FactoryJob])
    merged_prs: list[str] = Field(default_factory=list[str])
    previous_rc: str = Field(default="", description="Last same-version RC observed before this stable publication.")


class FactoryStage(_Frozen):
    """The count can be unknown even when a few individual items are visible."""

    count: int | None = None
    items: list[FactoryItem] = Field(default_factory=list[FactoryItem])
    note: str = ""


class FactoryWorkers(FactoryStage):
    """Report totals include recent completions. Running requires a fresh, explicit heartbeat."""

    running: int | None = None


class FactoryBacklog(FactoryStage):
    """Open features are a backlog. Only the tracker can determine what is ready."""

    features: int | None = None
    ready_command: str = "sm work list ready --format json"


class FactoryFlow(_Frozen):
    """The tracker, recorded checkouts, open pull requests, releases and agent assignments."""

    beads: FactoryBacklog = Field(default_factory=FactoryBacklog)
    worktrees: FactoryStage = Field(default_factory=FactoryStage)
    prs: FactoryStage = Field(default_factory=FactoryStage)
    rcs: FactoryStage = Field(default_factory=FactoryStage)
    releases: FactoryStage = Field(default_factory=FactoryStage)
    agents: FactoryWorkers = Field(default_factory=FactoryWorkers)
    subagents: FactoryWorkers = Field(default_factory=FactoryWorkers)


class FactoryReport(_Frozen):
    """The operational subset of Overview, without display galleries or raw host histories."""

    verdict: Verdict
    flow: FactoryFlow
    connections: list[FactoryConnection] = Field(default_factory=list[FactoryConnection])
    trends: list[FactoryTrend]
    next: list[PageRow]
    sources: list[Source]
    runner_waits: dict[str, Wait]
    read_at: AwareDatetime | None


class Overview(_Frozen):
    """The Overview page as data: verdict, numbers, delivery matrix, runners, next and events."""

    flow: FactoryFlow = Field(default_factory=FactoryFlow)
    connections: list[FactoryConnection] = Field(default_factory=list[FactoryConnection])
    runner_waits: dict[str, Wait] = Field(default_factory=dict[str, Wait])
    trends: list[FactoryTrend] = Field(default_factory=list[FactoryTrend])
    verdict: Verdict
    sources: list[Source] = Field(default_factory=list[Source])
    tiles: list[Tile] = Field(default_factory=list[Tile])
    delivery: list[DeliveryRow] = Field(default_factory=list[DeliveryRow])
    runners: RunnersGlance = Field(default_factory=RunnersGlance)
    next: list[PageRow] = Field(default_factory=list[PageRow])
    events: list[Event] = Field(default_factory=list[Event])
    read_at: AwareDatetime | None = Field(default=None, description="When the oldest used snapshot was read.")
    plugin_version: str = Field(default_factory=plugin_version, description="This plugin's version, for the header.")


# The Fleet page: what sm offers and whether its parts answer


class VmOffer(_Frozen):
    """The VMs one Mac offers to CI and release jobs."""

    host: str
    offered: int | None = Field(default=None, description="VM slots the Mac offers; None while sm does not say.")
    most: int = Field(default=2, description="macOS runs at most two macOS guests per Mac.")
    usable: int | None = Field(default=None, description="Capacity after gates, including occupied VMs.")
    busy: int | None = Field(default=None, description="VMs in jobs, when reported.")
    free: int | None = Field(default=None, description="Unoccupied capacity after gates, when known.")
    note: str = Field(default="", description="Why fewer can take a job than are offered.")
    tone: Tone = "neutral"


class ControlPlane(_Frozen):
    """The Fleet page as data: the VM slots per host, each part's state, controller, queue and release."""

    verdict: Verdict
    first: First | None = Field(default=None, description="The sentence every tab begins with, for 24 hours.")
    offers: list[VmOffer] = Field(default_factory=list[VmOffer])
    pace: str = ""
    consequence: str = Field(default="", description="What the offer means for jobs now.")
    parts: list[PageRow] = Field(default_factory=list[PageRow], description="Each part, with its tone.")
    driver: str = Field(default="", description="The controller: the host whose sm runs the writing loops.")
    queue: str = ""
    release: str = ""
    release_live: str = ""
    release_glance: ReleaseGlance | None = None
    cards: list[PageRow] = Field(
        default_factory=list[PageRow], description="The headline of each Overview card: Throughput, Lead time, Quality."
    )
    sources: list[Source] = Field(default_factory=list[Source])
    read_at: AwareDatetime | None = Field(default=None, description="When the oldest used snapshot was read.")
    plugin_version: str = Field(default_factory=plugin_version, description="This plugin's version, for the header.")


class MeasureDay(_Frozen):
    """One day of a measure. `value` null is a gap: nothing was measured."""

    day: dt.date
    value: float | None = None
    text: str = Field(description="The day, its value and how many cases it rests on, in words.")


class MeasureCase(_Frozen):
    """One case behind a measure: a merged change, a build, a bug, a check."""

    label: str
    value: str = ""
    detail: str = ""
    href: str | None = None


class Measure(_Frozen):
    """One result or lever: its value, its target, its trend and the days behind it."""

    key: str
    name: str
    text: str = Field(description="The value with its unit, or that there is none.")
    known: bool = Field(description="Whether there is a value.")
    value: float | None = Field(default=None, description="The value as sm sent it, to compare it with the target.")
    window: str = Field(default="", description="What the value covers, e.g. `24 h`, with the number of cases.")
    slowest: str = Field(default="", description="The slowest tenth, for a median; empty under ten cases.")
    target: str = Field(default="", description="The target in words; empty without one.")
    target_value: float | None = None
    top: float = Field(default=1, description="The upper edge of the chart; a day far above the others is cut there.")
    top_text: str = ""
    definition: str = Field(default="", description="How it is counted.")
    status: str = Field(description="`met`, `missed`, `no target` or `not measured`.")
    tone: Tone = "neutral"
    trend: Trend = "unknown"
    trend_text: str = ""
    note: str = ""
    next_step: str = Field(default="", description="What to do about a missed target.")
    days: list[MeasureDay] = Field(default_factory=list[MeasureDay])
    cases: list[MeasureCase] = Field(default_factory=list[MeasureCase])
    more_cases: int = Field(default=0, description="Cases sm sent that are not listed here.")


class ChannelNow(_Frozen):
    """A channel and the version on it now."""

    name: str
    version: str = Field(default="", description="Empty while nothing was published on it.")
    age: str = ""
    note: str = ""
    href: str | None = None


class MacNow(_Frozen):
    """A Mac and the version of hz it had when sm looked last."""

    name: str
    version: str
    channel: str = ""
    at: AwareDatetime | None = None
    updates: bool | None = Field(default=None, description="Whether hz there updates itself; None: not known.")


class Need(_Frozen):
    """Something that goes on only when the owner does it."""

    says: str
    how: str = ""


class Today(_Frozen):
    """What is there for a person: what only he can do, and what his Macs run."""

    needs: list[Need] = Field(default_factory=list[Need])
    macs: list[MacNow] = Field(default_factory=list[MacNow])
    stable: ChannelNow | None = Field(default=None, description="The version everybody has, and how old it is.")


class TimePart(_Frozen):
    """One part of the way from a pull request to a build, in order."""

    name: str
    minutes: float | None = None
    text: str = ""
    longest: bool = False


class ProcessMark(_Frozen):
    """A dated change of the process, to read the days before and after it apart."""

    day: dt.date
    text: str


class TokenVersion(_Frozen):
    """What one version cost in weighted tokens."""

    version: str
    kind: str = Field(description="build, release candidate or release.")
    cutting: str = Field(description="The coordination since the version before, or `no data`.")
    contents: str = Field(description="The changes in it that agents name, or `not known` when they name under half.")
    changes: str = Field(default="", description="How many changes are in it, in words.")
    href: str | None = None
    since: str = Field(default="", description="A change of the process right after this version, for a line above it.")


class TokenIssue(_Frozen):
    """One of the issues that cost most this week."""

    label: str
    tokens: str
    detail: str = ""


class Tokens(_Frozen):
    """What the work costs in tokens; approximate."""

    gap: str = Field(default="", description="Why there is nothing.")
    split: str = Field(default="", description="How the week divides into building, reviewing and coordinating.")
    unattributed: str = Field(default="", description="How much of the work names no issue and no pull request.")
    weights: str = Field(default="", description="How the kinds of tokens are weighted into one figure.")
    headline: list[Measure] = Field(default_factory=list[Measure])
    versions: list[TokenVersion] = Field(default_factory=list[TokenVersion], description="Newest first.")
    measures: list[Measure] = Field(default_factory=list[Measure])
    issues: list[TokenIssue] = Field(default_factory=list[TokenIssue])


class ReleaseMeasures(_Frozen):
    """The seven results and hz itself, the five levers, the channels and where the time of a build goes."""

    verdict: Verdict
    problem: Problem | None = None
    builds_last_hour: int | None = Field(default=None, description="Null: GitHub did not list the releases.")
    builds_target: float | None = None
    builds_text: str = Field(default="unknown", description="`3 of 4`: the builds of the last hour and the target.")
    channels: list[ChannelNow] = Field(default_factory=list[ChannelNow])
    results: list[Measure] = Field(default_factory=list[Measure])
    levers: list[Measure] = Field(default_factory=list[Measure])
    tokens: Tokens | None = Field(default=None, description="Null with an sm that does not measure tokens.")
    parts: list[TimePart] = Field(default_factory=list[TimePart])
    marks: list[ProcessMark] = Field(default_factory=list[ProcessMark])
    since: dt.date | None = Field(default=None, description="The first measured day.")
    source: Source
    read_at: AwareDatetime | None = Field(default=None, description=READ_AT)

    def result(self, key: str) -> Measure | None:
        """A result by its key; None when sm did not send it."""
        return next((m for m in self.results if m.key == key), None)


Releases.model_rebuild()
Page.model_rebuild()
