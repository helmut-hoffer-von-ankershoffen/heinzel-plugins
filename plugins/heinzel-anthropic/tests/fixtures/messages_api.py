"""A scripted Messages API on this computer, as strict as the real one about what the 5.6 models refuse.

It answers from a script, checks each request by the documented rules and keeps what it was sent. Started as a program
(`python messages_api.py PORT FILE`), it serves a throwaway hz and writes each request to FILE as one line of JSON.
With `credits` as a third word, the account has no credits left.
"""

import hashlib
import json
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ALWAYS_THINKING = ("claude-opus-5-6", "claude-sonnet-5-6")
SAMPLING = ("temperature", "top_p", "top_k")
BINDING_BETA = "thinking-binding-controls-2026-08-01"
CREDITS_USED_UP = (
    "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase "
    "credits."
)

Answer = dict[str, Any]
Script = Callable[[dict[str, Any], int], Answer]


class Refused(Exception):  # noqa: N818 - what the server says, not a fault of the test
    def __init__(self, status: int, kind: str, message: str) -> None:
        super().__init__(message)
        self.status, self.kind, self.message = status, kind, message


def say(text: str, *, stop: str = "end_turn") -> Answer:
    return {"content": [{"type": "text", "text": text}], "stop_reason": stop}


def call(name: str, arguments: dict[str, Any], *, stop: str = "tool_use", number: int = 1) -> Answer:
    block = {"type": "tool_use", "id": f"toolu_{number:04}", "name": name, "input": arguments}
    return {"content": [block], "stop_reason": stop}


def _bare(value: Any) -> Any:
    """`value` without what isn't part of the checked prefix: thinking blocks and cache marks."""
    if isinstance(value, list):
        return [_bare(v) for v in value if not (isinstance(v, dict) and v.get("type") == "thinking")]
    if isinstance(value, dict):
        return {k: _bare(v) for k, v in value.items() if k != "cache_control"}
    return value


def signature(body: dict[str, Any], before: int) -> str:
    """What binds a thinking block to its conversation: system, tools and every message before it."""
    prefix = [_bare(body.get("system")), _bare(body.get("tools")), _bare(body["messages"][:before])]
    return hashlib.sha256(json.dumps(prefix, sort_keys=True).encode()).hexdigest()


def problem(body: dict[str, Any], betas: str) -> str | None:
    """What the documentation says this request is refused for."""
    thinking = body.get("thinking") or {"type": "adaptive"}
    always = body["model"] in ALWAYS_THINKING
    sampling = next((name for name in SAMPLING if name in body), None)
    if always and (body.get("tool_choice") or {}).get("type") in {"any", "tool"}:
        return "tool_choice forces tool use is not compatible with this model."
    if always and thinking["type"] != "adaptive":
        return "thinking.type is not supported for this model. Use adaptive."
    if sampling:
        return f"`{sampling}` is deprecated for this model."
    if body["messages"][-1]["role"] == "assistant":
        return "This model does not support assistant message prefill."
    if "block_binding" in thinking and BINDING_BETA not in betas:
        return "thinking.adaptive.block_binding: Extra inputs are not permitted"
    return None


def check(body: dict[str, Any], betas: str) -> int:
    """Refuse what the real API refuses; how many stale thinking blocks were dropped."""
    if said := problem(body, betas):
        raise Refused(400, "invalid_request_error", said)
    stale = [
        f"messages.{index}.content.{position}"
        for index, message in enumerate(body["messages"])
        for position, block in enumerate(message["content"] if isinstance(message["content"], list) else [])
        if block.get("type") == "thinking" and block["signature"] != signature(body, index)
    ]
    binding = (body.get("thinking") or {}).get("block_binding") or {}
    if stale and binding.get("prefix_mismatch_behavior") != "drop_block":
        said = (
            f"{stale[0]}: Invalid `signature` in `thinking` block. The block is bound to a different conversation. "
            'Remove the block, or set `thinking.block_binding.prefix_mismatch_behavior` to "drop_block".'
        )
        raise Refused(400, "invalid_request_error", said)
    return len(stale)


