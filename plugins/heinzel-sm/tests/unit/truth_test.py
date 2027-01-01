"""A number that stands on two tabs is the same on both: one day makes all pages, and the test reads what they say.

The day has what once made them disagree: a combined pull request in the queue beside its parts, a change the queue
still lists though it got in, one that waits though sm calls it stuck, a test machine that is gone, and jobs that were
cancelled before a Mac took them.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from view_harness import TREE_HELPERS, VIEW, run_view_script

import heinzel_sm as sm
from heinzel_sm import SmService, SmSettings, _first, _flow_wire, _snapshot, _truth
from heinzel_sm._flow_page import FlowPage, document
from heinzel_sm._models import Activity, MacNow, Problem, Queue, QueueItem, QueueStats, Runners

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


def saved(folder, main):
    """sm's answers of one moment, as a round keeps them; `main`: how the program's own tests ended."""
    why = fixture("why.json")
    why["queue"] |= {"queued": [], "stalls": [], "merge_freeze": False}
    answers = {
        ("flow",): flow(),
        ("flow", "--hours", "168"): fixture("flow-hours-168.json"),
        ("queue", "list"): queue(),
        ("why",): why,
        ("why", "main"): main,
        ("status", "--runners"): runners(),
        ("status", "--activity"): fixture("activity.json"),
        ("status", "--releases"): fixture("releases.json"),
        ("status", "--metrics"): fixture("metrics.json"),
        ("release",): fixture("release.json"),
        _flow_wire.CLAIMS: _flow_wire.project(_flow_wire.CLAIMS, fixture("work-list.json")),
    }
    for args, data in answers.items():
        _snapshot.save(folder, args, data, None, NOW)
    return SmService(SmSettings(snapshot_dir=str(folder), read_from="snapshots"))


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "now", lambda: NOW)
    return saved(tmp_path, fixture("why-main.json"))


READ = """
process.env.TZ = "UTC";
const load = (name) => import(`${views}/${name}/model.js`);
const [f, p, r, m] = await Promise.all(["flow", "pulls", "releases", "machines"].map(load));
const s = await import(`${views}/flow/steps.js`), {finished} = await import(`${views}/flow/today.js`);
const {pulls, truth} = pages.pulls, {trains} = pages.releases, {macs} = pages.machines;
const flow = f.at(pages.flow.flow, null), now = f.at(pages.releases.flow, null).now;
const today = s.over(flow, pages.flow, "day"), station = (id) => flow.stations.find((entry) => entry.id === id);
const dev = {name: "Dev", version: "1.5.0rc24", age: "8 h", note: ""};
const workers = (kind) => flow.workers.filter((worker) => worker.kind === kind);
console.log(JSON.stringify({
  seven: Object.fromEntries(s.numbers({...pages.flow, flow: today}, "day", now).map((row) => [row.key, row])),
  wait: station("queue").median_minutes,
  stuck: f.listed(flow, "stuck").map((item) => item.pr),
  macs: workers("machine"),
  vms: workers("vm"),
  finished: finished(today).length,
  got: p.cameWords(truth, "day"),
  pulls: p.sentence(pages.pulls),
  rows: pulls,
  needs: p.listed(pulls, "work", null).found.map((pull) => pull.item),
  pace: p.paceWords(truth),
  day: p.total(p.columns(flow, p.DAY)),
  releases: r.sentence(pages.releases, now),
  dev: r.holds(dev, trains, now).note,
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
    assert said["seven"]["checks"]["count"] == 4
    assert number(r"(\d+) changes wait to get in", said["pulls"]) == len(said["rows"]) == 4
    assert {pull["name"] for pull in said["rows"]} == {"Core #2041", "Core #2042", "Core #2043", "Plugins #87"}
    assert said["seven"]["review"]["count"] == 0  # the combined pull request is no change of its own
    issues = sm.activity_page(service).sections[0]
    assert number(r"(\d+) wait to get in", next(row.value for row in issues.rows if row.label == "Now")) == 4
    assert number(r"(\d+) wait to get in", service.control().queue) == 4


AUTOMATIC = {"key": "p:core#7", "pr": 7, "kind": "chore", "stuck": "nobody has put it into the merge queue"}


@pytest.mark.parametrize(
    ("more", "days", "is_update"),
    [
        ({"title": "Bump the web group in /web with 9 updates"}, 6, True),
        ({"title": "bump the python group across 2 directories with 1 update"}, 2, True),
        ({"title": "chore(deps): bump example/action from 8.5.1 to 9.0.0 in the actions group"}, 0, True),
        ({"title": "Newer packages", "branch": "dependabot/npm/web-1"}, 1, True),
        ({"title": "Refresh the packages", "author_is_bot": True}, 1, True),
        ({"title": "Bump the web group with 9 updates", "author_is_bot": False}, 1, False),
        ({"title": "Newer packages", "branch": "dependabot/npm/web-1", "author_is_bot": False}, 1, False),
        ({"title": "Bump the web group with 9 updates", "author_is_bot": None}, 1, True),
        ({"title": "Bump the volume when it rains", "author_is_bot": "true"}, 1, False),
        ({"title": "Refresh the packages", "author_is_bot": True}, 8, False),
        ({"title": "Bump the web group with 9 updates"}, 8, False),  # after seven days it is stuck like any other
        ({"title": "Bump the web group with 9 updates", "branch": "chore/packages"}, 1, False),  # sm opened that one
        ({"title": "Bump the web group with 9 updates", "bead": "demo-a1b"}, 1, False),
        ({"title": "Bump the volume when it rains"}, 1, False),
    ],
)
def test_the_updates_of_a_robot_go_in_together_and_are_not_stuck_for_seven_days(more, days, is_update):
    data = fixture("flow.json")
    since = datetime.fromisoformat(data["as_of"]) - timedelta(days=days, minutes=5)
    step = {"station": "review", "since": since.isoformat(), "trail": [{"station": "review", "at": since.isoformat()}]}
    data["items"] = [AUTOMATIC | {"repo": "core"} | step | more]
    for problem in (AUTOMATIC["stuck"], None):
        data["items"][0]["stuck"] = problem
        made = _truth.agree(_truth.Told(document(data), None, Queue(), Runners(), Activity()), NOW)
        assert made.flow is not None
        (item,) = made.flow.items
        assert (item.is_update, item.stuck is None) == (is_update, is_update or problem is None)
        lead = made.truth.first["day"].lead
        if is_update:
            assert "stuck" not in lead
            assert "stand" not in lead
        elif problem:
            assert lead == "1 change is stuck and nobody is on it."


def test_what_needs_somebody_is_the_same_change_everywhere(said, service):
    assert said["stuck"] == [2042]  # the one in a group goes on by itself; of 2060 sm only knows this Mac's agents
    assert said["needs"] == ["b:2042"]
    assert number(r"(\d+) of them needs? somebody", said["pulls"]) == 1
    assert number(r"(\d+) of them needs? somebody", service.control().queue) == 1
    assert "1 stuck, nobody is on it" in said["seven"]["checks"]["line"]
    assert "1 without an agent on this Mac" in said["seven"]["building"]["line"]
    assert "stuck" not in said["seven"]["building"]["line"]


def test_the_time_to_get_in_is_one_number(said):
    assert said["wait"] == 7
    assert "Usually 7 min once" in said["pace"]


def test_a_test_version_stands_everywhere_the_same(said):
    words = "passed its tests 6 h 5 min ago"
    assert said["dev"].startswith(words)
    assert "is being built" in said["releases"]
    assert not re.search(r"RC\d", said["releases"])  # a time is what a person can place


def test_what_got_in_is_one_number(said, service):
    truth = service.facts().truth
    assert truth.merged_day == said["day"]
    week = number(r"(\d+) changes got in within 7 days", said["pace"])
    assert week == truth.changes_week == sum(day.merged or 0 for day in truth.days)


def test_what_came_to_the_macs_is_one_sum_everywhere(said, service):
    """The page has one number for a day: the first sentence, the last step, the list and the other tabs."""
    truth = service.facts().truth
    day = truth.done["day"]
    assert day
    assert said["seven"]["candidate"]["count"] == day == said["finished"]
    assert said["got"] == f", {day} came to your Macs"
    rows = [row for section in sm.activity_page(service).sections for row in section.rows]
    assert number(r"(\d+)", next(row.value for row in rows if row.label == "Came to your Macs")) == day
    assert "came to your Macs" not in truth.first["day"].rest  # while something is stuck, only that counts


def test_a_day_without_a_fault_says_how_much_came(tmp_path, service):
    runs = [{"status": "completed", "conclusion": "success", "head": "76543210", "run": 9100000202}]
    good = saved(tmp_path / "good", {"queue_state": "green", "runs": runs}).facts().truth
    assert good.done == service.facts().truth.done
    assert number(r"(\d+) changes? came to your Macs", good.first["day"].rest) == good.done["day"]


def test_who_mends_what_is_stuck_stands_in_the_first_sentence(service):
    first = service.facts().truth.first["day"]
    assert first.mends == "An agent is on it."
    assert first.is_alone is False


def test_the_macs_and_their_jobs_are_one_number(said, service):
    assert number(r"(\d+) jobs in the last 24 hours", said["jobs"]) == sum(
        mac["jobs"] or 0 for mac in said["rowsOfMacs"]
    )
    assert "2 more were cancelled before a Mac took them" in said["jobs"]
    busy = sum(slot["state"] == "busy" for mac in said["rowsOfMacs"] for slot in mac["slots"] or [])
    assert len(said["vms"]) == busy == 2
    assert [mac["note"] for mac in said["macs"]] == [mac["says"] for mac in said["rowsOfMacs"]]


def test_a_change_has_one_title_on_every_tab(said, service):
    names = {item.pr: item.title for item in service.facts().flow.items if item.repo == "core"}
    rows = {row["name"]: row["title"] for row in said["rows"]}
    assert rows["Core #2042"] == names[2042] == "Read a page aloud"
    assert next(item.title for item in service.queue().items if item.number == 2042) == "Read a page aloud"


DRAWN = """
import createView from %(view)s;
%(helpers)s
process.env.TZ = "UTC";
const React = {createElement: element, Fragment: "fragment", useMemo: (make) => make(), useCallback: (run) => run,
  useState: (first) => [typeof first === "function" ? first() : first, () => {}], useRef: (first) => ({current: first}),
  useEffect: () => {}, useLayoutEffect: () => {}, useId: () => "x"};
const expand = (node) => {
  if (!node || typeof node !== "object") return node;
  if (typeof node.type === "function") return expand(node.type({...node.props, children: node.children}));
  return {...node, children: (node.children || []).map(expand)};
};
const content = (node) => (node && typeof node === "object" ? node.children.map(content).join("") : node ?? "");
const said = {};
for (const [name, data] of Object.entries(%(pages)s)) {
  const Page = createView({abi: 1, React, PaneTitle: "h2", router: {Navigate: "x", useNavigate: () => () => {},
    useLocation: () => ({pathname: `/plugins/sm/${name}`, search: ""})}});
  const tree = expand(Page({data})), firsts = all(tree, (node) => node.props["data-first"]);
  const clocks = all(tree, (node) => node.props["aria-label"] === "Over which time");
  const status = firsts.flatMap((first) => all(first, (node) => node.props.role === "status")).map(content);
  said[name] = [firsts.map((first) => first.props["data-first"]), status, clocks.map(content)];
}
console.log(JSON.stringify(said));
"""


def test_every_tab_begins_with_the_one_judgement_and_the_one_clock(service, tmp_path):
    pages = {
        "flow": sm.flow(service),
        "issues": sm.activity_page(service),
        "pull-requests": sm.queue_page(service),
        "releases": sm.releases_page(service),
        "machines": sm.machines_page(service),
    }
    data = json.dumps({name: page.model_dump(mode="json") for name, page in pages.items()})
    source = DRAWN % {"view": json.dumps(VIEW.as_uri()), "helpers": TREE_HELPERS, "pages": data}
    said = json.loads(run_view_script(tmp_path, source))
    first = service.facts().truth.first["day"]
    for name, (moods, sentences, clocks) in said.items():
        assert (name, moods, clocks) == (name, [first.mood], ["24 hours7 days"])
        assert first.lead.rstrip(".") in sentences[0]
        assert sentences == said["flow"][1]


# What one function says when an answer is missing


def agreed(queue, runners=None, activity=None):
    """What the tabs share when sm has no flow."""
    return _truth.agree(_truth.Told(None, None, queue, runners or Runners(), activity or Activity()), NOW)


def test_without_a_flow_the_queue_alone_is_counted():
    rows = [QueueItem(key="1", number=1, repo=CORE, state="queued"), QueueItem(key="2", state="needs work")]
    facts = agreed(Queue(read_at=NOW, items=rows))
    assert facts.truth.waiting is not None
    assert (facts.truth.waiting.all, facts.truth.waiting.needs) == (2, 1)
    assert facts.truth.slowest is None
    assert facts.truth.merged_day is None


def test_an_older_sm_without_a_flow_still_tells_how_much_got_in():
    stats = QueueStats(merged_24h=3, merged_7d=20, queued_to_merged_median_minutes=12)
    gone = Problem(kind="failed", message="sm did not answer")
    facts = agreed(Queue(read_at=NOW, stats=stats), activity=Activity(problem=gone))
    assert (facts.truth.merged_day, facts.truth.merged_week, facts.truth.to_main_minutes) == (3, 20, 12)


def test_what_was_left_for_days_is_counted_but_no_alarm():
    old = QueueItem(key="7", number=7, repo=CORE, state="needs work", reason="merge conflicts", idle_days=12)
    facts = agreed(Queue(read_at=NOW, items=[old]))
    assert facts.truth.waiting is not None
    assert facts.truth.waiting.model_dump() == {"all": 1, "needs": 0, "left": 1}


def test_without_any_answer_nothing_is_counted():
    gone = Problem(kind="failed", message="sm did not answer")
    facts = agreed(Queue(problem=gone), Runners(problem=gone), Activity(problem=gone))
    assert facts.flow is None
    assert facts.truth.model_dump(exclude_none=True) == {
        "days": [],
        "done": {"day": None, "week": None},
        "first": {},
        "stay": "",
    }


def test_how_many_bugs_are_open_now_is_one_number_on_either_clock(service, tmp_path):
    week = fixture("flow-hours-168.json")
    week["measures"]["bugs_open"] |= {"now": 999, "before": 1}  # read some minutes later, or earlier
    _snapshot.save(tmp_path, ("flow", "--hours", "168"), week, None, NOW)
    page = sm.flow(service)
    assert page.flow is not None
    assert page.week is not None
    assert page.week.measures["bugs_open"] == page.flow.measures["bugs_open"]
    assert "more bugs are open" not in page.truth.first["week"].model_dump_json()


def card_text(card):
    return " ".join(field for row in card.items for field in (row.text, row.detail) if field)


def test_the_bottom_bar_and_the_card_on_today_judge_as_the_tabs_do(service):
    page, control = sm.flow(service), service.control()
    first = page.truth.first["day"]
    bar, card = sm.health_item(control), sm.flow_card(page)
    assert bar.text == f"How hz is made: {_first.inside(first)}"
    assert card_text(card).endswith(f"{_first.spoken(first)} {_first.after(first)}")
    assert page.release_glance == control.release_glance
    headline = "Release v1.4.3 · candidate CI · 18 min elapsed"
    assert (card.items[0].text, card.items[0].detail) == tuple(headline.split(" · ", 1))
    assert headline in [line.text for line in bar.detail]
    assert len(card.items) <= 8
    assert len(bar.detail) <= 10
    assert bar.tone == card.items[-1].tone
    text = f"{bar.text} {card.title} {card_text(card)}"
    assert not re.search(r"\bsm\b|median|24 h\b|auto-merge|[Rr]unner|\bRC", text)


def test_today_and_footer_use_the_same_candidate_and_its_testflight_observation(service, tmp_path):
    version = "1.5.0rc30"
    data = fixture("why.json")
    data["release"] |= {
        "version": version,
        "ios": f"ios: v{version} TestFlight upload accepted",
    }
    _snapshot.save(tmp_path, ("why",), data, None, NOW)
    _snapshot.save(tmp_path, ("release",), fixture("release.json") | {"candidate": version}, None, NOW)

    card = sm.flow_card(sm.flow(service))
    footer = sm.health_item(service.control())
    lines = ["Release v1.5.0rc30 · release PR CI · 18 min elapsed", "TestFlight: upload accepted"]
    assert card.items[0].text == "Release v1.5.0rc30"
    assert card.items[0].detail == "release PR CI · 18 min elapsed"
    assert card.items[1].text == lines[1]
    assert all(line in [detail.text for detail in footer.detail] for line in lines)
    assert "Publication in about" not in card_text(card)


@pytest.mark.parametrize(
    "scenario",
    [
        ("1.5.0rc30", True, 0, True, "No release in flight"),
        ("1.5.0rc31", True, 0, True, "Release v1.5.0rc31 · cut"),
        ("", False, 20, False, "Release status incomplete"),
        ("1.5.0rc30", True, 20, False, "Release status incomplete"),
        ("1.5.0rc31", False, 0, False, "Release v1.5.0rc31 · cut · +1 in flight"),
    ],
)
def test_glance_reconciles_exact_versions_across_quick_and_statistics_clocks(service, tmp_path, scenario):
    cut, terminal, metrics_age, accepted, headline = scenario
    version = "1.5.0rc30"
    newest = {"version": version, "published": True, "accepted": accepted, "rejected": False}
    tails = [f"{version} tail: ACCEPTED, acceptance run 100"] if terminal else []
    _snapshot.save(tmp_path, ("why",), {"release": {"active": False}}, None, NOW)
    handoffs = (
        [
            {
                "version": version,
                "state": "tagged",
                "pr": 100,
                "pr_opened_at": NOW.isoformat(),
                "handed_off_at": NOW.isoformat(),
            }
        ]
        if terminal
        else []
    )
    _snapshot.save(tmp_path, ("release",), {"candidate": cut, "tails": tails, "rc_handoffs": handoffs}, None, NOW)
    _snapshot.save(
        tmp_path, ("status", "--metrics"), {"rc": {"newest": newest}}, None, NOW - timedelta(minutes=metrics_age)
    )
    glance = service.flow().release_glance
    assert glance == service.control().release_glance
    assert glance.lines == [headline, *([f"Last accepted v{version}"] if terminal else [])]


def test_one_today_card_and_footer_show_measured_publication_and_distinct_acceptance(service, tmp_path):
    current, previous = "1.5.0rc30", "1.5.0rc29"
    requested = NOW - timedelta(minutes=18)
    why = {
        "release": {
            "version": current,
            "active": True,
            "candidate_ci": "running",
            "ios": f"ios: v{current} TestFlight upload accepted",
        }
    }
    published = []
    for number in (27, 28, 29):
        version = f"1.5.0rc{number}"
        at = NOW - timedelta(hours=31 - number)
        row = {
            "version": version,
            "tag": f"v{version}",
            "published": True,
            "published_at": at.isoformat(),
            "accepted": True,
            "start_kind": "request",
            "start": (at - timedelta(minutes=30)).isoformat(),
        }
        published.append({"repo": CORE, "tag": row["tag"], "published_at": row["published_at"]})
        _snapshot.save(tmp_path, ("why", version), {"newest": row}, None, NOW)
    _snapshot.save(tmp_path, ("status", "--activity"), {"releases": published}, None, NOW)
    _snapshot.save(tmp_path, ("why",), why, None, NOW)
    _snapshot.save(
        tmp_path, ("release",), {"candidate": current, "candidate_requested_at": requested.isoformat()}, None, NOW
    )
    _snapshot.save(
        tmp_path,
        ("status", "--metrics"),
        {"rc": {"newest": {"version": previous, "published": True, "accepted": True}}},
        None,
        NOW,
    )
    page = service.flow()
    glance = page.release_glance
    assert glance == service.control().release_glance
    assert glance.lines == [
        f"Release v{current} · release PR CI · 18 min elapsed",
        "Publication in about 12 min",
        "TestFlight: upload accepted",
        f"Last accepted v{previous}",
    ]
    text = card_text(sm.flow_card(page))
    assert all(
        fact in text
        for fact in [current, previous, "18 min elapsed", "Publication in about 12 min", "TestFlight: upload accepted"]
    )
    assert all(line in [row.text for row in sm.health_item(service.control()).detail] for line in glance.lines)


@pytest.mark.parametrize("evidence", ["activity", "receipt"])
def test_empty_legacy_metrics_cannot_confirm_idle_and_published_version_cannot_reappear(service, tmp_path, evidence):
    version = "1.5.0rc30"
    _snapshot.save(tmp_path, ("why",), {"release": {"active": False}}, None, NOW)
    _snapshot.save(tmp_path, ("status", "--metrics"), {}, None, NOW)
    _snapshot.save(tmp_path, ("release",), {"tails": []}, None, NOW)
    assert service.flow().release_glance.lines == ["Release status incomplete"]
    tagged = {
        "version": version,
        "pr": 100,
        "state": "tagged",
        "handed_off_at": NOW.isoformat(),
        "pr_opened_at": NOW.isoformat(),
    }
    release = {"candidate": version, "candidate_requested_at": NOW.isoformat(), "rc_handoffs": [tagged]}
    activity = {"releases": [{"repo": CORE, "tag": f"v{version}", "published_at": NOW.isoformat()}]}
    if evidence == "activity":
        _snapshot.save(tmp_path, ("status", "--activity"), activity, None, NOW)
    else:
        receipt = {"version": version, "stages": [{"name": "tag and release", "result": "published"}]}
        _snapshot.save(tmp_path, ("why", version), receipt, None, NOW)
    _snapshot.save(tmp_path, ("release",), release, None, NOW)
    assert service.control().release_glance.lines == ["Release status incomplete"]


def test_a_rejected_tail_overrules_an_older_metrics_verdict_and_tag(service, tmp_path):
    version = "1.5.0rc30"
    tagged = {
        "version": version,
        "pr": 100,
        "state": "tagged",
        "handed_off_at": NOW.isoformat(),
        "pr_opened_at": NOW.isoformat(),
    }
    release = {
        "candidate": version,
        "tails": [f"{version} tail: NOT ACCEPTED, acceptance run 100"],
        "rc_handoffs": [tagged],
    }
    newest = {"version": version, "published": True, "accepted": True, "rejected": False}
    _snapshot.save(tmp_path, ("why",), {"release": {"active": False}}, None, NOW)
    _snapshot.save(tmp_path, ("release",), release, None, NOW)
    _snapshot.save(tmp_path, ("status", "--metrics"), {"rc": {"newest": newest}}, None, NOW - timedelta(minutes=1))
    glance = service.flow().release_glance
    assert glance == service.control().release_glance
    assert glance.lines == [f"Release v{version} · rejected"]
    assert glance.tone == "bad"


def test_private_diagnostics_are_absent_on_today_and_in_footer(service, tmp_path):
    version = "1.4.3"
    why = {
        "release": {
            "active": True,
            "version": version,
            "phase": "see https://private.invalid",
            "ios": f"ios: v{version} TestFlight see https://private.invalid",
        }
    }
    _snapshot.save(tmp_path, ("why",), why, None, NOW)
    glance = service.flow().release_glance
    assert glance == service.control().release_glance
    assert glance.lines[:2] == [f"Release v{version} · in flight", "TestFlight: status unknown"]
    assert "private" not in glance.model_dump_json()


def test_the_card_on_today_says_why_there_is_nothing_to_say():
    problem = Problem(kind="missing", message="sm is not on this Mac.", fix="Install it.")
    empty = FlowPage(read_at=NOW, age_minutes=0)
    card = sm.flow_card(empty.model_copy(update={"problem": problem}))
    assert (card.title, card.tone) == ("How hz is made", "warn")
    assert "Install it." in card.body
    assert sm.flow_card(empty).body == "Nobody can say yet how it goes."


@pytest.mark.parametrize(
    ("trains", "macs", "stays"),
    [
        (("accepted", "rejected"), ("1.5.0rc1", "1.5.0rc1"), "1.5.0rc1"),
        (("accepted", "rejected"), ("1.5.0rc1", "1.5.0rc2"), ""),  # one runs the bad one all the same
        (("accepted", "rejected"), (), ""),  # nobody knows what they run
        (("rejected", "accepted"), ("1.5.0rc1",), ""),
        (("rejected", "rejected"), ("1.5.0rc0",), ""),
    ],
)
def test_the_macs_stay_on_the_good_version_only_when_that_is_known(trains, macs, stays):
    data = fixture("flow.json")
    data["candidates"] = [
        {"version": f"1.5.0rc{n}", "state": state, "at": f"2026-01-15T0{n}:00:00Z", "holds": []}
        for n, state in enumerate(trains, start=1)
    ]
    flow = document(data)
    assert flow is not None
    runs = [MacNow(name=f"Mac {n}", version=version, channel="dev") for n, version in enumerate(macs)]
    everybody = MacNow(name="Old", version="1.4.2", channel="stable")
    assert _truth.stay(flow, [*runs, everybody]) == stays
