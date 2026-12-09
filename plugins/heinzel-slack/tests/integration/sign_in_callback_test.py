"""Slack's return reaches a real one-shot listener on this computer, and the sign-in is registered with Core."""

import socket
import urllib.error
import urllib.request

import pytest
from heinzel.kernel import SignInLet

from heinzel_slack import module
from heinzel_slack._sign_in import GRANTS, Callback

pytestmark = pytest.mark.integration


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def get(url: str) -> tuple[int, str, str]:
    try:
        with urllib.request.urlopen(url, timeout=5) as reply:  # noqa: S310 - a local test address
            return (
                reply.status,
                reply.read().decode(),
                reply.headers.get("Cache-Control", ""),
            )
    except urllib.error.HTTPError as error:
        with error:
            return (
                error.code,
                error.read().decode(),
                error.headers.get("Cache-Control", ""),
            )


def test_the_listener_takes_only_the_matching_return_and_then_stops():
    port = free_port()
    callback = Callback(port, "st4te")
    callback.serve()
    try:
        assert get(f"http://127.0.0.1:{port}/auth/slack?code=c0de&state=wrong")[0] == 400
        assert not callback.done.is_set()
        status, text, cache = get(f"http://127.0.0.1:{port}/auth/slack?code=c0de&state=st4te")
        assert (status, cache) == (200, "no-store")
        assert "c0de" not in text
        assert callback.done.wait(1)
        assert callback.result == ("c0de", "")
        assert get(f"http://127.0.0.1:{port}/auth/slack?code=again&state=st4te")[0] == 400
    finally:
        callback.close()
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/auth/slack", timeout=2)  # noqa: S310


def test_a_taken_port_is_said_plainly():
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        with pytest.raises(Exception, match="slack.redirect_port"):
            Callback(port, "st4te")


def test_the_sign_in_is_declared_with_its_grants():
    lets = [let for let in module.lets if isinstance(let, SignInLet)]
    assert [let.name for let in lets] == ["slack"]
    assert lets[0].grants == GRANTS
