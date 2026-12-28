"""Flow, Releases and Machines in the real app and a real browser: mouse, keyboard, a phone, a reader without motion.

Run with `make acceptance NAME=heinzel-sm`: hz and this plugin's wheel are installed, sm is a fake with made-up answers.
"""

import json
import os
import re
import runpy
import select
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import pytest
from playwright.sync_api import Error, Page, expect, sync_playwright
from sm_fakes import ANSWERS, FAKE_SM, FIXTURES

pytestmark = [pytest.mark.e2e, pytest.mark.timeout(300)]
START = 60
MADE_UP = runpy.run_path(str(Path(__file__).resolve().parents[2] / "docs" / "flow_fixture.py"))
WATCH = """
globalThis.moved = 0;
const animate = Element.prototype.animate;
Element.prototype.animate = function (...args) { globalThis.moved += 1; return animate.apply(this, args); };
globalThis.clocks = new Set();
const set = globalThis.setInterval, clear = globalThis.clearInterval;
globalThis.setInterval = (run, every, ...rest) => {
  const id = set(run, every, ...rest);
  if (every === 250) globalThis.clocks.add(id);
  return id;
};
globalThis.clearInterval = (id) => { globalThis.clocks.delete(id); clear(id); };
localStorage.setItem("hz.onboarding", JSON.stringify({step: "you", visited: [], closed: true}));
"""


def announced(backend):
    """The address the backend prints once it answers."""
    assert backend.stdout is not None
    said, deadline = [], time.monotonic() + START
    while backend.poll() is None and time.monotonic() < deadline:
        if not select.select([backend.stdout], [], [], 1)[0]:
            continue
        said.append(line := backend.stdout.readline())
        if found := re.search(r"http://127\.0\.0\.1:\d+/[^\s]*#token=[\w-]+", line):
            return found.group()
    return pytest.fail("hz did not say its address: " + "".join(said))


def as_of_now(text):
    """The recorded day moved to today: Releases and Machines leave out a flow that is old."""
    moved = datetime.now(UTC) - datetime.fromisoformat(json.loads(text)["as_of"])
    times = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z"
    return re.sub(times, lambda found: (datetime.fromisoformat(found[0]) + moved).strftime("%Y-%m-%dT%H:%M:%SZ"), text)


@pytest.fixture(scope="module")
def address(tmp_path_factory):
    root = tmp_path_factory.mktemp("hz")
    sm, made_up = root / "sm", root / "made-up"
    shutil.copytree(FIXTURES, made_up)
    for name in ("flow-history-1.json", "flow-history-90.json"):
        (made_up / name).write_text(as_of_now((made_up / name).read_text()))
    (made_up / "flow.json").write_text(json.dumps(MADE_UP["flow"]("busy", datetime.now(UTC))))
    (made_up / "flow-hours-168.json").write_text(json.dumps(MADE_UP["week"]("busy", datetime.now(UTC))))
    answers = json.dumps({" ".join(key): value for key, value in ANSWERS.items()})
    sm.write_text(FAKE_SM.format(python=sys.executable, answers=answers, fixtures=str(made_up)))
    sm.chmod(0o755)
    env = {key: value for key, value in os.environ.items() if key in {"PATH", "LANG", "LC_ALL", "TMPDIR"}}
    folders = ("CONFIG_HOME", "DATA_DIR", "CACHE_DIR", "STATE_DIR", "LOG_DIR")
    env |= {f"HZ_{key}": str(root / key.lower()) for key in folders}
    env |= {"HOME": str(root), "XDG_CONFIG_HOME": str(root / "xdg"), "HZ_SYSTEM_DAEMON__UNIT_DIR": str(root / "units")}
    env |= {"HZ_ORG__HANDLE": "mira", "HZ_ORG__ROLE": "engineer", "HZ_ORG__TIMEZONE": "Europe/Berlin"}  # setup is done
    env |= {"HZ_SYSTEM_CREDENTIAL__BACKEND": "environment", "HZ_PLUGINS_ENABLED": "true"}
    env |= {"HZ_SM__EXECUTABLE": str(sm), "HZ_SM__READ_FROM": "sm", "HZ_SM__SNAPSHOT_DIR": str(root / "snapshots")}
    command = [sys.executable, "-m", "heinzel", "ui", "--no-browser", "--port", "0"]
    with subprocess.Popen(
        command, env=env, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    ) as backend:
        try:
            yield announced(backend)
        finally:
            backend.terminate()
            try:
                backend.wait(timeout=30)
            except subprocess.TimeoutExpired:
                backend.kill()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as run:
        try:
            found = run.chromium.launch()
        except Error:  # GitHub's machines bring Chrome
            found = run.chromium.launch(channel="chrome")
        yield found
        found.close()


