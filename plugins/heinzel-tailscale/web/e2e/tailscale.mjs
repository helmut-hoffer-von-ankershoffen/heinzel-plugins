// A real backend supplies all control/call/readiness data; only the OS vendor is faked by the Python fixture.
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright-core";
import { openSharing } from "./sharing-panel.mjs";
import { coreAtLeast } from "./core-version.mjs";

const ORIGIN = "https://workstation.tail-example.ts.net";

async function loaded(page) {
  await page.locator("#splash").waitFor({ state: "hidden" });
  await page.waitForFunction(() => !document.querySelector("#root")?.hasAttribute("inert"));
  await page.locator('[data-footer-part="tailscale:sharing"]').waitFor({ state: "attached" });
}

async function sharingStatus(page) {
  return page.evaluate(async () => {
    const response = await fetch("/api/tailscale/status", {
      headers: { Authorization: `Bearer ${sessionStorage.getItem("hz.token")}` },
    });
    if (!response.ok) throw new Error("Authenticated sharing status must succeed.");
    return response.json();
  });
}

const tokenOf = (url) => new URLSearchParams(new URL(url).hash.slice(1)).get("token");

/** Whether this Core makes a link of its own to hand on; an older one shares the page's own. */
async function makesOwnLinks(request, url) {
  const made = await request.post(new URL("/api/_web/link", url).href, {
    headers: { Authorization: `Bearer ${tokenOf(url)}` },
  });
  if (made.ok()) return true;
  assert.ok([404, 405].includes(made.status()), `Core answers ${made.status()} to a request for a link.`);
  return false;
}

async function externalStatus(request, url) {
  const session = tokenOf(url);
  assert.ok(session);
  return request.get(new URL("/api/tailscale/status", url).href, {
    headers: {
      Authorization: `Bearer ${session}`,
      Host: new URL(ORIGIN).host,
      Origin: ORIGIN,
    },
  });
}

async function withinViewport(locator) {
  await locator.page().waitForFunction(
    (element) => {
      const box = element.getBoundingClientRect();
      return box.x >= 0 && box.y >= 0 && box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1;
    },
    await locator.elementHandle(),
  );
}

let input = "";
for await (const chunk of process.stdin) input += chunk;
const { url, shots, core } = JSON.parse(input);
// Core 0.9.33 (links standard) renamed the pane copy; the plugin supports older cores, so assert the exact copy of the core under test.
const linksStandard = coreAtLeast(core, 0, 9, 33);
const masksToken = coreAtLeast(core, 0, 9, 69);
const COPY = linksStandard ? "Copy link" : "Copy URL";
const SHARE_FAILED = linksStandard
  ? "Could not share the link; copy it instead."
  : "Could not share the link. You can copy it instead.";
