"""Pydantic AI's own Anthropic model, on a client that takes exactly the key hz was given.

Four things are added to the stock model, each because the 5.6 models or hz need it:

- **The profile.** A Pydantic AI from before the 5.6 models gives them that of Claude Opus 5.5: no forced tool choice,
  no sampling settings, thinking always on, and a stale thinking block dropped with one retry.
- **The end of an answer.** `refusal` and `schema_enforcement_failed` come with HTTP 200. Neither is an answer.
- **Asking again.** Anthropic's client sends a request again after every failure. This one does it only when nobody was
  billed: Anthropic was not reached, or refused. A request that timed out or broke off may have been paid for, so hz
  has to hear of it and count it.
- **The words.** A failure the person can do something about becomes a sentence that says what.
"""

import asyncio
import contextlib
import os
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
from typing import Any

import httpx2
from anthropic import AsyncAnthropic
from pydantic_ai import RunContext
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelConnectionError,
    ModelHTTPError,
    ModelOverloadedError,
    ModelQuotaExceededError,
    ModelRateLimitError,
)
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import ModelRequestParameters, StreamedResponse, create_async_httpx2_client
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.settings import ModelSettings

from heinzel_anthropic._module import AnthropicSettings
from heinzel_anthropic._words import (
    BUSY,
    CUT_OFF,
    DECLINED,
    KEY_REFUSED,
    NO_CREDITS,
    NOT_ALLOWED,
    ClaudeApiError,
)

NEWEST_KNOWN = "claude-opus-5-5"
"""The model whose profile the 5.6 models take where Pydantic AI doesn't know them: the same rules hold for them."""
CUSTOM_HEADERS = "ANTHROPIC_CUSTOM_HEADERS"
"""Headers Anthropic's client adds to every request; people set it for a gateway of Claude Code."""
SIGN_IN_HEADERS = frozenset({"x-api-key", "authorization"})
PAUSES = (0.5, 2.0)
"""Seconds before the second and the third try, when Anthropic doesn't say how long to wait."""
LONGEST_PAUSE = 20.0
"""A longer wait is the person's to decide: hz says that Claude is busy."""
REFUSED_FOR_NOW = frozenset({409, 429, 500, 502, 503, 529})
"""The answers of a server that did not work on the request; 408 and 504 come from one that did."""


def _ambient_headers() -> dict[str, str]:
    """The headers `ANTHROPIC_CUSTOM_HEADERS` names, parsed as Anthropic's client does, names in lower case."""
    lines = (line.partition(":") for line in os.environ.get(CUSTOM_HEADERS, "").split("\n"))
    return {name.strip().lower(): value.strip() for name, colon, value in lines if colon}


def _http_client(*, local: bool, key: str) -> httpx2.AsyncClient:
    """An HTTP client that sends only what hz chose: `key`, and nothing from `ANTHROPIC_CUSTOM_HEADERS`."""

    async def drop_ambient(request: httpx2.Request) -> None:
        for name, value in _ambient_headers().items():
            kept = [
                item for item in map(str.strip, request.headers.get(name, "").split(",")) if item not in {value, ""}
            ]
            if kept and name not in SIGN_IN_HEADERS:
                request.headers[name] = ", ".join(kept)  # e.g. `anthropic-beta`, which the request adds to
            else:
                request.headers.pop(name, None)
        request.headers.pop("authorization", None)
        request.headers["x-api-key"] = key

    # A server on this computer is reached directly: through a proxy the key would cross the network in clear text.
    client = httpx2.AsyncClient(trust_env=False) if local else create_async_httpx2_client()
    client.event_hooks = {**client.event_hooks, "request": [*client.event_hooks["request"], drop_ambient]}
    return client


