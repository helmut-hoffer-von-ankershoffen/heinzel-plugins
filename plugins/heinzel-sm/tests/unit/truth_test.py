"""A number that stands on two tabs is the same on both: one day makes all pages, and the test reads what they say.

The day has what once made them disagree: a combined pull request in the queue beside its parts, a change the queue
still lists though it got in, one that waits though sm calls it stuck, a test machine that is gone, and jobs that were
cancelled before a Mac took them.
"""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from view_harness import VIEW, run_view_script

import heinzel_sm as sm
from heinzel_sm import SmService, SmSettings, _snapshot, _truth
from heinzel_sm._models import Activity, Problem, Queue, QueueItem, QueueStats, Runners

pytestmark = pytest.mark.unit
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
NOW = datetime(2026, 1, 15, 10, 6, tzinfo=UTC)
CORE = "example-org/heinzel"
GROUP = "feat: combine of 2 queued changes: #2041, #2043"


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


def change(number, station, title="A long name pushes the date away", **more):
    trail = [{"station": "building", "at": "2026-01-15T08:00:00Z"}, {"station": station, "at": "2026-01-15T09:30:00Z"}]
    item = {"key": f"b:{number}", "title": title, "kind": "bug", "repo": "core", "station": station, "pr": number}
    return item | {"since": "2026-01-15T09:30:00Z", "trail": trail} | more


def flow():
    data = fixture("flow.json")
    data["items"] += [
        change(2040, "main", "The clock stands still"),
        change(2041, "checks", stuck="it waits for the combined pull request #2050"),
        change(2042, "checks", "Read a page aloud", stuck="red: CI OK"),
        change(2043, "checks", "Fewer reads of the calendar"),
        change(2050, "review", GROUP, key="p:core:2050"),
        change(87, "checks", "Private accounts get no offer", repo="plugins"),
        change(2060, "building", "A quiet hour", stuck="no agent on this Mac works on it"),
    ]
    counts = {"building": 1, "review": 1, "checks": 4, "main": 1}
    for station in data["stations"]:
        station["count"] += counts.get(station["id"], 0)
    data["workers"].append({"key": "vm:gone", "kind": "vm", "title": "gone", "place": "Mini", "state": "busy"})
    data["measures"]["vms_busy"]["now"] = 3
    data["hours"][-2]["merged"] = 1
    return data


def row(number, detail, status="queued"):
    title = GROUP if number == 2050 else f"fix(web): what pull request {number} calls it"
    return {"key": str(number), "repo": CORE, "pr": number, "status": status, "detail": detail, "title": title}


def queue():
    data = fixture("queue-list.json")
    later = "not armed: waits for batch #2050, then joins the next batch"
    data["entries"] = [
        row(2040, later),
        row(2041, "in batch #2050"),
        row(2042, "checks CI OK; no failing test found in the log", "needs work"),
        row(2043, later),
        row(2050, "not armed: main's CI run 7 on main's tip has not completed"),
    ]
    data["stats"] |= {"queued": 4, "needs_work": 1, "merged_24h": 9, "merged_7d": 40, "blockers": []}
    return data


def runners():
    data = fixture("runners.json")
    lost = {"job": "Lint", "repo": CORE, "label": "heinzel-mac-ci", "conclusion": "cancelled", "runner": "", "host": ""}
    ran = [{"job": "Lint", "repo": CORE, "conclusion": "success", "runner": f"r{n}", "host": "pro"} for n in range(23)]
    data["jobs_24h"] = {"jobs": [lost, lost, *ran], "total": 25, "succeeded": 22, "failed": 1, "cancelled": 2}
    return data


@pytest.fixture
def service(tmp_path, monkeypatch):
    why = fixture("why.json")
    why["queue"] |= {"queued": [], "stalls": [], "merge_freeze": False}
    answers = {
        ("flow",): flow(),
        ("queue", "list"): queue(),
        ("why",): why,
        ("why", "main"): fixture("why-main.json"),
        ("status", "--runners"): runners(),
        ("status", "--activity"): fixture("activity.json"),
        ("status", "--releases"): fixture("releases.json"),
        ("status", "--metrics"): fixture("metrics.json"),
        ("release",): fixture("release.json"),
    }
    for args, data in answers.items():
        _snapshot.save(tmp_path, args, data, None, NOW)
    monkeypatch.setattr(sm, "now", lambda: NOW)
    return SmService(SmSettings(snapshot_dir=str(tmp_path), read_from="snapshots"))


