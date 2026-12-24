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
  // Starting a vertical finger drag on the globe must scroll the shared area, rather than being captured by rotation.
  await scroller.evaluate((element) => {
    element.scrollTop = element.scrollHeight - element.clientHeight - 200;
  });
  const dragLayer = panel.locator(".touch-pan-y");
  await dragLayer.waitFor();
  const globe = await dragLayer.boundingBox();
  assert.ok(globe, "interactive globe is present");
  const touch = await page.context().newCDPSession(page);
  const beforeTouch = await scroller.evaluate((element) => element.scrollTop);
  const x = globe.x + globe.width * 0.55;
  const y = globe.y + globe.height * 0.7;
  await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
  await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y: y - 120 }] });
  await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await page.waitForFunction(
    (before) => document.querySelector('[data-placement="below"]').parentElement.scrollTop > before,
    beforeTouch,
    { timeout: 3000 },
  ).catch(async (error) => {
    const now = await scroller.evaluate((e) => ({ top: e.scrollTop, end: e.scrollHeight - e.clientHeight }));
    const above = await page.evaluate(({ x, y }) => document.elementFromPoint(x, y)?.outerHTML.slice(0, 200), { x, y });
    throw new Error(`the finger scrolled nothing: ${JSON.stringify({ beforeTouch, now, globe, x, y, above })}`, { cause: error });
  });
  const afterTouch = await scroller.evaluate((element) => element.scrollTop);
  assert.ok(
    afterTouch > beforeTouch,
    `touch scroll: before=${beforeTouch} after=${afterTouch} globe=${JSON.stringify(globe)} metrics=${JSON.stringify(await scroller.evaluate((e) => [e.scrollHeight, e.clientHeight]))}`,
  );
  const last = panel.getByText("Los Angeles", { exact: true });
  // A single 120px swipe need not cover the 200px initially remaining. Keep
  // swiping as a person would, while still requiring the globe gesture above
  // to have scrolled the shared page rather than being captured as rotation.
  let box = await last.boundingBox();
  for (let attempt = 0; attempt < 3 && (!box || box.y + box.height > 844); attempt++) {
    const beforeSwipe = await scroller.evaluate((element) => element.scrollTop);
    await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y: 700 }] });
    await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y: 450 }] });
    await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await page.waitForFunction(
      (before) => document.querySelector('[data-placement="below"]').parentElement.scrollTop > before,
      beforeSwipe,
      { timeout: 3000 },
    );
    box = await last.boundingBox();
  }
  await touch.detach();
  assert.ok(box && box.y >= 0 && box.y + box.height <= 844, "last location is visible after scrolling");
  // The other workspace panels also follow the page, and switching preserves their contents.
  await page.getByRole("tab", { name: "Chat", exact: true }).click();
  const chat = page.getByRole("complementary", { name: "Chat", exact: true });
  const name = chat.getByLabel("What do you call it?");
  const composer = chat.getByRole("textbox", { name: /^Message / });
  await name.or(composer).waitFor();
  if (await name.isVisible()) {
    await name.fill("Clock test Heinzel");
    await chat.getByRole("button", { name: "Start", exact: true }).click();
  }
  await composer.scrollIntoViewIfNeeded();
  await composer.tap();
  await composer.fill("Draft remains available");
  const chatFacts = await pane.evaluate((element) => ({
    top: element.getBoundingClientRect().top,
    mainBottom: element.parentElement.querySelector("main").getBoundingClientRect().bottom,
    mainInert: element.parentElement.querySelector("main").inert,
  }));
  assert.ok(chatFacts.top >= chatFacts.mainBottom - 1, "chat follows the page");
  assert.equal(chatFacts.mainInert, false);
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
  assert.equal(await composer.inputValue(), "Draft remains available");
} finally {
  await browser.close();
}
