"""One request to Brave Search: over TLS, to one host written here, with the key in one header.

It follows no redirect and asks no proxy, and no setting or variable names another host, so the key goes nowhere else.
What Brave says in an error is read for its code alone and never repeated.
"""

import http.client
import json
import re
import ssl
import time
from typing import Literal, cast
from urllib.parse import urlencode

from heinzel import WebSearchError

type Fault = Literal["no-key", "key-refused", "used-up", "too-often", "no-answer"]
"""Why Brave did not search, in hz's words."""

HOST = "api.search.brave.com"
CONTEXT = "/res/v1/llm/context"
SECONDS = 8.0
"""How long Brave may take; hz waits 20 seconds for everything together."""
MOST_BYTES = 2 * 1024 * 1024
_KEY = re.compile(r"[\x21-\x7e]{8,512}")
_OK, _PAYMENT, _FORBIDDEN, _UNAUTHORIZED, _INVALID, _LIMITED = 200, 402, 403, 401, 422, 429


def connection() -> http.client.HTTPConnection:
    """A line to Brave; tests put their own here."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # it checks the certificate and the name
    context.load_default_certs()
    return http.client.HTTPSConnection(HOST, timeout=SECONDS, context=context)


def ask(path: str, asked: dict[str, str], key: str) -> tuple[dict[str, object], int | None]:
    """What Brave answers, and how many searches it says are left this month; None when its plan has no such number.

    Raises:
        WebSearchError: If it did not search; it says why by its code alone.
    """
    if not _KEY.fullmatch(key):
        refused: Fault = "key-refused"
        raise WebSearchError(refused)
    status, said, left = _once(f"{path}?{urlencode(asked)}", key)
    if status != _OK and _fault(status, said) == "too-often":
        time.sleep(1.0)  # its window is one second; once more is enough
        status, said, left = _once(f"{path}?{urlencode(asked)}", key)
    if status != _OK:
        raise WebSearchError(_fault(status, said))
    return said, left


def _once(target: str, key: str) -> tuple[int, dict[str, object], int | None]:
    line = connection()
    silent: Fault = "no-answer"
    try:
        line.request("GET", target, headers={"Accept": "application/json", "X-Subscription-Token": key})
        answer = line.getresponse()
        body = answer.read(MOST_BYTES + 1)
        if len(body) > MOST_BYTES:
            raise WebSearchError(silent)
        return answer.status, _object(body, answer.status), _left(answer)
    except (OSError, http.client.HTTPException, ValueError):  # their words may hold the address with the words in it
        raise WebSearchError(silent) from None
    finally:
        line.close()


def _object(body: bytes, status: int) -> dict[str, object]:
    """The answer as an object; an error that is none is empty, an answer that is none is no answer.

    Raises:
        ValueError: If a good answer is no object.
    """
    try:
        said: object = json.loads(body)
    except ValueError:
        said = None
    if isinstance(said, dict):
        return cast("dict[str, object]", said)
    if status == _OK:
        msg = "no object"
        raise ValueError(msg)
    return {}


def _fault(status: int, said: dict[str, object]) -> Fault:
    error = said.get("error")
    code = str(cast("dict[str, object]", error).get("code", "")) if isinstance(error, dict) else ""
    if code == "SUBSCRIPTION_TOKEN_INVALID" or status in {_UNAUTHORIZED, _FORBIDDEN}:
        return "key-refused"
    if status == _PAYMENT or code == "QUOTA_LIMITED":
        return "used-up"
    return "too-often" if status == _LIMITED else "no-answer"


def _left(answer: http.client.HTTPResponse) -> int | None:
    """The month's number: the second one, where the plan has a limit a month."""
    try:
        most = [int(each) for each in answer.getheader("X-RateLimit-Limit", "").split(",")]
        left = [int(each) for each in answer.getheader("X-RateLimit-Remaining", "").split(",")]
    except ValueError:
        return None
    return max(0, left[1]) if len(most) > 1 and len(left) > 1 and most[1] > 0 else None