READ = """
process.env.TZ = "UTC";
const load = (name) => import(`${views}/${name}/model.js`);
const [f, p, r, m] = await Promise.all(["flow", "pulls", "releases", "machines"].map(load));
const {pulls, truth} = pages.pulls, {more, trains} = pages.releases, {macs} = pages.machines;
const flow = f.at(pages.flow.flow, null), now = f.at(pages.releases.flow, null).now;
const station = (id) => flow.stations.find((entry) => entry.id === id);
const dev = {name: "Dev", version: "1.5.0rc24", age: "8 h", note: ""};
const workers = (kind) => flow.workers.filter((worker) => worker.kind === kind);
console.log(JSON.stringify({
  flow: f.sentence(flow),
  counts: Object.fromEntries(flow.stations.map((entry) => [entry.id, entry.count])),
  wait: f.pace(station("queue")).usual,
  longest: station(flow.slowest.station),
  measures: f.measures(flow),
  stuck: f.listed(flow, "stuck").map((item) => item.pr),
  macs: workers("machine"),
  vms: workers("vm"),
  pulls: p.sentence(pages.pulls),
  rows: pulls,
  needs: p.listed(pulls, "work", null).found.map((pull) => pull.item),
  pace: p.paceWords(truth),
  day: p.total(p.columns(flow, p.DAY)),
  releases: r.sentence(pages.releases, now),
  dev: r.holds(dev, trains, now).note,
  time: r.timeWords(more.measures.parts),
  goals: more.measures,
  jobs: m.dayWords(pages.machines.day),
  rowsOfMacs: macs,
}));
"""


@pytest.fixture
def said(service, tmp_path):
    """What each tab says, from its real page through its own view."""
    pages = {
        "flow": sm.flow(service),
        "pulls": sm.queue_page(service),
        "releases": sm.releases_page(service),
        "machines": sm.machines_page(service),
    }
    data = {name: page.model_dump(mode="json") for name, page in pages.items()}
    source = f"const pages = {json.dumps(data)}, views = {json.dumps(VIEW.parent.as_uri())};\n{READ}"
    return json.loads(run_view_script(tmp_path, source))


def number(pattern, text):
    found = re.search(pattern, text)
    assert found, f"{pattern!r} is not in {text!r}"
    return int(found[1])


def test_how_many_wait_to_get_in_is_one_number(said, service):
    assert said["counts"]["checks"] + said["counts"]["queue"] == 4
    assert number(r"(\d+) changes wait to get in", said["pulls"]) == len(said["rows"]) == 4
    assert {pull["name"] for pull in said["rows"]} == {"Core #2041", "Core #2042", "Core #2043", "Plugins #87"}
    assert said["counts"]["review"] == 0  # the combined pull request is no change of its own
    card, issues = sm.queue_card(service.queue()), sm.activity_page(service).sections[0]
    assert number(r"(\d+) wait to get in", card.items[0].text) == 4
    assert number(r"(\d+) wait to get in", next(row.value for row in issues.rows if row.label == "Now")) == 4
    assert number(r"(\d+) waiting", sm.activity_card(service.activity()).value) == 4
    assert number(r"(\d+) wait to get in", service.control().queue) == 4


def test_what_needs_somebody_is_the_same_change_everywhere(said, service):
    assert said["stuck"] == [2042, 2060]  # the one in a group goes on by itself, the one nobody works on does not
    assert said["needs"] == ["b:2042"]
    assert number(r"(\d+) of them needs? somebody", said["pulls"]) == 1
    assert number(r"(\d+) of them needs? somebody", service.control().queue) == 1
    assert "2 need somebody" in said["flow"]


