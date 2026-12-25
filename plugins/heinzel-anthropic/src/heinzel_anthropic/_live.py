"""The live check behind Test in Settings: one short question, whichever way leads to Claude."""

import asyncio
import concurrent.futures
import time
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from heinzel import AccessTest, HeinzelError

from heinzel_anthropic._words import ClaudeApiError

if TYPE_CHECKING:
    from pydantic_ai.models import Model

TEST_SECONDS = 40.0
LONGEST_ANSWER = 64


def live_test(build: "Callable[[str], Model]", model_id: str, *, fixes: Mapping[str, str]) -> AccessTest:
    """One short request to the model `build` gives for `model_id`; a failure is a result.

    `fixes` has the command that helps for a sentence. A failure of the account counts as skipped: it says nothing
    about the model.
    """
    started = time.monotonic()
    try:
        model = build(model_id)
        # Its own thread and event loop: hz may ask from a thread whose loop is running.
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(asyncio.run, _ask(model)).result()
    except ClaudeApiError as error:
        said = str(error)
        result = AccessTest(ok=False, detail=said, fix=fixes.get(said, ""), skipped=error.account)
    except HeinzelError as error:
        result = AccessTest(ok=False, detail=str(error))
    return result.model_copy(update={"model": model_id, "duration_seconds": time.monotonic() - started})


async def _ask(model: "Model") -> AccessTest:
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
        return AccessTest(ok=False, detail=f"Claude failed the request ({status or type(error).__name__}).")
    return AccessTest(
        ok=True,
        detail=response.text or "Claude answered.",
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )
