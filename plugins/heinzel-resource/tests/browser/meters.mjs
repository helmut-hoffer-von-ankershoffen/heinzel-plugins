import assert from "node:assert/strict";
import {createRequire} from "node:module";
const require = createRequire(new URL("../../web/package.json", import.meta.url));
const {chromium} = require("playwright-core");
const [url] = process.argv.slice(2);
const browser = await chromium.launch().catch(() => chromium.launch({channel:"chrome"}));
try {
  const page = await browser.newPage({viewport:{width:1280,height:900}});
  await page.addInitScript(() => localStorage.setItem("hz.onboarding", JSON.stringify({step:"you", visited:[], closed:true})));
  // Core 0.9.59 holds setup open until the profile is answered: meters_test.py starts a known person.
  const profile = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/org/show" && r.ok());
  await page.goto(url);
  await page.locator("#splash").waitFor({state:"hidden"});
  assert.equal((await (await profile).json()).complete, true, "the backend must start as a known person");
  await page.waitForFunction(() => !document.getElementById("root")?.hasAttribute("inert"));
  // Not scoped to the footer: when the meter doesn't fit, "More status items" shows it in a popover outside it.
  const control = page.locator('[data-footer-content="resource:machine"] button').first();
  for (const width of [1280,360,390]) {
    // Clear hover previews before relocating the footer under the pointer.
    await page.mouse.move(0, 0);
    await page.setViewportSize({width,height:900});
    await page.evaluate(async () => {await document.fonts.ready; await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));});
    const more = page.getByRole("button",{name:"More status items",exact:true});
    // Splash completion does not mean asynchronous status loading and footer measurement have finished.
    // Only this item's overflow placement justifies opening More; an absent item is not overflow.
    await page.waitForFunction(() => {
      const visible = (node) => node && node.getBoundingClientRect().width > 0 && getComputedStyle(node).visibility === "visible";
      const control = document.querySelector('[data-footer-content="resource:machine"] button');
      const overflow = document.querySelector('[data-footer-part="resource:machine"][data-footer-hidden="overflow"]');
      return visible(control) || (overflow && visible(document.querySelector('button[aria-label="More status items"]')));
    });
    if (!await control.isVisible()) {
      await more.click();
      // Opening More relocates status triggers. Move away from any incidental preview.
      await page.mouse.move(0, 0);
    }
    await control.waitFor({state:"visible"});
    assert.match(await control.getAttribute("aria-label"), /CPU.*Memory.*Load/);
    assert.equal(await control.locator('span[aria-hidden] > span').count(),4);
    await control.click();
    const detail = page.getByRole("region",{name:/^Computer resources/});
    await detail.waitFor();
    assert.match(await detail.innerText(),/Host:.*CPU:.*Memory:.*Disk free:.*Load \(1 min\):/s);
    const box = await detail.boundingBox();
    assert.ok(box && box.x >= 0 && box.x + box.width <= width + 1);
    // The click leaves the pointer on the meter, whose hover preview would hold the pane open after Escape.
    await page.mouse.move(0, 0);
    await page.keyboard.press("Escape");
    await detail.waitFor({state:"hidden"});
    const popup = page.getByRole("region",{name:"More status items",exact:true});
    if (await popup.isVisible()) {
      await page.keyboard.press("Escape");
      await popup.waitFor({state:"hidden"});
    }
  }
} finally {await browser.close();}
