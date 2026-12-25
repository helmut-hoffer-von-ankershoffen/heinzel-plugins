"""The AI access option "Claude API": the models, the sign-in in use and a live check."""

import asyncio
import concurrent.futures
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from heinzel import AccessTest, Config, Credentials, HeinzelError, ModelOffer, ModelUnavailableError

from heinzel_anthropic._account import Account, account
from heinzel_anthropic._module import API_KEY, AnthropicSettings, module
from heinzel_anthropic._offers import OFFERS
from heinzel_anthropic._words import ADD_KEY, NOT_SIGNED_IN, STORE_KEY, ClaudeApiError

if TYPE_CHECKING:
    from heinzel_anthropic._client import ClaudeModel

NAME = "claude-api"
TEST_SECONDS = 40.0
LONGEST_ANSWER = 64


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
        started = time.monotonic()
        try:
            model = self.model(model_id)
            # Its own thread and event loop: hz may ask from a thread whose loop is running.
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(asyncio.run, _ask(model)).result()
        except ClaudeApiError as error:
            fix = STORE_KEY if str(error) == NOT_SIGNED_IN else ""
            result = AccessTest(ok=False, detail=str(error), fix=fix, skipped=error.account)
        except HeinzelError as error:
            result = AccessTest(ok=False, detail=str(error))
        return result.model_copy(update={"model": model_id, "duration_seconds": time.monotonic() - started})


async def _ask(model: "ClaudeModel") -> AccessTest:
    """Ask for one word and say what came back."""
    from pydantic_ai.direct import model_request  # noqa: PLC0415 - heavy imports, only for a test
    from pydantic_ai.exceptions import ModelAPIError  # noqa: PLC0415
    from pydantic_ai.messages import ModelRequest  # noqa: PLC0415
    from pydantic_ai.models.anthropic import AnthropicModelSettings  # noqa: PLC0415

    settings = AnthropicModelSettings(anthropic_effort="low", max_tokens=LONGEST_ANSWER)
    try:
        async with asyncio.timeout(TEST_SECONDS):
            response = await model_request(
                model, [ModelRequest.user_text_prompt("Reply with the single word OK.")], model_settings=settings
            )
    except TimeoutError:
        return AccessTest(ok=False, detail=f"Claude did not answer within {TEST_SECONDS:g} seconds.")
    except ModelAPIError as error:  # its kind and status only: the API's text is never shown
        status = getattr(error, "status_code", None)
        return AccessTest(ok=False, detail=f"The Claude API failed the request ({status or type(error).__name__}).")
    return AccessTest(
        ok=True,
        detail=response.text or "Claude answered.",
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )
