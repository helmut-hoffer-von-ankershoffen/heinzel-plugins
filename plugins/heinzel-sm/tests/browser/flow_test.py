"""The Flow tab in the real app and a real browser: mouse, keyboard, a phone, and a reader who wants no motion.

Run with `make acceptance NAME=heinzel-sm`: hz and this plugin's wheel are installed, sm is a fake with made-up answers.
"""

import json
import os
import re
import select
import subprocess
import sys
import time

import pytest
from playwright.sync_api import Error, Page, expect, sync_playwright
from sm_fakes import ANSWERS, FAKE_SM, FIXTURES

pytestmark = [pytest.mark.e2e, pytest.mark.timeout(300)]
START = 60
# Counts what moves and what wakes, before the page's own code runs. The flow's clock is the only interval of 250 ms.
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


@pytest.fixture(scope="module")
def address(tmp_path_factory):
    root = tmp_path_factory.mktemp("hz")
    sm = root / "sm"
    answers = json.dumps({" ".join(key): value for key, value in ANSWERS.items()})
    sm.write_text(FAKE_SM.format(python=sys.executable, answers=answers, fixtures=str(FIXTURES)))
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
def open_flow(browser, address):
    """Open the Flow tab in a window of its own; at the end nothing may have gone wrong in it."""
    opened, wrong = [], []

    def start(width=1440, height=900, **options) -> Page:
        context = browser.new_context(viewport={"width": width, "height": height}, **options)
        opened.append(context)
        page = context.new_page()
        page.on("pageerror", lambda error: wrong.append(str(error)))
        page.add_init_script(WATCH)
        page.goto(address.replace("/#", "/plugins/sm/flow#"))
        expect(page.locator("#splash")).to_be_hidden(timeout=30_000)
        expect(page.locator("[data-flow-picture]")).to_be_visible(timeout=30_000)
        return page

    yield start
    for context in opened:
        context.close()
    assert not wrong


def until(page, condition):
    """Wait for a condition; hz's content policy forbids Playwright's own waiting for one."""
    for _ in range(100):
        if page.evaluate(condition):
            return
        page.wait_for_timeout(50)
    pytest.fail(f"never came true: {condition}")


def stop(page):
    return page.evaluate("document.activeElement.dataset.stop || null")


def test_a_click_on_a_change_opens_its_story_and_close_gives_the_focus_back(open_flow):
    page = open_flow()
    mark = page.locator("[data-stop^='i:']").first
    key = mark.get_attribute("data-stop")
    mark.click()
    panel = page.get_by_role("dialog")
    expect(panel).to_have_attribute("data-flow-panel", "item")
    expect(panel.get_by_role("heading")).to_be_focused()
    expect(panel).to_contain_text(re.compile(r"\w\.$|\. "))  # a story in sentences
    panel.get_by_role("button", name="Close").click()
    expect(panel).to_have_count(0)
    assert stop(page) == key


def test_the_sentence_opens_what_it_counts(open_flow):
    page = open_flow()
    page.get_by_role("status").get_by_role("button").first.click()
    expect(page.get_by_role("dialog")).to_have_attribute("data-flow-panel", "list")


def test_arrows_walk_the_line_enter_opens_and_escape_closes(open_flow):
    page = open_flow()
    page.locator("[data-stop='s:asked']").focus()
    walk = []
    for key in ("ArrowRight", "ArrowRight", "ArrowLeft", "End", "Home", "ArrowDown"):
        page.keyboard.press(key)
        walk.append(stop(page))
    assert walk[:5] == ["s:building", "s:review", "s:building", "s:released", "s:asked"]
    assert walk[5].startswith("i:")  # into the station, to its first change
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog")).to_have_attribute("data-flow-panel", "item")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert stop(page) == walk[5]


def test_on_a_phone_the_story_is_a_sheet_that_keeps_the_focus(open_flow):
    page = open_flow(390, 844, has_touch=True, is_mobile=True)
    assert page.locator("[data-flow-picture]").get_attribute("data-flow-picture") == "down"
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    mark = page.locator("[data-stop^='i:']").first
    size = mark.bounding_box()
    assert size is not None
    assert min(size["width"], size["height"]) >= 44  # a finger wide
    mark.tap()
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


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
def test_the_past_plays_without_motion_for_those_who_want_none(open_flow, motion):
    page = open_flow(reduced_motion=motion)
    page.get_by_role("button", name=re.compile("^Speed: 60")).click()
    page.get_by_role("button", name="Play the past hours").click()
    expect(page.get_by_text("Then:")).to_be_visible()
    page.wait_for_timeout(3_000)
    moved = page.evaluate("globalThis.moved")
    assert (moved == 0) == (motion == "reduce")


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
