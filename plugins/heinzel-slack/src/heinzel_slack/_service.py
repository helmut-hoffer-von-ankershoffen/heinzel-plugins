"""The engine behind the channel: deliver a notice, share a draft, bring back an exact, owner-bound answer."""

import atexit
import hashlib
import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from typing import Any, Literal, cast

from heinzel import (
    ChannelApprovalReply,
    ChannelApprovalRequest,
    ChannelNotice,
    ChannelReceipt,
    ChannelTarget,
    Check,
    HeinzelError,
    Settings,
    Status,
    __version__,
    clean_text,
)
from pydantic import BaseModel, Field

from heinzel_slack import _blocks
from heinzel_slack._decide import Decided, Denied, decide
from heinzel_slack._digest import check_draft, draft_digest
from heinzel_slack._late import ClientUnavailable, client_problem, ensure_client
from heinzel_slack._models import DECIDED, DraftStanding, State
from heinzel_slack._settings import SlackSettings
from heinzel_slack._slack import Listener, SlackApi, SlackRefused, Transport
from heinzel_slack._store import Row, Store
from heinzel_slack._web import obj, objs, text_of

DISTRIBUTION = "heinzel-slack"
CHANNEL = "slack"
SELF_ACTION = "hz_self_"
"""Prefix of a self-channel question button's `action_id` (ADR 0160); approvals use `hz_approve` and `hz_decline`."""
Outcome = Literal["approved", "declined", "expired", "superseded"]
WITHDRAW_GRACE = 3.0
"""Seconds a process waits at most, at exit, for Withdrawn edits still on their way (a CLI delete exits at once)."""


class Metadata(BaseModel):
    """Static public distribution metadata; no machine or account state."""

    plugin: str = Field(description="Distribution name.")
    version: str = Field(description="Installed version.")
    heinzel_version: str = Field(description="Version of the Heinzelmännchen it runs in.")


def metadata() -> Metadata:
    """Describe the installed distribution without consulting settings, credentials or storage."""
    try:
        installed = version(DISTRIBUTION)
    except PackageNotFoundError:  # pragma: no cover - only from an uninstalled source tree
        installed = "0.0.0"
    return Metadata(plugin=DISTRIBUTION, version=installed, heinzel_version=__version__)


class About(Metadata):
    """Private setup information; never a token."""

    owner: str = Field(description="Slack member ID drafts go to; empty if not set.")
    bot_token: bool = Field(description="Whether a bot token is stored.")
    app_token: bool = Field(description="Whether an app-level token is stored.")
    pending: int = Field(description="Shared drafts still waiting for an answer.")


class Listened(BaseModel):
    """What a listening pass saw."""

    approved: int = Field(description="Requests approved by their owner.")
    declined: int = Field(description="Requests declined by their owner.")
    refused: int = Field(description="Clicks that were not an answer; each is in the audit trail.")


def slot(request_id: str) -> str:
    """The identifier this plugin gives a host request: stable, so posting twice is one request."""
    return hashlib.sha256(request_id.encode("utf-8")).hexdigest()[:32]


