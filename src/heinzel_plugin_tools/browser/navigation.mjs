// The app's navigation and top bar for a plugin's browser tests, at any width and with any Core. A wide window shows
// the plugin's entry in the rail or the sidebar. A phone has no rail since Core 0.9.99rc38: the entry is in the drawer
// that "Open navigation" opens, and the top bar keeps most of its actions under "More workspace actions".
// Usage: await (await navigationEntry(page, /^World clock/)).click();

/** `entry` once it can be pressed: at once where it shows, else after pressing `opener`, which reveals it. */
async function revealed(entry, opener) {
  await entry.or(opener).first().waitFor();
  if (!(await entry.isVisible())) await opener.click();
  await entry.waitFor();
  return entry;
}

/** A plugin's entry in the navigation, by its name: a button in the rail, a link in the sidebar and in the drawer. */
export function navigationEntry(page, name, { exact = false } = {}) {
  const entry = page.getByRole("button", { name, exact }).or(page.getByRole("link", { name, exact })).first();
  return revealed(entry, page.getByRole("button", { name: /^Open navigation/ }));
}

/** An action of the top bar, by its name, wherever this width keeps it. */
export function topBarAction(page, name) {
  const more = page.getByRole("button", { name: "More workspace actions", exact: true });
  return revealed(page.getByRole("button", { name, exact: true }), more);
}
