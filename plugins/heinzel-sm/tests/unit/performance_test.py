"""The Performance page: gaps stay gaps, few samples say so, busy samples are never compared. Fictional hosts only."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sm_fakes import FIXTURES, FakeRun
from view_harness import TREE_HELPERS, VIEW, machines_page, run_view_script

import heinzel_sm
from heinzel_sm import SmService, render_performance
from heinzel_sm._models import Problem, SmSettings
from heinzel_sm._performance import build, reading, shown
from heinzel_sm._sm import Answer, SmClient

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)
DATA = json.loads((FIXTURES / "performance.json").read_text())


def page(data=None, problem=None, now=NOW):
    return build(reading(Answer(data, problem, NOW), now, 15))


def metric(value, key="cli_start_ms"):
    return next(m for m in value.metrics if m.key == key)


def chart(value, label="24 h", key="cli_start_ms"):
    return next(r for r in metric(value, key).ranges if r.label == label)


def samples(host, values, *, version="1.4.2", start=NOW - timedelta(hours=10), **more):
    return [
        {
            "time": (start + timedelta(minutes=30 * i)).isoformat(),
            "host": host,
            "hz_version": version,
            "cli_start_ms": v,
        }
        | more
        for i, v in enumerate(values)
    ]


def test_each_host_has_a_line_and_a_host_that_was_off_is_a_gap():
    mini, pro, air = chart(page(DATA)).lines
    assert [line.host for line in (mini, pro, air)] == ["Mini", "Pro", "Air"]
    assert [p.value is None for p in pro.points] == [False] * 4 + [True] + [False] * 4  # three samples are missing
    assert all(p.value for p in mini.points)
    assert (air.samples, air.points) == (0, [])


def test_a_host_says_whether_hz_updates_itself_there_and_an_older_sm_leaves_it_unknown():
    mini, pro, air = (host.updates for host in page(DATA).hosts)
    assert (mini.itself, mini.why, mini.changed) == (False, DATA["hosts"][0]["updates_why"], True)
    assert mini.since == datetime(2026, 1, 15, 7, 12, tzinfo=UTC)
    assert (pro.itself, pro.why, pro.changed) == (True, "", False)
    assert (air.itself, air.why, air.since) == (None, "no sample says so yet", None)
    old = page({**DATA, "hosts": [{"host": "mini", "error": ""}]}).hosts[0].updates
    assert (old.itself, old.why) == (None, "this sm is too old to ask")
    odd = page({**DATA, "hosts": [{"host": "mini", "updates": "yes", "updates_why": "Ask `hz ui\nstatus`."}]})
    assert (odd.hosts[0].updates.itself, odd.hosts[0].updates.why) == (None, "Ask hz ui status.")


def test_the_change_compares_medians_of_two_versions_without_busy_samples():
    value = page(DATA)
    mini, pro, air = metric(value).now
    assert (mini.text, mini.change_percent, mini.tone) == ("1.51 s", 49.5, "warn")
    assert mini.change == "+50 % against 1.4.2"
    assert (pro.change_percent, pro.change) == (None, "no previous version sampled")
    assert (air.value, air.text) == (None, "no current value")
    assert air.note == "no sample yet: not reachable over ssh"
    assert value.verdict.tone == "warn"
    assert "3 figures" not in value.verdict.sentence
    assert value.verdict.sentence == "1 figure is at least 10 % higher than on the previous version."
    assert [(r.version, r.hosts) for r in value.releases] == [("1.4.3rc1", ["Mini"])]


def test_a_faster_version_is_shown_with_a_minus_and_a_small_change_is_noise():
    rows = samples("mini", [100, 100, 100]) + samples(
        "mini", [80, 80, 80], version="1.4.3", start=NOW - timedelta(hours=2)
    )
    assert metric(page({"samples": rows})).now[0].change == "\u221220 % against 1.4.2"
    assert metric(page({"samples": rows})).now[0].tone == "ok"
    assert page({"samples": rows}).verdict.sentence.startswith("No figure is 10 %")
    rows[3:] = samples("mini", [105, 105, 105], version="1.4.3", start=NOW - timedelta(hours=2))
    assert metric(page({"samples": rows})).now[0].tone == "neutral"


def test_a_host_that_updates_days_later_gets_its_own_marker_and_no_change_is_called_unchanged():
    def updated(host, at):
        return samples(host, [100] * 3, start=at - timedelta(hours=3)) + samples(
            host, [100] * 3, version="1.4.3", start=at
        )

    first, late = NOW - timedelta(days=4), NOW - timedelta(hours=2)
    value = page(
        {"samples": updated("mini", first) + updated("pro", first + timedelta(hours=1)) + updated("air", late)}
    )
    assert [(r.version, r.hosts) for r in value.releases] == [("1.4.3", ["Mini", "Pro"]), ("1.4.3", ["Air"])]
    assert metric(value).now[2].change == "unchanged against 1.4.2"


def test_fewer_than_three_samples_are_not_enough_for_a_line_or_a_comparison():
    rows = samples("mini", [100, 100, 100]) + samples(
        "mini", [500, 500], version="1.4.3", start=NOW - timedelta(hours=1)
    )
    now = metric(page({"samples": rows})).now[0]
    assert (now.change_percent, now.change, now.tone) == (None, "not enough data to compare with 1.4.2", "neutral")
    two = page({"samples": samples("mini", [100, 100], start=NOW - timedelta(hours=1))})
    assert (chart(two).lines[0].samples, chart(two).lines[0].points) == (2, [])
    assert two.verdict.sentence == "Not enough data yet to compare two versions."
    zero = samples("mini", [0, 0, 0]) + samples("mini", [1, 1, 1], version="1.4.3", start=NOW - timedelta(hours=2))
    assert "no percentage" in metric(page({"samples": zero})).now[0].change


def test_a_value_sm_could_not_read_is_not_read_never_zero():
    rows = samples("mini", [100, 100, 100], start=NOW - timedelta(hours=1))
    rows[-1] |= {"cli_start_ms": None, "missing": {"cli_start_ms": "hz --version: exit 1"}}
    now = metric(page({"samples": rows})).now[0]
    assert (now.value, now.text, now.note) == (None, "not read", "hz --version: exit 1")
    assert metric(page(DATA), "web_cpu_pct").now[0].text == "0.00 %"  # a measured zero is a zero


def test_long_ranges_draw_medians_and_leave_busy_samples_out():
    busy = chart(page(DATA)).lines[0].points
    assert [p.value for p in busy if p.high_load] == [9000]
    week = chart(page(DATA), "7 d").lines[0].points
    assert max(p.value or 0 for p in week) < 9000
    assert not any(p.high_load for p in week)
    only_busy = samples("mini", [700, 700, 700], start=NOW - timedelta(hours=2), high_load=True)
    assert all(p.high_load for p in chart(page({"samples": only_busy}), "30 d").lines[0].points)


def test_an_old_sample_is_no_current_value():
    old = page({"samples": samples("mini", [100, 100, 100], start=NOW - timedelta(hours=9))})
    assert metric(old).now[0].text == "no current value"
    assert old.hosts[0].note == "last sample Jan 15 02:05 UTC"


def test_an_sm_without_performance_samples_is_said_plainly(fake_sm):
    run = FakeRun({("status", "--performance"): (2, '{"error": "No such option: --performance", "code": 2}', "")})
    client = SmClient(SmSettings(executable=str(fake_sm)), run=run, background=False)
    value = build(reading(client.read("status", "--performance"), NOW, 15))
    assert value.verdict.sentence == "The installed sm does not record performance yet, so there is no trend to show."
    assert value.problem is not None
    assert "uv tool upgrade steuermaschine" in (value.problem.fix or "")
    assert value.metrics == []


def test_no_samples_and_other_problems_say_why():
    assert page({"samples": [], "problem": "the controller mini is off"}).verdict.sentence.endswith("mini is off.")
    assert page({}).verdict.sentence == "No performance samples yet."
    failed = page(problem=Problem(kind="busy", message="sm is busy."))
    assert (failed.verdict.sentence, failed.metrics) == ("sm is busy.", [])
    assert page().verdict.sentence == "No answer from sm."
    assert page(DATA, now=NOW + timedelta(hours=3)).verdict.details[0] == "This reading is stale."


@pytest.mark.parametrize(
    ("value", "unit", "text"),
    [(3340, "ms", "3.34 s"), (2.14, "ms", "2.1 ms"), (112.3, "MB", "112 MB"), (0.654, "%", "0.65 %")],
)
def test_values_carry_their_unit(value, unit, text):
    assert shown(value, unit) == text


def test_the_service_and_the_terminal_show_the_same_page(fake_sm, monkeypatch, tmp_path):
    monkeypatch.setattr(heinzel_sm, "now", lambda: datetime.now(UTC))
    service = SmService(SmSettings(executable=str(fake_sm), read_from="sm", snapshot_dir=str(tmp_path)))
    value = service.performance()
    table = render_performance(value)
    assert table.row_count == len(value.verdict.details) + 3 + 9 * 4
    outdated = page(problem=Problem(kind="outdated", message="x", fix="Update sm."))
    assert render_performance(outdated).row_count == 1


SCRIPT = """
import createView from %(view)s;
%(helpers)s
const React = {createElement: element, Fragment: "fragment", useMemo: (make) => make(),
  useState: (v) => [typeof v === "function" ? v() : v, () => {}],
  useRef: (current) => ({current}),  useEffect: () => {}, useLayoutEffect: () => {}};
