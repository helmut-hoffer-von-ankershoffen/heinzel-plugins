"""Reconcile local tag receipts with the slower publication and acceptance reports."""

from heinzel_sm import _candidates, _flow, _read
from heinzel_sm._facts import Reading
from heinzel_sm._flow_wire import version
from heinzel_sm._models import Candidate, PageRow, Releases


def next_release(row: PageRow, source: Reading) -> PageRow:
    """Remove a pre-tag prediction when a newer handoff is already on this Mac."""
    for handoff in _flow.handoffs(source):
        if row.value.partition(",")[0] == handoff.version:
            return row.model_copy(
                update={
                    "eta": None,
                    "value": f"{handoff.version}, {handoff.state}",
                    "detail": f"Handed off {handoff.handed_off_at:%H:%M UTC}",
                }
            )
    return row


def releases(result: Releases, source: Reading) -> Releases:
    """Never let an RC disappear between the tag and the next GitHub activity sample."""
    receipts = _flow.handoffs(source)
    if not receipts:
        return result
    key = _candidates.version_key
    final = _latest_final(result)
    accepted = result.accepted_rc
    candidates = {c.version: c for c in result.candidates}
    settled = {v for v, state in _read.tails(source.data).items() if state.startswith(("ACCEPTED", "NOT ACCEPTED"))}
    for receipt in receipts:
        name = receipt.version
        if (
            name in settled
            or (receipt.state == "tagged" and name in result.past_cut)
            or (final and key(name) <= key(final))
        ):
            continue
        if receipt.state == "accepted":
            if not accepted or key(name) > key(accepted):
                accepted = name
            if name in candidates and candidates[name].stage != "accepted":
                del candidates[name]
        elif receipt.state == "rejected" and name != accepted:
            candidates[name] = Candidate(version=name, stage="rejected")
        elif name != accepted and (
            name not in candidates or candidates[name].stage not in ("accepted", "tail running")
        ):
            start = receipt.requested_at
            candidates[name] = Candidate(
                version=name,
                stage="tagged" if receipt.state == "tagged" else "tail running",
                elapsed_from="request",
                elapsed_minutes=(source.observed_at - start).total_seconds() / 60 if start else None,
                next_stage="published" if receipt.state == "tagged" else "accepted",
            )
    items = sorted(candidates.values(), key=lambda c: key(c.version), reverse=True)
    updated = result.model_copy(
        update={
            "candidates": items,
            "accepted_rc": accepted,
            "accepted_rc_testflight": result.accepted_rc_testflight if accepted == result.accepted_rc else "",
        }
    )
    if not result.active or result.version in {r.version for r in receipts}:
        return _primary(updated)
    return updated


def _primary(updated: Releases) -> Releases:
    """Only choose the receipt as primary if a simultaneous active release does not already own that spot."""
    items = updated.candidates
    current = next((item for item in items if item.stage in ("tagged", "tail running")), None)
    if current:
        return updated.model_copy(
            update={"active": True, "version": current.version, "phase": current.stage, "next": None, "blockers": []}
        )
    return (
        updated.model_copy(update={"active": False, "version": None, "phase": "", "next": None, "blockers": []})
        if updated.active
        else updated
    )


def _latest_final(result: Releases) -> str | None:
    finals = [v for v in (result.accepted, result.live, result.published) if v and version(v) and "rc" not in v]
    return max(finals, key=_candidates.version_key, default=None)
