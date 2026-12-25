"""Shared reading helpers: one sm answer judged for freshness, and facts in words."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from pydantic import ValidationError

from heinzel_sm._flow_wire import version as candidate_version
from heinzel_sm._models import Freshness, Source, TailRow, Waiting
from heinzel_sm._sm import Answer

MINUTE = 60
HOUR = 60
DAY = 24
MIN_SAMPLES = 3
"""A median needs this many samples; fewer are shown as the samples themselves, on every surface."""


def dict_of(value: object) -> dict[str, Any]:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def list_of(value: object) -> list[Any]:
    return list(value) if isinstance(value, list) else []  # pyright: ignore[reportUnknownArgumentType]


def int_of(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


URGENCY = {"P0": "at once", "P1": "next", "P2": "later", "P3": "some day"}
"""What a priority asks for, in words: a reader need not know the codes."""


def urgency(name: str) -> str:
    return URGENCY.get(name, name)


def bug_totals(beads: dict[str, Any]) -> dict[str, int | None]:
    """One backlog per tracker date. A missing priority makes the day unknown."""
    by_day: dict[str, int | None] = {}
    for row in map(dict_of, list_of(beads.get("bug_history"))):
        counts = [row.get(f"P{i}") for i in range(4)]
        day = str(row.get("date"))
        verified = [n for n in counts if type(n) is int and n >= 0]
        by_day[day] = sum(verified) if len(verified) == len(counts) else None
    return by_day


def time_of(text: object) -> datetime | None:
    try:
        found = datetime.fromisoformat(str(text)) if text else None
    except ValueError:
        return None
    return found.astimezone(UTC) if found is not None and found.tzinfo is not None else None


def words(minutes: float) -> str:
    """A duration in words: `47 min`, `1 h 16 min`, `5 h`, `2 d 3 h`."""
    total = round(minutes)
    if total < 1:
        return "under 1 min"
    if total < HOUR:
        return f"{total} min"
    hours, rest = divmod(total, HOUR)
    if hours < DAY:
        return f"{hours} h {rest} min" if rest else f"{hours} h"
    days, hours = divmod(hours, DAY)
    return f"{days} d {hours} h" if hours else f"{days} d"


PRODUCTS = {"heinzel": "Core", "steuermaschine": "sm", "heinzel-plugins": "Plugins"}


def needs_work(count: int) -> str:
    return f"{count} needs work" if count == 1 else f"{count} need work"


def waiting_words(waiting: Waiting) -> str:
    """How many changes wait to get in, by the one wording of every card, footer and terminal view."""
    if not waiting.all:
        return "nothing waits to get in"
    needs = f", {waiting.needs} of them {'needs' if waiting.needs == 1 else 'need'} somebody" if waiting.needs else ""
    left = f", {waiting.left} left for days" if waiting.left else ""
    return f"{waiting.all} {'waits' if waiting.all == 1 else 'wait'} to get in{needs}{left}"


def short_repo(repo: str) -> str:
    """`owner/heinzel` as `Core`, the two other products by name, else the repository without its owner."""
    name = repo.rsplit("/", 1)[-1]
    return PRODUCTS.get(name, name)


def _age(read_at: datetime, now: datetime) -> str:
    return f"{words(max(0.0, (now - read_at).total_seconds() / MINUTE))} old"


class Reading:
    """One answer, judged: usable only while fresh."""

    def __init__(self, name: str, command: str, answer: Answer, now: datetime, budget_minutes: float) -> None:
        self.answer = answer
        self.observed_at = now
        self.fresh_after = now - timedelta(minutes=budget_minutes)
        self.cutoff = min(answer.read_at, now)
        self.data: dict[str, Any] = {}
        state: Freshness
        problem: str | None
        if answer.problem is not None or answer.data is None:
            state, problem = "missing", (answer.problem.message if answer.problem else "No answer.")
        elif answer.read_at < self.fresh_after:
            state, problem = "stale", None
        else:
            state, problem = "fresh", None
        if answer.data is not None:
            self.data = answer.data
        self.source = Source(
            name=name,
            command=command,
            state=state,
            read_at=answer.read_at,
            age=_age(answer.read_at, now),
            problem=problem,
        )

    @property
    def usable(self) -> bool:
        return self.source.state == "fresh"

    @property
    def why_not(self) -> str:
        """Why its facts are unknown, in a few words."""
        if self.source.state == "missing":
            return f"{self.source.name.lower()} could not be read"
        return f"{self.source.name.lower()} are {self.source.age}"


def running_version(data: dict[str, Any]) -> str:
    """The version the live service runs as `sm release` read it now; empty from an sm that does not say."""
    return str(dict_of(data.get("state")).get("running") or data.get("running") or "")


def proof_gap(data: dict[str, Any], also_proven: str | None = None) -> str | None:
    """Whether the running version lacks a recorded health proof.

    None when it has one (or sm names no running version), else the version a proof was last recorded for, empty
    when there is none at all.
    """
    running = running_version(data)
    if not running:
        return None
    recorded = str(dict_of(data.get("state")).get("live") or data.get("live") or "")
    proven = {recorded, also_proven}
    proven |= {
        str(dict_of(row).get("version")) for row in list_of(data.get("tail_rows")) if dict_of(row).get("live_at")
    }
    return None if running in proven else recorded or also_proven or ""


def proof_words(last: str) -> str:
    """How a running version without a health proof is told."""
    return f"health proof last recorded for {last}" if last else "no health proof"


def release_rows(reading: Reading) -> list[TailRow]:
    rows: list[TailRow] = []
    for row in list_of(reading.data.get("tail_rows")):
        try:
            tail = TailRow.model_validate(row)
            if candidate_version(tail.version):
                rows.append(tail)
        except ValidationError:
            continue
    return rows


def live_rows(rows: Sequence[TailRow]) -> list[tuple[TailRow, datetime]]:
    found = [(row, at) for row in rows if (at := time_of(row.live_at)) is not None]
    return sorted(found, key=lambda pair: pair[1])


def span_start(live: Sequence[tuple[TailRow, datetime]], now: datetime, days: int) -> tuple[datetime, bool]:
    """The window's start and whether history, not the range, set it."""
    wanted = now - timedelta(days=days)
    first = live[0][1] if live else wanted
    return (first, True) if first > wanted else (wanted, False)