@pytest.fixture
def open_tab(browser, address):
    """Open a tab in a window of its own and wait for what it shows; at the end nothing may have gone wrong in it."""
    opened, wrong = [], []

    def start(tab, sign, width=1440, height=900, **options) -> Page:
        context = browser.new_context(viewport={"width": width, "height": height}, **options)
        opened.append(context)
        page = context.new_page()
        page.on("pageerror", lambda error: wrong.append(str(error)))
        page.add_init_script(WATCH)
        page.goto(address.replace("/#", f"/plugins/sm/{tab}#"))
        expect(page.locator("#splash")).to_be_hidden(timeout=30_000)
        expect(page.locator(sign).first).to_be_visible(timeout=30_000)
        return page

    yield start
    for context in opened:
        context.close()
    assert not wrong


@pytest.fixture
def open_flow(open_tab):
    return partial(open_tab, "flow", "[data-flow-picture]")


@pytest.fixture
def open_machines(open_tab):
    return partial(open_tab, "machines", "[data-tile]")


@pytest.fixture
def open_releases(open_tab):
    return partial(open_tab, "releases", "[data-tile]")


def until(page, condition):
    """Wait for a condition; hz's content policy forbids Playwright's own waiting for one."""
    for _ in range(100):
        if page.evaluate(condition):
            return
        page.wait_for_timeout(50)
    pytest.fail(f"never came true: {condition}")


def first_words(page):
    """The sentence every tab begins with."""
    return page.locator("[data-first]").get_by_role("status").inner_text()


def test_a_click_on_a_change_opens_its_way_and_close_gives_the_focus_back(open_flow):
    page = open_flow()
    row = page.locator("[data-part-of-page='work'] li").first.get_by_role("button")
    row.click()
    panel = page.get_by_role("dialog")
    expect(panel).to_have_attribute("data-flow-panel", "item")
    expect(panel.get_by_role("heading").first).to_be_focused()
    expect(panel.locator("ol li")).to_have_count(6)
    expect(panel.locator("[aria-current=step]")).to_have_count(1)
    panel.get_by_role("button", name="Close").click()
    expect(panel).to_have_count(0)
    expect(row).to_be_focused()
    page.keyboard.press("Enter")
    expect(panel).to_have_count(1)
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    expect(row).to_be_focused()


def stop(page):
    return page.evaluate("document.activeElement.dataset.stop || null")


def test_a_click_on_a_change_opens_its_story_and_close_gives_the_focus_back(open_flow):
    page = open_flow()
    mark = page.locator("[data-stop^='i:']").first
    key = mark.get_attribute("data-stop")
    mark.click()
    panel = page.get_by_role("dialog")
    expect(panel).to_have_attribute("data-flow-panel", "item")
    expect(panel.get_by_role("heading").first).to_be_focused()
    expect(panel.locator("ol li")).to_have_count(6)
    panel.get_by_role("button", name="Close").click()
    expect(panel).to_have_count(0)
    assert stop(page) == key


def test_a_train_says_what_is_in_it(open_flow):
    page = open_flow()
    page.locator("[data-stop^='t:']").first.click()
    panel = page.get_by_role("dialog")
    expect(panel).to_have_attribute("data-flow-panel", "train")
    expect(panel).to_contain_text(re.compile(r"It holds \d+ changes?|Nobody noted"))
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)


def test_arrows_walk_the_line_enter_opens_and_escape_closes(open_flow):
    page = open_flow()
    page.locator("[data-stop='s:asked']").focus()
    walk = []
    for key in ("ArrowRight", "ArrowRight", "ArrowLeft", "End", "Home", "ArrowDown"):
        page.keyboard.press(key)
        walk.append(stop(page))
    assert walk[:5] == ["s:building", "s:review", "s:building", "s:candidate", "s:asked"]
    assert walk[5].startswith("i:")  # into the station, to its first change
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog")).to_have_attribute("data-flow-panel", "item")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert stop(page) == walk[5]


