"""Fresh installed adapter proof: all external I/O is a loopback Slack stand-in.

Core 0.9.59 deleted the connected_channels and captured_writes previews (ADR 0120 host, ADR 0121 rejected), so there
is no host to drive over the web API: this proves the installed, source-captured channel itself.
"""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from heinzel import ApprovalChannel, ChannelApprovalRequest, ChannelNotice, Config, CurrentUser, HeinzelError, Settings
from heinzel.kernel import boot

state = Path(sys.argv[1])
state.mkdir(mode=0o700)
config = Config(files=(), data={})
settings = Settings(
    plugins_enabled=True,
    state_dir=state / "state",
    data_dir=state / "data",
    cache_dir=state / "cache",
    log_dir=state / "logs",
)

with patch.object(Config, "load", return_value=config):
    kernel = boot(settings)
    assert not kernel.errors, kernel.errors
    slack = sys.modules["heinzel_slack"]
    assert type(slack.__spec__.loader).__name__ == "SourceOnlyFinder"
    # Start the stand-in only after real boot captured the installed packages. No manual MIME/runtime preload.
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import parse_qs

    seen = {"posts": [], "updates": [], "account": "U0BOT0001", "headers": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            method = self.path.rsplit("/", 1)[-1]
            raw = self.rfile.read(int(self.headers.get("content-length", "0"))).decode()
            body = (
                json.loads(raw)
                if raw and self.headers.get("content-type", "").startswith("application/json")
                else {key: value[0] for key, value in parse_qs(raw).items()}
            )
            seen["headers"].append(self.headers.get("authorization"))
            assert self.headers.get("authorization") == "Bearer synthetic-fixture-bot"
            if method == "auth.test":
                reply = {"ok": True, "team_id": "T0TEAM001", "team": "Synthetic", "user_id": seen["account"]}
            elif method == "conversations.open":
                assert body["users"] in ("U0OWNER01", "U0OTHER01")
                reply = {"ok": True, "channel": {"id": "D0DM000001"}}
            elif method == "chat.postMessage":
                assert body["channel"] == "D0DM000001"
                seen["posts"].append(body)
                reply = {"ok": True, "channel": body["channel"], "ts": f"{len(seen['posts'])}.000100"}
            elif method == "chat.update":
                seen["updates"].append(body)
                reply = {"ok": True}
            else:
                raise AssertionError("Unexpected stand-in request")
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    late = ("heinzel_slack._client", "heinzel_slack._sdk", "heinzel_slack._vendor")
    assert not [name for name in sys.modules if name.startswith(late)], "the bundled SDK was loaded at start"

    class LoopbackTransport:
        def api(self):
            # What the plugin's own Transport does, with a loopback address.
            sys.modules["heinzel_slack._late"].ensure_client()
            return sys.modules["heinzel_slack._client"].WebApi(
                "synthetic-fixture-bot", 2, base_url=f"http://127.0.0.1:{httpd.server_port}/"
            )

        def has_tokens(self):
            return True, True

        def listener(self):
            raise AssertionError("No real Socket Mode connection in an offline proof")

    try:
        kernel.bind(CurrentUser, CurrentUser(state / "identity"))
        kernel.bind(slack.Transport, LoopbackTransport())
        kernel.bind(slack.SlackSettings, slack.SlackSettings(owner="U0OWNER01", team="T0TEAM001"))
        service = kernel.resolve(slack.SlackService)
        capture = kernel.source_discovery.service_capture(kernel, kernel.module("slack"), ApprovalChannel)
        assert len(capture.finder.snapshot.files) < 256
        assert sum(len(data) for _, data in capture.finder.snapshot.files) < 2_000_000
        channel = slack.SlackChannel(service)
        assert channel.available()

        def late_notice():
            return ChannelNotice(key="late", helper="Lotte", title="Ready", body="Synthetic fixture only.", route="")

        # An update in place before the first use: Core's source-bound loader refuses the late import, so nothing is
        # sent or marked as sent, and the same notice is delivered once the captured files are back.
        client_file = Path(slack.__file__).parent / "_client.py"
        captured_bytes = client_file.read_bytes()
        client_file.write_bytes(captured_bytes + b"\nraise SystemError('a newer file must never run')\n")
        # The health check says so before any send, from Core's comparison and without loading the client.
        stale = [check for check in service.checks() if check.status.value == "degraded"]
        assert [check.fix for check in stale] == ["Restart Heinzel"], stale
        assert not [name for name in sys.modules if name.startswith(late)]
        refused = channel.deliver(late_notice())
        assert refused.status == "refused" and "Restart Heinzel" in (refused.detail or ""), refused
        assert service.store.delivery("late") is None
        assert seen["posts"] == [] and seen["headers"] == []
        assert not [name for name in sys.modules if name.startswith(late)]
        client_file.write_bytes(captured_bytes)
        first_uses = [threading.Thread(target=sys.modules["heinzel_slack._late"].ensure_client) for _ in range(8)]
        for first_use in first_uses:
            first_use.start()
        for first_use in first_uses:
            first_use.join()
        assert channel.deliver(late_notice()).status == "delivered"
        assert all(check.status.value == "up" for check in service.checks())
        assert len(seen["posts"]) == 1
        loaded = [module for name, module in sys.modules.items() if name.startswith(late)]
        assert len(loaded) > 30
        assert all(type(module.__spec__.loader).__name__ == "SourceOnlyFinder" for module in loaded)
        seen["posts"].clear()
        assert channel.owner_actor() == "slack:T0TEAM001:U0OWNER01"
        target = channel.delivery_target()
        assert target is not None

        def notice(key):
            return ChannelNotice(key=key, helper="Lotte", title="Ready", body="Synthetic fixture only.", route="")

        assert channel.deliver_reviewed(notice("notice-one"), target).status == "delivered"
        assert len(seen["posts"]) == 1
        # A changed posting account or owner scope refuses before any post.
        seen["account"] = "U0OTHER01"
        assert channel.deliver_reviewed(notice("account-drift"), target).status == "refused"
        seen["account"] = "U0BOT0001"
        original_settings = service.settings
        service._settings = original_settings.model_copy(update={"owner": "U0OTHER01"})
        assert channel.deliver_reviewed(notice("scope-drift"), target).status == "refused"
        service._settings = original_settings
        assert len(seen["posts"]) == 1
        request = ChannelApprovalRequest(
            request_id="approval-one",
            helper="Lotte",
            action="Share a draft",
            preview="Synthetic exact replacement.",
            arguments_sha256="a" * 64,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        receipt = channel.post_reviewed(request, target)
        assert receipt.status == "delivered" and receipt.reference, receipt
        assert len(seen["posts"]) == 2
        row = service.store.by_external(request.request_id)
        assert row is not None
        payload = {
            "type": "block_actions",
            "team": {"id": row.team},
            "user": {"id": "U0OTHER01"},
            "channel": {"id": row.channel},
            "container": {"type": "message", "channel_id": row.channel, "message_ts": row.message_ts},
            "message": {"ts": row.message_ts},
            "actions": [
                {
                    "type": "button",
                    "action_id": "hz_approve",
                    "value": f"v1:{row.id}:{row.bound}",
                    "action_ts": str(datetime.now(UTC).timestamp()),
                }
            ],
        }
        assert service.handle(payload).reason == "not_the_owner"
        assert channel.replies([receipt.reference]) == []
        payload["user"]["id"] = row.owner
        assert service.handle(payload).state == "approved"
        replies = channel.replies([receipt.reference])
        assert [(reply.request_id, reply.decision, reply.actor) for reply in replies] == [
            ("approval-one", "approve", "slack:T0TEAM001:U0OWNER01")
        ], replies
        assert service.handle(payload).reason == "already_approved"
        # The captured service resolves while the installed source is intact and is refused once it drifts.
        capture.service(kernel, kernel.module("slack"), ApprovalChannel)
        version = Path(slack.__file__).parent / "_vendor/slack_sdk/version.py"
        version.write_text(version.read_text() + "\n# Synthetic source drift in this disposable installation.\n")
        try:
            capture.service(kernel, kernel.module("slack"), ApprovalChannel)
        except HeinzelError:
            pass
        else:
            raise AssertionError("A drifted installed source must be refused")
        assert len(seen["posts"]) == 2
        assert all(header == "Bearer synthetic-fixture-bot" for header in seen["headers"])
        print(
            json.dumps(
                {
                    "captured_packages": ["heinzel_slack"],
                    "notice_posts": 1,
                    "approval_posts": 1,
                    "wrong_scope_refused": True,
                    "changed_account_refused": True,
                    "nonowner_click_refused": True,
                    "repeat_click_refused": True,
                    "vendor_source_tamper_refused": True,
                    "late_client_verified": True,
                }
            )
        )
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(5)
