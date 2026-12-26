"""The Machines tab: each Mac with its VM slots and the job in each, why a slot stays empty, and what keeps it going.

sm speaks to those who run it ("gated", "swap used 3449 MB (limit 7800 MB)"). This module turns its words into plain
ones with the reason and a number, ties a job to the change `sm flow` knows it belongs to, and guesses nothing: a Mac
that did not answer has no slots, and a reason it does not know is shown as sm wrote it.
"""

import re
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from heinzel_sm._flow_page import REPOS, FlowDocument, RepoKey, change_of, one_line
from heinzel_sm._models import (
    ControlPlane,
    Event,
    Host,
    HostPoint,
    HostUsage,
    Job,
    PageSection,
    Problem,
    Runners,
    Source,
    Truth,
    Vm,
    image_number,
    newest_image,
    plugin_version,
    runner_host,
)
from heinzel_sm._performance import HostUpdates, Performance

type MacState = Literal["works", "free", "waits", "off", "silent"]
type SlotState = Literal["busy", "ready", "free", "waits"]
type HoldKind = Literal["memory", "power", "user", "restart", "other"]
ROLES = {"runner-ci": "checks", "runner-release": "releases"}
JOBS = {
    "e2e": "End-to-end tests",
    "test": "Tests",
    "macos-units": "macOS unit tests",
    "macos-e2e": "macOS end-to-end tests",
    "macos-web": "macOS browser tests",
    "shard": "Acceptance tests, one part",
}
"""Job names that are ids of a workflow file, in words; any other id is spelled out."""
MAIN = {"main", "master"}
MOST_WORDS = 200
_GB = 1024.0


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Hold(_Frozen):
    """Why a Mac starts no further VM."""

    kind: HoldKind
    words: str = Field(description="After the Mac's name: `waits for memory`.")
    why: str = Field(default="", description="The figures or the cause: `6.1 of 8 GB free`.")


class Slot(_Frozen):
    """One VM slot of a Mac and the job in it."""

    key: str
    number: int
    state: SlotState
    job: str = Field(default="", description="The job in words; empty without one.")
    target: str = Field(default="", description="What it runs for: main, a pull request or a branch.")
    minutes: float | None = Field(default=None, description="For how long the job runs, else the VM is up.")
    item: str | None = Field(default=None, description="The change it works on, as `sm flow` names it.")
    repo: RepoKey | None = None
    pr: int | None = Field(default=None, gt=0)
    run: int | None = Field(default=None, gt=0)


class Mac(_Frozen):
    """One Mac: whether it takes jobs, its slots, its sizes and its last 24 hours."""

    name: str
    state: MacState
    says: str = Field(default="", description="Its state in a few words, the same on every tab: `waits for memory`.")
    roles: list[str] = Field(default_factory=list[str])
    holds: list[Hold] = Field(default_factory=list[Hold])
    slots: list[Slot] | None = Field(default=None, description="None is unknown.")
    cores: int | None = None
    vm_cores: int | None = None
    memory_gb: float | None = None
    vm_memory_gb: float | None = None
    disk_gb: float | None = None
    jobs: int | None = Field(default=None, description="Jobs of the last 24 hours.")
    failed: int | None = None
    image: str = Field(default="", description="The image new VMs start from.")
    newest: str = Field(default="", description="The newest image, only when this Mac or one of its VMs is behind it.")
    old_vms: int = Field(default=0, description="VMs that still run on an older image.")
    notes: list[str] = Field(default_factory=list[str], description="Warnings as sm wrote them.")
    history: list[HostPoint] = Field(default_factory=list[HostPoint])
    usage: HostUsage | None = None
    updates: HostUpdates = Field(default_factory=HostUpdates, description="Whether hz on this Mac updates itself.")


class Day(_Frozen):
    """The jobs of the last 24 hours and who waits for a runner now."""

    total: int | None = Field(default=None, description="Those a Mac took, so the Macs add up to it; None: not known.")
    failed: int | None = None
    dropped: int = Field(default=0, description="Cancelled before a Mac took them; not in `total`.")
    waiting: int | None = Field(default=None, description="Jobs that wait for a hosted Mac now.")


