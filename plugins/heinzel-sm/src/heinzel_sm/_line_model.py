"""The option as a Pydantic AI model: it learns which chat and which turn asks, and says one text.

Apart from `_line_option.py`, for only a turn needs Pydantic AI.
"""

from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable, Sequence
from contextlib import asynccontextmanager
from typing import Any, Final

from heinzel import HeinzelError
from pydantic_ai._run_context import get_current_run_context  # pyright: ignore[reportPrivateImportUsage]
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextContent,
    TextPart,
    ToolCallPart,
    UserContent,
    UserPromptPart,
)
from pydantic_ai.models import CompletedStreamedResponse, Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.settings import ModelSettings
from pydantic_ai.tools import RunContext

type Answers = Callable[[str, str, Iterable[str]], Awaitable[str]]
"""From the chat, the turn and the texts of the request to what stands in the chat."""
_NO_TURN: Final = "hz did not say which message this is about; the line reads it when the next one comes"


class LineModel(Model):
    """Says what `answers` makes of a turn."""

    def __init__(self, name: str, answers: Answers) -> None:
        """Nothing is asked yet."""
        super().__init__()
        self._name, self._answers = name, answers

    @property
    def model_name(self) -> str:
        """The id hz shows."""
        return self._name

    @property
    def system(self) -> str:
        """Who makes it."""
        return "sm-line"

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        """Answer a turn nobody watches: hz then hands no run over, and Pydantic AI has it at hand itself."""
        del model_settings
        return await self._response(messages, model_request_parameters, get_current_run_context())

    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncGenerator[StreamedResponse]:
        """The same for a page that watches.

        Yields:
            The whole answer, as a stream.
        """
        del model_settings
        said = await self._response(messages, model_request_parameters, run_context or get_current_run_context())
        yield CompletedStreamedResponse(said, model_request_parameters=model_request_parameters, replay_events=True)

    async def _response(
        self, messages: list[ModelMessage], parameters: ModelRequestParameters, run: RunContext[Any] | None
    ) -> ModelResponse:
        """The answer in the shape hz asks for.

        Raises:
            HeinzelError: If hz did not say which turn this is.
        """
        deps = run.deps if run is not None else None
        chat, turn = getattr(deps, "session_id", None), getattr(deps, "turn_id", None)
        if not isinstance(chat, str) or not isinstance(turn, str) or not chat or not turn:
            raise HeinzelError(_NO_TURN)
        text = await self._answers(chat, turn, _asked(messages))
        if parameters.output_tools:
            parts = [ToolCallPart(parameters.output_tools[0].name, {"report": text})]
            return ModelResponse(parts=parts, model_name=self._name)
        return ModelResponse(parts=[TextPart(text)], model_name=self._name)


def _asked(messages: list[ModelMessage]) -> list[str]:
    """The words of the newest request that has any."""
    for message in reversed(messages):
        if isinstance(message, ModelRequest):
            found = [_text(part.content) for part in message.parts if isinstance(part, UserPromptPart)]
            if any(found):
                return found
    return []


def _text(content: str | Sequence[UserContent]) -> str:
    if isinstance(content, str):
        return content
    words = [
        each if isinstance(each, str) else each.content for each in content if isinstance(each, (str, TextContent))
    ]
    return "\n".join(words)
