"""One item of the tracker as JSON brings it: every field may be missing or of another kind."""

from collections.abc import Mapping
from typing import Any, cast


def text_of(row: Mapping[str, Any], key: str) -> str:
    """A text field; empty when there is none."""
    value = row.get(key)
    return value if isinstance(value, str) else ""


def objects(value: object) -> list[dict[str, Any]]:
    """The JSON objects of a list; empty for anything else."""
    found = cast("list[object]", value) if isinstance(value, list) else []
    return [cast("dict[str, Any]", entry) for entry in found if isinstance(entry, dict)]


def details(row: Mapping[str, Any]) -> dict[str, Any]:
    """The metadata; empty when it has none."""
    found = row.get("metadata")
    return cast("dict[str, Any]", found) if isinstance(found, dict) else {}


def labels_of(row: Mapping[str, Any]) -> list[str]:
    """The labels."""
    value = row.get("labels")
    return [label for label in cast("list[object]", value) if isinstance(label, str)] if isinstance(value, list) else []
