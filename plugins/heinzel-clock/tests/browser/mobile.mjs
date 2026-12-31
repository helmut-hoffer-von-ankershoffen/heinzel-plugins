// Mounted Chromium phone emulation; this does not claim physical iPhone coverage.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(new URL("../../web/package.json", import.meta.url));
const { chromium } = require("playwright-core");
import { navigationEntry, topBarAction } from "../../../../src/heinzel_plugin_tools/browser/navigation.mjs";
import { openAppWithSetupClosed } from "./app-ready.mjs";

const [url] = process.argv.slice(2);
assert.ok(url);
const browser = await chromium.launch().catch(() => chromium.launch({ channel: "chrome" }));
const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
await page.addInitScript(() =>
  localStorage.setItem("hz.onboarding", JSON.stringify({ step: "you", visited: [], closed: true })),
);
await page.clock.install({ time: new Date("2026-10-26T17:00:00Z") });
try {
  await openAppWithSetupClosed(page, url);
  await (await navigationEntry(page, /^World clock(?: \(\d+\))?$/)).click();
  const panel = page.getByRole("region", { name: "World clock", exact: true });
  await panel.waitFor();
  const pane = page.locator('[data-placement="below"]');
  const scroller = pane.locator("..");
  const geometry = await pane.evaluate((element) => ({
    panelTop: element.getBoundingClientRect().top,
    mainBottom: element.parentElement.querySelector("main").getBoundingClientRect().bottom,
    overflow: getComputedStyle(element.parentElement).overflowY,
    mainInert: element.parentElement.querySelector("main").inert,
    mainHidden: element.parentElement.querySelector("main").getAttribute("aria-hidden"),
  }));
  assert.equal(geometry.overflow, "auto");
  assert.equal(geometry.mainInert, false, "Today remains interactive");
  assert.notEqual(geometry.mainHidden, "true", "Today remains accessible");
  assert.ok(geometry.panelTop >= geometry.mainBottom - 1, "clock should follow Today content");
  // hz brings the opened clock into view by itself, smoothly. A position set meanwhile does not hold: the browser adds
  // what that scroll covered since the last frame, on a slow machine up to the very end, and the finger has nothing
  // left to scroll. So let the clock arrive, then touch it: hz scrolls no more.
  await page.waitForFunction(() => {
    const pane = document.querySelector('[data-placement="below"]');
    const area = pane.parentElement;
    return Math.abs(area.scrollTop - Math.min(pane.offsetTop, area.scrollHeight - area.clientHeight)) <= 1;
  });
  // What moves the page from here on, for the message of a drag that fails.
  await scroller.evaluate((area) => {
    const start = Date.now();
    globalThis.moves = [];
    const note = (what) => {
      const end = area.scrollHeight - area.clientHeight;
      globalThis.moves.push(`${Date.now() - start}ms ${what} ${Math.round(area.scrollTop)}/${end}`);
    };
    area.addEventListener("scroll", () => note("scroll"), { passive: true });
    for (const name of ["touchstart", "touchmove", "touchend", "touchcancel"])
      document.addEventListener(name, () => note(name), { capture: true, passive: true });
    const today = area.querySelector("main");
    const clock = area.querySelector('[data-placement="below"]');
    const heights = new ResizeObserver(() => note(`Today ${today.offsetHeight} clock ${clock.offsetHeight}`));
    heights.observe(today);
    heights.observe(clock);
  });
  await panel.getByRole("heading", { name: "World clock", exact: true }).tap();
  // Starting a vertical finger drag on the globe must scroll the shared area, rather than being captured by rotation.
  await scroller.evaluate((element) => {
    element.scrollTop = element.scrollHeight - element.clientHeight - 200;
  });
  const dragLayer = panel.locator(".touch-pan-y");
  await dragLayer.waitFor();
  const globe = await dragLayer.boundingBox();
  assert.ok(globe, "interactive globe is present");
  const touch = await page.context().newCDPSession(page);
  const clockTop = () => pane.evaluate((element) => element.getBoundingClientRect().top);
  // A finger drags up: the clock itself has to move up on the screen. scrollTop can't tell, as Today above the clock
  // may change its height meanwhile.
  const dragUp = async (x, y, distance) => {
    const before = await clockTop();
    await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
    await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y: y - distance }] });
    await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    try {
      await page.waitForFunction(
        (before) => document.querySelector('[data-placement="below"]').getBoundingClientRect().top < before,
        before,
        { timeout: 3000 },
      );
      assert.ok((await clockTop()) < before, "the clock went back to where it was");
    } catch (error) {
      const facts = await scroller.evaluate(
        (area, { x, y }) => ({
          scrollTop: area.scrollTop,
          scrollHeight: area.scrollHeight,
          clientHeight: area.clientHeight,
          finger: document.elementFromPoint(x, y)?.outerHTML.slice(0, 120),
          moves: globalThis.moves.slice(-20),
        }),
        { x, y },
      );
      const said = JSON.stringify({ clockTop: { before, after: await clockTop() }, x, y, ...facts });
      throw new Error(`the finger did not move the clock: ${said}`, { cause: error });
    }
  };
  const x = globe.x + globe.width * 0.55;
  await dragUp(x, globe.y + globe.height * 0.7, 120);
  const last = panel.getByText("Los Angeles", { exact: true });
  // A single 120px swipe need not cover the 200px initially remaining. Keep
  // swiping as a person would, while still requiring the globe gesture above
  // to have scrolled the shared page rather than being captured as rotation.
  let box = await last.boundingBox();
  for (let attempt = 0; attempt < 3 && (!box || box.y + box.height > 844); attempt++) {
    await dragUp(x, 700, 250);
    box = await last.boundingBox();
  }
  await touch.detach();
  assert.ok(box && box.y >= 0 && box.y + box.height <= 844, "last location is visible after scrolling");
  // The other workspace panels also follow the page, and switching preserves their contents.
  await page.getByRole("tab", { name: "Chat", exact: true }).click();
  const chat = page.getByRole("complementary", { name: "Chat", exact: true });
  const name = chat.getByLabel("What do you call it?");
  const composer = chat.getByRole("textbox", { name: /^Message / });
  // A newer core first asks what the Heinzel should do; its name is one press further.
  const naming = chat.getByRole("button", { name: "Choose a name and a look first", exact: true });
  await name.or(composer).or(naming).first().waitFor();
  if (await naming.isVisible()) {
    await naming.click();
    await name.waitFor();
  }
  if (await name.isVisible()) {
    await name.fill("Clock test Heinzel");
    await chat.getByRole("button", { name: "Start", exact: true }).click();
  }
  await composer.scrollIntoViewIfNeeded();
  await composer.tap();
  await composer.fill("Draft remains available");
  const back = page.getByRole("button", { name: "Back to the page", exact: true });
  const pageTab = page.locator("[data-chat-alone] .workspace-tabs").getByRole("tab", { name: "Page", exact: true });
  const shared = await pageTab.isVisible();
  if (shared || (await back.isVisible())) {
    // Chat fills the phone above the shared footer. Older cores hide the footer while chat is open.
    const alone = await chat.boundingBox();
    assert.ok(alone && alone.x <= 1 && alone.width >= 389, "chat is as wide as the phone");
    const footer = page.getByRole("contentinfo");
    let chatTop = 0;
    if (shared) {
      assert.equal(await back.isVisible(), false, "Page is the way back in the shared tabs");
      const toolbar = await page.locator(".workspace-topbar").boundingBox();
      const tabs = await page.locator("[data-chat-alone] .workspace-tabs").boundingBox();
      assert.ok(toolbar && toolbar.height > 0 && Math.abs(toolbar.y) <= 1, "the toolbar starts at the top");
      assert.ok(tabs && tabs.height > 0 && Math.abs(tabs.y - toolbar.height) <= 1, "tabs follow the toolbar");
      chatTop = tabs.y + tabs.height;
      assert.ok(await footer.isVisible(), "the shared navigation keeps its footer");
    }
    if (await footer.isVisible()) {
      const bar = await footer.boundingBox();
      assert.ok(bar && bar.height > 0 && Math.abs(bar.y + bar.height - 844) <= 1, "footer reaches the phone bottom");
      assert.ok(
        Math.abs(alone.y - chatTop) <= 1 && Math.abs(alone.y + alone.height - bar.y) <= 1,
        "chat fills the phone above its footer",
      );
    } else {
      assert.ok(alone.y <= 1 && alone.y + alone.height >= 843, "chat is as tall as the phone");
    }
    const leave = shared ? pageTab : back;
    await leave.click();
    await leave.waitFor({ state: "hidden" });
    const today = pane.locator("..").locator("main");
    await today.waitFor();
    const shown = await today.evaluate((main) => {
      const { top, height } = main.getBoundingClientRect();
      const middle = document.elementFromPoint(innerWidth / 2, Math.max(top, 0) + 60);
      return { height, touched: main.contains(middle), inert: !!main.closest("[inert]") };
    });
    assert.ok(shown.height > 0 && shown.touched && !shown.inert, `the page is there again: ${JSON.stringify(shown)}`);
  } else {
    const chatFacts = await pane.evaluate((element) => ({
      top: element.getBoundingClientRect().top,
      mainBottom: element.parentElement.querySelector("main").getBoundingClientRect().bottom,
      mainInert: element.parentElement.querySelector("main").inert,
    }));
    assert.ok(chatFacts.top >= chatFacts.mainBottom - 1, "chat follows the page");
    assert.equal(chatFacts.mainInert, false);
  }
  await (await topBarAction(page, "Open a terminal")).click();
  const terminal = page.getByRole("region", { name: "Terminal", exact: true });
  await terminal.scrollIntoViewIfNeeded();
  const terminalFacts = await pane.evaluate((element) => ({
    top: element.getBoundingClientRect().top,
    mainBottom: element.parentElement.querySelector("main").getBoundingClientRect().bottom,
    mainInert: element.parentElement.querySelector("main").inert,
  }));
  assert.ok(terminalFacts.top >= terminalFacts.mainBottom - 1, "terminal follows the page");
  assert.equal(terminalFacts.mainInert, false);
  await terminal.getByRole("button", { name: "Full screen", exact: true }).click();
  assert.equal(
    await pane.evaluate((element) => getComputedStyle(element).position),
    "absolute",
    "explicit full screen remains an overlay",
  );
  await terminal.getByRole("button", { name: "Leave full screen", exact: true }).click();
  await page.getByRole("tab", { name: "Chat", exact: true }).click();
  await composer.waitFor();
  assert.equal(await composer.inputValue(), "Draft remains available");
} finally {
  await browser.close();
}
