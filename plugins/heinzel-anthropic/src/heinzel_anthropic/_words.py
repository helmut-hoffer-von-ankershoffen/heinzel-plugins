"""What people read when the Claude API can't be used: one plain sentence each, never the API's own text."""

from heinzel import ModelUnavailableError

STORE_KEY = "hz system credential set api-key --service anthropic"
SIGN_IN = "ant auth login"

NOT_SIGNED_IN = "The Claude API has no sign-in yet. Add an API key in Settings, AI."
ADD_KEY = "Add an API key"
NO_CREDITS = "Your Claude API credits are used up. Add credits at platform.claude.com under Billing, then ask again."
KEY_REFUSED = (
    "Anthropic refused the API key. Create a new one at platform.claude.com under API keys and add it in Settings, AI."
)
SIGN_IN_ENDED = f"The sign-in of `ant` no longer works. Sign in again with `{SIGN_IN}`."
NO_WAY_THERE = "Anthropic could not be reached to renew the sign-in of `ant`. Check the network, then ask again."
NOT_ALLOWED = "Your Claude API account may not use this model. Its owner can allow it at platform.claude.com."
BUSY = "The Claude API is busy, or your account reached its rate limit. Try again in a minute."
DECLINED = "Claude declined this request: a safety check stopped the answer. Ask for it in another way."
CUT_OFF = "Claude's answer broke off before it was complete, so it is not used. Ask again."


class ClaudeApiError(ModelUnavailableError):
    """A request the Claude API didn't serve, in plain words.

    A `ModelUnavailableError`, because hz ends a chat turn with that one's message and keeps the chat usable. The
    message is the sentence alone: another model of the same account would fail the same way.
    """

    def __init__(self, model_id: str, sentence: str, *, account: bool = True) -> None:
        """Say `sentence`; `account` is whether the account is the reason, not this model or this question."""
        super().__init__(model_id)
        self.args = (sentence,)
        self.account = account