def test_the_time_to_get_in_and_the_longest_step_are_one_number(said):
    assert said["wait"] == "usually 7 min"
    assert "Usually 7 min once" in said["pace"]
    longest = said["longest"]
    assert longest["title"] in said["time"]
    assert said["time"].endswith("usually 3 h 5 min.")
    assert longest["median_minutes"] == 185


def test_a_test_version_stands_everywhere_the_same(said):
    words = "passed its tests 6 h 5 min ago"
    assert said["dev"].startswith(words)
    assert said["releases"].count("RC24") <= 1
    assert "RC25 is being built" in said["flow"]
    assert "RC25 is being built" in said["releases"]


def test_what_got_in_is_one_number(said, service):
    assert number(r"(\d+) got in within 24 hours", said["pulls"]) == said["day"]
    assert number(r"(\d+) pull requests got in within 7 days", said["pace"]) == 21
    merged = next(row for row in sm.activity_page(service).sections[0].rows if row.label == "Merged")
    assert number(r"(\d+) in 7 days", merged.detail) == 21


def test_the_macs_and_their_jobs_are_one_number(said, service):
    assert number(r"(\d+) jobs in the last 24 hours", said["jobs"]) == sum(
        mac["jobs"] or 0 for mac in said["rowsOfMacs"]
    )
    assert "2 more were cancelled before a Mac took them" in said["jobs"]
    assert sm.runners_card(service.runners()).rows[0].value == "23 jobs"
    busy = sum(slot["state"] == "busy" for mac in said["rowsOfMacs"] for slot in mac["slots"] or [])
    assert len(said["vms"]) == busy == 2
    assert next(one for one in said["measures"] if one["key"] == "vms_busy")["now"] == busy
    assert [mac["note"] for mac in said["macs"]] == [mac["says"] for mac in said["rowsOfMacs"]]


def test_a_change_has_one_title_on_every_tab(said, service):
    names = {item.pr: item.title for item in service.facts().flow.items if item.repo == "core"}
    rows = {row["name"]: row["title"] for row in said["rows"]}
    assert rows["Core #2042"] == names[2042] == "Read a page aloud"
    assert next(item.title for item in service.queue().items if item.number == 2042) == "Read a page aloud"


def test_no_measure_of_the_flow_stands_on_releases_with_another_time(said):
    kept = {one["key"] for one in said["goals"]["results"] + said["goals"]["levers"]}
    assert kept
    assert not kept & {"builds_per_hour", "open_bugs", "first_try"}


# What one function says when an answer is missing


def test_without_a_flow_the_queue_alone_is_counted():
    rows = [QueueItem(key="1", number=1, repo=CORE, state="queued"), QueueItem(key="2", state="needs work")]
    facts = _truth.agree(None, Queue(read_at=NOW, items=rows), Runners(), Activity(), NOW)
    assert facts.truth.waiting is not None
    assert (facts.truth.waiting.all, facts.truth.waiting.needs) == (2, 1)
    assert facts.truth.slowest is None
    assert facts.truth.merged_day is None


def test_an_older_sm_without_a_flow_still_tells_how_much_got_in():
    stats = QueueStats(merged_24h=3, merged_7d=20, queued_to_merged_median_minutes=12)
    gone = Problem(kind="failed", message="sm did not answer")
    facts = _truth.agree(None, Queue(read_at=NOW, stats=stats), Runners(), Activity(problem=gone), NOW)
    assert (facts.truth.merged_day, facts.truth.merged_week, facts.truth.to_main_minutes) == (3, 20, 12)


def test_what_was_left_for_days_is_counted_but_no_alarm():
    old = QueueItem(key="7", number=7, repo=CORE, state="needs work", reason="merge conflicts", idle_days=12)
    facts = _truth.agree(None, Queue(read_at=NOW, items=[old]), Runners(), Activity(), NOW)
    assert facts.truth.waiting is not None
    assert facts.truth.waiting.model_dump() == {"all": 1, "needs": 0, "left": 1}


def test_without_any_answer_nothing_is_counted():
    gone = Problem(kind="failed", message="sm did not answer")
    facts = _truth.agree(None, Queue(problem=gone), Runners(problem=gone), Activity(problem=gone), NOW)
    assert facts.flow is None
    assert facts.truth.model_dump(exclude_none=True) == {}