class Around(_Frozen):
    """What the tab says below the Macs: three former tabs, each folded behind one sentence."""

    services: ControlPlane = Field(description="What coordinates the Macs, and whether each part answers.")
    events: list[Event] = Field(default_factory=list[Event], description="What went live or failed, newest first.")
    event_sources: list[Source] = Field(default_factory=list[Source])
    performance: Performance = Field(description="How fast hz answers per Mac, its memory and CPU.")


class MachinesPage(_Frozen):
    """The Machines tab as data: the Macs, their jobs, and what stands around them."""

    title: str = "Machines"
    read_at: AwareDatetime | None = Field(default=None, description="When sm looked at the Macs.")
    age_minutes: float = 0
    is_stale: bool = False
    problem: Problem | None = None
    macs: list[Mac] = Field(default_factory=list[Mac])
    flow: FlowDocument | None = Field(default=None, description="For the story of the change a job belongs to.")
    day: Day = Field(default_factory=Day)
    jobs: list[PageSection] = Field(default_factory=list[PageSection], description="Jobs, waits and registrations.")
    around: Around
    truth: Truth = Field(default_factory=Truth, description="The numbers that stand on other tabs too.")
    plugin_version: str = Field(default_factory=plugin_version)


# Why a slot stays empty

_FREE = re.compile(r"(?P<free>\d+(?:\.\d+)?) GB free, needs (?P<needs>\d+(?:\.\d+)?)")
_AVAILABLE = re.compile(r"available memory (?P<free>\d+) MB \(floor (?P<needs>\d+) MB\)")
_SWAP = re.compile(r"swap used (?P<used>\d+) MB \(limit (?P<limit>\d+) MB\)")
_FLOOR = re.compile(r"available memory floor (?P<floor>\d+) MB")
_LEVEL = re.compile(r"pressure level (?P<level>\d+)")
_IDLE = re.compile(r"idle (?P<idle>\d+) of (?P<needs>\d+) min")
_CRITICAL, _WARN = 4, 2
"""macOS's memory pressure levels above normal."""


def _gb(megabytes: float) -> str:
    size = megabytes / _GB
    return f"{size:.0f} GB" if size >= 10 or size == round(size) else f"{size:.1f} GB"  # noqa: PLR2004


def _free(free: float, needs: float) -> str:
    """`6.1 of 8 GB free`, from megabytes; two figures that print alike would explain nothing."""
    least = _gb(needs)
    has = _gb(free).removesuffix(" GB").removesuffix(".0")
    return f"needs {least} free" if f"{has} GB" == least else f"{has} of {least} free"


def _memory(reason: str) -> str:
    """The figure that keeps a further VM away, from what the gate measured."""
    if found := _FREE.search(reason):
        return _free(float(found["free"]) * _GB, float(found["needs"]) * _GB)
    if (found := _SWAP.search(reason)) and int(found["used"]) > int(found["limit"]):
        return f"{_gb(int(found['used']))} moved out to disk, at most {_gb(int(found['limit']))} allowed"
    level = int(found["level"]) if (found := _LEVEL.search(reason)) else 0
    if level >= _WARN:
        return "macOS says memory is " + ("nearly used up" if level >= _CRITICAL else "short")
    if (found := _AVAILABLE.search(reason)) and int(found["free"]) < int(found["needs"]):
        return _free(int(found["free"]), int(found["needs"]))
    if found := _FLOOR.search(reason):
        return f"needs {_gb(int(found['floor']))} free"
    return ""


def hold(reason: str) -> Hold:
    """One of sm's reasons in plain words; an unknown one stays as it is."""
    kind, _, rest = reason.partition(":")
    match kind.strip().lower():
        case "memory":
            return Hold(kind="memory", words="waits for memory", why=_memory(rest))
        case "ac":
            return Hold(kind="power", words="waits for its power supply", why="runs on battery")
        case "idle":
            found = _IDLE.search(rest)
            why = f"nobody has touched it for {found['idle']} of {found['needs']} min" if found else ""
            return Hold(kind="user", words="waits until nobody uses it", why=why)
        case "drain":  # said of a Mac that still works, too
            return Hold(kind="restart", words="restarts soon", why="finishes its jobs first")
        case _:
            return Hold(kind="other", words="waits", why=one_line(reason)[:MOST_WORDS])