const expand = (node) => {
  if (!node || typeof node !== "object") return node;
  if (typeof node.type === "function") return expand(node.type(node.props));
  return {...node, children: (node.children || []).map(expand)};
};
const useLocation = () => ({pathname: "/plugins/sm/machines", search: "?part=performance"});
const sdk = {abi: 1, React, PaneTitle: "h2", router: {useLocation, useNavigate: () => () => {}}};
const text = (node) => {
  if (node === false || node == null) return "";
  return typeof node === "object" ? (node.children || []).map(text).join("") : String(node);
};
const tree = expand(createView(sdk)({data: %(data)s}));
const card = all(tree, (n) => n.props["aria-label"] === "Command start")[0];
console.log(JSON.stringify({text: text(tree), card: card ? text(card) : "",
  moves: card ? all(card, (n) => n.type === "path").map((p) => (p.props.d.match(/M/g) || []).length) : [],
  releases: card ? all(card, (n) => n.props["data-release"]).length : 0,
  spoken: card ? all(card, (n) => n.props.role === "slider").map((n) => n.props["aria-valuetext"]) : []}));
"""


def draw(tmp_path, value):
    data = machines_page(performance=value.model_dump(mode="json"))
    source = SCRIPT % {"view": json.dumps(VIEW.as_uri()), "helpers": TREE_HELPERS, "data": json.dumps(data)}
    return json.loads(run_view_script(tmp_path, source))


def test_the_view_breaks_the_line_marks_the_release_and_speaks_the_values(tmp_path):
    rows = [
        row | {"time": (datetime.fromisoformat(row["time"]) - timedelta(days=d)).isoformat()}
        for d in (4, 0)
        for row in DATA["samples"]
    ]
    seen = draw(tmp_path, page(DATA | {"samples": rows}))
    assert seen["moves"][0] == 2  # two days with samples, nothing drawn between them
    assert seen["releases"] >= 1
    assert "Mini 1.51 s" in seen["spoken"][0]
    assert "not enough data for a line (0 of 3 samples)" in seen["card"]


def test_the_view_says_not_enough_data_and_an_old_sm_plainly(tmp_path):
    few = draw(tmp_path, page({"samples": samples("mini", [100, 100], start=NOW - timedelta(hours=1))}))
    assert "Not enough data in 7 d: a line needs 3 samples of a host." in few["card"]
    assert few["moves"] == []
    old = draw(tmp_path, page(problem=Problem(kind="outdated", message="x", fix="Update sm.")))
    assert "The installed sm does not record performance yet" in old["text"]
    assert "Update sm." in old["text"]
