"""The release measures: sm's numbers in words, gaps with their reason, one definition per page. Fictional answers."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from heinzel import GraphicWidget
from sm_fakes import FIXTURES, FakeRun
from view_harness import TREE_HELPERS, VIEW, run_view_script

import heinzel_sm
from heinzel_sm import SmService, _trains, render
from heinzel_sm._facts import Reading
from heinzel_sm._measures import COMMAND, build, shown
from heinzel_sm._models import Page, Problem, Releases, SmSettings
from heinzel_sm._present import releases_page, releases_widget
from heinzel_sm._sm import Answer, SmClient, allowed

pytestmark = pytest.mark.unit
NOW = datetime(2026, 1, 15, 10, 5, tzinfo=UTC)
DATA = json.loads((FIXTURES / "releases.json").read_text())


def measures(data=DATA, problem=None, now=NOW):
    return build(Reading("Release measures", COMMAND, Answer(data, problem, NOW), now, 75))


def measure(value, key):
    return next(m for m in (*value.results, *value.levers) if m.key == key)


def changed(key, **values):
    """The fixture with one result changed."""
    data = json.loads(json.dumps(DATA))
    next(m for m in data["results"] if m["key"] == key).update(values)
    return data


@pytest.mark.parametrize(
    ("value", "unit", "text"),
    [
        (0.1, "min", "0.1 min"),
        (7.4, "min", "7.4 min"),
        (120.4, "min", "2 h"),
        (5.8, "h", "5 h 48 min"),
        (56.7, "%", "56.7 %"),
        (0.86, "per working hour", "0.86 per hour"),
        (1740.0, "ms", "1.74 s"),
        (19.0, "P0 or P1", "19"),
        (24.5, "days", "24.5 d"),
        (0.0, "tests", "0"),
    ],
)
def test_a_value_is_told_in_words(value, unit, text):
    assert shown(value, unit) == text


def test_a_result_names_its_target_and_whether_it_is_met():
    value = measures()
    lead, stable, bugs = (measure(value, key) for key in ("lead_time_dev", "lead_time_stable", "bugs_on_stable"))
    assert (lead.text, lead.target, lead.status, lead.tone) == ("24 min", "at most 15 min", "missed", "warn")
    assert (lead.slowest, lead.window, lead.trend_text) == (
        "slowest tenth 58 min",
        "24 h, n 18",
        "better than in the 7 days before",
    )
    assert (stable.target, stable.status, stable.tone, stable.next_step) == ("at most 2 d", "met", "ok", "")
    assert bugs.target == "0"
    assert measure(value, "builds_per_hour").target == "at least 4 per hour"
    assert value.verdict.sentence == "1 of 5 targets met, 1 not measured yet."
    assert all(m.definition for m in (*value.results, *value.levers))


def test_a_gap_is_no_data_with_its_reason_and_never_a_zero():
    value = measures()
    fix = measure(value, "stable_fix_hours")
    assert (fix.text, fix.known, fix.status) == ("no data", False, "not measured")
    assert fix.note == "no release has fixed one in the last 14 days"
    days = {d.day.day: d for d in measure(value, "lead_time_dev").days}
    assert (days[9].value, days[9].text) == (None, "9 Jan: no data")
    assert days[15].text == "15 Jan: 24 min (n 6)"
    assert measure(value, "builds_per_hour").days[3].text == "9 Jan: 0 per hour"  # nothing was built: that is a zero


def test_a_target_missed_while_a_case_is_open_is_missed_without_a_value():
    fix = measure(measures(changed("stable_fix_hours", met=False, next_step="release the fix")), "stable_fix_hours")
    assert (fix.text, fix.status, fix.next_step) == ("no data", "missed", "release the fix")


def test_one_extreme_day_does_not_flatten_the_others():
    lead = measure(measures(), "lead_time_dev")
    assert lead.top == pytest.approx(96 * 1.25)
    assert lead.top_text == "2 h"
    assert measure(measures(), "first_try").top == 90  # the target is always inside the chart


def test_a_case_says_its_own_unit_and_the_figures_that_got_worse():
    value = measures()
    assert measure(value, "runner_wait").cases[0].value == "36 %"
    assert measure(value, "open_bugs").cases[0].value == "6.2 d"
    hz = measure(value, "hz_performance")
    assert (hz.status, hz.tone) == ("worse than the last release", "warn")
    assert hz.cases[0].detail.startswith("worse than 1.4.2: command start · ")
    many = [{"id": f"#{i}", "url": "javascript:alert(1)"} for i in range(40)]
    lead = measure(measures(changed("lead_time_dev", cases=many)), "lead_time_dev")
    assert (len(lead.cases), lead.more_cases, lead.cases[0].href) == (12, 28, None)


def test_a_stale_or_incomplete_reading_says_so():
    value = measures(now=NOW + timedelta(hours=3))
    assert value.stale
    assert value.verdict.details == ["This reading is stale, 3 h old."]
    partial = measures({**DATA, "unknown": ["GitHub releases: HTTP 502"], "builds_last_hour": None})
    assert (partial.verdict.tone, partial.verdict.details) == ("warn", ["Not read: GitHub releases: HTTP 502"])
    assert partial.builds_text == "unknown"


def test_a_channel_that_could_not_be_read_is_unknown_not_empty():
    value = measures(
        {**DATA, "channels": [{"name": "Dev", "note": "could not be read"}, {"name": "Beta", "note": "no"}]}
    )
    assert [(c.name, c.version) for c in value.channels] == [("Dev", "unknown"), ("Beta", "")]
    empty = {"name": "Beta", "note": "no release candidate under a plain number yet"}
    assert measures({**DATA, "channels": [empty]}).channels[0].note == "The first Beta has not been published yet."
    assert [row.value for row in releases_widget(Releases(measures=value)).rows[:2]] == ["unknown", "none yet"]


def test_broken_rows_are_dropped_without_an_error():
    value = measures({"results": [None, {"key": "x", "days": [{"date": "?"}, 3], "trend": "sideways"}], "marks": [{}]})
    assert [(m.text, m.trend, m.days) for m in value.results] == [("no data", "unknown", [])]
    assert (value.marks, value.verdict.sentence) == ([], "No result with a target yet.")


# Tokens


def test_tokens_are_approximate_and_name_what_is_estimated():
    tokens = measures().tokens
    assert tokens is not None
    bead, build = tokens.headline
    assert (bead.text, bead.status, bead.trend_text, bead.next_step) == (
        "1.4 M",
        "approximate",
        "better than in the 7 days before",
        "",
    )
    assert build.next_step == "let sm do what the coordinator still does by hand"  # only when it gets worse
    rows = {v.version: v for v in tokens.versions}
    assert next(iter(rows)) == "1.5.0-dev.12"
    assert (rows["1.5.0-dev.12"].cutting, rows["1.5.0-dev.12"].contents) == ("0.4 M", "1.8 M")
    assert (rows["1.5.0-dev.11"].contents, rows["1.5.0-dev.11"].changes) == ("at least 3.1 M", "2 changes, 1 known")
    assert (rows["1.5.0-dev.10"].contents, rows["1.5.0-dev.10"].changes) == ("not known", "1 change")
    assert rows["1.4.3"].kind == "release candidate"
    assert (rows["1.5.0-dev.8"].contents, rows["1.5.0-dev.8"].changes) == ("0 M", "no change")
    assert tokens.split == "148 M in 7 days: building 61 %, reviewing 22 %, coordinating 14 %, other 3 %"
    assert tokens.issues[0].detail == "size m · closed · building 4.2 M · reviewing 1.9 M"
    assert all(m.definition for m in (*tokens.headline, *tokens.measures))


def test_a_change_of_the_process_divides_the_versions_and_says_what_cutting_cost():
    versions = measures().tokens.versions
    assert [v.version for v in versions if v.since] == ["1.5.0-dev.10"]  # the newest version before the change
    assert versions[2].since == (
        "15 Jan 09:20: the cut runs on GitHub alone. Cutting, median: 0.55 M since then (2 so far), "
        "0.75 M in the 7 days before (8). Too few to judge"
    )
    enough = json.loads(json.dumps(DATA))
    enough["marks"] = [{"date": "2026-01-14", "text": "x", "at": "2026-01-14T12:00:00Z"}]
    said = next(v.since for v in measures(enough).tokens.versions if v.since)
    assert "(5 so far)" in said
    assert "Too few" not in said
    for at in ("", "2025-01-01T00:00:00Z"):  # a day without a time, or before every version
        enough["marks"][0]["at"] = at
        assert not any(v.since for v in measures(enough).tokens.versions)


def test_no_trend_word_without_enough_days():
    assert measure(measures(), "runner_wait").trend_text == ""


def test_no_token_part_with_an_older_sm_and_a_reason_without_records():
    older = {key: value for key, value in DATA.items() if key != "tokens"}
    assert measures(older).tokens is None
    without = measures({**DATA, "tokens": {"gap": "no folder with usage records is set"}}).tokens
    assert (without.gap, without.headline, without.versions) == ("no folder with usage records is set", [], [])


# The card, the page and the terminal


def test_the_card_shows_builds_channels_and_lead_time():
    card = releases_widget(Releases(active=True, version="1.4.3", phase="candidate CI", measures=measures()))
    assert isinstance(card, GraphicWidget)
    assert (card.value, card.caption, card.detail) == ("3 of 4", "builds in the last hour", "v1.4.3: candidate CI")
    assert [(row.label, row.value, row.detail) for row in card.rows] == [
        ("Dev", "1.5.0-dev.12", "19 min"),
        ("Beta", "1.4.3", "15 h"),
        ("Stable", "1.4.2", "1 d"),
        ("From in to Dev", "24 min", "target 15 min"),
    ]


def test_the_card_puts_a_blocker_first_and_dates_old_numbers():
    value = Releases(
        blockers=["Lint failed"],
        active=True,
        version="1.4.3",
        unproven="1.4.4",
        measures=measures(now=NOW + timedelta(hours=3)),
    )
    card = releases_widget(value)
    assert (card.tone, card.detail) == ("bad", "Lint failed · running v1.4.4 without a health proof")
    assert card.caption.startswith("builds in the last hour, as of ")


def test_the_card_keeps_its_older_form_without_measures():
    old = releases_widget(Releases(published="1.4.2", accepted="1.4.2", live="1.4.2"))
    failed = measures(None, Problem(kind="timeout", message="sm gave no answer."))
    assert failed.verdict.sentence == "sm gave no answer."
    same = releases_widget(Releases(published="1.4.2", accepted="1.4.2", live="1.4.2", measures=failed))
    assert old == same


@pytest.fixture
def service(fake_sm, monkeypatch):
    monkeypatch.setattr(heinzel_sm, "now", lambda: NOW)
    made = SmService(SmSettings(executable=str(fake_sm), read_from="sm"))
    made.client = SmClient(made.settings, run=FakeRun(), background=False)
    return made


def test_the_page_has_one_definition_of_each_number(service):
    assert allowed(("status", "--releases"))
    service._flow_read = lambda: None
    page = heinzel_sm.releases_page(service).more
    assert page.measures is not None
    assert (page.tiles, page.summary) == ([], None)
    assert "sm status --releases" in page.commands
    service.client._run.overrides[("status", "--releases")] = (2, "", "No such option: --releases")
    service.client._answers.clear()
    older = heinzel_sm.releases_page(service).more
    assert older.measures is None
    assert older.tiles


def test_the_terminal_lists_every_measure():
    page = releases_page(Releases(measures=measures()))
    table = render(page)
    labels = list(table.columns[0].cells)
    assert {
        "From getting in to a test version",
        "Tests that fail now and then without a fault",
        "Beta",
        "[bold]What moves them[/bold]",
    } <= set(labels)


# The view


def drawn(tmp_path, page: Page) -> dict:
    """The tab with every part behind a fold opened in turn, as its address would open it."""
    data = _trains.build(Releases(measures=page.measures), page, [], None, NOW).model_dump_json()
    source = (
        TREE_HELPERS
        + f"""