@dataclass
class MessagesApi:
    """The server, what it was asked and how it answers."""

    script: Script = lambda _body, _number: say("OK")
    key: str = "sk-ant-made-up"
    token: str = "made-up-token"
    requests: list[dict[str, Any]] = field(default_factory=list)
    headers: list[dict[str, str]] = field(default_factory=list)
    refusals: list[str] = field(default_factory=list)
    renewals: list[dict[str, Any]] = field(default_factory=list)
    renewal: int = 200
    """How the server answers a request to renew a sign-in: its HTTP status."""
    log: Path | None = None
    cached: set[str] = field(default_factory=set)
    url: str = ""

    def answer(self, body: dict[str, Any], headers: dict[str, str]) -> Answer:
        self.requests.append(body)
        self.headers.append(headers)
        signed = headers.get("x-api-key") == self.key or headers.get("authorization") == f"Bearer {self.token}"
        if not signed:
            raise Refused(401, "authentication_error", "invalid x-api-key")
        dropped = check(body, headers.get("anthropic-beta", ""))
        answer = {**self.script(body, len(self.requests))}
        thought = {"type": "thinking", "thinking": "", "signature": signature(body, len(body["messages"]))}
        content = [thought, *answer["content"]] if answer.get("thinks", True) else answer["content"]
        usage = {"input_tokens": 12, "output_tokens": 7, **self._cache(body)}
        message = {
            "id": f"msg_{len(self.requests):04}",
            "type": "message",
            "role": "assistant",
            "model": body["model"],
            "content": content,
            "stop_reason": answer["stop_reason"],
            "stop_sequence": None,
            "usage": usage,
        }
        if dropped:
            message["input_transformations"] = [
                {
                    "type": "thinking_dropped",
                    "reason": "prefix_binding_mismatch",
                    "message_index": 0,
                    "content_index": 0,
                }
            ]
        return message

    def renew(self, body: dict[str, Any]) -> dict[str, Any]:
        """A new token for a sign-in whose token has run out."""
        self.renewals.append(body)
        if self.renewal != 200:
            raise Refused(self.renewal, "invalid_grant", "made up")
        return {"access_token": self.token, "expires_in": 3600, "refresh_token": "made-up-next"}

    def note(self, body: dict[str, Any]) -> None:
        """Write the request to the log, for a server that runs as a program."""
        if self.log is not None:
            with self.log.open("a") as file:
                file.write(json.dumps(body) + "\n")

    def _cache(self, body: dict[str, Any]) -> dict[str, int]:
        system = body.get("system")
        if not (isinstance(system, list) and any("cache_control" in block for block in system)):
            return {"cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        prefix = signature(body, 0)
        known, _ = prefix in self.cached, self.cached.add(prefix)
        return {
            "cache_creation_input_tokens": 0 if known else 900,
            "cache_read_input_tokens": 900 if known else 0,
        }


def _events(message: Answer) -> Iterator[Answer]:
    """The message as the stream sends it."""
    start = {**message, "content": [], "stop_reason": None}
    start["usage"] = {**message["usage"], "output_tokens": 1}
    yield {"type": "message_start", "message": start}
    for index, block in enumerate(message["content"]):
        if block["type"] == "text":
            empty, deltas = {**block, "text": ""}, [{"type": "text_delta", "text": block["text"]}]
        elif block["type"] == "tool_use":
            text = json.dumps(block["input"])
            empty = {**block, "input": {}}
            deltas = [{"type": "input_json_delta", "partial_json": part} for part in (text[:5], text[5:])]
        else:
            empty = {**block, "signature": ""}
            deltas = [{"type": "signature_delta", "signature": block["signature"]}]
        yield {"type": "content_block_start", "index": index, "content_block": empty}
        for delta in deltas:
            yield {"type": "content_block_delta", "index": index, "delta": delta}
        yield {"type": "content_block_stop", "index": index}
    ended = {"stop_reason": message["stop_reason"], "stop_sequence": None}
    yield {"type": "message_delta", "delta": ended, "usage": {"output_tokens": message["usage"]["output_tokens"]}}
    yield {"type": "message_stop"}


def _written(message: Answer, *, stream: bool) -> tuple[str, str]:
    """The content type and the text of an answer."""
    if not stream:
        return "application/json", json.dumps(message)
    return "text/event-stream", "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in _events(message))


def _handler(api: MessagesApi) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            headers = {name.lower(): value for name, value in self.headers.items()}
            if self.path == "/v1/oauth/token":
                self._renew(body)
                return
            try:
                message = api.answer(body, headers)
            except Refused as refused:
                api.refusals.append(refused.message)
                error = {"type": refused.kind, "message": refused.message}
                self._send(refused.status, "application/json", json.dumps({"type": "error", "error": error}))
            else:
                self._send(200, *_written(message, stream=bool(body.get("stream"))))
            api.note(body)

        def _renew(self, body: dict[str, Any]) -> None:
            try:
                self._send(200, "application/json", json.dumps(api.renew(body)))
            except Refused as refused:
                self._send(refused.status, "application/json", json.dumps({"error": refused.kind}))

        def _send(self, status: int, kind: str, text: str) -> None:
            data = text.encode()
            self.send_response(status)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(data)))
            self.send_header("retry-after", "0")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the base class's name
            """Say nothing."""

    return Handler


@contextmanager
def serving(api: MessagesApi, port: int = 0) -> Iterator[MessagesApi]:
    """Run `api` on this computer while the block runs."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _handler(api))
    api.url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield api
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def heinzel_turn(body: dict[str, Any], number: int) -> Answer:
    """A turn of hz: one look with a tool that needs nothing, when the turn has one, then the typed answer."""
    if "format" not in (body.get("output_config") or {}):
        return say("OK")
    looked = any(
        block.get("type") == "tool_result"
        for message in body["messages"]
        if isinstance(message["content"], list)
        for block in message["content"]
    )
    free = next((t["name"] for t in body.get("tools", []) if not t["input_schema"].get("required")), None)
    if not looked and free is not None:
        return call(free, {}, number=number)
    summary = "Hello from the scripted Claude" + (", after one look with a tool." if looked else ".")
    return say(json.dumps({"report": "Answered", "summary": summary}))


def no_credits(_body: dict[str, Any], _number: int) -> Answer:
    """What an account without credits gets."""
    raise Refused(400, "invalid_request_error", CREDITS_USED_UP)


if __name__ == "__main__":
    chosen = no_credits if sys.argv[3:] == ["credits"] else heinzel_turn
    with serving(MessagesApi(script=chosen, log=Path(sys.argv[2])), int(sys.argv[1])) as running:
        print(running.url, flush=True)  # noqa: T201 - a program's own output
        threading.Event().wait()