# What a job does


def _job(name: str) -> str:
    """`CI / e2e` as `End-to-end tests`: the job without its workflow, an id in words."""
    last = one_line(name).rsplit(" / ", 1)[-1][:MOST_WORDS]
    if last.lower() in JOBS:
        return JOBS[last.lower()]
    if not re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", last):
        return last  # a name somebody wrote for readers
    words = re.sub(r"[-_]", " ", last)
    return "macOS" + words[5:] if words.startswith("macos") else words[:1].upper() + words[1:]


def _branch(ref: str) -> tuple[str, int | None]:
    """A Git ref as a branch, or as the number of a pull request."""
    if found := re.fullmatch(r"refs/pull/(\d+)/(?:merge|head)", ref):
        return "", int(found.group(1)) or None
    return one_line(ref.removeprefix("refs/heads/"))[:MOST_WORDS], None


def _change(flow: FlowDocument | None, vm: str, repo: RepoKey | None, pr: int | None, branch: str) -> str | None:
    """The change a job belongs to: the one sm ties to this VM, else the only one with its pull request or branch."""
    if flow is None:
        return None
    known = {item.key for item in flow.items}
    for worker in flow.workers:
        if worker.kind == "vm" and worker.key.removeprefix("vm:") == vm:
            return worker.doing if worker.doing in known else None
    if pr is not None:
        return change_of(flow, repo, pr)
    if not branch or branch in MAIN:
        return None
    found = [item.key for item in flow.items if item.branch == branch and repo in {None, item.repo}]
    return found[0] if len(found) == 1 else None


def _slot(mac: str, number: int, vm: Vm, jobs: dict[str, Job], flow: FlowDocument | None) -> Slot:
    now = jobs.get(vm.name)
    if not vm.job and now is None:
        return Slot(key=f"{mac}/{number}", number=number, state="ready", minutes=vm.age_minutes)
    branch, pr = _branch(vm.ref or (now.branch if now else "") or "")
    pr = pr or (now.pr if now and now.pr and now.pr > 0 else None)
    repo = REPOS.get(now.repo.rsplit("/", 1)[-1]) if now else None
    minutes = now.elapsed_minutes if now and now.elapsed_minutes is not None else vm.age_minutes
    return Slot(
        key=f"{mac}/{number}",
        number=number,
        state="busy",
        job=_job(vm.name_of_job or (now.job if now else "")),
        target=f"pull request #{pr}" if pr else branch,
        minutes=minutes,
        item=_change(flow, vm.name, repo, pr, branch),
        repo=repo,
        pr=pr,
        run=vm.run or (now.run if now else None),
    )


def _image(name: str) -> str:
    """`hz-golden-v7` or `9` as `v7`, `v9`: nobody needs to know the file's name."""
    number = image_number(name)
    return one_line(name)[:MOST_WORDS] if number is None else f"v{number}"


def _says(state: MacState, slots: list[Slot] | None, holds: Sequence[Hold]) -> str:
    """A Mac's state in two or three words, for its row and for the picture of the flow."""
    if state in {"off", "silent"}:
        return "off" if state == "off" else "not reached, it may be asleep"
    if slots is None:
        return "nobody told how many places it has"
    busy, most = busy_slots(slots), len(slots)
    if state == "waits":
        return holds[0].words if holds else "waits"
    if busy == most:
        return "all in use"
    return f"{busy} of {most} in use" if busy else "free"


def busy_slots(slots: Sequence[Slot]) -> int:
    """How many test machines work now: the one count behind every "N at work"."""
    return sum(slot.state == "busy" for slot in slots)


