# Notes for developers

## Two changes this plugin waits for in hz

Both were found with hz 0.9.99rc72. Nothing breaks without them. The tests at the end fail there today, for exactly
these two reasons, and pass once hz has the changes.

### 1. A reply appears only when it is finished

- **Place:** `src/heinzel/modules/heinzel/_reply_stream.py`, `ReplyStream.on_event`, `_start` and `_delta`.
- **Cause:** they follow the arguments of an output *tool call* only. A Claude model with adaptive thinking takes no
  forced tool choice, so Pydantic AI asks for the typed outcome as JSON text (`output_config.format`). That arrives as
  `TextPart` and `TextPartDelta`, and `FinalResultEvent.tool_name` is None.
- **Change:** follow text parts too, and take the part that is open when a `FinalResultEvent` without a tool name comes.
  `reply_text` already reads the JSON so far, and returns None for ordinary text before a tool call.

### 2. Thinking uses up the room for the answer

- **Place:** `src/heinzel/services/ai/_models.py`, `effort_settings`, last line: `"max_tokens": OUTPUT_TOKENS`.
- **Cause:** `OUTPUT_TOKENS` (16,384) is meant to be the room besides thinking. For `budget` models hz adds the thinking
  on top. For `adaptive` models it doesn't, though the API counts their thinking in `max_tokens` as well.
- **Change:** `EFFORT_BUDGETS[effort] + OUTPUT_TOKENS` for `adaptive` too. `tests/unit/kernel/ai_models_test.py` expects
  the old number and changes with it. This plugin was tried with up to 80,383 tokens against the scripted server,
  streamed and whole; the real API was not asked.

### The tests

```python
import asyncio
import json

import pytest
from pydantic_ai import Agent, NativeOutput
from pydantic_ai.models.function import FunctionModel

from heinzel import ModelOffer
from heinzel.kernel.ai._ai_models import EFFORT_BUDGETS, OUTPUT_TOKENS, effort_settings
from heinzel.modules.heinzel._engine import Outcome
from heinzel.modules.heinzel._reply_stream import ReplyStream


def test_a_reply_that_comes_as_json_text_streams_too():
    sent = []

    async def chunks(_messages, _info):
        raw = json.dumps({"report": "Answered", "summary": "Hello, word by word"})
        for index in range(0, len(raw), 5):
            yield raw[index : index + 5]

    async def run():
        relay = ReplyStream(lambda kind, data: sent.append((kind, dict(data))))
        agent = Agent(FunctionModel(stream_function=chunks), output_type=NativeOutput(Outcome), capabilities=[relay])
        async with agent.iter("hello") as turn:
            async for _ in turn:
                pass
        return turn.result.output

    assert asyncio.run(run()).summary == "Hello, word by word"
    assert len(sent) > 3
    assert "".join(data["text"] for _, data in sent) == "Hello, word by word"


@pytest.mark.parametrize("effort", ["low", "medium", "high", "xhigh", "max"])
def test_an_adaptive_model_has_room_for_its_thinking_and_the_whole_answer(effort):
    offer = ModelOffer(id="big", thinking="adaptive", efforts=[effort])
    assert effort_settings(offer, effort)["max_tokens"] >= EFFORT_BUDGETS[effort] + OUTPUT_TOKENS
```

## Try it without an account

`tests/fixtures/messages_api.py` is a scripted Messages API that also runs as a program:

```shell
python tests/fixtures/messages_api.py 8965 requests.jsonl          # answers, after one look with a tool
python tests/fixtures/messages_api.py 8965 requests.jsonl credits  # an account without credits
```

Point a throwaway hz with its own home folder at it with `HZ_ANTHROPIC__BASE_URL=http://127.0.0.1:8965`,
`HZ_SYSTEM_CREDENTIAL__BACKEND=environment` and `HZ_CREDENTIAL_ANTHROPIC_API_KEY=sk-ant-made-up`.
