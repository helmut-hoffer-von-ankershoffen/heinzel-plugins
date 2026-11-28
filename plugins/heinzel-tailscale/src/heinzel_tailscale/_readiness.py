"""Only an authenticated owning web instance can confirm its bound listener and loaded origin policy."""

import contextlib
import json
import logging
import os
import socket
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from heinzel import CurrentUser, HeinzelError, LocalWebRuntime

from heinzel_tailscale._mapping import Mapping

_LOG = logging.getLogger(__name__)
_EVENT = "tailscale.status.finish"
RECORD = "web-ready.json"


def listening(port: int) -> bool:
    """Whether something accepts a connection on this machine's loopback `port` within half a second."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


class ReadyRecord:
    """What the web owner verified, for a CLI or MCP process that has no listener of its own (bead ws6g).

    `{origin, backend_port, verified_at}` in the plugin's state folder, written atomically and readable by this user
    only. It never makes a status ready by itself: the reader also needs the same mapping in Tailscale and a live
    loopback listener on that port, so a record a crash left behind changes nothing.
    """

    def __init__(self, state_dir: Path) -> None:
        """Keep the record in `<state_dir>/tailscale`."""
        self.path = state_dir / "tailscale" / RECORD

    def keep(self, mapping: Mapping) -> None:
        """Record a verified mapping; a full or locked disk only loses the record, never the status."""
        data = {
            "origin": mapping.origin,
            "backend_port": mapping.backend_port,
            "verified_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        with contextlib.suppress(OSError):
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            handle, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".web-ready-", suffix=".json")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as file:
                    json.dump(data, file)
                Path(temporary).replace(self.path)
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise

    def clear(self) -> None:
        """Forget the record: sharing is off, so the CLI reports off with the right target."""
        with contextlib.suppress(OSError):
            self.path.unlink(missing_ok=True)

    def confirms(self, mapping: Mapping) -> bool:
        """Whether the web owner verified exactly this mapping and its listener still answers on loopback."""
        try:
            data: object = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(data, dict):
            return False
        record = cast("dict[str, object]", data)
        return (
            record.get("origin") == mapping.origin
            and record.get("backend_port") == mapping.backend_port
            and listening(mapping.backend_port)
        )


class SharingReadiness:
    """The existing call identity plus tokenless in-process facts; no new credential or discovery registry."""

    def __init__(self, runtime: LocalWebRuntime, user: CurrentUser) -> None:
        """Use only facts supplied by the trusted head and its current authenticated request."""
        self.runtime = runtime
        self.user = user

    def verifies(self, mapping: Mapping) -> bool:
        """Whether this authenticated web instance actually loaded this listener and exact external origin."""
        if mapping.origin not in self.runtime.loaded_origins:
            return False
        return self.owns_listener(mapping)

    def owns_listener(self, mapping: Mapping) -> bool:
        """Whether an authenticated web call reached the very listener the mapping forwards to."""
        if self.runtime.port is None or self.runtime.port != mapping.backend_port:
            return False
        return self.web_owner()

    def web_owner(self) -> bool:
        """Whether this call is an authenticated browser call to a process that hosts a bound web listener."""
        if self.runtime.port is None:
            return False
        try:
            return self.user.context().authentication in {"web-session", "web-device"}
        except HeinzelError:
            return False

    def finish(self, mapping: Mapping, configured: frozenset[str]) -> bool | None:
        """Load the mapping's own origin when the saved request is complete but this web owner has not loaded it yet.

        A status read may call this: it changes neither Tailscale Serve nor the configuration, only adds the one
        origin the configuration already allows to this listener's policy, and keeps every origin already loaded, so
        no session is revoked. It is idempotent: once loaded it does nothing.

        Returns:
            True when it loaded the origin, False when loading failed, None when there was nothing for it to do.
        """
        loaded = self.runtime.loaded_origins
        if mapping.origin in loaded or mapping.origin not in configured or not self.owns_listener(mapping):
            return None
        fields: dict[str, object] = {"operation": "status", "step": "finish", "plugin": "heinzel-tailscale"}
        fields["port"] = mapping.backend_port
        _LOG.info(_EVENT, extra={**fields, "phase": "start"})
        started = time.monotonic()
        try:
            self.runtime.apply_origins(loaded | {mapping.origin})
        except (HeinzelError, ValueError) as error:
            elapsed = round((time.monotonic() - started) * 1000)
            _LOG.error(
                _EVENT,
                extra={
                    **fields,
                    "phase": "end",
                    "outcome": "error",
                    "duration_ms": elapsed,
                    "error_type": type(error).__name__,
                    "error": str(error).splitlines()[0][:200],
                },
            )
            return False
        elapsed = round((time.monotonic() - started) * 1000)
        _LOG.info(_EVENT, extra={**fields, "phase": "end", "outcome": "ok", "duration_ms": elapsed})
        return True

    def apply_origins(self, origins: frozenset[str]) -> None:
        """Apply policy only in the process that owns the live web listener.

        CLI and MCP services have no bound listener and must only persist requested state. The web-owned service
        supplies its current validated origins here after each completed Serve transaction, before reporting status.
        """
        if self.runtime.port is not None:
            self.runtime.apply_origins(origins)