def mac(host: Host, jobs: dict[str, Job], flow: FlowDocument | None, latest: str) -> Mac:
    """One Mac as the page shows it; one that did not answer keeps its name and its roles only."""
    host = runner_host(host)
    roles = [ROLES.get(role, role) for role in host.roles]
    if host.error or host.availability == "offline":
        gone: MacState = "silent" if host.error else "off"
        return Mac(name=host.name, state=gone, says=_says(gone, None, ()), roles=roles)
    slots = [_slot(host.name, number, vm, jobs, flow) for number, vm in enumerate(host.vms, 1)]
    most = host.slots
    is_full = most is not None and len(slots) >= most
    # With every slot taken a further VM would not fit anyway, so memory is no reason to name.
    holds = [found for found in map(hold, host.reasons) if not (is_full and found.kind == "memory")]
    if most is not None:
        empty: SlotState = "waits" if holds else "free"
        slots += [
            Slot(key=f"{host.name}/{number}", number=number, state=empty) for number in range(len(slots) + 1, most + 1)
        ]
    states = Counter(slot.state for slot in slots)
    state: MacState = "works" if states["busy"] else "waits" if holds and not states["ready"] else "free"
    known = slots if most is not None or slots else None
    newest, behind = image_number(latest), [vm for vm in host.vms if _is_older(vm.golden, latest)]
    return Mac(
        name=host.name,
        state=state,
        says=_says(state, known, holds),
        roles=roles,
        holds=holds,
        slots=known,
        cores=host.cores,
        vm_cores=host.vm_cpu,
        memory_gb=host.mem_gb,
        vm_memory_gb=host.vm_mem_gb,
        disk_gb=host.disk_gb,
        jobs=host.jobs_24h,
        failed=host.failed_24h,
        image=_image(host.golden) if host.golden else "",
        newest=f"v{newest}" if behind or _is_older(host.golden, latest) else "",
        old_vms=len(behind),
        notes=[one_line(note)[:MOST_WORDS] for note in host.warnings],
        history=host.history,
        usage=host.usage,
    )


def _is_older(image: str, latest: str) -> bool:
    own, newest = image_number(image), image_number(latest)
    return own is not None and newest is not None and own < newest


def macs(value: Runners, flow: FlowDocument | None) -> list[Mac]:
    """Every Mac sm names, in its order."""
    if value.problem is not None:
        return []
    jobs = {job.runner: job for job in value.jobs_now if job.runner}
    latest = newest_image(value.hosts, value.golden_latest)
    return [mac(host, jobs, flow, latest) for host in value.hosts]


def _with_updates(macs: Sequence[Mac], performance: Performance) -> list[Mac]:
    """Each Mac with what its hz says of its own updates: also one whose test machines are off."""
    told = {host.host.lower(): host.updates for host in performance.hosts}
    unknown = HostUpdates(why="sm does not measure this Mac" if told else "sm gave no answer about it")
    return [mac.model_copy(update={"updates": told.get(mac.name.lower(), unknown)}) for mac in macs]


SECTIONS = ("Active GitHub jobs", "Waiting for a runner", "Job history, last 24 hours", "Speed gain, last 7 days")
"""What the former Runners tab listed and the rows of the Macs do not say."""


def build(
    value: Runners, sections: Sequence[PageSection], flow: FlowDocument | None, now: datetime, around: Around
) -> MachinesPage:
    """The whole tab; `sections` are those of the Runners page, of which the jobs and waits are kept."""
    age = max(0.0, (now - value.read_at).total_seconds() / 60) if value.read_at else 0.0
    order = [*SECTIONS, "Self-hosted runners"]
    return MachinesPage(
        read_at=value.read_at,
        age_minutes=round(age, 1),
        is_stale=age > value.stale_minutes,
        problem=value.problem,
        macs=_with_updates(macs(value, flow), around.performance),
        flow=flow,
        day=Day(
            total=value.jobs_total if value.history_complete and not value.problem else None,
            failed=value.jobs_failed if value.history_complete and not value.problem else None,
            dropped=value.jobs_dropped,
            waiting=value.macos_queued,
        ),
        jobs=sorted((one for one in sections if one.title in order), key=lambda one: order.index(one.title)),
        around=around,
    )
