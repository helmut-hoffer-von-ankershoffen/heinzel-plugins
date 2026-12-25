# Claude API for Heinzelmännchen

Your Heinzels chat, use their tools and do their jobs with Claude, through Anthropic's Claude API. A plugin for
[Heinzelmännchen](https://github.com/helmut-hoffer-von-ankershoffen/heinzel).

You need an API key from [platform.claude.com](https://platform.claude.com), under API keys. What your Heinzels use is
billed to that key's account.

## Set it up

1. Add the plugin: `hz system plugin add anthropic --confirm`.
2. Open Settings, AI, and press **Set up Claude API**. Paste your key and press **Keep this key**. It stays in your
   computer's keychain and is never shown again.
3. Choose **Claude API** in the same list.

A Heinzel can also have Claude to itself while the others use another AI: choose it on that Heinzel's page, under
Intelligence.

In a terminal, `hz setup anthropic` asks for the key and `hz ai access use claude-api` chooses it.

## Which model answers

| Level of the Heinzel | Model |
| --- | --- |
| Low | Claude Haiku 5.5: short, simple tasks; costs the least |
| Medium | Claude Sonnet 5.6: everyday work |
| High | Claude Opus 5.6: hard work that needs care; costs the most |

hz counts the tokens of every answer and works out the dollars from Anthropic's list prices: `hz ai usage --period month`
shows them by Heinzel and job. Your bill at Anthropic is the one that holds.

A Heinzel stops at $1.00 for one answer and at $10.00 in a month, says so, and goes on when you say so. Both limits are
in Settings, Team.

## When something is wrong

hz says it in a sentence, before the first message where it can:

| You read | What to do |
| --- | --- |
| The Claude API has no key yet. | Add a key in Settings, AI. |
| Anthropic refused the API key. | Create a new key and add it in Settings, AI. |
| Your Claude API credits are used up. | Add credits at platform.claude.com, under Billing. |
| Your Claude API account may not use this model. | Ask the owner of the account to allow it, or choose another level. |
| The Claude API is busy, or your account reached its rate limit. | Try again in a minute. |

hz never goes to another AI by itself when Claude doesn't answer.

## Where your key and your words go

- The key goes from Settings into your keychain, and from there only to `api.anthropic.com`.
- What you write, and what your Heinzels read for you, goes to Anthropic when a Heinzel works with this AI.
- Only that key pays. `ANTHROPIC_API_KEY` in your environment and the sign-in of Anthropic's own programs are not used, so
  no other account is billed by accident. Take the key away in Settings, and the spending stops.

## Settings

| Key | Default | |
| --- | --- | --- |
| `anthropic.base_url` | `https://api.anthropic.com` | Only Anthropic's address, or a server on your own computer for a test |

A project's `hz.toml` can't change it.
