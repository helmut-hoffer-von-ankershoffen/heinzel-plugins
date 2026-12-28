"""Signing in to Slack from the app: missing scopes, the consent address, and replacing the bot token (fakes only)."""

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from heinzel import HeinzelError
from heinzel.kernel import SignInProgress

from heinzel_slack import SlackSettings
from heinzel_slack._sign_in import (
    CLIENT_SECRET,
    GRANTS,
    PASTED,
    PEOPLE_EMAIL,
    Callback,
    SlackSignIn,
    consent_url,
    installed,
    redirect_uri,
    scopes,
    user_scopes,
)
from heinzel_slack._slack import APP_TOKEN, BOT_TOKEN

pytestmark = pytest.mark.unit

CLIENT = "1234567890.1234567890"
OLD = "xoxb-old-token"
NEW = "xoxb-new-token"
BASE = [
    "channels:history",
    "channels:read",
    "chat:write",
    "im:history",
    "im:write",
    "users:read",
]


@dataclass
class Keychain:
    values: dict[str, str] = field(default_factory=dict)

    def get(self, let: Any) -> str | None:
        return self.values.get(let.name)

    def has(self, let: Any) -> bool:
        return let.name in self.values

    def require(self, let: Any) -> str:
        if let.name not in self.values:
            raise HeinzelError(f"missing {let.name}")
        return self.values[let.name]

    def set(self, let: Any, value: str) -> None:
        self.values[let.name] = value

    def delete(self, let: Any) -> bool:
        return self.values.pop(let.name, None) is not None


@dataclass
class Editor:
    written: dict[str, object] = field(default_factory=dict)

    def write(self, key: str, value: object, scope: str = "user") -> Path:
        self.written[key] = value
        return Path("/dev/null")


@dataclass
class View:
    chat: str | None = "slack"

    def bound(self, capability: str) -> str | None:
        return self.chat if capability == "chat" else None