def test_each_number_of_the_picture_opens_what_it_counts(open_flow):
    page = open_flow()
    steps = page.locator("[data-step]")
    names = ["asked", "building", "review", "checks", "main", "candidate"]  # none is out for everybody
    assert [step.get_attribute("data-step") for step in steps.all()] == names
    many = steps.nth(3).locator("strong").inner_text()
    steps.nth(3).click(position={"x": 30, "y": 40})  # its number; the marks below it are changes of their own
    panel = page.get_by_role("dialog")
    expect(panel).to_have_attribute("data-flow-panel", "step")
    assert panel.locator(".sm-flow-row").count() == int(many)


def test_one_clock_changes_every_tab_and_stays(open_flow):
    page = open_flow()
    clock, speed = (
        page.get_by_role("radiogroup", name="Over which time"),
        page.get_by_role("region", name="The numbers"),
    )
    expect(clock.get_by_role("radio", name="24 hours")).to_be_checked()
    expect(speed).to_contain_text("last 24 hours")
    day, out = first_words(page), page.locator("[data-step='candidate'] strong").inner_text()
    clock.get_by_role("radio", name="24 hours").focus()
    page.keyboard.press("ArrowRight")  # one switch, the arrow keys go through it
    expect(clock.get_by_role("radio", name="7 days")).to_be_checked()
    expect(speed).to_contain_text("last 7 days")
    week = first_words(page)
    assert week == day  # what is stuck now is stuck for either time; a good day and week have sums of their own
    assert int(page.locator("[data-step='candidate'] strong").inner_text()) > int(out)
    for name in ("Issues", "Pull requests", "Releases", "Machines"):
        page.get_by_role("navigation", name="Steuermaschine").get_by_role("link", name=name, exact=True).click()
        expect(page.get_by_role("radio", name="7 days").first).to_be_checked()
        assert first_words(page) == week
    page.reload()
    expect(page.get_by_role("radio", name="7 days").first).to_be_checked(timeout=30_000)


@pytest.mark.parametrize("window", [(1440, 900), (390, 844)])
def test_the_i_says_where_a_number_comes_from_and_closes_in_three_ways(open_flow, window):
    page = open_flow(*window)
    card = page.locator("[data-measure]").first
    button = card.get_by_role("button", name="About these numbers")
    button.scroll_into_view_if_needed()
    size, note = button.bounding_box(), card.get_by_role("note")
    assert size is not None
    assert min(size["width"], size["height"]) >= 44
    button.focus()
    page.keyboard.press("Enter")
    expect(note).to_be_visible()
    expect(note).to_contain_text("From: ")
    assert 1 <= note.locator("p").count() <= 4
    box = note.bounding_box()
    assert box is not None
    assert box["x"] >= 0
    assert box["x"] + box["width"] <= window[0]
    page.keyboard.press("Escape")
    expect(note).to_have_count(0)
    expect(button).to_be_focused()
    button.click()
    expect(note).to_be_visible()
    button.click()
    expect(note).to_have_count(0)
    button.click()
    page.get_by_role("heading", name="The numbers").click()  # anywhere else
    expect(note).to_have_count(0)


def test_on_a_phone_there_is_one_head_and_everything_is_a_finger_high(open_flow):
    page = open_flow(390, 844, has_touch=True, is_mobile=True)
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    expect(page.locator(".sm-head")).to_be_hidden()
    small = page.evaluate("""[...document.querySelectorAll(".sm-flow button")]
      .filter((node) => node.checkVisibility()).map((node) => [node, node.getBoundingClientRect()])
      .filter(([, box]) => Math.min(box.height, box.width) < 44).map(([node, box]) => node.textContent + box.height)""")
    assert small == []


def test_on_a_phone_the_line_runs_down_and_every_mark_is_a_finger_wide(open_flow):
    page = open_flow(390, 844, has_touch=True, is_mobile=True)
    assert page.locator("[data-flow-picture]").get_attribute("data-flow-picture") == "down"
    mark = page.locator("[data-stop^='i:']").first
    size = mark.bounding_box()
    assert size is not None
    assert min(size["width"], size["height"]) >= 44
    mark.tap()
    expect(page.get_by_role("dialog")).to_have_attribute("aria-modal", "true")


