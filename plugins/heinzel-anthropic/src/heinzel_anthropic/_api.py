"""The AI access option "Claude API": the models, the sign-in in use and a live check."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from heinzel import AccessTest, Config, Credentials, HeinzelError, ModelOffer, ModelUnavailableError

from heinzel_anthropic._account import Account, account
from heinzel_anthropic._live import live_test
from heinzel_anthropic._module import API_KEY, AnthropicSettings, module
from heinzel_anthropic._offers import OFFERS
from heinzel_anthropic._words import ADD_KEY, NOT_SIGNED_IN, STORE_KEY, ClaudeApiError

if TYPE_CHECKING:
    from heinzel_anthropic._client import ClaudeModel

NAME = "claude-api"


def current_settings() -> AnthropicSettings:
    """`[anthropic]` as the files say now: hz keeps running while a person changes them."""
    return Config.load().settings(AnthropicSettings, "anthropic")


@module.provides("ai-models", modes={"read"}, hosts=["api.anthropic.com"], name=NAME)
class ClaudeApi:
    """Claude through the Claude API, billed to the account of the key or sign-in."""

    title = "Claude API"
    billing = "api"
    prices = "anthropic"
    """hz works out what an answer costs from Anthropic's list prices."""

    def __init__(self, credentials: Credentials, settings: Callable[[], AnthropicSettings] = current_settings) -> None:
        """Read the sign-in from `credentials`; `settings` gives `[anthropic]` afresh."""
        self._credentials = credentials
        self._settings = settings

    @property
    def account(self) -> Account:
        """What is set up now."""
        return account(self._settings(), self._credentials)

    @property
    def summary(self) -> str:
        """Which sign-in is in use, for Settings and `hz ai access list`; never fails."""
        try:
            return self.account.sentence
        except HeinzelError:
            return "The keychain can't be read now, so nobody knows whether a key is stored."

    def sign_in(self) -> dict[str, object]:
        """The sign-in as Settings shows it; asked offline.

        Raises:
            HeinzelError: If the keychain can't be read; hz then shows `summary`.
        """
        found = self.account
        return {
            "signed_in": found.way is not None,
            "says": found.sentence,
            "needs": ADD_KEY if found.way is None else "",
            "fix": STORE_KEY if found.way is None else "",
            "key": "kept" if found.key else "missing",
        }

    def keep_key(self, key: str) -> None:
        """Keep the API key a person typed in Settings in the keychain."""
        self._credentials.set(API_KEY, key)

    def forget_key(self) -> None:
        """Remove the API key from the keychain."""
        self._credentials.delete(API_KEY)

    def models(self) -> list[ModelOffer]:
        """The three models; no request is made."""
        return list(OFFERS)

    def model(self, model_id: str) -> "ClaudeModel":
        """The model `model_id` on the sign-in in use, not yet called.

        Raises:
            ModelUnavailableError: If it isn't offered.
            ClaudeApiError: If nobody is signed in.
        """
        others = [offer.id for offer in OFFERS if offer.id != model_id]
        if len(others) == len(OFFERS):
            raise ModelUnavailableError(model_id, others)
        found = self.account
        if found.way is None:
            raise ClaudeApiError(model_id, NOT_SIGNED_IN)
        from heinzel_anthropic._client import build  # noqa: PLC0415 - loads the API's package, only for a turn

        key = (self._credentials.get(API_KEY) or "").strip() if found.way == "key" else None
        return build(model_id, self._settings(), key=key)

    def test(self, model_id: str) -> AccessTest:
        """One short request to `model_id`; a failure is a result.

        A failure of the account counts as skipped: it says nothing about the model, which must not be marked as
        unavailable for it.
        """
        return live_test(self.model, model_id, fixes={NOT_SIGNED_IN: STORE_KEY})
