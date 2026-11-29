// Open the mounted app the way Core 0.9.59's own e2e drivers do (web/e2e/chat-ready.mjs): setup closes only once the
// profile's required step is answered, so mobile_test.py starts the backend as a known person, and this waits for
// the profile, the splash and any setup dialog before a driver touches the plugin.

/** Go to `url`, require a complete profile, close setup when it shows, then wait until the app takes input. */
export async function openAppWithSetupClosed(page, url, options = {}) {
  const profileShown = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/api/org/show" && response.ok(),
    { timeout: 30000 },
  );
  await page.goto(url, options);
  await page.locator("#splash").waitFor({ state: "hidden", timeout: 30000 });
  const { complete, missing } = await (await profileShown).json();
  if (complete === false)
    throw new Error(
      `The profile is incomplete (missing ${missing?.join(", ")}), so setup can't be closed: start the backend as a ` +
        "known person (HZ_ORG__HANDLE, HZ_ORG__ROLE, HZ_ORG__TIMEZONE)",
    );
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
  const setup = page.getByRole("dialog", { name: "Set up hz" });
  if (await setup.isVisible()) {
    await setup.getByRole("button", { name: "Close setup" }).click();
    await setup.waitFor({ state: "hidden", timeout: 15000 });
  }
  // Neither the splash nor a dialog may still hold the app inert.
  await page.waitForFunction(
    () => !document.getElementById("root")?.inert && document.getElementById("splash")?.hidden !== false,
    null,
    { timeout: 15000 },
  );
}