def _finished(response: ModelResponse, model: str) -> None:
    """Refuse a response that arrived with HTTP 200 and is no answer.

    Raises:
        ClaudeApiError: If Claude declined, or its output never matched the schema.
    """
    reason = (response.provider_details or {}).get("finish_reason")
    if reason == "refusal":
        raise ClaudeApiError(model, DECLINED, account=False, response=response)
    if reason == "schema_enforcement_failed":
        raise ClaudeApiError(model, CUT_OFF, account=False, response=response)


def _pause(error: ModelAPIError, pause: float) -> float | None:
    """How long to wait before the same request goes out again; None when it must not."""
    if isinstance(error, ModelQuotaExceededError) or error.in_stream:
        return None
    if isinstance(error, ModelHTTPError):
        if error.status_code not in REFUSED_FOR_NOW or (error.headers or {}).get("x-should-retry") == "false":
            return None
    elif not (isinstance(error, ModelConnectionError) and error.phase in {"pool", "connect"}):
        return None
    wait = pause if error.retry_after is None else error.retry_after
    return wait if wait <= LONGEST_PAUSE else None


async def _asked[T](send: Callable[[], Awaitable[T]]) -> T:
    """What `send` brings, sent again after a pause as long as nobody was billed for it.

    Raises:
        ModelAPIError: If it was billed, or may have been, or failed the last time too.
    """
    for pause in PAUSES:
        try:
            return await send()
        except ModelAPIError as error:
            if (wait := _pause(error, pause)) is None:
                raise
        await asyncio.sleep(wait)
    return await send()


@contextlib.contextmanager
def _plain_words(model: str) -> Generator[None]:
    """Turn a failure the person can act on into its sentence; leave every other one to hz.

    Raises:
        ClaudeApiError: For used-up credits, a refused key, a model the account may not use, or a busy API.
        ModelHTTPError: For every other failure, as it came.
    """
    try:
        yield
    except ModelQuotaExceededError:
        raise ClaudeApiError(model, NO_CREDITS) from None
    except (ModelRateLimitError, ModelOverloadedError):
        raise ClaudeApiError(model, BUSY) from None
    except ModelHTTPError as error:
        if error.status_code == 401:  # noqa: PLR2004 - HTTP's own numbers
            raise ClaudeApiError(model, KEY_REFUSED) from None
        if error.status_code == 403:  # noqa: PLR2004
            raise ClaudeApiError(model, NOT_ALLOWED) from None
        raise


class ClaudeModel(AnthropicModel):
    """Pydantic AI's Anthropic model with the end of an answer checked and failures in plain words."""

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        """One request; an answer only when Claude finished it."""
        with _plain_words(self.model_name):
            ask = super().request
            response = await _asked(lambda: ask(messages, model_settings, model_request_parameters))
        _finished(response, self.model_name)
        return response

    @contextlib.asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncGenerator[StreamedResponse]:
        """One streamed request; how it ended is known, and checked, once it has been read.

        Yields:
            The response while it arrives.
        """
        with _plain_words(self.model_name):
            ask = super().request_stream
            async with contextlib.AsyncExitStack() as opened:
                # Only the opening is tried again: from then on it is an answer, and Anthropic counts it.
                streamed = await _asked(
                    lambda: opened.enter_async_context(
                        ask(messages, model_settings, model_request_parameters, run_context)
                    )
                )
                yield streamed
        _finished(streamed.get(), self.model_name)


def build(model: str, settings: AnthropicSettings, *, key: str) -> ClaudeModel:
    """The model `model` on `key`, ready and not yet called."""
    client = AsyncAnthropic(
        api_key=key,
        base_url=settings.base_url,
        http_client=_http_client(local=settings.local, key=key),
        max_retries=0,  # `_asked` knows what may be sent again
    )
    own = AnthropicProvider.model_profile(model) or {}
    known = own if own.get("thinking_always_enabled") or not model.endswith("-5-6") else None
    return ClaudeModel(
        model,
        provider=AnthropicProvider(anthropic_client=client),
        profile=known or AnthropicProvider.model_profile(NEWEST_KNOWN),
    )
