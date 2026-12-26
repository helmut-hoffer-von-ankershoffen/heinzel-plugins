"""Project SM's two work reports before they enter the snapshot cache.

The agent table includes its own absolute path. Worktree identifiers include the host and a home
directory. Neither belongs in a snapshot. Ignore arbitrary table columns, free-form notes and URLs.
"""

import re
from datetime import datetime
from typing import Any, cast

WORK = ("work", "stats", "--by", "worktree")
AGENTS = ("work", "agents", "list")
CLAIMS = ("work", "list")
"""What somebody has taken: only read while main is red, to tell whether anybody mends it."""
REPORTS = (WORK, AGENTS, CLAIMS)

_SECRET = re.compile(r"(?i)gh[pousr]_|github_pat_|sk-|xox[baprs]-|bearer|password|token[ =:]")
_OPAQUE_ID = re.compile(r"[a-z0-9]{40,}", re.IGNORECASE)
_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}")
_REPO = re.compile(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+")
_AGENT = re.compile(r"(?:/root(?:/[a-zA-Z0-9_-]+)*|[a-zA-Z0-9][a-zA-Z0-9_-]{0,47})")
_BRANCH = re.compile(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_.-]+)*")
_BEAD = re.compile(r"(?:[a-z][a-z0-9]{0,20}-)?[a-z0-9]{3,8}(?:\.[a-z0-9]{1,6})*")
_BRANCH_KEY = re.compile(r"[0-9a-f]{64}")
_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)")
VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(?:rc[1-9][0-9]{0,5})?")
_STATE = re.compile(r"[A-Za-z][A-Za-z _-]{0,28}")
_MAIN_RED = re.compile(r"(?i)\bmain(?:'s)?\b[^.\n]{0,24}\bred\b|\bred\b[^.\n]{0,12}\bmain\b")
_RUN = re.compile(r"\b(?:[0-9]{9,14}|[0-9a-f]{8,40})\b")
_MAX_LABEL = 110
_TITLE = re.compile(r"[\w #.,:()+-]{1,110}")


def safe(value: object, pattern: re.Pattern[str] = _NAME) -> str:
    """One bounded identifier or label. Never coerce containers or return a partial match."""
    if (
        not isinstance(value, str)
        or len(value) > _MAX_LABEL
        or ".." in value
        or _SECRET.search(value)
        or _OPAQUE_ID.search(value)
    ):
        return ""
    return value if pattern.fullmatch(value) else ""


def number(value: object) -> int | None:
    """A positive pull request number as used in the activity or queue document."""
    text = str(value) if type(value) is int or isinstance(value, str) else ""
    return int(text) if re.fullmatch(r"[1-9][0-9]{0,8}", text) else None


def fields(row: dict[str, Any]) -> dict[str, Any]:
    """Only explicit associations. An assignee may be a person, never assume they are an agent."""
    return {
        "agent": safe(row.get("agent"), _AGENT),
        "parent": safe(row.get("parent"), _AGENT),
        "bead": safe(row.get("bead"), _BEAD),
        "repo": safe(row.get("repo"), _REPO),
        "pr": number(row.get("pr")),
        "branch": safe(row.get("branch"), _BRANCH),
        "target": safe(row.get("target"), VERSION),
        "state": safe(row.get("state") or row.get("status") or row.get("phase"), _STATE),
        "title": safe(row.get("activity") or row.get("title") or row.get("role"), _TITLE),
    }


def _route(line: object) -> dict[str, Any]:
    """SM's append-only routing table has four cells: bead, PR and role, agent ID, model."""
    if not isinstance(line, str) or not line.startswith("|") or not line.endswith("|"):
        return {}
    cells = [part.strip() for part in line[1:-1].split("|")]
    if len(cells) != 4:  # noqa: PLR2004 - fixed table format
        return {}
    bead, task, agent, _ = cells
    match = re.fullmatch(r"(?:PR #([1-9][0-9]*)|-)(?: (builder|reviewer))?", task)
    return fields(
        {
            "bead": bead,
            "agent": agent,
            "state": "registered",
            "pr": match[1] if match else None,
            "role": match[2] if match else "",
        }
    )


