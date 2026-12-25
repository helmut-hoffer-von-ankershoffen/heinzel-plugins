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

Below the key stand four limits, which you can change before you keep the key and at any time after:

| Limit | Usually | What happens there |
| --- | --- | --- |
| All your Heinzels together, a month | $20 | They say so and ask for nothing more until next month, or until you raise it. |
| Each Heinzel, a month | $10 | The same, for this Heinzel. |
| One answer | $1 | It stops, and you can tell it to go on. |
| Each Heinzel's jobs, a day | $1 | No job starts by itself until tomorrow. |

No other AI takes over at a limit. A job that has begun is finished, so a day can cost more than its limit, by about
what one answer may cost.

hz counts on each computer for itself, so a key you use on two can cost twice as much. What holds for all of them is
the limit Anthropic keeps: make a workspace for hz, create the key in it, and set its monthly limit under
[Spend limits](https://platform.claude.com/spending/spend-limits). Test in Settings costs less than a cent and isn't
counted here, nor is a contract file, which has its own limit for each run.

## When something is wrong

hz says it in a sentence, before the first message where it can:

| You read | What to do |
| --- | --- |
| This needs hz 0.9.99 or newer. | Update hz: an older one can't stop at a limit in dollars, so it isn't offered Claude here. |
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