def test_on_a_phone_the_way_of_a_change_is_a_sheet_that_keeps_the_focus(open_flow):
    page = open_flow(390, 844, has_touch=True, is_mobile=True)
    page.locator("[data-part-of-page='work'] li").first.get_by_role("button").tap()
    sheet = page.get_by_role("dialog")
    expect(sheet).to_have_attribute("aria-modal", "true")
    until(page, "document.getAnimations().every((one) => one.playState !== 'running')")
    box = sheet.bounding_box()
    assert box is not None
    assert (round(box["x"]), round(box["width"])) == (0, 390)
    assert round(box["y"] + box["height"]) == 844
    for _ in range(12):
        page.keyboard.press("Tab")
        assert page.evaluate("Boolean(document.activeElement.closest('[role=dialog]'))")
    page.keyboard.press("Escape")
    expect(sheet).to_have_count(0)


def test_the_page_has_one_switch_for_the_time_and_one_play(open_flow):
    page = open_flow()
    expect(page.get_by_role("radio", name="7 days")).to_have_count(1)
    expect(page.get_by_role("button", name=re.compile("Play"))).to_have_count(1)


@pytest.mark.parametrize("window", [(1440, 900), (390, 844)])
def test_the_picture_comes_right_after_the_first_sentence_and_the_signs_wait_behind_the_i(open_flow, window):
    page = open_flow(*window)
    picture = page.get_by_role("region", name="Every change on its way")
    first, drawn = page.locator("[data-first]").bounding_box(), page.locator("[data-flow-picture]").bounding_box()
    assert first is not None
    assert drawn is not None
    assert drawn["y"] - first["y"] - first["height"] < 180
    expect(picture.get_by_role("note")).to_have_count(0)
    picture.get_by_role("button", name="About these numbers").click()
    expect(picture.get_by_role("note")).to_be_visible()
    lists = [part.get_attribute("data-part-of-page") for part in page.locator("[data-part-of-page]").all()]
    assert lists == ["asked", "new", "finished", "work"]


@pytest.mark.parametrize(("window", "along"), [((1440, 900), "x"), ((390, 844), "y")])
def test_while_hz_fails_its_tests_a_barrier_stands_in_the_picture_and_the_signs_have_words(open_flow, window, along):
    page = open_flow(*window)
    expect(page.locator("[data-first]")).to_contain_text("When it is mended is not known yet.")
    tests, barrier, comes = (
        page.locator(sign).bounding_box() for sign in ("[data-step='checks']", "[data-gate]", "[data-step='main']")
    )
    assert tests is not None
    assert barrier is not None
    assert comes is not None
    middle = barrier[along] + barrier["width" if along == "x" else "height"] / 2
    assert tests[along] < middle
    assert abs(middle - comes[along]) < 6  # where the way into the next test version begins
    expect(page.locator("[data-step='checks']")).to_contain_text("still: nothing gets in")
    signs = page.locator("[data-signs]")
    expect(signs).to_contain_text("something new")
    assert signs.locator("svg").count() >= 3


def test_what_you_asked_for_opens_the_whole_list(open_flow):
    page = open_flow()
    wishes = page.locator("[data-part-of-page='asked']")
    assert wishes.locator("li").count() == 4
    wishes.get_by_role("button", name=re.compile(r"^all \d+")).click()
    panel = page.get_by_role("dialog")
    expect(panel).to_have_attribute("data-flow-panel", "list")
    assert panel.locator(".sm-flow-row").count() > 4


def test_the_bar_of_the_day_can_be_drawn_by_hand_and_ends_at_now(open_flow):
    page = open_flow()
    picture = page.get_by_role("region", name="Every change on its way")
    bar = picture.get_by_role("slider", name="Moment shown")
    now = bar.input_value()
    bar.focus()
    page.keyboard.press("ArrowLeft")
    assert bar.input_value() != now
    before = bar.input_value()
    page.wait_for_timeout(1_000)
    assert bar.input_value() == before  # it plays only when somebody presses play
    page.keyboard.press("End")
    expect(bar).to_have_value(now)
    expect(picture.get_by_role("heading", name="Every change on its way, now")).to_be_visible()


