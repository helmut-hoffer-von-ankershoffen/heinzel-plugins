"""One item of the tracker as JSON brings it: every field may be missing or of another kind."""

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

from heinzel_issues._words import REOPENED, cut, outcome_of

OPENINGS, OUTCOME = 5, 300
"""How often it is remembered that an item was opened again, and characters of what had been done before."""


def text_of(row: Mapping[str, Any], key: str) -> str:
    """A text field; empty when there is none."""
    value = row.get(key)
    return value if isinstance(value, str) else ""


def references_of(row: Mapping[str, Any]) -> str:
    """What whoever worked on it wrote: there pull requests are named. Never the words of the one who asked."""
    return "\n".join(part for key in ("notes", "external_ref", "close_reason") if (part := text_of(row, key)))


def objects(value: object) -> list[dict[str, Any]]:
    """The JSON objects of a list; empty for anything else."""
    found = cast("list[object]", value) if isinstance(value, list) else []
    return [cast("dict[str, Any]", entry) for entry in found if isinstance(entry, dict)]


def details(row: Mapping[str, Any]) -> dict[str, Any]:
    """The metadata; empty when it has none."""
    found = row.get("metadata")
    return cast("dict[str, Any]", found) if isinstance(found, dict) else {}


def openings_of(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each time it was opened again lately, oldest first; `bd` keeps metadata as text, others as what it means."""
    kept = details(row).get(REOPENED)
    if isinstance(kept, str):
        try:
            kept = json.loads(kept)
        except ValueError:
            kept = None
    return objects(kept)[-OPENINGS:]


def opened_again(row: Mapping[str, Any], at: datetime, by: str) -> str:
    """What the metadata says of the closed `row` once `by` opens it: closing it leaves no trace otherwise."""
    outcome = cut(outcome_of(text_of(row, "close_reason")), OUTCOME)
    now = {"done_at": row.get("closed_at"), "outcome": outcome, "at": at.isoformat(), "by": by}
    return json.dumps([*openings_of(row), now][-OPENINGS:], ensure_ascii=False)


def labels_of(row: Mapping[str, Any]) -> list[str]:
    """The labels."""
    value = row.get("labels")
    return [label for label in cast("list[object]", value) if isinstance(label, str)] if isinstance(value, list) else []
