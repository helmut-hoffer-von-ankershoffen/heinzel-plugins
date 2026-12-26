"""Claude for your Heinzels, through the Claude API: chat, drafts and schedules on Haiku, Sonnet or Opus."""

from heinzel import Check, Credentials, HeinzelError, Prompter, Status

from heinzel_anthropic._api import NAME, ClaudeApi
from heinzel_anthropic._module import API_KEY, LIMITS_HOLD, AnthropicSettings, module
from heinzel_anthropic._words import NEEDS_NEWER, NO_KEY_YET, UPDATE, USES_KEY


@module.health
def key_there(credentials: Credentials) -> list[Check]:
    """Whether there is a key for the Claude API; no request is made.

    No key is no fault: hz may reach its AI another way, and its own check of the way in use says when that one fails.
    """
    if not LIMITS_HOLD:
        return [Check(name="claude api", status=Status.DEGRADED, detail=NEEDS_NEWER, fix=UPDATE)]
    if ClaudeApi(credentials).signed_in:
        return [Check(name="claude api", status=Status.UP, detail=USES_KEY)]
    return [Check(name="claude api", status=Status.UP, detail=NO_KEY_YET)]


@module.setup(required=False)
def setup(prompter: Prompter, credentials: Credentials) -> None:
    """Add the API key your Heinzels use for Claude; what they use is billed to its account."""
    if not LIMITS_HOLD:
        prompter.say(NEEDS_NEWER)
        return
    if ClaudeApi(credentials).signed_in:
        prompter.say(USES_KEY)
        return
    if not prompter.confirm("Do you have a Claude API key? You get one at platform.claude.com under API keys"):
        return
    try:
        credentials.set(API_KEY, prompter.secret("Claude API key").strip())
    except HeinzelError as error:
        prompter.say(str(error))


__all__ = ["API_KEY", "NAME", "AnthropicSettings", "ClaudeApi", "key_there", "module", "setup"]
