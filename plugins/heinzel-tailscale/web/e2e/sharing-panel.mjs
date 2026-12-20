import { errors } from "playwright-core";

export async function openSharing(page) {
  const trigger = page.locator('[data-footer-content="tailscale:sharing"] button').first();
  // Other items can keep More visible even when the sharing control is inline.
  const more = page
    .locator('body:has([data-footer-part="tailscale:sharing"][data-footer-hidden="overflow"])')
    .getByRole("button", { name: "More status items", exact: true, expanded: false });
  const choices = trigger.or(more).filter({ visible: true }).first();
  const panel = page.getByRole("region", { name: "Tailscale", exact: true });
  const deadline = performance.now() + 30_000;
  const remaining = () => Math.max(1, Math.ceil(deadline - performance.now()));
  while (performance.now() < deadline) {
    await choices.waitFor({ timeout: remaining() });
    const target = (await trigger.isVisible()) ? trigger : more;
    try {
      // A late measurement can relocate the same node during pointer actionability.
      // Recheck its placement while preserving a single overall budget for slower runners.
      await target.click({ timeout: Math.min(2000, remaining()) });
    } catch (error) {
      if (!(error instanceof errors.TimeoutError) || performance.now() >= deadline) throw error;
      continue;
    }
    if (target === trigger) {
      await panel.waitFor({ timeout: remaining() });
      return panel;
    }
  }
  throw new Error("The Tailscale footer control kept relocating while opening its panel.");
}
