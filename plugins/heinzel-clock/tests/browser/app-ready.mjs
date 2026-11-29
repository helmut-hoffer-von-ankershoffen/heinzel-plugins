// Open the mounted app as Core 0.9.59's own e2e drivers do (web/e2e/chat-ready.mjs openAppWithSetupClosed): setup
// can be closed only once the profile's required step is answered, so the backend starts as a known person
// (mobile_test.py) and this waits for the profile, the splash and any open dialog before the plugin is driven.

/** Go to `url`, require a complete profile, close setup when it shows, and wait until the app takes input. */
export async function openAppWithSetupClosed(page, url, options = {}) {
  const profileAnswered = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/api/org/show" && response.ok(),
    { timeout: 30000 },
  );
  await page.goto(url, options);
  await page.locator("#splash").waitFor({ state: "hidden", timeout: 30000 });
  const profile = await (await profileAnswered).json();
  if (profile.complete === false)
    throw new Error(
      `The profile is incomplete (missing ${profile.missing?.join(", ")}), so setup can't be closed: start the ` +
        "backend as a known person (HZ_ORG__HANDLE, HZ_ORG__ROLE, HZ_ORG__TIMEZONE)",
    );
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const setup = page.getByRole("dialog", { name: "Set up hz" });
  if (await setup.isVisible()) {
    await setup.getByRole("button", { name: "Close setup" }).click();
    await setup.waitFor({ state: "hidden", timeout: 15000 });
  }
  await appTakesInput(page);
}

/** Neither the splash nor a dialog holds the app inert. */
export async function appTakesInput(page) {
  await page.waitForFunction(
    () => {
      const root = document.getElementById("root");
      return root !== null && !root.hasAttribute("inert") && document.getElementById("splash")?.hidden !== false;
    },
    null,
    { timeout: 15000 },
  );
}