if (shots) mkdirSync(shots, { recursive: true });
let browser;
try {
  browser = await chromium.launch();
} catch {
  browser = await chromium.launch({ channel: "chrome" });
}
try {
  const context = await browser.newContext({
    viewport: { width: 1280, height: 900 },
    isMobile: true,
    hasTouch: true,
    deviceScaleFactor: 3,
    permissions: ["clipboard-read", "clipboard-write"],
  });
  // Exercise the real native-share failure and clipboard fallback without opening any OS share target.
  await context.addInitScript(() => {
    const calls = [];
    Object.defineProperty(window, "__tailscaleShareCalls", { value: calls });
    Object.defineProperty(navigator, "share", {
      configurable: true,
      value: async (data) => {
        calls.push(data);
        throw new DOMException("Fictional native share target is unavailable", "NotAllowedError");
      },
    });
  });
  const page = await context.newPage();
  const errors = [];
  const failedRequests = [];
  const mutations = { enable: 0, disable: 0, restart: 0 };
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("requestfailed", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/api/")) failedRequests.push({ path, error: request.failure()?.errorText });
  });
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() !== "POST") return;
    if (path === "/api/tailscale/enable") mutations.enable++;
    if (path === "/api/tailscale/disable") mutations.disable++;
    if (path === "/api/restart") mutations.restart++;
  });
  await page.goto(url);
  assert.equal(await page.evaluate(() => window.__tailscaleShareCalls.length), 0);
  await loaded(page);
  const anonymous = await context.request.get(new URL("/api/tailscale/status", url).href);
  assert.equal(anonymous.status(), 401);
  assert.equal((await externalStatus(context.request, url)).status(), 403);
  let panel = await openSharing(page);
  let control = panel.getByRole("switch", { name: "Share over Tailscale", exact: true });
  assert.equal(await control.getAttribute("aria-checked"), "false");
  assert.equal(await panel.getByRole("button", { name: COPY, exact: true }).count(), 0);
  await control.click();
  // The live server applies access policy in-process; no daemon restart or replacement process is needed.
  await page.waitForFunction(
    () => document.querySelector('[role="switch"][aria-checked="true"][aria-busy="false"]'),
    null,
    { timeout: 15_000 },
  );
  assert.equal(await control.getAttribute("aria-busy"), "false");
  assert.equal(mutations.enable, 1);
  assert.equal(mutations.restart, 0);
  const ready = await sharingStatus(page);
  assert.equal(ready.state, "ready");
  assert.equal(ready.target, `http://127.0.0.1:${new URL(url).port}`);
  assert.equal((await externalStatus(context.request, url)).status(), 200);
  assert.equal(await panel.getByRole("button", { name: COPY, exact: true }).count(), 0);
  await panel.getByRole("button", { name: "Share", exact: true }).click();
  await panel.getByRole("alert").filter({ hasText: SHARE_FAILED }).waitFor();
  const shared = await page.evaluate(() => window.__tailscaleShareCalls);
  assert.equal(shared.length, 1);
  assert.deepEqual(Object.keys(shared[0]), ["url"]);
  assert.equal(new URL(shared[0].url).origin, ORIGIN);
  // Whoever gets the link signs in with it, and removing their device must not sign this page out.
  const ownLink = await makesOwnLinks(context.request, url);
  if (ownLink) assert.notEqual(tokenOf(shared[0].url), tokenOf(url), "The shared link hands on this page's own key.");
  else assert.equal(tokenOf(shared[0].url), tokenOf(url));
  const elsewhere = new URL(url);
  elsewhere.hash = new URL(shared[0].url).hash;
  assert.equal((await externalStatus(context.request, elsewhere.href)).status(), 200, "The shared link signs in.");
  await panel.getByRole("button", { name: COPY, exact: true }).click();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  assert.equal(shared[0].url, copied);
  assert.equal(new URL(copied).origin, "https://workstation.tail-example.ts.net");
  // Core 0.9.69 masks the token in the shown link (older cores print it); Copy keeps the whole link either way.
  const shownText = await panel.textContent();
  const masked = shownText.includes("#token=••••••••");
  if (masksToken) assert.ok(masked, "The shown link masks its token.");
  assert.equal(shownText.includes(new URL(copied).hash), !masked);
  const layouts = [];
  let shareAttempts = 1;
  for (const [width, height] of [
    [360, 780],
    [390, 844],
    [430, 932],
    [780, 360],
    [844, 390],
    [932, 430],
  ]) {
    await page.keyboard.press("Escape");
    await page.setViewportSize({ width, height });
    await page.waitForFunction(() => {
      // Phone layouts use a drawer. Older cores and wider viewports keep a collapsed navigation rail.
      const drawer = document.querySelector("dialog.mobile-navigation");
      if (drawer) return !drawer.open;
      const rail = document.querySelector('aside[aria-label="Main"]');
      return rail && rail.getBoundingClientRect().width <= 57;
    });
    panel = await openSharing(page);
    control = panel.getByRole("switch", { name: "Share over Tailscale", exact: true });
    await withinViewport(panel);
    await control.focus();
    assert.equal(await control.evaluate((element) => document.activeElement === element), true);
    await page.keyboard.press("Tab");
    // Core 0.9.33 puts the server's explanation behind a native Details disclosure between the switch and the actions.
    const details = panel.locator("details > summary");
    if (linksStandard && (await details.count())) {
      assert.equal(await details.evaluate((element) => document.activeElement === element), true);
      await page.keyboard.press("Tab");
    }
    const share = panel.getByRole("button", { name: "Share", exact: true });
    assert.equal(await share.evaluate((element) => document.activeElement === element), true);
    await share.press("Enter");
    const attempts = await page.evaluate(() => window.__tailscaleShareCalls);
    assert.equal(attempts.length, ++shareAttempts);
    assert.equal(attempts.at(-1).url, copied);
    const copy = panel.getByRole("button", { name: COPY, exact: true });
    await copy.waitFor({ state: "visible" });
    await page.keyboard.press("Tab");
    assert.equal(await copy.evaluate((element) => document.activeElement === element), true);
    await copy.press("Enter");
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), copied);
    await withinViewport(copy);
    const geometry = await page.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth }));
    assert.equal(geometry.width, width, "The mobile viewport must not silently scale a wider layout.");
    assert.ok(geometry.scroll <= geometry.width, JSON.stringify(geometry));
    if (shots) await page.screenshot({ path: join(shots, `sharing-${width}x${height}.png`) });
    layouts.push({ width, height, keyboard: true, noOverflow: true });
  }
  await control.click();
  await page.waitForFunction(() => !document.querySelector('[role="switch"][aria-checked="true"]'));
  await page.waitForFunction(() => document.querySelector('[role="switch"][aria-busy="false"]'));
  assert.equal(await panel.getByRole("button", { name: COPY, exact: true }).count(), 0);
  const status = await sharingStatus(page);
  assert.equal(status.state, "off");
  assert.equal(status.desired_enabled, false);
  assert.equal((await externalStatus(context.request, url)).status(), 403);
  assert.deepEqual(status.apply_settings, {});
  assert.deepEqual(mutations, { enable: 1, disable: 1, restart: 0 });
  assert.deepEqual(errors, []);
  console.log(
    JSON.stringify({
      mutations,
      copied: new URL(copied).origin,
      layouts,
      errors,
      browser: browser.version(),
    }),
  );
} finally {
  await browser.close();
}