def _agent(row: dict[str, Any]) -> dict[str, Any]:
    item = fields({**row, "agent": row.get("agent") or row.get("id")})
    if row.get("parent") and not item["parent"]:
        return {}
    if row.get("seen"):
        try:
            seen = datetime.fromisoformat(str(row["seen"]))
        except ValueError:
            return {}
        if seen.tzinfo is None:
            return {}
        item["seen"] = seen.isoformat()
    return item


def branch_key(value: object) -> str:
    """SM's opaque repository and branch join key. Never a user-facing field."""
    return value if isinstance(value, str) and _BRANCH_KEY.fullmatch(value) else ""


def stamp(value: object) -> str:
    """An ISO UTC timestamp, without free text or local time guesses."""
    return value if isinstance(value, str) and _STAMP.fullmatch(value) else ""


def assignment(value: object) -> dict[str, str]:
    """Keep the one bead, its own clocks and an optional private join key."""
    # Keep duplicate keys even if a clock is missing so ambiguous joins stay ambiguous.
    row = cast("dict[str, Any]", value) if isinstance(value, dict) else {}
    return {
        "bead": safe(row.get("bead"), _BEAD),
        "created_at": stamp(row.get("created_at")),
        "assigned_at": stamp(row.get("assigned_at")),
        "branch_key": branch_key(row.get("branch_key")),
    }


def _claim(row: dict[str, Any]) -> dict[str, Any]:
    """One issue somebody has taken: does it speak of a red main, which runs and commits does it name; no word of it."""
    noted = cast("list[object]", row.get("notes") or [])
    notes = [cast("dict[str, Any]", note).get("text") for note in noted if isinstance(note, dict)]
    text = " ".join(str(part) for part in (row.get("title"), row.get("description"), *notes) if part)
    return {
        "bead": safe(row.get("bead"), _BEAD),
        "is_taken": row.get("status") == "in_progress",
        "is_core": "core" in cast("list[object]", row.get("repo") or []),
        "is_red": bool(_MAIN_RED.search(text)),
        "names": sorted(set(_RUN.findall(text)))[:20],
    }


def _claims(rows: object) -> dict[str, Any]:
    """What `sm work list` says of the issues somebody has taken; without a list nothing is known."""
    if not isinstance(rows, list):
        return {}
    known = [cast("dict[str, Any]", row) for row in cast("list[object]", rows) if isinstance(row, dict)]
    return {"claims": [_claim(row) for row in known]}


def project(args: tuple[str, ...], data: dict[str, Any]) -> dict[str, Any]:
    """Discard private fields before caching. Missing collections stay missing."""
    if args == CLAIMS:
        return _claims(data.get("rows"))
    if args == WORK:
        result: dict[str, Any] = {}
        if type(data.get("open")) is int and data["open"] >= 0:
            result["open"] = data["open"]
        if isinstance(data.get("assignments"), list):
            result["assignments"] = [assignment(row) for row in data["assignments"]]
        if isinstance(data.get("building"), list):
            building: list[dict[str, Any]] = []
            for row in data["building"]:
                if not isinstance(row, dict):
                    building.append({})
                    continue
                item = fields(cast("dict[str, Any]", row))
                raw = cast("dict[str, Any]", row).get("worktree")
                item["worktree"] = safe(raw.rsplit("/", 1)[-1]) if isinstance(raw, str) else ""
                building.append(item)
            result["building"] = building
        return result
    if isinstance(data.get("agents"), list) and data["agents"]:
        return {
            "agents": [_agent(cast("dict[str, Any]", row)) if isinstance(row, dict) else {} for row in data["agents"]]
        }
    if isinstance(data.get("rows"), list):
        return {"routes": [item for row in data["rows"] if (item := _route(row)).get("agent") and item["bead"]]}
    return {}


def version(value: object) -> str:
    """A bounded Core release identifier without its tag prefix."""
    return safe(value, VERSION)
