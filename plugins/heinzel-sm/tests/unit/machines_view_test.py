"""The words and curves of the Machines tab: the sentence, the places, the stories, the gaps of a day."""

import json

import pytest
from view_harness import VIEW, run_view_script

pytestmark = pytest.mark.unit
END = "2026-01-15T10:00:00Z"
MEMORY = {"kind": "memory", "words": "waits for memory", "why": "6.1 of 8 GB free"}


def slot(state="free", number=1, **more):
    empty = dict.fromkeys(("minutes", "item", "repo", "pr", "run"))
    return empty | {"key": f"x/{number}", "number": number, "state": state, "job": "", "target": ""} | more


def busy(number=1, **more):
    return slot("busy", number, **({"job": "Lint", "target": "main", "minutes": 12} | more))


def mac(name="pro", state="works", *slots, **more):
    empty = {"holds": [], "roles": ["checks"], "slots": list(slots), "cores": 18, "vm_cores": 6, "memory_gb": 48}
    empty |= {"vm_memory_gb": 7, "disk_gb": 9, "jobs": 14, "failed": 0, "image": "v7", "newest": "", "old_vms": 0}
    empty |= {"updates": {"itself": True, "why": "", "since": None, "changed": False}}
    return empty | {"name": name, "state": state, "notes": [], "history": [], "usage": None} | more


PINNED = "hz was installed from a file or folder on this computer, not from a release, so it doesn't update itself."


def stopped(since="2026-01-15T07:12:00Z", *, changed=True, itself=False, why=PINNED):
    return {"updates": {"itself": itself, "why": why, "since": since, "changed": changed}}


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


def test_the_sentence_counts_the_test_machines_and_names_every_mac_that_does_less(tmp_path):
    mini = mac("mini", "works", busy(), slot("waits", 2), cores=10, vm_cores=3, holds=[MEMORY])
    pro = mac("pro", "works", busy(), busy(2))
    assert sentence(tmp_path, mini, pro, gone("air", "off")) == (
        "3 test machines are at work, a place on the Mini waits for memory, the Air is off."
    )
    held = mac("mini", "waits", slot("waits"), cores=10, vm_cores=3, holds=[MEMORY])
    assert sentence(tmp_path, held, mac("pro", "works", busy(), slot("ready", 2)), gone("air", "silent")) == (
        "1 test machine is at work, the Mini waits for memory, the Air is not reached, 1 place is free."
    )


def test_the_sentence_without_work_and_with_many_macs(tmp_path):
    assert sentence(tmp_path) == "No Mac is listed."
    assert sentence(tmp_path, gone("air", "off")) == "No Mac can test now, the Air is off."
    assert sentence(tmp_path, mac("pro", "works", busy(), busy(2))) == (
        "2 test machines are at work, every place is taken."
    )
    assert sentence(tmp_path, mac("build-2", "free", slot(), slot("free", 2))) == (
        "No test machine is at work, 2 places are free."
    )
    many = [mac("pro", "works", busy())] + [gone(f"m{n}", "off") for n in range(3)] + [gone("x", "silent")]
    assert sentence(tmp_path, *many) == "1 test machine is at work, 1 Mac is not reached, 3 Macs are off."


def test_a_place_shows_its_change_else_its_job_else_why_it_is_empty(tmp_path):
    one = mac("mini", "works", holds=[MEMORY])
    steps = "out = [m.brief(slot, one, item), m.brief(slot, one, null)];"
    assert run(tmp_path, steps, one=one, slot=busy(), item={"title": "A quiet hour"}) == [
        "Mini, place 1: A quiet hour. Lint, 12 min.",
        "Mini, place 1: Lint for main. 12 min.",
    ]
    assert run(tmp_path, "out = m.brief(slot, one);", one=one, slot=slot("waits", 2)) == (
        "Mini, place 2: Waits for memory. 6.1 of 8 GB free."
    )


def test_only_a_mac_that_waits_for_memory_says_what_free_means(tmp_path):
    waits = mac("mini", "waits", slot("waits"), holds=[MEMORY])
    said = run(tmp_path, "out = m.aboutMemory(one);", one=waits)
    assert said["counted"].startswith("Free means memory that is empty or was not used lately.")
    power = MEMORY | {"kind": "power", "words": "waits for its power supply"}
    for other in (mac("mini", "waits", slot("waits"), holds=[power]), mac("pro", "works", busy()), gone("air", "off")):
        assert run(tmp_path, "out = m.aboutMemory(one);", one=other) is None


def test_the_story_of_a_mac_and_of_one_that_is_silent(tmp_path):
    one = mac("mini", "works", busy(), slot("waits", 2), holds=[MEMORY], image="v6", newest="v7", failed=1)
    assert run(tmp_path, "out = m.macStory(one, end);", one=one) == [
        "1 of its 2 places for test machines is in use.",
        "It starts no further test machine until it has the memory: 6.1 of 8 GB free.",
        "It ran 14 jobs in the last 24 hours, 1 failed.",
        "It has 18 cores and 48 GB of memory; one test machine takes 6 cores and 7 GB.",
        "New test machines still start with the system v6; the newest is v7.",
        "hz updates itself here.",
    ]
    assert run(tmp_path, "out = m.macStory(one, end);", one=gone("air", "silent")) == [
        "The Air did not answer. It may be asleep or away from the network; nobody knows what runs on it.",
        "hz updates itself here.",
    ]


