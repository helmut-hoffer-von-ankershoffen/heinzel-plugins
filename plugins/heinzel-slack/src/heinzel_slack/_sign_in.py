# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""Sign in to Slack from the app, and add the permissions a feature needs, through Slack's own consent page.

Slack's OAuth v2 installs the person's own app with the bot scopes asked for; asking again with more scopes adds them
to the same bot token (incremental authorization). This provider builds the consent address with the app's Client
ID, a fresh `state` and exactly the scopes of the grants Core asks for, listens once on
`http://localhost:PORT/auth/slack` on this computer for Slack's return, checks the `state`, exchanges the code with
the Client Secret in the request body (never in an address), and replaces the stored bot token with the new one.

Slack does not allow PKCE for bot scopes (a PKCE redirect to localhost may only ask for user scopes), so the app
stays a confidential client: its Client Secret is kept in the keychain like the tokens. What OAuth can't change is
said in plain words with a link to the app's settings: the Redirect URL to add once, and the app-level token for
button clicks, which Slack only issues on the app's Basic Information page.

Which scopes hold comes from Slack: the `scope` of the last exchange, kept beside the plugin's state (no secret), and
with `live` the `x-oauth-scopes` header of one `auth.test`.
"""

import contextlib
import json
import secrets
import socket
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from urllib.parse import parse_qs, urlencode, urlsplit

from heinzel import ConfigEditor, Credentials, HeinzelError, Settings
from heinzel.kernel import (
    CapabilityView,
    Grant,
    GrantState,
    GrantStatus,
    SignInOutcome,
    SignInProgress,
    SignInStatus,
)

from heinzel_slack._late import ClientUnavailable, ensure_client
from heinzel_slack._module import module
from heinzel_slack._settings import SlackSettings
from heinzel_slack._slack import APP_TOKEN, BOT_TOKEN

CLIENT_SECRET = module.credential(
    "client-secret",
    purpose="Client Secret of your own Heinzelmännchen Slack app (Basic Information, App Credentials), to sign in",
    service="slack",
    required=False,
)
AUTHORIZE = "https://slack.com/oauth/v2/authorize"
CALLBACK = "/auth/slack"
APPS = "https://api.slack.com/apps"
"""Slack's list of the person's apps; `APPS/<app id>/oauth` once the app is known."""
PEOPLE_EMAIL = "people-email"
QUERY_LIMIT = 8192
"""Longest return address accepted; Slack's carries a code and the state, far less."""
LIVE = 15.0
"""Seconds the live status's one read may take."""
SECRET_HINT = "hz system credential set client-secret --service slack"  # noqa: S105 - a command, no secret

GRANTS = (
    Grant(
        id="chat-write",
        title="Message you in Slack",
        explanation="Heinzel can write to you in your direct message with your Slack app, and post where you ask.",
        capability="chat",
        modes=["write"],
        scopes=["chat:write", "im:write"],
        default=True,
    ),
    Grant(
        id="chat-read",
        title="Read your replies and invited channels",
        explanation=(
            "Heinzel can read your direct message with the app, channels the app was invited to, and people's names."
        ),
        capability="chat",
        modes=["read"],
        scopes=["channels:history", "channels:read", "im:history", "users:read"],
        default=True,
    ),
    Grant(
        id=PEOPLE_EMAIL,
        title="Find people by email address",
        explanation=(
            "Heinzel can look up a member of your workspace by email address, to message a meeting's guests for you."
        ),
        capability="chat",
        modes=["write"],
        scopes=["users:read.email"],
    ),
)
"""What signing in to Slack can allow. The first two are what the app's manifest always asked for."""


def scopes(grants: Iterable[str]) -> list[str]:
    """The bot scopes of `grants`, in declared order, each once."""
    chosen = set(grants)
    return list(dict.fromkeys(scope for grant in GRANTS if grant.id in chosen for scope in grant.scopes))


