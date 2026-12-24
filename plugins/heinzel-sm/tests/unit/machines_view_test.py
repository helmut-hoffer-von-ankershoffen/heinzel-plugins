"""The words and curves of the Machines tab: the sentence, the slots, the stories, the gaps of a day."""

import json

import pytest
from view_harness import VIEW, run_view_script

pytestmark = pytest.mark.unit
END = "2026-01-15T10:00:00Z"
MEMORY = {"kind": "memory", "words": "waits for memory", "why": "6 GB free, needs 12 GB"}


def slot(state="free", number=1, **more):
    empty = dict.fromkeys(("minutes", "item", "repo", "pr", "run"))
    return empty | {"key": f"x/{number}", "number": number, "state": state, "job": "", "target": ""} | more


def busy(number=1, **more):
    return slot("busy", number, **({"job": "Lint", "target": "main", "minutes": 12} | more))


def mac(name="pro", state="works", *slots, **more):
    empty = {"holds": [], "roles": ["checks"], "slots": list(slots), "cores": 18, "vm_cores": 6, "memory_gb": 48}
    empty |= {"vm_memory_gb": 7, "disk_gb": 9, "jobs": 14, "failed": 0, "image": "v7", "newest": "", "old_vms": 0}
    return empty | {"name": name, "state": state, "notes": [], "history": [], "usage": None} | more


def gone(name, state):
    return mac(name, state, slots=None, cores=None, vm_cores=None, jobs=None, failed=None)


def run(tmp_path, steps, **data):
    source = f"""
process.env.TZ = "UTC";
const m = await import({json.dumps((VIEW.parent / "machines" / "model.js").as_uri())});
const {{macs, one, slot, item, end}} = {{end: Date.parse("{END}"), ...{json.dumps(data)}}};
let out;
{steps}
console.log(JSON.stringify(out));"""
    return json.loads(run_view_script(tmp_path, source))


def sentence(tmp_path, *macs):
    return run(tmp_path, "out = m.sentence(macs);", macs=macs)


def test_the_sentence_counts_the_cores_and_names_every_mac_that_does_less(tmp_path):
    mini = mac("mini", "works", busy(), slot("waits", 2), cores=10, vm_cores=3, holds=[MEMORY])
    pro = mac("pro", "works", busy(), busy(2))
    assert sentence(tmp_path, mini, pro, gone("air", "off")) == (
        "15 of 28 cores work, a slot on the Mini waits for memory, the Air is off."
    )
    held = mac("mini", "waits", slot("waits"), cores=10, vm_cores=3, holds=[MEMORY])
    assert sentence(tmp_path, held, mac("pro", "works", busy(), slot("ready", 2)), gone("air", "silent")) == (
        "6 of 28 cores work, the Mini waits for memory, the Air does not answer, 1 VM slot is free."
    )


def test_the_sentence_without_sizes_without_work_and_with_many_macs(tmp_path):
    assert sentence(tmp_path) == "No Mac is listed."
    assert sentence(tmp_path, gone("air", "off")) == "No Mac takes a job, the Air is off."
    assert sentence(tmp_path, mac("pro", "works", busy(), busy(2), cores=None)) == (
        "2 of 2 VM slots work, every VM slot is taken."
    )
    assert sentence(tmp_path, mac("build-2", "free", slot(), slot("free", 2))) == (
        "None of 18 cores works, 2 VM slots are free."
    )
    many = [mac("pro", "works", busy())] + [gone(f"m{n}", "off") for n in range(3)] + [gone("x", "silent")]
    assert sentence(tmp_path, *many) == "6 of 18 cores work, 1 Mac does not answer, 3 Macs are off."


def test_a_slot_shows_its_change_else_its_job_else_why_it_is_empty(tmp_path):
    one = mac("mini", "works", holds=[MEMORY])
    steps = "out = [m.brief(slot, one, item), m.brief(slot, one, null)];"
    assert run(tmp_path, steps, one=one, slot=busy(), item={"title": "A quiet hour"}) == [
        "Mini, VM slot 1: A quiet hour. Lint, 12 min.",
        "Mini, VM slot 1: Lint for main. 12 min.",
    ]
    assert run(tmp_path, "out = m.brief(slot, one);", one=one, slot=slot("waits", 2)) == (
        "Mini, VM slot 2: Waits for memory. 6 GB free, needs 12 GB."
    )


