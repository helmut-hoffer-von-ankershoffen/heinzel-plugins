"""The Machines page as data: plain reasons, the job in each slot, its change, and nothing guessed."""

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from heinzel_sm import _machines
from heinzel_sm._flow_page import FlowDocument
from heinzel_sm._models import Host, HostUsage, Job, Problem, Runners, Verdict, Vm
from heinzel_sm._performance import HostUpdates, Performance, PerformanceHost

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)
FLOW = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "flow.json").read_text())


def flow(*items, workers=()):
    """The recorded flow with these changes and VMs only."""
    data = copy.deepcopy(FLOW)
    pattern = data["items"][0]
    data["items"] = [
        pattern | {"key": key, "pr": pr, "branch": branch, "repo": repo} for key, pr, branch, repo in items
    ]
    data["workers"] = [
        {"key": key, "title": "VM 1", "kind": "vm", "state": "busy", "doing": doing} for key, doing in workers
    ]
    data["candidates"] = []
    return FlowDocument.model_validate(data)


def vm(job="", name="vm-1", **more):
    return Vm.model_validate({"name": name, "age_minutes": 12, "job": job, "golden": 7} | more)


def mac(jobs=(), known=None, latest="", **host):
    return _machines.mac(
        Host.model_validate({"name": "pro", "slots": 2, "availability": "busy", "supervisor": "up"} | host),
        {job.runner: job for job in jobs},
        known,
        latest,
    )


@pytest.mark.parametrize(
    ("reason", "words", "why"),
    [
        ("memory: 6 GB free, needs 12", "waits for memory", "6 of 12 GB free"),
        (
            "memory: pressure level 1, swap used 5680 MB (limit 7800 MB), available memory 6246 MB (floor 8192 MB)",
            "waits for memory",
            "6.1 of 8 GB free",
        ),
        ("memory: pressure level 1, available memory 8190 MB (floor 8192 MB)", "waits for memory", "needs 8 GB free"),
        ("memory: pressure level 1, available memory 0 MB (floor 8192 MB)", "waits for memory", "0 of 8 GB free"),
        # it had enough again when it was asked: no figure is better than one that contradicts itself
        ("memory: pressure level 1, available memory 9000 MB (floor 8192 MB)", "waits for memory", ""),
        (
            "memory: pressure level 1, swap used 9216 MB (limit 7800 MB), available memory floor 8192 MB",
            "waits for memory",
            "9 GB moved out to disk, at most 7.6 GB allowed",
        ),
        (
            "memory: pressure level 4, swap used 1 MB (limit 7800 MB)",
            "waits for memory",
            "macOS says memory is nearly used up",
        ),
        (
            "memory: pressure level 1, swap used 1 MB (limit 9 MB), available memory floor 8192 MB",
            "waits for memory",
            "needs 8 GB free",
        ),
        ("memory: supervisor gate closed, measurements unavailable", "waits for memory", ""),
        ("AC: on battery", "waits for its power supply", "runs on battery"),
        ("idle: in use (idle 2 of 5 min)", "waits until nobody uses it", "nobody has touched it for 2 of 5 min"),
        ("drain: the supervisor finishes its jobs for a restart", "restarts soon", "finishes its jobs first"),
        ("moon: full", "waits", "moon: full"),
    ],
)
def test_a_reason_is_said_in_plain_words_with_its_figure(reason, words, why):
    found = _machines.hold(reason)
    assert (found.words, found.why) == (words, why)


def test_a_slot_says_its_job_what_it_is_for_and_how_long():
    one = mac(vms=[vm("CI / e2e  push refs/heads/main  by mira  run 515"), vm(name="vm-2")])
    busy, ready = one.slots
    assert (busy.state, busy.job, busy.target, busy.run) == ("busy", "End-to-end tests", "main", 515)
    assert (busy.minutes, busy.item, busy.pr) == (12, None, None)
    assert (ready.state, ready.job, one.state) == ("ready", "", "works")


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("CI / macos-tests", "macOS tests"),
        ("CI / coverage-floor", "Coverage floor"),
        ("Acceptance / shard", "Acceptance tests, one part"),
        ("CI / Test (macOS, CI)", "Test (macOS, CI)"),
    ],
)
def test_an_id_of_a_job_is_spelled_out_and_a_name_stays(name, words):
    assert mac(vms=[vm(f"{name}  push refs/heads/main  by mira  run 5")]).slots[0].job == words


def test_a_job_is_tied_to_the_change_sm_names_for_its_vm():
    job = "CI / Lint  pull_request refs/pull/41/merge  by mira  run 7"
    known = flow(("a", 41, "x", "core"), ("b", 42, "y", "core"), workers=[("vm:vm-1", "b")])
    assert mac(vms=[vm(job)], known=known).slots[0].item == "b"


