import assert from "node:assert/strict";
import test from "node:test";
import { chromium } from "playwright-core";
import { openSharing } from "./sharing-panel.mjs";

test("the sharing trigger can move into More after Playwright starts its click", async () => {
  const browser = await chromium.launch().catch(() => chromium.launch({ channel: "chrome" }));
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(4000);
    await page.setContent(`
      <div id="anchor" data-footer-part="tailscale:sharing">
        <span id="host" data-footer-content="tailscale:sharing">
          <button onclick="document.querySelector('#panel').hidden=false">Sharing</button>
        </span>
      </div>
      <button id="more" hidden aria-expanded="false" aria-label="More status items"
        onclick="this.setAttribute('aria-expanded','true'); document.querySelector('#popup').append(host)">More</button>
      <div id="popup"></div>
      <section id="panel" hidden aria-label="Tailscale">Sharing details</section>
    `);
    const trigger = page.getByRole("button", { name: "Sharing", exact: true });
    // Playwright runs this after the helper chose the inline trigger but before dispatching its physical click.
    await page.addLocatorHandler(trigger, () => page.evaluate(() => {
      const anchor = document.querySelector("#anchor");
      anchor.dataset.footerHidden = "overflow";
      anchor.hidden = true;
      document.querySelector("#more").hidden = false;
    }), { times: 1, noWaitAfter: true });
    const panel = await openSharing(page);
    assert.equal(await panel.innerText(), "Sharing details");
    assert.equal(await page.locator("#more").getAttribute("aria-expanded"), "true");
  } finally {
    await browser.close();
  }
});
