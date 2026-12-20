"""Opt-in notices when Core has a newly verified live release."""

import fcntl
import json
from datetime import UTC, datetime, timedelta
from typing import cast

from heinzel import NoticeKind, Notifications

from heinzel_sm._facts import Reading, live_rows, release_rows, time_of
from heinzel_sm._models import SmSettings
from heinzel_sm._sm import VERSION, SmClient
from heinzel_sm._snapshot import directory

POLL_GAP = timedelta(minutes=3)
VERSION_LENGTH = 32
ROUTE = "/plugins/sm/releases"
COMMAND = "hz sm releases"


def _deliver_new(
    proofs: dict[str, datetime], seen: set[str], cutoff: datetime, notifications: Notifications
) -> tuple[int, bool]:
    """Keep acknowledged versions quiet while a failed delivery can retry at the previous cutoff."""
    acknowledged = 0
    complete = True
    for version, at in proofs.items():
        if version in seen or at <= cutoff:
            seen.add(version)
        elif notifications.emit_once(
            NoticeKind.PLUGIN,
            f"Core {version} passed its live check",
            f"Verified {at:%d %b %Y at %H:%M UTC}.",
            route=ROUTE,
            command=COMMAND,
            key=f"sm:core-live:{version}",
        ):
            seen.add(version)
            acknowledged += 1
        else:
            complete = False
    return acknowledged, complete


def poll(
    settings: SmSettings, client: SmClient, notifications: Notifications | None, *, now: datetime | None = None
) -> int:
    """Check the live proof and acknowledge only releases seen during continuous polling."""
    path = directory(settings) / "release-notices.json"
    enabled = settings.release_notices and notifications is not None and notifications.enabled(NoticeKind.PLUGIN)
    if not enabled and not path.is_file():
        return 0
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a+", encoding="utf-8") as state:
            fcntl.flock(state, fcntl.LOCK_EX)
            state.seek(0)
            try:
                raw: object = json.load(state)
            except ValueError:
                raw = None
            previous = cast("dict[str, object]", raw) if isinstance(raw, dict) else {}
            if not enabled or notifications is None:
                state.truncate(0)
                return 0

            answer = client.read("release")
            observed = now if now is not None else datetime.now(UTC)
            reading = Reading("Releases", "sm release", answer, observed, settings.stale_minutes)
            if not reading.usable or answer.read_at > observed or not isinstance(reading.data.get("tail_rows"), list):
                state.truncate(0)
                return 0

            source = [settings.snapshot_host, settings.read_from, settings.executable]
            last_poll = time_of(previous.get("polled"))
            cutoff = time_of(previous.get("cutoff"))
            proofs: dict[str, datetime] = {}
            for row, at in live_rows(release_rows(reading)):
                if at <= answer.read_at and len(row.version) <= VERSION_LENGTH and VERSION.fullmatch(row.version):
                    proofs.setdefault(row.version, at)
            seen_before = previous.get("versions")
            acknowledged = 0
            if (
                previous.get("source") == source
                and isinstance(seen_before, list)
                and last_poll is not None
                and cutoff is not None
                and timedelta(0) <= observed - last_poll <= POLL_GAP
            ):
                seen = {
                    v
                    for v in cast("list[object]", seen_before)
                    if isinstance(v, str) and len(v) <= VERSION_LENGTH and VERSION.fullmatch(v)
                }
                acknowledged, complete = _deliver_new(proofs, seen, cutoff, notifications)
                if complete:
                    cutoff = max(cutoff, answer.read_at)
            else:
                # A first read, an upgrade from timestamp-based notice keys or a gap starts quietly.
                seen = set(proofs)
                cutoff = observed
            state.seek(0)
            state.truncate()
            json.dump(
                {
                    "source": source,
                    "polled": observed.isoformat(),
                    "cutoff": cutoff.isoformat(),
                    "versions": sorted(seen),
                },
                state,
            )
            return acknowledged
    except OSError:
        return 0