class FakeCallback:
    """Slack's return without a socket: answers as soon as it is served."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.served = False
        self.closed = False
        self.inner: Callback | None = None

    def __call__(self, port: int, state: str) -> "FakeCallback":
        self.port, self.state = port, state
        self.done = threading.Event()
        self.result: tuple[str, str] | None = None
        return self

    def serve(self) -> None:
        self.served = True

    def answer_with(self, path: str) -> None:
        self.inner = Callback.__new__(Callback)
        self.inner.state, self.inner.done, self.inner.result = (
            self.state,
            self.done,
            None,
        )
        self.inner.answer(path)
        self.result = self.inner.result

    def close(self) -> None:
        self.closed = True


def provider(tmp_path: Path, keys: dict[str, str] | None = None, **settings: object) -> SlackSignIn:
    config = SlackSettings(**{"client_id": CLIENT, "team": "T0TEAM001", **settings})  # type: ignore[arg-type]
    keychain = Keychain(dict(keys if keys is not None else {"client-secret": "s3cret", "bot-token": OLD}))
    sign_in = SlackSignIn(config, keychain, Editor(), View(), SimpleNamespace(state_dir=tmp_path))  # type: ignore[arg-type]
    sign_in.held = lambda token, timeout: set(BASE)
    return sign_in


def by_id(status) -> dict[str, tuple[str, bool]]:
    return {s.grant.id: (s.state, s.needed) for s in status.grants}


def reply(**over: object) -> dict[str, Any]:
    return {
        "ok": True, "token_type": "bot", "access_token": NEW, "scope": ",".join([*BASE, "users:read.email"]),
        "team": {"id": "T0TEAM001", "name": "Fictional Co"}, "app_id": "A0APP0001", "authed_user": {"id": "U0OWNER01"},
        **over,
    }  # fmt: skip


# --- missing scopes -----------------------------------------------------------


def test_a_token_from_the_old_manifest_lacks_the_email_scope_a_feature_needs(tmp_path, monkeypatch):
    from heinzel_slack._adapter import SlackChatAdapter

    monkeypatch.setattr(SlackChatAdapter, "message_person", lambda self: None, raising=False)
    status = provider(tmp_path).status(live=True)
    assert status.signed_in is True
    assert status.live is True
    assert by_id(status) == {
        "chat-write": ("granted", True),
        "chat-read": ("granted", True),
        "read-as-me": ("missing", False),
        "send-as-me": ("missing", False),
        PEOPLE_EMAIL: ("missing", True),
    }


def test_finding_people_is_not_needed_until_the_feature_exists(tmp_path, monkeypatch):
    from heinzel_slack._adapter import SlackChatAdapter

    monkeypatch.delattr(SlackChatAdapter, "message_person", raising=False)
    assert by_id(provider(tmp_path).status(live=True))[PEOPLE_EMAIL] == (
        "missing",
        False,
    )


def test_nothing_is_needed_when_slack_does_not_serve_chat(tmp_path):
    sign_in = provider(tmp_path)
    sign_in._view = View(chat=None)  # type: ignore[assignment]
    assert not any(needed for _, needed in by_id(sign_in.status(live=True)).values())


def test_offline_status_uses_the_last_known_scopes_and_says_unknown_before_any(
    tmp_path,
):
    sign_in = provider(tmp_path)
    assert {state for state, _ in by_id(sign_in.status(live=False)).values()} == {"unknown"}
    sign_in.status(live=True)  # remembers what Slack said
    assert by_id(sign_in.status(live=False))[PEOPLE_EMAIL][0] == "missing"


def test_a_refused_token_is_not_signed_in(tmp_path):
    sign_in = provider(tmp_path)

    def refused(token: str, timeout: float) -> set[str]:
        raise HeinzelError("Slack refused the bot token (invalid_auth); sign in to Slack again")

    sign_in.held = refused
    status = sign_in.status(live=True)
    assert status.signed_in is False
    assert "invalid_auth" in status.problem


def test_without_client_credentials_it_says_exactly_what_to_do(tmp_path):
    status = provider(tmp_path, keys={}, client_id="").status(live=False)
    assert status.tool == "missing"
    assert "slack.client_id" in status.install
    assert "hz system credential set client-secret --service slack" in status.install
    assert status.signed_in is False


def test_app_settings_that_oauth_cannot_change_are_named_with_the_redirect_url(
    tmp_path,
):
    status = provider(tmp_path).status(live=False)
    said = getattr(status, "configure", "") or status.problem
    assert redirect_uri(8749) in said
    assert "app-level token" in said
    if hasattr(status, "configure_url"):
        assert status.configure_url == "https://api.slack.com/apps"


# --- the consent address ------------------------------------------------------


def test_the_consent_address_asks_for_the_held_scopes_plus_the_extra_one():
    url = consent_url(
        CLIENT,
        scopes({"chat-write", "chat-read", PEOPLE_EMAIL}),
        "st4te",
        redirect_uri(8749),
        "T0TEAM001",
    )
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://slack.com/oauth/v2/authorize"
    assert query["scope"] == [
        "chat:write,im:write,channels:history,channels:read,im:history,users:read,users:read.email"
    ]
    assert query["client_id"] == [CLIENT]
    assert query["state"] == ["st4te"]
    assert query["redirect_uri"] == ["http://localhost:8749/auth/slack"]
    assert query["team"] == ["T0TEAM001"]
    assert "secret" not in url.lower()
    assert "user_scope" not in query  # never acts as the person


def test_every_scope_is_declared_once_and_the_defaults_are_the_old_manifest():
    assert sorted(scopes(g.id for g in GRANTS if g.default)) == BASE
    assert scopes([PEOPLE_EMAIL]) == ["users:read.email"]


def test_sign_in_reports_the_consent_page_with_the_extra_scope_and_never_the_secret(
    tmp_path,
):
    sign_in = provider(tmp_path)
    callback = FakeCallback("")
    sign_in.callback = callback  # type: ignore[assignment]
    sign_in.exchange = lambda *args: reply()
    seen: list[SignInProgress] = []

    def progress(page: SignInProgress) -> None:
        seen.append(page)
        callback.answer_with(f"/auth/slack?code=c0de&state={callback.state}")

    outcome = sign_in.sign_in(
        frozenset({"chat-write", "chat-read", PEOPLE_EMAIL}),
        progress,
        threading.Event(),
    )
    assert outcome.state == "succeeded"
    assert len(seen) == 1
    assert seen[0].finish_on == "host"
    assert "users%3Aread.email" in seen[0].url
    assert "s3cret" not in seen[0].url
    assert callback.served and callback.closed


# --- the return and token replacement ----------------------------------------


def test_consent_replaces_the_stored_bot_token_and_remembers_the_scopes(tmp_path):
    sign_in = provider(tmp_path)
    calls: list[tuple[object, ...]] = []

    def exchange(*args: object) -> dict[str, Any]:
        calls.append(args)
        return reply()

    sign_in.exchange = exchange
    outcome = sign_in._finish("c0de", "s3cret", redirect_uri(8749))
    assert outcome.state == "succeeded"
    assert outcome.account == "Fictional Co"
    assert sign_in._credentials.get(BOT_TOKEN) == NEW  # type: ignore[attr-defined]
    assert calls == [(CLIENT, "s3cret", "c0de", redirect_uri(8749), 30.0)]
    record = json.loads((tmp_path / "slack" / "sign-in.json").read_text())
    assert "users:read.email" in record["scopes"]
    assert NEW not in json.dumps(record) and "s3cret" not in json.dumps(record)
    assert record["app"] == "A0APP0001"
    assert by_id(sign_in.status(live=False))[PEOPLE_EMAIL][0] == "granted"
    assert sign_in.settings_page() == "https://api.slack.com/apps/A0APP0001/oauth"


def test_a_token_for_another_workspace_is_never_stored(tmp_path):
    sign_in = provider(tmp_path)
    sign_in.exchange = lambda *args: reply(team={"id": "T0OTHER01", "name": "Elsewhere"})
    outcome = sign_in._finish("c0de", "s3cret", redirect_uri(8749))
    assert outcome.state == "failed"
    assert sign_in._credentials.get(BOT_TOKEN) == OLD  # type: ignore[attr-defined]


def test_a_first_sign_in_fills_in_whose_slack_it_is(tmp_path):
    sign_in = provider(tmp_path, keys={"client-secret": "s3cret"}, team="")
    sign_in.exchange = lambda *args: reply()
    assert sign_in._finish("c0de", "s3cret", redirect_uri(8749)).state == "succeeded"
    assert sign_in._editor.written == {
        "slack.team": "T0TEAM001",
        "slack.owner": "U0OWNER01",
        "slack.bot_enabled": True,
    }  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "answer",
    [
        {"ok": False, "error": "invalid_code"},
        {"ok": True, "token_type": "user", "access_token": "xoxp-person"},
        {"ok": True, "token_type": "bot", "access_token": "xoxp-person"},
    ],
)
def test_anything_but_a_bot_token_is_refused(answer):
    with pytest.raises(HeinzelError):
        installed(answer)


def test_the_installed_reply_never_shows_its_token():
    assert NEW not in repr(installed(reply()))


@pytest.mark.parametrize(
    ("path", "status", "result"),
    [
        ("/auth/slack?code=c0de&state=good", 200, ("c0de", "")),
        ("/auth/slack?error=access_denied&state=good", 200, ("", "declined")),
        ("/auth/slack?code=c0de&state=bad", 400, None),
        ("/auth/slack?code=c0de&state=good&state=good", 400, None),
        ("/auth/slack?code=c0de", 400, None),
        ("/elsewhere?code=c0de&state=good", 400, None),
        ("/auth/slack?state=good", 400, None),
    ],
)
def test_only_the_matching_state_ends_the_sign_in_and_nothing_is_echoed(path, status, result):
    callback = Callback.__new__(Callback)
    callback.state, callback.done, callback.result = "good", threading.Event(), None
    code, text = callback.answer(path)
    assert (code, callback.result) == (status, result)
    assert "c0de" not in text and "good" not in text


def test_a_declined_consent_changes_nothing(tmp_path):
    sign_in = provider(tmp_path)
    callback = FakeCallback("")
    sign_in.callback = callback  # type: ignore[assignment]
    sign_in.exchange = lambda *args: pytest.fail("no exchange after a refusal")
    outcome = sign_in.sign_in(
        frozenset({PEOPLE_EMAIL}),
        lambda page: callback.answer_with(f"/auth/slack?error=access_denied&state={callback.state}"),
        threading.Event(),
    )
    assert outcome.state == "failed"
    assert sign_in._credentials.get(BOT_TOKEN) == OLD  # type: ignore[attr-defined]


def test_a_stopped_sign_in_ends_cancelled_and_stops_listening(tmp_path):
    sign_in = provider(tmp_path)
    callback = FakeCallback("")
    sign_in.callback = callback  # type: ignore[assignment]
    stop = threading.Event()
    outcome = sign_in.sign_in(frozenset({PEOPLE_EMAIL}), lambda page: stop.set(), stop)
    assert outcome.state == "cancelled"
    assert callback.closed


def test_sign_out_removes_the_bot_token_only(tmp_path):
    sign_in = provider(
        tmp_path,
        keys={"client-secret": "s3cret", "bot-token": OLD, "app-token": "xapp-1"},
    )
    assert "removed" in sign_in.sign_out()
    keys = sign_in._credentials  # type: ignore[attr-defined]
    assert not keys.has(BOT_TOKEN) and keys.has(APP_TOKEN) and keys.has(CLIENT_SECRET)


# --- the Slack client is loaded late ---------------------------------------------


def test_a_client_that_cannot_load_stops_the_sign_in_before_the_person_consents(tmp_path, monkeypatch):
    from heinzel_slack import _late, _sign_in

    def refuse() -> None:
        raise _late.ClientUnavailable("Restart Heinzel, then try again")

    monkeypatch.setattr(_sign_in, "ensure_client", refuse)
    sign_in = provider(tmp_path)
    shown: list[object] = []
    outcome = sign_in.sign_in(frozenset({"chat-write"}), shown.append, threading.Event())
    assert (outcome.state, outcome.message) == ("failed", "Restart Heinzel, then try again")
    assert shown == []
    sign_in.held = _sign_in._held  # the live check says it does not know, never "signed out"
    status = sign_in.status(live=True)
    assert (status.signed_in, status.problem) == (None, "Restart Heinzel, then try again")


def test_one_consent_also_asks_for_the_persons_own_scopes():
    chosen = [g.id for g in GRANTS if g.default]
    mine = user_scopes(chosen)
    assert "search:read" in mine and "users:read.email" not in mine
    query = parse_qs(urlsplit(consent_url(CLIENT, scopes(chosen), "s", "http://localhost:1/x", as_me=mine)).query)
    assert query["scope"] == [",".join(scopes(chosen))]
    assert query["user_scope"] == [",".join(mine)]
    assert user_scopes(["chat-write"]) == []


def test_the_persons_token_is_taken_from_slacks_answer_and_never_shown():
    reply = {
        "ok": True,
        "token_type": "bot",
        "access_token": NEW,
        "scope": "chat:write",
        "authed_user": {"id": "U0OWNER01", "access_token": "xoxp-mine", "scope": "search:read"},
    }
    done = installed(reply)
    assert (done.token, done.user_token, done.user_scopes) == (NEW, "xoxp-mine", frozenset({"search:read"}))
    assert "xox" not in repr(done)
    only = installed({"ok": True, "authed_user": {"access_token": "xoxp-mine"}})
    assert (only.token, only.user_token) == ("", "xoxp-mine")
    with pytest.raises(HeinzelError):
        installed({**reply, "authed_user": {"access_token": "xoxb-not-mine"}})


def test_the_settings_offer_a_field_for_each_secret_where_heinzel_has_such_fields(tmp_path):
    status = provider(tmp_path, {"user-token": "xoxp-mine"}).status(live=False)
    offered = {s.name: s.stored for s in getattr(status, "secrets", [])}
    expected = {"user-token": True, "bot-token": False, "app-token": False, "client-secret": False}
    assert offered == (expected if "secrets" in type(status).model_fields else {})
    begins = {let.name: start for let, _, _, start in PASTED}
    assert begins == {"user-token": "xoxp-", "bot-token": "xoxb-", "app-token": "xapp-", "client-secret": ""}
    told = {s.name: s.begins for s in getattr(status, "secrets", []) if hasattr(s, "begins")}
    assert told in ({}, begins)  # a Core that knows it refuses another token before it is stored
    assert "xoxp-mine" not in status.model_dump_json()
