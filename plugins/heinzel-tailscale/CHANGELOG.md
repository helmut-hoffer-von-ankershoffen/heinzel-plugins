# Changelog

## 0.9.16

The sharing browser check waits for the phone navigation drawer to close or the desktop sidebar to collapse before measuring the page. Sharing behavior is unchanged.

## 0.9.15

The sharing browser check knows that Heinzelmännchen gives every link you share a key of its own since 0.9.99rc39.
It checks that the link signs in and doesn't carry the page's own key.

## 0.9.14

The sharing browser check now follows Share into More when the footer changes size during startup.
It checks both positions before reporting a missing button.

## 0.9.13

The sharing browser check reads Heinzelmännchen pre-release versions such as 0.9.99rc1 correctly, so it expects
the current share-failure message instead of the one from before 0.9.33.

## 0.9.12

`hz tailscale status` and the assistant's status tool report sharing as ready once the web app has verified it,
instead of staying on "Turning on…". They check that the Tailscale route matches what the web app verified and that
the web app still answers on this computer.

## 0.9.11

Works with Heinzelmännchen 0.9.69, which shows the share link with its access token masked; Copy still gives the
whole link.

## 0.9.10

Turn sharing on after reinstall to adopt an existing private Tailscale Serve route that already points to the
running Heinzel web app. Heinzel checks the route before taking ownership and leaves its Serve configuration intact.

## 0.9.9

**Try again** now moves sharing that still forwards to an earlier hz port (or address) to this hz, as switching
off and on did, and the web app does it once by itself on its first status read after a restart. A handler hz did
not set is never replaced; a failed move keeps hz's own mapping, so Try again still works.

## 0.9.8

Requires Python 3.15; relocked.

## 0.9.7

Relock opentelemetry-api to 1.45.2 (CVE-2026-126360).

## 0.9.6

The footer pane no longer has a Details line that only repeats the switch (*Private web sharing is off.*);
Details stay for anything to act on or wait for. The CLI and JSON message is unchanged.

## 0.9.5

Relock for Heinzel Core 0.9.40 (its AI extra adds pyjwt) and refresh the gallery.

## 0.9.4

The switch shows your choice: On reads On while hz finishes turning it on. One short status line replaces the
long text under it (*Turning on…*, the URL, or one cause such as *Sign in to Tailscale, then try again.* with
Try again); the full explanation moves to Details on cores that support it. Sharing turned on from the CLI, or
after a web restart, now finishes on the web app's next status read instead of waiting for a restart.

## 0.9.3

Require Heinzel 0.9.16 as the supported standard-app installation and plugin-change baseline.
Refresh the dependency lock, including the pinned uv runtime, and the source-bound gallery.

## 0.9.2

Rewrite the sharing messages in plain words: what Tailscale already does, what hz left alone and what you can do,
with the exact command. The footer popup now shows one bullet per sentence instead of cutting a sentence at 80
characters.

## 0.9.1

Move this plugin to its independent repository project for the Heinzel 0.9.1 plugin contract.
Own its dependencies, tests and artifacts; consume public contracts without concrete provider dependencies.

Earlier history: the heinzel repository before 0.9.
