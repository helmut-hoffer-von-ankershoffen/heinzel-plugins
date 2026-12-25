"""One admission rule and clock for candidate merge estimates on every surface."""

from datetime import datetime, timedelta
from math import isfinite

from heinzel_sm._facts import MINUTE, time_of
from heinzel_sm._models import Queue, QueueItem

_MAX_MINUTES = 7 * 24 * MINUTE


def supported(value: Queue) -> bool:
    return bool(
        value.eta
        and "estimate" in value.eta.model_fields_set
        and value.eta.estimate
        and value.eta.basis.strip()
        and not value.eta.after_blockers
        and value.main
        and value.main.state == "green"
        and not value.freeze
        and not (value.stats and value.stats.blockers)
    )


def eligible(item: QueueItem) -> bool:
    return (
        item.state == "queued"
        and item.batch_pr is None
        and not item.unarmed
        and "not armed" not in item.reason
        and "is diverged against main" not in item.reason
        and "required checks not green" not in item.reason
        and "main's CI run" not in item.reason
        and "main's latest run is not green" not in item.reason
    )


def remaining(at: str, minutes: float | None, sampled: datetime, now: datetime) -> float | None:
    """Prefer SM's absolute time. Missing or past deadlines do not slide forward on refresh."""
    if minutes is not None and (not isfinite(minutes) or not 0 < minutes <= _MAX_MINUTES):
        return None
    end = time_of(at) if at else sampled + timedelta(minutes=minutes) if minutes is not None else None
    if not end or end <= max(sampled, now) or end - sampled > timedelta(minutes=_MAX_MINUTES):
        return None
    return (end - now).total_seconds() / MINUTE


def project(value: Queue, sampled: datetime, now: datetime) -> Queue:
    """Project remaining minutes, preserving the original queue sample and absolute deadlines."""
    eta = value.eta
    if not eta:
        return value
    items = [item.model_copy(update={"minutes": remaining(item.at, item.minutes, sampled, now)}) for item in eta.items]
    total = remaining(eta.done_at, eta.total_minutes, sampled, now)
    return value.model_copy(update={"eta": eta.model_copy(update={"items": items, "total_minutes": total})})


def minutes_for(value: Queue, item: QueueItem) -> float | None:
    """Only one unambiguous time for this key is a usable forecast."""
    if not value.eta or not supported(value) or not eligible(item):
        return None
    matched = [row.minutes for row in value.eta.items if row.key == item.key]
    if len(matched) != 1 or (minutes := matched[0]) is None or not isfinite(minutes) or minutes <= 0:
        return None
    return minutes


def soonest(value: Queue) -> float | None:
    """How long until the next pull request gets in, whichever it is."""
    return min((minutes for item in value.items if (minutes := minutes_for(value, item)) is not None), default=None)


def deadline(value: Queue, item: QueueItem, now: datetime) -> datetime | None:
    minutes = minutes_for(value, item)
    return now + timedelta(minutes=minutes) if minutes is not None else None
