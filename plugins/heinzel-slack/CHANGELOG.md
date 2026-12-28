# Changelog

## 0.5.1

`hz slack read` works without `--since` again: Slack refuses a zero as the start (`invalid_ts_oldest`), so nothing is
sent when no start is given. The search without `search:read` had the same fault.

## 0.5.0

Read Slack as you: `hz slack channels`, `read`, `thread` and `search` list the channels and direct messages you are in
and read them newest first, with a time span and paging, who wrote what and links. `hz slack send` posts or answers as
you. On a Heinzelmännchen that knows the kind of data `messages` (newer than 0.9.99rc90), your own Heinzel may do the
same: it asks before it reads, and sends only what you press. On an older one they stay your own commands. Programs
connected to Heinzelmännchen over MCP can neither read your Slack nor send as you.

Connect with your app's User OAuth Token: create the app again from `hz slack manifest` (or add the user scopes), install
it, and store the token (`hz system credential set user-token --service slack`, or a password field in Heinzel's
settings on a Heinzel that has one, which refuses a value of another kind). Signing in to Slack from Heinzel asks for the same scopes. The manifest now lists
user scopes; without `search:read`, search looks through recent messages only and says so.

## 0.4.2

Heinzel starts faster: the bundled Slack SDK loads when Slack is first used, not at every start.
If Heinzel was updated while it runs and Slack was not used before, the first Slack action asks you to restart Heinzel.
Nothing is sent, marked as sent or deleted then, and the action works after the restart. The Doctor shows this state
before the first action.

## 0.4.1

`message_person` for Core ADR 0185: Core sends one line it composed, such as "I'm stuck in X, will be N min late for
Y." when you extend a meeting, to the workspace member found by email, in a direct message from your app. It needs the
bot scope `users:read.email`: grant "Find people by email address" when signing in to Slack, or reinstall the app
from the manifest, which now lists it; until then the send reports that. Older Cores never call it.

## 0.4.0

Sign in to Slack from Heinzel (Settings, Connectors, Slack, or `hz system connector connect slack`) through Slack's
OAuth consent page, and add a missing permission with one click: the sign-in declares three grants (message you, read
replies and invited channels, find people by email address with `users:read.email`), reports which the bot token
holds (Slack's `x-oauth-scopes`) and which a feature needs, and asks Slack for exactly the missing scopes; the new bot
token replaces the stored one. New settings `slack.client_id` and `slack.redirect_port`, and the optional credential
`client-secret`. The manifest adds the Redirect URL `http://localhost:8749/auth/slack`.

## 0.3.3

The plugin-local `make` targets use the current plugin tools (0.4.2).
A CLI delete waits, at most 3 seconds, for the Withdrawn edit before the process exits.
An approved or declined message that is replaced later keeps its Approved or Declined ending.

## 0.3.2

Bound SlackCLI subprocess cleanup and preserve process-group ownership while retiring the child.

## 0.3.1

Requires Python 3.15; relocked.

## 0.3.0

Slack as Core's `chat` capability, with the self channel of Core ADR 0160. `messages` reads a public channel the bot
was invited to over a time window (paged, threads included, mentions shown as names, all text cleaned as untrusted);
`post` posts with every mention and broadcast neutralised. `notify_self` and `ask_self` reach the owner in their own
DM: a question carries one button per option and is answered by the owner's click (Socket Mode) or a typed reply
(polled), bounded by its timeout, cancellable, and never leaving a socket open. Self-channel clicks are routed through
the local store, so a click that reaches the approval listener still answers, and they never count as an approval.
Slack's rate limits are waited out within bounds. The app manifest adds the scopes `channels:history`, `channels:read` and `im:history` and lets
the owner type in the DM: reinstall the app from `hz slack manifest`. Reviewed notices and draft approvals are
unchanged.

## 0.2.0

Forget a request when its Heinzel is deleted for good (Core ADR 0148). The channel's new
`forget(request_id, reference)` finds a request by either key, also a draft stored before a post that never got a
receipt, and deletes its rows (draft preview, approval state and audit trail) from `approvals.sqlite3`, zeroes the freed pages,
rewrites the file and empties the WAL, so no byte of the draft stays in the database, its free pages, the -wal or the
-shm file. It works offline and is idempotent. Every posted message of the request, also one Core has just settled
as replaced, is then edited in Slack to a short "Withdrawn" without its draft, best effort and in the background;
forgetting never waits on the network. A Core without the hook never calls it.

## 0.1.0

First version: notices and shared drafts in the owner's own Slack direct message, through the owner's private Slack
app (official Web API and Socket Mode). Approve and Decline are bound to the exact draft bytes and to the owner;
a reply, a reaction, another person, a replaced or expired draft and a replayed click never approve.
