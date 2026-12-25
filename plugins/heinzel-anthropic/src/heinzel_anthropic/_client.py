"""Pydantic AI's own Anthropic model, on a client that takes exactly the sign-in hz chose.

Three things are added to the stock model, each because the 5.6 models or hz need it:

- **The profile.** A Pydantic AI from before the 5.6 models gives them that of Claude Opus 5.5: no forced tool choice,
  no sampling settings, thinking always on, and a stale thinking block dropped with one retry.
- **The end of an answer.** `refusal` and `schema_enforcement_failed` come with HTTP 200. Neither is an answer.
- **The words.** A failure the person can do something about becomes a sentence that says what.
"""

import contextlib
import os
from collections.abc import AsyncGenerator, Generator
from typing import Any

import httpx2
from anthropic import AnthropicError, AsyncAnthropic
from anthropic.lib.credentials import WorkloadIdentityError
from heinzel import HeinzelError
from pydantic_ai import RunContext
from pydantic_ai.exceptions import (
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

from heinzel_anthropic._account import Way
from heinzel_anthropic._module import AnthropicSettings
from heinzel_anthropic._words import (
    BUSY,
    CUT_OFF,
    DECLINED,
    KEY_REFUSED,
    NO_CREDITS,
    NO_WAY_THERE,
    NOT_ALLOWED,
    SIGN_IN_ENDED,
    ClaudeApiError,
)

NEWEST_KNOWN = "claude-opus-5-5"
"""The model whose profile the 5.6 models take where Pydantic AI doesn't know them: the same rules hold for them."""
CUSTOM_HEADERS = "ANTHROPIC_CUSTOM_HEADERS"
"""Headers Anthropic's client adds to every request; people set it for a gateway of Claude Code."""
SIGN_IN_HEADERS = frozenset({"x-api-key", "authorization"})


def _ambient_headers() -> dict[str, str]:
    """The headers `ANTHROPIC_CUSTOM_HEADERS` names, parsed as Anthropic's client does, names in lower case."""
    lines = (line.partition(":") for line in os.environ.get(CUSTOM_HEADERS, "").split("\n"))
    return {name.strip().lower(): value.strip() for name, colon, value in lines if colon}


def _http_client(*, local: bool, key: str | None) -> httpx2.AsyncClient:
    """An HTTP client that sends only what hz chose: nothing from `ANTHROPIC_CUSTOM_HEADERS`, and `key` if given."""

    async def drop_ambient(request: httpx2.Request) -> None:
        for name, value in _ambient_headers().items():
            kept = [
                item for item in map(str.strip, request.headers.get(name, "").split(",")) if item not in {value, ""}
            ]
            if kept and name not in SIGN_IN_HEADERS:
                request.headers[name] = ", ".join(kept)  # e.g. `anthropic-beta`, which the request adds to
            else:
                request.headers.pop(name, None)
        if key is not None:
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
        raise ClaudeApiError(model, DECLINED, account=False)
    if reason == "schema_enforcement_failed":
        raise ClaudeApiError(model, CUT_OFF, account=False)


@contextlib.contextmanager
def _plain_words(model: str, way: Way) -> Generator[None]:
    """Turn a failure the person can act on into its sentence; leave every other one to hz.

    Raises:
        ClaudeApiError: For used-up credits, a refused sign-in, a model the account may not use, or a busy API.
        ModelConnectionError: If the network failed on the way to Claude, as it came.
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
            raise ClaudeApiError(model, KEY_REFUSED if way == "key" else SIGN_IN_ENDED) from None
        if error.status_code == 403:  # noqa: PLR2004
            raise ClaudeApiError(model, NOT_ALLOWED) from None
        raise
    except ModelConnectionError as error:
        if way == "profile" and _renewing(error):
            raise ClaudeApiError(model, NO_WAY_THERE) from None
        raise
    except AnthropicError as error:  # the sign-in of `ant`; the text may name a path, so it is never shown
        raise ClaudeApiError(model, _sign_in_failure(error)) from None


def _renewing(error: BaseException | None) -> bool:
    """Whether a failed connection was the one that renews a sign-in, not the one that asks Claude."""
    while error is not None:
        if isinstance(error, WorkloadIdentityError):
            return True
        error = error.__cause__ or error.__context__
    return False


def _sign_in_failure(error: AnthropicError) -> str:
    """Why the profile gave no token: only when it has ended does signing in again help."""
    if isinstance(error.__cause__, httpx2.HTTPError):
        return NO_WAY_THERE
    status = getattr(error, "status_code", None)
    return BUSY if isinstance(status, int) and (status == 429 or status >= 500) else SIGN_IN_ENDED  # noqa: PLR2004


class ClaudeModel(AnthropicModel):
    """Pydantic AI's Anthropic model with the end of an answer checked and failures in plain words."""

    way: Way = "key"

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        """One request; an answer only when Claude finished it."""
        with _plain_words(self.model_name, self.way):
            response = await super().request(messages, model_settings, model_request_parameters)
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
        with _plain_words(self.model_name, self.way):
            async with super().request_stream(
                messages, model_settings, model_request_parameters, run_context
            ) as streamed:
                yield streamed
        _finished(streamed.get(), self.model_name)


def build(model: str, settings: AnthropicSettings, *, key: str | None) -> ClaudeModel:
    """The model `model`, ready and not yet called: with `key` when there is one, else with the profile of `ant`.

    Raises:
        HeinzelError: If `ANTHROPIC_CUSTOM_HEADERS` holds a sign-in of its own.
        ClaudeApiError: If the profile can't be read.
    """
    if key is None and SIGN_IN_HEADERS & _ambient_headers().keys():
        msg = f"{CUSTOM_HEADERS} holds another sign-in for the Claude API. Start Heinzel without that variable."
        raise HeinzelError(msg)
    way: Way = "profile" if key is None else "key"
    http_client = _http_client(local=settings.local, key=key)
    try:
        if key is None:
            client = AsyncAnthropic(profile=settings.profile, base_url=settings.base_url, http_client=http_client)
        else:
            client = AsyncAnthropic(api_key=key, base_url=settings.base_url, http_client=http_client)
    except AnthropicError:
        raise ClaudeApiError(model, SIGN_IN_ENDED) from None
    own = AnthropicProvider.model_profile(model) or {}
    known = own if own.get("thinking_always_enabled") or not model.endswith("-5-6") else None
    built = ClaudeModel(
        model,
        provider=AnthropicProvider(anthropic_client=client),
        profile=known or AnthropicProvider.model_profile(NEWEST_KNOWN),
    )
    built.way = way
    return built