def test_only_what_came_since_the_last_look_is_called_new(open_flow):
    page = open_flow()
    lists = page.locator("[data-part-of-page='new'] li, [data-part-of-page='finished'] li")
    marked = lists.get_by_text("new", exact=True)
    expect(marked).to_have_count(0)  # nobody knows of an earlier look
    whole = lists.count()
    page.add_init_script("localStorage.setItem('heinzel-sm.flow.seen', String(Date.now() - 3 * 3600000))")
    page.reload()
    page.locator("[data-flow-picture]").first.wait_for(timeout=30_000)
    expect(marked.first).to_be_visible()
    assert 0 < marked.count() < whole


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
def test_a_mark_moves_when_its_change_goes_on_and_a_line_says_which(open_flow, motion):
    page = open_flow(reduced_motion=motion)
    picture = page.get_by_role("region", name="Every change on its way")
    where = "[...document.querySelectorAll('[data-key]')].map((node) => node.dataset.key + node.dataset.station).join()"
    page.get_by_role("button", name="Play the past hours").click()
    until(page, "!document.querySelector('.sm-flow').textContent.includes('Nothing has moved yet.')")
    before = page.evaluate(where)
    page.wait_for_timeout(3_000)
    assert page.evaluate(where) != before
    assert (page.evaluate("globalThis.moved") == 0) == (motion == "reduce")
    picture.get_by_role("button", name="To now").click()
    expect(picture.get_by_role("button", name="Play the past hours")).to_be_visible()


def test_nothing_wakes_while_nobody_can_see_the_page(open_flow):
    page = open_flow()
    clocks = "globalThis.clocks.size"
    hide = """(state) => {
      Object.defineProperty(document, "hidden", {configurable: true, get: () => state === "hidden"});
      document.dispatchEvent(new Event("visibilitychange"));
    }"""
    before = page.evaluate(clocks)
    page.get_by_role("button", name="Play the past hours").click()
    until(page, f"{clocks} === {before + 1}")
    page.evaluate(hide, "hidden")
    until(page, f"{clocks} === {before}")
    page.evaluate(hide, "visible")
    until(page, f"{clocks} === {before + 1}")


def test_a_card_has_its_curve_and_opens_what_was_longer_ago(open_flow):
    page = open_flow()
    numbers = page.get_by_role("region", name="The numbers")
    expect(numbers.locator("[data-measure]")).to_have_count(6)
    expect(numbers.get_by_role("radio")).to_have_count(0)  # the one switch of the page is at its top
    curve = numbers.get_by_role("slider").first
    curve.focus()
    last = curve.get_attribute("aria-valuetext")
    assert last.startswith("the last 24 hours: ")
    page.keyboard.press("ArrowLeft")
    assert curve.get_attribute("aria-valuetext") != last
    page.keyboard.press("Escape")
    assert curve.get_attribute("aria-valuetext") == last
    curve.scroll_into_view_if_needed()
    box = curve.bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + 6, box["y"] + box["height"] / 2)
    until(page, "document.querySelector('.sm-flow-curve').getAttribute('aria-valuenow') === '0'")
    numbers.get_by_role("button", name="Open bugs: further back").click()
    panel = page.get_by_role("dialog")
    expect(panel).to_have_attribute("data-flow-panel", "measure")
    expect(panel.get_by_role("heading", name="30 days")).to_be_visible()
    assert panel.get_by_role("slider").count() >= 2
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)


def test_on_a_phone_a_finger_reads_a_curve(open_flow):
    page = open_flow(390, 844, has_touch=True, is_mobile=True)
    numbers = page.get_by_role("region", name="The numbers")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    curve = numbers.get_by_role("slider").first
    curve.scroll_into_view_if_needed()
    box = curve.bounding_box()
    assert box is not None
    assert box["height"] >= 44  # a finger high
    page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    assert int(curve.get_attribute("aria-valuenow")) < int(curve.get_attribute("aria-valuemax"))


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
def test_the_way_of_a_change_plays_its_steps_to_where_it_is_now(open_flow, motion):
    page = open_flow(reduced_motion=motion)
    page.locator("[data-part-of-page='finished'] li").first.get_by_role("button").click()
    way = page.get_by_role("dialog").get_by_role("region", name="The way of this change")
    expect(way.locator("li").last).to_have_attribute("aria-current", "step")
    bar = way.get_by_role("slider", name="Moment shown")
    play = way.get_by_role("button", name="Play it again")
    if motion == "reduce":  # whoever wants no motion draws the bar
        expect(play).to_have_count(0)
        bar.focus()
        page.keyboard.press("Home")
        expect(way.locator("li").first).to_have_attribute("aria-current", "step")
        return
    play.click()
    expect(way.locator("li").first).to_have_attribute("aria-current", "step")
    expect(way.locator("li").last).to_have_attribute("aria-current", "step", timeout=20_000)
    expect(play).to_be_visible()


