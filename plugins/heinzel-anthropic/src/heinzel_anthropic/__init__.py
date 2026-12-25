"""Claude for your Heinzels, through the Claude API: chat, drafts and schedules on Haiku, Sonnet or Opus."""

from heinzel import Check, Credentials, HeinzelError, Prompter, Status

from heinzel_anthropic._api import NAME, ClaudeApi
from heinzel_anthropic._module import API_KEY, AnthropicSettings, module
from heinzel_anthropic._words import STORE_KEY


@module.health
def signed_in(credentials: Credentials) -> list[Check]:
    """Whether the Claude API has a sign-in, and which one is used; no request is made."""
    found = ClaudeApi(credentials).account
    status = Status.DEGRADED if found.way is None else Status.UP
    return [Check(name="claude api", status=status, detail=found.sentence, fix=STORE_KEY if found.way is None else "")]


@module.setup(required=False)
def setup(prompter: Prompter, credentials: Credentials) -> None:
    """Add the API key your Heinzels use for Claude; what they use is billed to its account."""
    found = ClaudeApi(credentials).account
    if found.way is not None:
        prompter.say(found.sentence)
        return
    if not prompter.confirm("Do you have a Claude API key? You get one at platform.claude.com under API keys"):
        return
    try:
        credentials.set(API_KEY, prompter.secret("Claude API key").strip())
    except HeinzelError as error:
        prompter.say(str(error))


__all__ = ["API_KEY", "NAME", "AnthropicSettings", "ClaudeApi", "module", "setup", "signed_in"]