import createView from {json.dumps(VIEW.as_uri())};
let hooks = 0, part = "";
const React = {{createElement: element, Fragment: "fragment", useMemo: (make) => make(),
  useState: (v) => [typeof v === "function" ? v() : v, () => hooks++],
  useRef: () => ({{current: null}}), useEffect: () => {{}}, useLayoutEffect: () => {{}}}};
const sdk = {{abi: 1, React, PaneTitle: "title", router: {{
  useLocation: () => ({{pathname: "/plugins/sm/releases", search: `?part=${{part}}`}}),
  useNavigate: () => () => {{}}, Navigate: "navigate"}}}};
const expand = (node) => {{
  if (Array.isArray(node)) return node.map(expand);
  if (!node || typeof node !== "object") return node;
  if (typeof node.type === "function") return expand(node.type({{...node.props, children: node.children}}));
  return {{...node, children: node.children.flat(9).map(expand)}};
}};
const view = createView(sdk), data = {data};
const tree = element("all", {{}}, ["targets", "time", "levers", "tokens"].map((name) => {{
  part = name;
  return expand(element(view, {{data, loading: false}}));
}}));
const text = (node) => typeof node === "object" && node ? (node.children || []).map(text).join("") : node ?? "";
const say = (test) => all(tree, test);
console.log(JSON.stringify({{
  text: text(tree),
  tiles: say((n) => n.type === "h4").map(text),
  gaps: say((n) => n.props["data-gap"]).length,
  sliders: say((n) => n.props.role === "slider").map((n) => n.props["aria-valuetext"]),
  targets: say((n) => n.props["data-target"]).length,
  cut: say((n) => n.props.style?.clipPath).length,
  bar: say((n) => n.props.role === "img").map((n) => n.props["aria-label"]),
}}));
"""
    )
    return json.loads(run_view_script(tmp_path, source))


def test_the_page_draws_channels_tiles_one_bar_and_the_levers(tmp_path):
    seen = drawn(tmp_path, releases_page(Releases(measures=measures())))
    assert len([name for name in seen["tiles"] if "oken" not in name and "Coordination" not in name]) >= 13
    assert seen["tiles"][0] == "From getting in to a test version"
    assert seen["bar"] == [
        ", ".join(f"{part['name']} {shown(part['minutes'], 'min')} (n {part['n']})" for part in DATA["time_parts"])
    ]
    assert seen["sliders"][0] == "15 Jan: 24 min (n 6). Changed: the cut runs on GitHub alone"
    assert len(seen["sliders"]) == 22  # two measures have no day with data: they draw no empty chart
    assert seen["gaps"] > 0
    assert seen["cut"] == 1
    for word in (
        "Furthest away: ",
        "1.5.0-dev.12",
        "Target at most 15 min · better than in the 7 days before",
        "not measured",
    ):
        assert word in seen["text"]


def test_the_token_part_shows_two_numbers_the_versions_and_folds_the_rest(tmp_path):
    seen = drawn(tmp_path, releases_page(Releases(measures=measures())))
    for word in ("Tokens per version", "1.5.0-dev.12", "at least 3.1 M", "2 older versions", "More measures (9)"):
        assert word in seen["text"]
    gone = drawn(tmp_path, releases_page(Releases(measures=measures({**DATA, "tokens": {"gap": "no records"}}))))
    assert "No data: no records." in gone["text"]
    assert "Tokens per version" not in gone["text"]


def test_the_page_without_an_answer_says_why(tmp_path):
    failed = measures(None, Problem(kind="timeout", message="sm gave no answer.", fix="It is tried again."))
    seen = drawn(tmp_path, releases_page(Releases(measures=failed)))
    assert seen["tiles"] == []
    assert "sm gave no answer." in seen["text"]
    assert "It is tried again." in seen["text"]