class SlackService:
    """Posts to the owner's direct message and turns their clicks into exact, bound decisions."""

    def __init__(self, settings: SlackSettings, transport: Transport, hz: Settings) -> None:
        """Create the service; nothing is read or sent."""
        self._settings = settings
        self._transport = transport
        self._directory = hz.state_dir / "slack"
        self._store: Store | None = None
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)
        self._lock = threading.Lock()
        self._counts = {"approved": 0, "declined": 0, "refused": 0}
        self.withdrawing: list[threading.Thread] = []
        self._draining = False

    @property
    def store(self) -> Store:
        """The request store, created on first use."""
        if self._store is None:
            self._store = Store(self._directory)
        return self._store

    @property
    def settings(self) -> SlackSettings:
        """The plugin's settings."""
        return self._settings

    def bot_active(self) -> bool:
        """Keep legacy partial setup active unless the owner explicitly disables the bot."""
        if self._settings.bot_enabled is not None:
            return self._settings.bot_enabled
        bot, app = self._transport.has_tokens()
        return bool(self._settings.owner or self._settings.team or bot or app)

    def _require_bot(self) -> None:
        if not self.bot_active():
            raise HeinzelError("The Slack bot channel is disabled or unconfigured; enable slack.bot_enabled first")

    def _inactive_check(self) -> list[Check]:
        detail = "disabled" if self._settings.bot_enabled is False else "not configured"
        return [Check(name="bot channel", status=Status.UP, detail=f"{detail}; reviewed links are independent")]

    def usable(self) -> bool:
        """Whether an owner is set and both tokens are stored; no network."""
        if not self.bot_active():
            return False
        bot, app = self._transport.has_tokens()
        return bool(self._settings.owner and self._settings.team) and bot and app

    def reading(self, *, offered: bool) -> list[Check]:
        """Whether Heinzel can read Slack as the person, and offer that to their Heinzel; not connecting is fine."""
        if not self._transport.has_user_token():
            return []  # optional: the sign-in offers it, nothing is wrong without it
        if not offered:
            detail = "connected, but this Heinzel cannot ask you about messages yet, so your Heinzel cannot read them"
            return [Check(name="reading Slack", status=Status.DEGRADED, detail=detail, fix="Update Heinzel.")]
        detail = "connected: your Heinzel reads after your yes and sends only what you press"
        return [Check(name="reading Slack", status=Status.UP, detail=detail)]

    def about(self) -> About:
        """Describe the plugin and its setup."""
        public = metadata()
        bot, app = self._transport.has_tokens()
        return About(
            plugin=public.plugin, version=public.version, heinzel_version=public.heinzel_version,
            owner=self._settings.owner, bot_token=bot, app_token=app, pending=len(self.store.pending()),
        )  # fmt: skip

    # --- notices ---------------------------------------------------------

    def delivery_target(self) -> ChannelTarget | None:
        """Observe the configured target through one authenticated client, or disable reviewed delivery."""
        if not self.usable():
            return None
        owner, team = self._settings.owner, self._settings.team
        try:
            return self._transport.api().delivery_target(owner, team)
        except HeinzelError:
            return None

    def deliver(self, notice: ChannelNotice, *, target: ChannelTarget | None = None) -> ChannelReceipt:
        """Post one notice to the owner's DM at most once per key; never raises for a delivery failure."""
        try:
            api, channel, team, owner = self._ready(target)
        except HeinzelError as error:
            return _receipt("refused", None, str(error))
        if not self.store.begin_delivery(notice.key, self.clock()):
            known = self.store.delivery(notice.key)
            if known and known[0] == "delivered":
                return _receipt("delivered", known[1], "already sent")
            return _receipt("unknown", known[1] if known else None, "an earlier attempt may have been sent")
        text, blocks = _blocks.notification(notice.helper, notice.title, notice.body, notice.route)
        try:
            ts = (
                api.post(channel, text, blocks)
                if target is None
                else api.post_reviewed(target, owner, team, text, blocks)
            )
        except SlackRefused as error:
            self.store.forget_delivery(notice.key)
            return _receipt("refused", None, str(error))
        except HeinzelError as error:
            self.store.end_delivery(notice.key, "unknown", None)
            return _receipt("unknown", None, str(error))
        self.store.end_delivery(notice.key, "delivered", f"{channel}:{ts}")
        return _receipt("delivered", f"{channel}:{ts}", None)

    # --- approvals -------------------------------------------------------

    def post(self, request: ChannelApprovalRequest, *, target: ChannelTarget | None = None) -> ChannelReceipt:  # noqa: PLR0911 - one return per receipt kind
        """Share one request in the owner's DM, bound to its digest and expiry; idempotent by request id."""
        now = self.clock()
        if request.expires_at <= now:
            return _receipt("refused", None, "the request has already expired")
        try:
            check_draft(request.preview)
            api, channel, team, owner = self._ready(target)
        except HeinzelError as error:
            return _receipt("refused", None, str(error))
        row = Row(
            id=slot(request.request_id), external=request.request_id, owner=owner, team=team,
            channel=channel, message_ts="", bound=request.arguments_sha256, digest=draft_digest(request.preview),
            draft=request.preview, action=clean_text(request.action)[:150], helper=clean_text(request.helper)[:40],
            state="posting", created_at=now, expires_at=request.expires_at, decided_at=None, decided_by=None,
            detail="",
        )  # fmt: skip
        known = self.store.insert(row)
        if known is not None:
            if (
                known.bound != row.bound
                or known.digest != row.digest
                or (known.owner, known.team, known.channel) != (row.owner, row.team, row.channel)
            ):
                return _receipt("refused", None, "this request id was already used for different arguments")
            if known.state == "posting":
                return _receipt("unknown", None, "an earlier attempt may have been posted")
            return _receipt("delivered" if known.state != "failed" else "refused", known.id, f"already {known.state}")
        try:
            text, blocks = _blocks.approval(
                row.id, row.bound, row.action, row.helper, request.preview, request.link, row.expires_at
            )
            ts = (
                api.post(channel, text, blocks)
                if target is None
                else api.post_reviewed(target, owner, team, text, blocks)
            )
        except SlackRefused as error:
            self.store.failed(row.id, "refused", self.clock())
            return _receipt("refused", None, str(error))
        except HeinzelError as error:
            return _receipt("unknown", None, str(error))
        self.store.posted(row.id, ts, self.clock())
        return _receipt("delivered", row.id, None)

    def replies(self, references: Sequence[str]) -> list[ChannelApprovalReply]:
        """The owner's decisions on these posted requests, oldest first: only clicks that passed every check."""
        if not self.bot_active():
            return []
        self._expire_quietly()
        rows = [r for r in (self.store.get(ref) for ref in references) if r and r.state in DECIDED and r.decided_at]
        return [
            ChannelApprovalReply(
                request_id=row.external,
                arguments_sha256=row.bound,
                decision="approve" if row.state == "approved" else "decline",
                actor=f"slack:{row.team}:{row.owner}",
                at=cast("datetime", row.decided_at),
            )
            for row in sorted(rows, key=lambda r: r.decided_at or r.created_at)
        ]

    def settle(self, reference: str, outcome: Outcome) -> None:
        """Mark a posted request as no longer open, best effort."""
        self._require_bot()
        row = self.store.get(reference)
        if row is None:
            return
        if outcome in {"expired", "superseded"}:
            self.store.mark(row.id, outcome, self.clock())
        row = self.store.get(reference) or row
        # A decided request keeps its own ending: an approved message replaced later still reads as approved.
        shown = row.state if row.state in DECIDED else outcome
        try:
            self._settle(self._transport.api(), row, shown)
        except HeinzelError:
            self.store.deny(row.id, "message_not_updated", self.clock())

    def forget(self, request_id: str, reference: str | None) -> None:
        """Delete every local copy of a request, offline (ADR 0148); idempotent, unknown keys are a no-op.

        `request_id` is the host's id (stored as `external`, its row id is `slot(request_id)`), so a draft stored
        before a post that never got a receipt is found too; `reference` is the receipt's, when there was one. A
        posted message is withdrawn in Slack, best effort, on a background thread, replacing even a settled one
        that still shows the draft: forgetting never waits on the network and never fails because of it. At exit the
        process waits for those threads, at most `WITHDRAW_GRACE` seconds in total.

        Raises:
            ClientUnavailable: If a message must be withdrawn but the Slack client cannot be loaded; nothing is deleted
                then, and Core retries.
        """
        keys = {key for key in (request_id, slot(request_id) if request_id else "", reference) if key}
        if not keys or (self._store is None and not (self._directory / "approvals.sqlite3").exists()):
            return  # nothing was ever stored here; do not create the store just to forget
        if self.usable():
            # Decided before the delete, so a retry after a busy checkpoint has already withdrawn. Every posted
            # message goes, whatever its state: settle has just re-rendered it with the full draft.
            self.withdrawing = [thread for thread in self.withdrawing if thread.is_alive()]
            posted = [row for row in self.store.matching(keys) if row.message_ts]
            if posted:
                ensure_client()  # refuse before the delete: once the row is gone, nothing can withdraw the message
            for row in posted:
                where = (row.team, row.owner, row.channel, row.message_ts)
                thread = threading.Thread(target=self._withdraw, args=where, name="slack-withdraw", daemon=True)
                self.withdrawing.append(thread)
                thread.start()
                if not self._draining:
                    self._draining = True
                    atexit.register(self.drain)
        self.store.forget(keys)

    def drain(self, timeout: float | None = None) -> None:
        """Wait for started withdrawals, together at most `timeout` (`WITHDRAW_GRACE`) seconds; run at exit."""
        deadline = time.monotonic() + (WITHDRAW_GRACE if timeout is None else timeout)
        for thread in list(self.withdrawing):
            thread.join(max(0.0, deadline - time.monotonic()))

    def _withdraw(self, team: str, owner: str, channel: str, ts: str) -> None:
        # Content-free: nothing of the draft is sent again, and the edit replaces the whole message.
        try:
            api = self._transport.api()
            if api.identity().team_id != team or api.open_dm(owner) != channel:
                return
            text, blocks = _blocks.withdrawn()
            api.update(channel, ts, text, blocks)
        except Exception:  # noqa: BLE001, S110 - best effort by contract; the local delete already happened
            pass

    def outcome(self, request_id: str, *, now: datetime | None = None) -> DraftStanding:
        """Where a request (by the id the host or `ask` gave) stands; applies expiry first.

        Raises:
            HeinzelError: If there is no such request.
        """
        self._expire_quietly(now)
        row = self.store.by_external(request_id)
        if row is None:
            msg = "There is no such approval request"
            raise HeinzelError(msg)
        decided = row.state in DECIDED
        return DraftStanding(
            request_id=row.external, state=cast("State", row.state), digest=row.bound,
            approver=row.decided_by if decided else None, decided_at=row.decided_at if decided else None,
            detail=_DETAIL[row.state],
        )  # fmt: skip

    def wait(self, request_id: str, seconds: float) -> DraftStanding:
        """Listen for clicks until `request_id` is decided or `seconds` pass, then say where it stands."""
        deadline = time.monotonic() + max(0.0, seconds)
        listener = self._listen_start()
        try:
            while True:
                result = self.outcome(request_id)
                if result.state != "pending" or time.monotonic() >= deadline:
                    return result
                time.sleep(0.2)
        finally:
            listener.stop()

    def listen(self, seconds: float) -> Listened:
        """Answer clicks on pending drafts for up to `seconds`, and stop early once none is waiting."""
        self._counts.update({"approved": 0, "declined": 0, "refused": 0})
        deadline = time.monotonic() + max(0.0, seconds)
        listener = self._listen_start()
        try:
            while time.monotonic() < deadline:
                self._expire_quietly()
                if not self.store.pending():
                    break
                time.sleep(0.2)
        finally:
            listener.stop()
        return Listened(**self._counts)

    def _listen_start(self) -> Listener:
        self._ready()
        listener = self._transport.listener()
        listener.start(self._on_payload)
        return listener

    def _on_payload(self, payload: dict[str, Any]) -> None:
        self.dispatch(payload)

    def dispatch(self, payload: dict[str, Any]) -> None:
        """Route one interactive payload from any listener: a self-channel click to the store, the rest to `handle`."""
        click = self_click(payload)
        if click is None:
            self.handle(payload)
        elif self.bot_active():
            self.store.record_click(click, self.clock())

    def require_owner(self) -> tuple[str, str]:
        """The configured owner and workspace, for the self channel.

        Raises:
            HeinzelError: If the bot is disabled or the owner or workspace is not set.
        """
        self._require_bot()
        owner, team = self._settings.owner, self._settings.team
        if not owner or not team:
            msg = "No Slack owner or workspace is set; run `hz setup slack`"
            raise HeinzelError(msg)
        return owner, team

    def handle(self, payload: object) -> Decided | Denied:
        """Treat one Slack interactive payload: decide it, record it, and mark the message answered."""
        if not self.bot_active():
            return Denied("bot_disabled")
        now = self.clock()
        with self._lock:
            result = decide(self.store, payload, now)
            if isinstance(result, Denied):
                self.store.deny(result.request_id or "-", result.reason, now)
                self._counts["refused"] += 1
            else:
                self._counts[result.state] += 1
        if isinstance(result, Decided):
            row = self.store.get(result.request_id)
            if row is not None:
                try:
                    self._settle(self._transport.api(), row, f"answered_{result.state}")
                except HeinzelError:
                    self.store.deny(row.id, "message_not_updated", now)
        elif result.reason == "expired":
            self._expire_quietly()
        return result

    # --- internals -------------------------------------------------------

    def _ready(self, target: ChannelTarget | None = None) -> tuple[SlackApi, str, str, str]:
        self._require_bot()
        owner, team = self._settings.owner, self._settings.team
        if not owner or not team:
            msg = "No Slack owner or workspace is set; run `hz setup slack`"
            raise HeinzelError(msg)
        api = self._transport.api()
        if target is not None:
            if api.delivery_target(owner, team) != target:
                raise SlackRefused("Slack posting account, destination or scope changed; review the target again")
            return api, target.destination, team, owner
        who = api.identity()
        if who.team_id != team:
            msg = "The bot token belongs to another workspace than slack.team; refusing to post"
            raise HeinzelError(msg)
        return api, api.open_dm(owner), who.team_id, owner

    def _expire_quietly(self, now: datetime | None = None) -> None:
        expired = self.store.expire_due(now or self.clock())
        if not expired or not self.bot_active():
            return
        try:
            api = self._transport.api()
        except HeinzelError:
            for row in expired:  # expired here either way; the audit trail says its message still looks open
                self.store.deny(row.id, "message_not_updated", self.clock())
            return
        for row in expired:
            try:
                self._settle(api, row, "expired")
            except HeinzelError:
                self.store.deny(row.id, "message_not_updated", self.clock())

    def _settle(self, api: SlackApi, row: Row, state: str) -> None:
        self._require_bot()
        # The decision is already recorded; failing to edit the message must not undo or hide it.
        if api.identity().team_id != row.team or api.open_dm(row.owner) != row.channel:
            raise HeinzelError("Slack does not match the recorded workspace and direct message; refusing to update")
        at = row.decided_at or self.clock()
        text, blocks = _blocks.settled(state, row.action, row.draft, row.bound, at)
        api.update(row.channel, row.message_ts, text, blocks)

    def checks(self) -> list[Check]:
        """Report prerequisites for an active bot, and whether its client can still be loaded; no SDK import."""
        if not self.bot_active():
            return self._inactive_check()
        bot, app = self._transport.has_tokens()
        owner = self._settings.owner
        team = self._settings.team
        problem = client_problem()
        refused = (
            [
                Check(
                    name="slack client",
                    status=Status.DEGRADED,
                    detail=f"Slack notices, approvals, questions, messages and sign-in are refused. {problem}",
                    fix="Restart Heinzel",
                )
            ]
            if problem
            else []
        )
        return [
            *refused,
            Check(
                name="owner",
                status=Status.UP if owner else Status.DEGRADED,
                detail=f"drafts go to {owner}" if owner else "no Slack member ID set",
                fix="" if owner else "hz system config set slack.owner U01ABCDEF",
            ),
            Check(
                name="workspace",
                status=Status.UP if team else Status.DEGRADED,
                detail="workspace configured" if team else "no Slack workspace ID set",
                fix="" if team else "hz system config set slack.team T01ABCDEF",
            ),
            Check(
                name="bot token",
                status=Status.UP if bot else Status.DEGRADED,
                detail="stored" if bot else "not stored; posting needs the app's bot token",
                fix="" if bot else "hz system credential set bot-token --service slack",
            ),
            Check(
                name="app token",
                status=Status.UP if app else Status.DEGRADED,
                detail="stored" if app else "not stored; button clicks need the app-level token",
                fix="" if app else "hz system credential set app-token --service slack",
            ),
        ]

    def live(self) -> list[Check]:
        """Ask Slack who the bot token is and who it would write to: two reads, nothing posted."""
        if not self.bot_active():
            return self._inactive_check()
        if not self._settings.owner or not self._settings.team:
            return [
                Check(
                    name="auth.test",
                    status=Status.DOWN,
                    detail="No Slack owner or workspace is set; the target cannot be verified",
                    fix="hz setup slack",
                )
            ]
        try:
            api = self._transport.api()
            who = api.identity()
            if who.team_id != self._settings.team:
                return [
                    Check(
                        name="auth.test",
                        status=Status.DOWN,
                        detail="The bot token does not match slack.team; refusing to use this workspace",
                        fix="hz setup slack",
                    )
                ]
            name = api.display_name(self._settings.owner)
        except ClientUnavailable as error:
            return [Check(name="auth.test", status=Status.DOWN, detail=str(error), fix="Restart Heinzel")]
        except HeinzelError as error:
            return [Check(name="auth.test", status=Status.DOWN, detail=str(error), fix="hz slack manifest")]
        shown = f"{clean_text(name)} ({self._settings.owner})" if name else self._settings.owner or "nobody yet"
        return [
            Check(name="auth.test", status=Status.UP, detail=f"workspace {clean_text(who.team)} ({who.team_id})"),
            Check(name="drafts go to", status=Status.UP, detail=shown),
        ]