def test_the_story_of_a_mac_and_of_one_that_is_silent(tmp_path):
    one = mac("mini", "works", busy(), slot("waits", 2), holds=[MEMORY], image="v6", newest="v7", failed=1)
    assert run(tmp_path, "out = m.macStory(one);", one=one) == [
        "1 of 2 VM slots works.",
        "It starts no more VM until it has the memory: 6 GB free, needs 12 GB.",
        "It ran 14 jobs in the last 24 hours, 1 failed.",
        "It has 18 cores and 48 GB of memory; one VM takes 6 cores and 7 GB.",
        "New VMs still start from image v6; the newest is v7.",
    ]
    assert run(tmp_path, "out = m.macStory(one);", one=gone("air", "silent")) == [
        "The Air did not answer, so nobody knows what runs on it."
    ]


def point(quarter, **more):
    at = f"2026-01-15T{quarter // 4:02d}:{quarter % 4 * 15:02d}:00Z"
    return {"at": at, "slots": 2, "available": 2, "used": 1, "busy": 1, "cpu_busy": None} | more


def test_the_curves_break_where_nothing_was_measured(tmp_path):
    history = [
        point(10, cpu_busy=50),
        point(11, cpu_busy=100),
        point(13, cpu_busy=0),
        point(14),
        point(15, cpu_busy=25),
    ]
    steps = """
const points = m.quarters(one, end);
out = {cpu: m.line(points, "cpu_busy", 2), busy: m.area(points, "busy", 2), known: points.filter(Boolean).length,
  says: [m.moment(points[65]), m.moment(points[67])], first: new Date(m.startOf(0, end)).toISOString()};"""
    seen = run(tmp_path, steps, one=mac(history=history))
    assert seen["first"] == "2026-01-14T10:15:00.000Z"
    assert seen["known"] == 5
    assert seen["cpu"].count("M") == 3  # quarter 12 has no reading, 14 no processor
    assert "L66.5 0H67" in seen["cpu"]  # 100 % is the top
    assert seen["busy"].count("M") == seen["busy"].count("Z") == 2
    assert seen["says"] == ["1 of 2 open slots worked, processor 50 %", "no reading"]


def test_the_averages_leave_out_what_is_unknown(tmp_path):
    steps = "out = m.averages(one);"
    usage = {"slots_open": None, "vms_busy": None, "cpu_busy_avg": 59.4, "cpu_busy_p95": None, "cpu_from": "load"}
    usage |= {"pressure_normal": 0.75, "pressure_warn": 0.245, "pressure_critical": 0.005}
    assert run(tmp_path, steps, one=mac(usage=usage)) == [
        "The processor was 59 % busy on average, worked out from its load.",
        "Memory was short 25 % of the time and nearly used up under 1 % of the time.",
    ]
    known = usage | {"slots_open": 1.9, "vms_busy": 1.25, "cpu_busy_avg": None, "pressure_normal": None}
    assert run(tmp_path, steps, one=mac(usage=known)) == ["1.3 of 1.9 open VM slots worked on average."]
    assert run(tmp_path, steps, one=mac(history=[point(10), point(11, busy=0)])) == [
        "0.5 of 2.0 open VM slots worked on average."
    ]
    assert run(tmp_path, steps, one=mac()) == []


def test_the_folds_say_what_is_in_them(tmp_path):
    steps = """
const parts = [{label: "Readings", value: "4 of 5 fresh", tone: "warn"},
  {label: "Runner mini", value: "x", tone: "bad"},
  {label: "Merge queue", value: "blocked: merge freeze is on", tone: "warn"}];
out = [m.servicesWords({parts, driver: "mini"}), m.servicesWords({parts: [], driver: ""}),
  m.dayWords({total: 41, failed: 3, waiting: 2}), m.dayWords({total: null, failed: null, waiting: null})];"""
    assert run(tmp_path, steps) == [
        "The Mini leads. Only 4 of 5 readings are fresh. Merge queue: blocked, merge freeze is on.",
        "Nobody told which Mac leads, every part answers.",
        "41 jobs in the last 24 hours, 3 failed. 2 wait for a Mac at GitHub.",
        "Not all jobs of the last 24 hours could be read.",
    ]
