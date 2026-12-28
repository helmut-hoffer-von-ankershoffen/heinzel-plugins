# Brave Search

Your Heinzels search the web with [Brave Search](https://brave.com/search/api/), on your own key. Each result comes with
the passages of the page that matter, so an answer rests on what stands there.

## Your key

1. Make an account at [api-dashboard.search.brave.com](https://api-dashboard.search.brave.com), choose the plan with
   search and make a key under API keys.
2. In hz open Settings, Connectors, Brave Search, paste the key and press "Keep this key".

The key goes into your keychain and is never shown again. "Remove key" takes it away. Without a key, or when Brave does
not answer, your Heinzels' own AI searches, and the line below an answer says who did.

## What it costs, and what leaves your computer

- Brave takes $5 for 1,000 searches, so half a cent each. hz stops at 1,000 a month until you raise it, and counts each
  search against the limit in dollars of your Heinzel.
- The words of a search go to Brave, with your key, over TLS, to `api.search.brave.com` and nowhere else.
- What Brave finds is used for the one answer and is not stored: Brave's terms forbid it.

`BRAVE_API_KEY` is not read.

<!-- screenshots:start -->
## Screenshots

<img src="docs/assets/screenshots/connectors.png" alt="Brave Search among the connectors in Settings, in a fresh demo profile without a key." width="960">

Brave Search among the connectors in Settings, in a fresh demo profile without a key.

<img src="docs/assets/screenshots/brave-page.png" alt="The Brave Search page in Settings takes your key and keeps it; this demo profile has none." width="960">

The Brave Search page in Settings takes your key and keeps it; this demo profile has none.

<details>
<summary>Command line</summary>

<img src="docs/assets/screenshots/standing-cli.png" alt="Who searches the web for your Heinzels, and how much of the month is left, in a demo profile without a key." width="960">

Who searches the web for your Heinzels, and how much of the month is left, in a demo profile without a key.

</details>

[Open the screenshot gallery](docs/assets/screenshots/index.html).
<!-- screenshots:end -->