def test_a_mac_whose_hz_does_not_update_itself_says_why_and_since_when(tmp_path):
    macs = [
        mac("mini", "works", busy(), **stopped()),
        mac("pro", "works", busy(), **stopped("2026-01-14T21:40:00Z", changed=False)),
        mac("air", "off", **stopped(None, itself=None, why="this hz is too old to say whether it updates itself")),
        mac("new-1", "free", slot()),
    ]
    assert run(tmp_path, "out = macs.map((mac) => m.updateWords(mac, end));", macs=macs) == [
        f"hz here stopped updating itself today at 07:12. {PINNED}",
        f"hz here doesn't update itself, first seen yesterday at 21:40. {PINNED}",
        None,  # nobody knows: a sign nobody can use is no sign
        None,
    ]


def test_the_story_of_a_mac_says_whether_its_hz_updates_itself(tmp_path):
    told = 'out = macs.map((mac) => m.macStory(mac, end).filter((line) => line.startsWith("hz ")));'
    old = stopped(None, itself=None, why="this hz is too old to say whether it updates itself")
    macs = [mac("mini", "works", busy(), **stopped()), mac("pro", "works", busy()), gone("air", "off") | old]
    assert run(tmp_path, told, macs=macs) == [
        [f"hz here stopped updating itself today at 07:12. {PINNED}"],
        ["hz updates itself here."],
        [],  # nobody knows, so nothing is said
    ]


def test_the_sentence_names_the_mac_whose_hz_does_not_update_itself(tmp_path):
    mini, pro = mac("mini", "works", busy(), **stopped()), mac("pro", "works", busy(), busy(2))
    assert sentence(tmp_path, mini, pro) == (
        "3 test machines are at work, every place is taken, hz on the Mini doesn't update itself."
    )
    both = [mini, mac("pro", "works", busy(), **stopped()), gone("air", "off")]
    assert sentence(tmp_path, *both) == (
        "2 test machines are at work, the Air is off, hz on 2 Macs doesn't update itself."
    )
    assert run(tmp_path, 'out = m.listed(macs, "stale").map((mac) => mac.name);', macs=both) == ["mini", "pro"]


def point(quarter, **more):
    at = f"2026-01-15T{quarter // 4:02d}:{quarter % 4 * 15:02d}:00Z"
    return {"at": at, "slots": 2, "available": 2, "used": 1, "busy": 1, "cpu_busy": None} | more


def test_the_curves_break_where_nothing_was_measured(tmp_path):
    history = [point(10), point(11), point(13), point(14), point(15)]
    steps = """
const points = m.quarters(one, end);
out = {busy: m.area(points, "busy", 2), known: points.filter(Boolean).length,
  says: [m.moment(points[65]), m.moment(points[67])], first: new Date(m.startOf(0, end)).toISOString()};"""
    seen = run(tmp_path, steps, one=mac(history=history))
    assert seen["first"] == "2026-01-14T10:15:00.000Z"
    assert seen["known"] == 5
    assert seen["busy"].count("M") == seen["busy"].count("Z") == 2  # quarter 12 has no reading
    assert seen["says"] == ["1 of 2 places in use", "no reading"]


def test_the_averages_leave_out_what_is_unknown(tmp_path):
    steps = "out = m.averages(one);"
    usage = {"slots_open": None, "vms_busy": None, "cpu_busy_avg": 59.4, "cpu_busy_p95": None, "cpu_from": "load"}
    usage |= {"pressure_normal": 0.75, "pressure_warn": 0.245, "pressure_critical": 0.005}
    assert run(tmp_path, steps, one=mac(usage=usage)) == [
        "The processor was 59 % busy on average, worked out from its load.",
        "Memory was short 25 % of the time and nearly used up under 1 % of the time.",
    ]
    known = usage | {"slots_open": 1.9, "vms_busy": 1.25, "cpu_busy_avg": None, "pressure_normal": None}
    assert run(tmp_path, steps, one=mac(usage=known)) == ["On average 1.3 of 1.9 open places were in use."]
    assert run(tmp_path, steps, one=mac(history=[point(10), point(11, busy=0)])) == [
        "On average 0.5 of 2.0 open places were in use."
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
        (
            "The Mini leads the queue and the releases. Only 4 of 5 readings are fresh. "
            "Merge queue: blocked, merge freeze is on."
        ),
        "Nobody told which Mac leads the queue and the releases, and every part answers.",
        "41 jobs in the last 24 hours, 3 failed. 2 wait for a Mac at GitHub.",
        "Not all jobs of the last 24 hours could be read.",
    ]