def redirect_uri(port: int) -> str:
    """Where Slack sends the browser back to on this computer; it must be a Redirect URL of the app."""
    return f"http://localhost:{port}{CALLBACK}"


def consent_url(client_id: str, asked: Iterable[str], state: str, redirect: str, team: str = "") -> str:
    """Slack's consent page asking for exactly the bot scopes `asked`; no secret is ever part of it."""
    query = {
        "client_id": client_id,
        "scope": ",".join(asked),
        "redirect_uri": redirect,
        "state": state,
    }
    if team:
        query["team"] = team
    return f"{AUTHORIZE}?{urlencode(query)}"


def states(held: set[str] | None) -> dict[str, GrantState]:
    """Each grant's state from the scopes Slack says the token holds; all unknown when nothing says."""
    if held is None:
        return {grant.id: "unknown" for grant in GRANTS}
    return {grant.id: "granted" if set(grant.scopes) <= held else "missing" for grant in GRANTS}


@dataclass(frozen=True, slots=True)
class Installed:
    """What Slack's `oauth.v2.access` answered, reduced to what is kept; the token goes to the keychain only."""

    token: str
    scopes: frozenset[str]
    team: str
    team_name: str
    app: str
    person: str

    def __repr__(self) -> str:
        """Never show the token."""
        return f"Installed(team={self.team!r}, app={self.app!r})"


def installed(reply: dict[str, Any]) -> Installed:
    """The bot installation in Slack's answer.

    Raises:
        HeinzelError: If it is not a successful bot installation.
    """
    token = reply.get("access_token")
    if not reply.get("ok") or reply.get("token_type") != "bot" or not isinstance(token, str):
        raise HeinzelError("Slack did not return a bot token; sign in to Slack again")
    if not token.startswith("xoxb-"):
        raise HeinzelError("Slack returned a token that is not a bot token; sign in to Slack again")
    team = reply.get("team")
    team_obj = cast("dict[str, Any]", team) if isinstance(team, dict) else {}
    person = reply.get("authed_user")
    person_obj = cast("dict[str, Any]", person) if isinstance(person, dict) else {}
    granted = str(reply.get("scope") or "")
    return Installed(
        token=token,
        scopes=frozenset(s for s in granted.split(",") if s),
        team=str(team_obj.get("id") or ""),
        team_name=str(team_obj.get("name") or ""),
        app=str(reply.get("app_id") or ""),
        person=str(person_obj.get("id") or ""),
    )


class Callback:
    """One return from Slack on this computer: the first request with this sign-in's `state` ends it.

    The page never echoes a parameter, every reply is `no-store`, and anything but a GET of `CALLBACK` is refused.
    """

    def __init__(self, port: int, state: str) -> None:
        """Bind `localhost:port` (IPv4, and IPv6 where the computer has it); nothing is served until `serve`.

        Raises:
            HeinzelError: If the port is taken.
        """
        self.state = state
        self.result: tuple[str, str] | None = None
        self.done = threading.Event()
        self._servers: list[ThreadingHTTPServer] = []
        handler = self._handler()
        try:
            self._servers.append(ThreadingHTTPServer(("127.0.0.1", port), handler))
        except OSError:
            msg = (
                f"Port {port} on this computer is taken, so Slack can't return to Heinzel; "
                "free it or change slack.redirect_port"
            )
            raise HeinzelError(msg) from None
        with contextlib.suppress(OSError):

            class V6(ThreadingHTTPServer):
                address_family = socket.AF_INET6

            self._servers.append(V6(("::1", port), handler))

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        callback = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002, PLR6301 - never log a code
                del format, args

            def _reply(self, status: int, text: str) -> None:
                body = text.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802 - the stdlib's name
                self._reply(*callback.answer(self.path))

        return Handler

    def answer(self, path: str) -> tuple[int, str]:
        """Take Slack's return at `path`: the code, or the person's refusal; anything else changes nothing."""
        parts = urlsplit(path)
        if parts.path != CALLBACK or len(parts.query) > QUERY_LIMIT or self.done.is_set():
            return 400, "There is no matching Slack sign-in here."
        query = parse_qs(parts.query, keep_blank_values=True)
        state = query.get("state", [])
        if len(state) != 1 or not secrets.compare_digest(state[0].encode(), self.state.encode()):
            return 400, "There is no matching Slack sign-in here."
        if "error" in query:
            self.result = ("", "declined")
            self.done.set()
            return 200, "Slack was not allowed. Return to Heinzel."
        code = query.get("code", [])
        if len(code) != 1 or not code[0]:
            return (
                400,
                "Slack's return was incomplete. Return to Heinzel and try again.",
            )
        self.result = (code[0], "")
        self.done.set()
        return 200, "Signed in. Return to Heinzel."

    def serve(self) -> None:
        """Answer requests in background threads until `close`."""
        for server in self._servers:
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()

    def close(self) -> None:
        """Stop listening."""
        for server in self._servers:
            server.shutdown()
            server.server_close()