def test_a_job_is_tied_by_its_number_or_branch_only_when_one_change_fits():
    pull = "CI / Lint  pull_request refs/pull/41/merge  by mira  run 7"
    push = "CI / Lint  push refs/heads/{}  by mira  run 7"
    known = flow(("a", 41, "x", "core"), ("b", 42, "main", "core"))
    assert mac(vms=[vm(pull)], known=known).slots[0].item == "a"
    assert mac(vms=[vm(push.format("x"))], known=known).slots[0].item == "a"
    assert mac(vms=[vm(push.format("main"))], known=known).slots[0].item is None  # main belongs to no single change
    two = flow(("a", 41, "x", "core"), ("b", 41, "y", "plugins"))
    assert mac(vms=[vm(pull)], known=two).slots[0].item is None
    # GitHub's own row names the repository, so the number is enough again.
    row = Job(run=9, job="Lint", repo="example-org/heinzel-plugins", runner="vm-1")
    slot = mac([row], vms=[vm(pull)], known=two).slots[0]
    assert (slot.item, slot.repo, slot.pr) == ("b", "plugins", 41)


def test_free_slots_wait_only_for_a_reason():
    reason = ["memory: 6 GB free, needs 12"]
    assert [slot.state for slot in mac(vms=[]).slots] == ["free", "free"]
    held = mac(vms=[], reasons=reason)
    assert (held.state, [slot.state for slot in held.slots]) == ("waits", ["waits", "waits"])
    partly = mac(vms=[vm("CI / Lint  push refs/heads/x")], reasons=reason)
    assert (partly.state, [slot.state for slot in partly.slots]) == ("works", ["busy", "waits"])
    full = mac(vms=[vm("CI / Lint  push refs/heads/x"), vm(name="vm-2")], reasons=reason)
    assert full.holds == []  # with every slot taken, memory keeps nobody away
    assert mac(vms=[], slots=None).slots is None


def test_a_mac_that_did_not_answer_shows_neither_slots_nor_its_address():
    silent = mac(error="ssh exited 255: pro.private.example", vms=[vm("CI / Lint")], cores=18, jobs_24h=4)
    assert (silent.state, silent.slots, silent.cores, silent.jobs) == ("silent", None, None, None)
    assert "private" not in silent.model_dump_json()
    assert mac(availability="offline").state == "off"


def test_an_older_image_is_named_with_the_newest_one():
    own = mac(golden="hz-golden-v6", vms=[vm(golden=6)], latest="hz-golden-v7")
    assert (own.image, own.newest, own.old_vms) == ("v6", "v7", 1)
    assert mac(golden="hz-golden-v7", vms=[vm()], latest="hz-golden-v7").newest == ""


def test_an_average_sm_did_not_give_is_unknown_and_not_nought():
    usage = HostUsage.model_validate({"samples": 9, "cpu_busy_avg": 40.0})
    assert (usage.slots_open, usage.vms_busy) == (None, None)


def test_a_mac_carries_what_its_hz_says_of_its_updates_also_when_its_runners_are_off():
    hosts = [Host(name="mini", availability="offline"), Host(name="pro", availability="free"), Host(name="new-1")]
    told = HostUpdates(itself=False, why="Update checks are off.", since=NOW)
    speed = Performance(
        verdict=Verdict(tone="ok", sentence=""),
        hosts=[
            PerformanceHost(host="Mini", updates=told),
            PerformanceHost(host="Pro", updates=HostUpdates(itself=True)),
        ],
    )
    around = _machines.Around.model_construct(performance=speed)
    page = _machines.build(Runners(read_at=NOW, hosts=hosts), [], None, NOW, around)
    assert [mac.updates.itself for mac in page.macs] == [False, True, None]
    assert (page.macs[0].state, page.macs[0].updates) == ("off", told)
    assert page.macs[2].updates.why == "sm does not measure this Mac"


def test_the_day_is_unknown_when_not_every_job_was_read():
    around = _machines.Around.model_construct(performance=Performance(verdict=Verdict(tone="ok", sentence="")))
    value = Runners(read_at=NOW, jobs_total=9, jobs_failed=1, history_complete=False)
    page = _machines.build(value, [], None, NOW, around)
    assert (page.day.total, page.day.failed, page.macs) == (None, None, [])
    broken = value.model_copy(update={"history_complete": True, "problem": Problem(kind="failed", message="x", fix="")})
    assert _machines.build(broken, [], None, NOW, around).day.total is None
