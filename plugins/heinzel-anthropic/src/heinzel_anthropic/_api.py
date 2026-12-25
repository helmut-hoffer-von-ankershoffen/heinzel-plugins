"""The AI access option "Claude API": the models, the key and a live check."""

import os
from collections.abc import Callable
from typing import TYPE_CHECKING

from heinzel import AccessTest, Config, Credentials, HeinzelError, ModelOffer, ModelUnavailableError

from heinzel_anthropic._live import live_test
from heinzel_anthropic._module import API_KEY, AnthropicSettings, module
from heinzel_anthropic._offers import OFFERS
from heinzel_anthropic._words import ADD_KEY, NOT_SIGNED_IN, STORE_KEY, USES_KEY, ClaudeApiError

if TYPE_CHECKING:
    from heinzel_anthropic._client import ClaudeModel

NAME = "claude-api"
IGNORED_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
"""Variables Anthropic's own clients read; the plugin says that they are there and leaves them alone."""


def current_settings() -> AnthropicSettings:
    """`[anthropic]` as the files say now: hz keeps running while a person changes them."""
    return Config.load().settings(AnthropicSettings, "anthropic")


@module.provides("ai-models", modes={"read"}, hosts=["api.anthropic.com"], name=NAME)
class ClaudeApi:
    """Claude through the Claude API, billed to the account of the key."""

    title = "Claude API"
    billing = "api"
    prices = "anthropic"
    """hz works out what an answer costs from Anthropic's list prices."""

    def __init__(self, credentials: Credentials, settings: Callable[[], AnthropicSettings] = current_settings) -> None:
        """Read the key from `credentials`; `settings` gives `[anthropic]` afresh."""
        self._credentials = credentials
        self._settings = settings

    @property
    def goes_to(self) -> str:
        """Who gets what a person writes and what a Heinzel reads; hz says it before this option is chosen."""
        settings = self._settings()
        return f"{settings.base_url} on this computer" if settings.local else "Anthropic"

    @property
    def signed_in(self) -> bool:
        """Whether a key is kept, read afresh: a person may store one in a terminal while hz runs.

        Raises:
            HeinzelError: If the keychain can't be read.
        """
        return bool(self._key())

    @property
    def summary(self) -> str:
        """Whether there is a key, for Settings and `hz ai access list`; never fails."""
        try:
            return self._sentence()
        except HeinzelError:
            return "The keychain can't be read now, so nobody knows whether a key is stored."

    def sign_in(self) -> dict[str, object]:
        """The key as Settings shows it; asked offline.

        Raises:
            HeinzelError: If the keychain can't be read; hz then shows `summary`.
        """
        said = self._sentence()
        if self.signed_in:
            return {"signed_in": True, "says": said, "key": "kept"}
        return {"signed_in": False, "says": said, "needs": ADD_KEY, "fix": STORE_KEY, "key": "missing"}

    def keep_key(self, key: str) -> None:
        """Keep the API key a person typed in Settings in the keychain."""
        self._credentials.set(API_KEY, "".join(key.split()))  # copied from a page, it may have a break in it

    def forget_key(self) -> None:
        """Remove the API key from the keychain."""
        self._credentials.delete(API_KEY)

    def models(self) -> list[ModelOffer]:
        """The three models; no request is made."""
        return list(OFFERS)

    def model(self, model_id: str) -> "ClaudeModel":
        """The model `model_id` on the key, not yet called.

        Raises:
            ModelUnavailableError: If it isn't offered.
            ClaudeApiError: If there is no key.
        """
        others = [offer.id for offer in OFFERS if offer.id != model_id]
        if len(others) == len(OFFERS):
            raise ModelUnavailableError(model_id, others)
        if not (key := self._key()):
            raise ClaudeApiError(model_id, NOT_SIGNED_IN)
        from heinzel_anthropic._client import build  # noqa: PLC0415 - loads the API's package, only for a turn

        return build(model_id, self._settings(), key=key)

    def test(self, model_id: str) -> AccessTest:
        """One short request to `model_id`; a failure is a result.

        A failure of the account counts as skipped: it says nothing about the model, which must not be marked as
        unavailable for it.
        """
        return live_test(self.model, model_id, fixes={NOT_SIGNED_IN: STORE_KEY})

    def _sentence(self) -> str:
        said = USES_KEY if self.signed_in else NOT_SIGNED_IN
        if (settings := self._settings()).local:
            said += f" It goes to {settings.base_url} on this computer, not to Anthropic."
        if ignored := [name for name in IGNORED_KEYS if os.environ.get(name)]:
            said += f" {' and '.join(ignored)} {'is' if len(ignored) == 1 else 'are'} set here and not used."
        return said

    def _key(self) -> str:
        return (self._credentials.get(API_KEY) or "").strip()