def _exchange(client_id: str, secret: str, code: str, redirect: str, timeout: float) -> dict[str, Any]:
    """`oauth.v2.access`: the Client ID and Secret travel as HTTP basic auth, the code in the body."""
    ensure_client()
    from heinzel_slack._sdk import sdk_proxy, sdk_web_client  # noqa: PLC0415 - loaded by ensure_client
    from heinzel_slack._vendor.slack_sdk.errors import SlackApiError  # noqa: PLC0415 - the same

    client = sdk_web_client(proxy=sdk_proxy(), timeout=max(1, int(timeout)))
    try:
        reply = client.oauth_v2_access(client_id=client_id, client_secret=secret, code=code, redirect_uri=redirect)
    except SlackApiError as error:
        found = error.response.get("error", "unknown") if error.response is not None else "unknown"
        raise HeinzelError(f"Slack refused the sign-in ({found})") from None
    except Exception as error:  # noqa: BLE001 - never expose a transport error that may carry the code
        raise HeinzelError(f"Slack did not answer the sign-in ({type(error).__name__})") from None
    data = reply.data
    return cast("dict[str, Any]", data) if isinstance(data, dict) else {}


def _held(token: str, timeout: float) -> set[str]:
    """The bot token's scopes, from the `x-oauth-scopes` header of one `auth.test`.

    Raises:
        HeinzelError: If Slack refuses the token or does not answer, or the Slack client cannot be loaded.
    """
    ensure_client()
    from heinzel_slack._sdk import sdk_proxy, sdk_web_client  # noqa: PLC0415 - loaded by ensure_client
    from heinzel_slack._vendor.slack_sdk.errors import SlackApiError  # noqa: PLC0415 - the same

    client = sdk_web_client(proxy=sdk_proxy(), token=token, timeout=max(1, int(timeout)))
    try:
        reply = client.auth_test()
    except SlackApiError as error:
        found = error.response.get("error", "unknown") if error.response is not None else "unknown"
        raise HeinzelError(f"Slack refused the bot token ({found}); sign in to Slack again") from None
    except Exception as error:  # noqa: BLE001 - never expose a transport error
        raise HeinzelError(f"Slack did not answer ({type(error).__name__})") from None
    headers = {str(k).lower(): v for k, v in (reply.headers or {}).items()}
    raw = headers.get("x-oauth-scopes", "")
    value = raw[0] if isinstance(raw, list) and raw else raw
    return {s.strip() for s in str(value).split(",") if s.strip()}