def self_click(payload: object) -> tuple[str, str, str, str, str] | None:
    """A self-channel button click as (message ts, team, user, channel, value), or None for anything else.

    Only ids and the button's value are kept; whose click it is and on which question is checked by the question.
    """
    data = obj(payload)
    actions = objs(data.get("actions"))
    if data.get("type") != "block_actions" or len(actions) != 1:
        return None
    action_id, value = text_of(actions[0].get("action_id")), text_of(actions[0].get("value"))
    if action_id is None or not action_id.startswith(SELF_ACTION) or value is None:
        return None
    container = obj(data.get("container"))
    ts, team = text_of(container.get("message_ts")), text_of(obj(data.get("team")).get("id"))
    user, channel = text_of(obj(data.get("user")).get("id")), text_of(container.get("channel_id"))
    if ts is None or team is None or user is None or channel is None:
        return None
    return ts, team, user, channel, value[:100]


_DETAIL: dict[str, str] = {
    "posting": "The draft is being posted; it cannot be approved yet.",
    "pending": "Waiting for the owner to click Approve or Decline.",
    "approved": "The owner approved exactly this draft.",
    "declined": "The owner declined this draft.",
    "expired": "No answer in time. This is not an approval.",
    "superseded": "A newer draft replaced this one. This is not an approval.",
    "failed": "The draft never reached Slack. This is not an approval.",
}


def _receipt(
    status: Literal["delivered", "queued", "refused", "unknown"], reference: str | None, detail: str | None
) -> ChannelReceipt:
    return ChannelReceipt(
        channel=CHANNEL, status=status, reference=reference, detail=clean_text(detail)[:200] if detail else None
    )
