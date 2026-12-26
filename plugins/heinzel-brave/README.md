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