class SlackSignIn:
    """Signs in to Slack through its consent page; the kernel injects settings, keychain, config and bindings."""

    def __init__(
        self,
        settings: SlackSettings,
        credentials: Credentials,
        editor: ConfigEditor,
        view: CapabilityView,
        hz: Settings,
    ) -> None:
        """Read nothing yet."""
        self._settings = settings
        self._credentials = credentials
        self._editor = editor
        self._view = view
        self._record = hz.state_dir / "slack" / "sign-in.json"
        self.exchange: Callable[[str, str, str, str, float], dict[str, Any]] = _exchange
        self.held: Callable[[str, float], set[str]] = _held
        self.callback: Callable[[int, str], Callback] = Callback

    # --- what is known -------------------------------------------------------

    def _recorded(self) -> dict[str, Any]:
        try:
            data = json.loads(self._record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return cast("dict[str, Any]", data) if isinstance(data, dict) else {}

    def _remember(self, scopes_held: Iterable[str], **known: str) -> None:
        record = {
            **self._recorded(),
            **{k: v for k, v in known.items() if v},
            "scopes": sorted(scopes_held),
        }
        self._record.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._record.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
        tmp.replace(self._record)

    def settings_page(self) -> str:
        """The app's OAuth & Permissions page once its id is known, else the list of the person's apps."""
        app = str(self._recorded().get("app") or "")
        return f"{APPS}/{app}/oauth" if app.isalnum() else APPS

    def _needed(self) -> set[str]:
        """What is in use now: both message grants when Slack serves chat, and finding people when that feature is."""
        if self._view.bound("chat") != "slack":
            return set()
        from heinzel_slack._adapter import SlackChatAdapter  # noqa: PLC0415 - the adapter builds on the service

        needed = {"chat-write", "chat-read"}
        if callable(getattr(SlackChatAdapter, "message_person", None)):
            needed.add(PEOPLE_EMAIL)
        return needed

    def _missing_setup(self) -> str:
        """What the person must give Heinzel before it can sign in; empty when nothing."""
        lacks = []
        if not self._settings.client_id:
            lacks.append("set slack.client_id (Settings, Slack, advanced settings)")
        if not self._credentials.has(CLIENT_SECRET):
            lacks.append(f"store the Client Secret: {SECRET_HINT}")
        if not lacks:
            return ""
        return f"From your Slack app's Basic Information page, App Credentials: {'; '.join(lacks)}."

    def _configure(self) -> str:
        """What only the app's settings page can change, while a sign-in has not shown it is done."""
        parts = []
        if not self._recorded().get("redirect"):
            parts.append(
                f"In your Slack app, OAuth & Permissions, add the Redirect URL "
                f"{redirect_uri(self._settings.redirect_port)} and save"
            )
        if not self._credentials.has(APP_TOKEN):
            parts.append(
                "for button clicks, create an app-level token with the scope connections:write on Basic "
                "Information and store it: hz system credential set app-token --service slack"
            )
        return "; ".join(parts) + "." if parts else ""

    def status(self, *, live: bool) -> SignInStatus:
        """Whether a bot token is stored and which scopes it holds: the last sign-in's, or Slack's with `live`."""
        needed = self._needed()
        token = self._credentials.get(BOT_TOKEN)
        recorded = self._recorded().get("scopes")
        held = {str(s) for s in cast("list[object]", recorded)} if token and isinstance(recorded, list) else None
        signed_in: bool | None = bool(token)
        problem = ""
        if token and live:
            try:
                held = self.held(token, LIVE)
                self._remember(held)
            except ClientUnavailable as exc:  # says nothing about the token
                problem, signed_in = str(exc), None
            except HeinzelError as exc:
                problem = str(exc)
                signed_in = None if "did not answer" in problem else False
        found = states(held)
        grants = [GrantStatus(grant=g, state=found[g.id], needed=g.id in needed) for g in GRANTS]
        account = str(self._recorded().get("team_name") or "") if token else ""
        configure = self._configure()
        fields = SignInStatus.model_fields
        if "configure" in fields and "configure_url" in fields:
            extra: dict[str, str] = {
                "configure": configure,
                "configure_url": self.settings_page() if configure else "",
            }
        else:  # a Core before 0.9.78 has no field for it: say it as the problem
            extra = {}
            problem = problem or configure
        setup = self._missing_setup()
        status = SignInStatus(
            signed_in=signed_in,
            account=account,
            grants=grants,
            tool="missing" if setup else "ready",
            install=setup,
            problem=problem
            or ("Heinzel needs your Slack app's Client ID and Client Secret to sign in." if setup else ""),
            live=bool(token) and live,
        )
        # Validated like every field: the words cleaned, the page one https address.
        return SignInStatus.model_validate({**status.model_dump(), **extra}) if extra else status

    # --- signing in ----------------------------------------------------------

    def sign_in(
        self,
        grants: frozenset[str],
        progress: Callable[[SignInProgress], None],
        stop: threading.Event,
    ) -> SignInOutcome:
        """Ask Slack for exactly `grants`' scopes; on consent, store the new bot token in place of the old one."""
        asked = scopes(grants)
        if not asked:
            return SignInOutcome(
                state="failed",
                message="Choose at least one thing Heinzel may do in Slack.",
            )
        if setup := self._missing_setup():
            return SignInOutcome(state="failed", message=setup)
        secret = self._credentials.require(CLIENT_SECRET)
        redirect = redirect_uri(self._settings.redirect_port)
        state = secrets.token_urlsafe(24)
        try:
            ensure_client()  # before the person consents: Slack's code is good for one exchange, soon
            callback = self.callback(self._settings.redirect_port, state)
        except HeinzelError as exc:
            return SignInOutcome(state="failed", message=str(exc))
        try:
            callback.serve()
            url = consent_url(self._settings.client_id, asked, state, redirect, self._settings.team)
            progress(SignInProgress(url=url, finish_on="host"))
            while not callback.done.wait(0.25):
                if stop.is_set():
                    return SignInOutcome(state="cancelled", message="The Slack sign-in was stopped.")
        finally:
            callback.close()
        code, refused = callback.result or ("", "declined")
        if refused:
            return SignInOutcome(state="failed", message="Slack was not allowed; nothing changed.")
        return self._finish(code, secret, redirect)

    def _finish(self, code: str, secret: str, redirect: str) -> SignInOutcome:
        """Exchange the code and keep the new bot token; a token for another workspace is refused, never stored."""
        try:
            done = installed(
                self.exchange(
                    self._settings.client_id,
                    secret,
                    code,
                    redirect,
                    self._settings.timeout,
                )
            )
        except HeinzelError as exc:
            return SignInOutcome(state="failed", message=str(exc))
        team = self._settings.team
        if team and done.team != team:
            message = (
                f"That sign-in was to another Slack workspace ({done.team_name or done.team}), not slack.team "
                f"({team}); nothing was stored."
            )
            return SignInOutcome(state="failed", message=message)
        self._credentials.set(BOT_TOKEN, done.token)  # replaces the old token: Slack's scopes add up on one token
        self._remember(
            done.scopes,
            team=done.team,
            team_name=done.team_name,
            app=done.app,
            redirect=redirect,
        )
        self._adopt(done)
        return SignInOutcome(state="succeeded", message="Signed in to Slack.", account=done.team_name)

    def _adopt(self, done: Installed) -> None:
        """Fill in whose Slack this is when it was not set; never overwrite what the person chose."""
        with contextlib.suppress(HeinzelError):
            if not self._settings.team and done.team:
                self._editor.write("slack.team", done.team)
            if not self._settings.owner and done.person:
                self._editor.write("slack.owner", done.person)
            if self._settings.bot_enabled is None:
                self._editor.write("slack.bot_enabled", True)

    def sign_out(self) -> str:
        """Forget the bot token here; the app stays installed in Slack until removed there."""
        removed = self._credentials.delete(BOT_TOKEN)
        with contextlib.suppress(OSError):
            self._record.unlink()
        if removed:
            return f"Signed out of Slack here: the bot token is removed. Remove the app itself at {APPS}."
        return "No Slack bot token was stored here."


module.sign_in(grants=GRANTS)(SlackSignIn)
