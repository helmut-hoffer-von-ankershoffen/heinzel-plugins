"""Claude for your Heinzels, through the Claude API: chat, drafts and schedules on Haiku, Sonnet or Opus."""

from heinzel import Check, Credentials, Status

from heinzel_anthropic._api import NAME, ClaudeApi
from heinzel_anthropic._module import API_KEY, AnthropicSettings, module
from heinzel_anthropic._words import STORE_KEY


@module.health
def signed_in(credentials: Credentials) -> list[Check]:
    """Whether the Claude API has a sign-in, and which one is used; no request is made."""
    found = ClaudeApi(credentials).account
    status = Status.DEGRADED if found.way is None else Status.UP
    return [Check(name="claude api", status=status, detail=found.sentence, fix=STORE_KEY if found.way is None else "")]


__all__ = ["API_KEY", "NAME", "AnthropicSettings", "ClaudeApi", "module", "signed_in"]