def test_a_slot_and_a_mac_open_their_story_and_escape_gives_the_focus_back(open_machines):
    page = open_machines()
    expect(page.locator("[data-first]")).to_contain_text("work")
    slot = page.locator("[data-tile='pro/1']")
    slot.click()
    panel = page.get_by_role("dialog")
    expect(panel).to_contain_text("Place 1")
    panel.get_by_role("button", name=re.compile("^Pro")).click()  # from the job to its Mac
    expect(panel).to_have_attribute("data-flow-panel", "mac")
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    assert page.evaluate("document.activeElement.dataset.tile") == "pro/1"


def test_the_parts_below_the_macs_open_and_an_old_address_opens_its_part(open_machines, open_tab):
    page = open_machines()
    jobs = page.locator("#sm-jobs")
    expect(jobs.get_by_text("Active GitHub jobs")).to_have_count(0)  # made only once somebody opens it
    jobs.locator("summary").first.click()
    expect(jobs.get_by_text("Active GitHub jobs")).to_be_visible()
    old = open_tab("performance", "#sm-performance")
    expect(old.locator("#sm-performance")).to_have_attribute("open", "")
    expect(old.locator("#sm-jobs")).not_to_have_attribute("open", "")


def test_on_a_phone_a_job_opens_as_a_sheet(open_machines):
    page = open_machines(390, 844, has_touch=True, is_mobile=True)
    page.locator("[data-tile='pro/1']").tap()
    expect(page.get_by_role("dialog")).to_have_attribute("aria-modal", "true")


def test_releases_open_a_channel_and_walk_the_trains_of_the_day(open_releases):
    page = open_releases()
    expect(page.locator("[data-first]")).to_contain_text("Stable has")
    page.locator("[data-tile='Dev']").click()
    panel = page.get_by_role("dialog")
    expect(panel).to_have_attribute("data-flow-panel", "channel")
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    page.locator("[data-tile='Stable']").click()
    page.locator("[data-tile='Dev']").focus()  # Escape works from the line too, not only inside the story
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    trains = page.locator("[data-train]")
    assert trains.count() > 1
    trains.last.focus()
    page.keyboard.press("ArrowLeft")
    before = trains.nth(trains.count() - 2).get_attribute("data-train")
    assert page.evaluate("document.activeElement.dataset.train") == before
    page.keyboard.press("Enter")
    expect(panel).to_have_attribute("data-flow-panel", "train")
    expect(panel).to_contain_text(str(before))  # its number stands small over its time


def test_a_pull_request_opens_the_story_of_its_change_and_the_hours_of_the_day_can_be_walked(open_tab):
    page = open_tab("pull-requests", "[data-tile]")
    expect(page.locator("[data-first]")).to_contain_text("hz does not pass its own tests")
    page.locator("[data-tile]").filter(has_text="Core #2041").click()
    panel = page.get_by_role("dialog")
    expect(panel).to_have_attribute("data-flow-panel", "pull")
    expect(panel).to_contain_text("It goes on when the program passes its tests again.")
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    hours = page.locator("[data-hour]")
    hours.last.focus()
    page.keyboard.press("ArrowLeft")
    before = hours.nth(hours.count() - 2).get_attribute("data-hour")
    assert page.evaluate("document.activeElement.dataset.hour") == before
    page.keyboard.press("Enter")
    expect(panel).to_have_attribute("data-flow-panel", "merged")


@pytest.mark.parametrize("tab", ["pull-requests", "releases", "machines"])
def test_on_a_phone_every_fold_and_tile_is_a_finger_high(open_tab, tab):
    page = open_tab(tab, "[data-tile]", 390, 844, has_touch=True, is_mobile=True)
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    for fold in page.locator(".sm-flow-fold > summary").all():
        fold.click()
    small = page.evaluate("""["summary", "[data-tile]", "[data-train]", "[data-hour]"]
      .flatMap((name) => [...document.querySelectorAll(`.sm-flow ${name}`)])
      .filter((node) => node.checkVisibility() && node.getBoundingClientRect().height < 44)
      .map((node) => `${node.textContent} ${node.getBoundingClientRect().height}`)""")
    assert small == []
