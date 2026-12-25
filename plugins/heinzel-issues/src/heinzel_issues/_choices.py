"""What Settings offers: the trackers there are, by name, and the settings of further connectors as fields.

Both come from what the installed packages say about themselves; no tracker is asked anything.
"""

import logging
import textwrap
from collections.abc import Iterable
from importlib.metadata import entry_points
from typing import Any

from pydantic import BaseModel, GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

from heinzel_issues._contract import ENTRY_POINTS, SETTINGS_POINTS

NONE = "none"
"""The value that switches Issues off."""
OWN = {NONE: "None · Issues is off", "beads": "Beads · a database on this computer"}
"""What Issues brings itself, first in the list."""
SPELLED = {"github": "GitHub", "gitlab": "GitLab"}
"""Names that a capital letter alone does not get right."""
ABOUT_LIMIT = 48
"""Characters of a package's own line that still fit a list on a phone."""
logger = logging.getLogger("heinzel_issues")


def named(connector: str) -> str:
    """A connector's name as a person knows it: `github` is GitHub, `team-board` is Team board."""
    return SPELLED.get(connector) or connector.replace("-", " ").replace("_", " ").capitalize()


def choices(installed: Iterable[str]) -> dict[str, str]:
    """The trackers one can choose, each with its name and half a line on what it is.

    None and Beads come first, then the others `installed`, each with its package's own line. One that is chosen and not
    installed is left out: the app then shows it under Other, by the name it was given, and keeps it.
    """
    about = {
        point.name: _about(point.dist.metadata.get("Summary", ""))
        for point in entry_points(group=ENTRY_POINTS)
        if point.dist
    }
    others = sorted({*installed} - {*OWN}, key=named)
    return {**OWN, **{name: f"{named(name)}{about.get(name, '')}" for name in others}}


def _about(summary: str) -> str:
    line = textwrap.shorten(summary.rstrip("."), ABOUT_LIMIT, placeholder="…")
    return f" · {line}" if line else ""


def models() -> dict[str, type[BaseModel]]:
    """The model of its settings of each installed connector that registers one; a broken one is left out."""
    found: dict[str, type[BaseModel]] = {}
    for point in entry_points(group=SETTINGS_POINTS):
        try:
            model = point.load()
            if point.name not in OWN and issubclass(model, BaseModel) and model.model_json_schema().get("properties"):
                found[point.name] = model
        except Exception as error:  # noqa: BLE001 - a broken third-party connector must not take Settings down
            event = "issues.settings.skipped"
            logger.warning(event, extra={"event": event, "connector": point.name, "error": type(error).__name__})
    return found


class AsFields:
    """Shows the tables of `issues.connectors` as a group of fields for each installed connector that registers them.

    Without one there is nothing to fill in but raw tables, which only experts get to see.
    """

    @classmethod
    def __get_pydantic_json_schema__(cls, source: CoreSchema, handler: GetJsonSchemaHandler) -> JsonSchemaValue:
        """The fields of the installed connectors, else the raw tables."""
        groups: dict[str, Any] = {
            name: {**handler(model.__pydantic_core_schema__), "title": named(name), "additionalProperties": False}
            for name, model in sorted(models().items())
        }
        return {"type": "object", "properties": groups} if groups else {**handler(source), "x-expert": True}
