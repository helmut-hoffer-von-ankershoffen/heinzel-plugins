"""Which Core versions are release candidates.

`X.Y.ZrcN` says it itself. A plain `X.Y.Z` does not: a candidate on Beta and the release it becomes are the same files
under the same number, so sm reads the stage from GitHub and `sm status --activity` names it per release. An sm that
does not name it knows no plain candidate: its plain numbers are releases, as they always were.
"""

from collections.abc import Mapping
from datetime import datetime

from heinzel_sm._facts import dict_of, list_of, short_repo, time_of
from heinzel_sm._flow_wire import version as core_version

type Promotions = Mapping[str, datetime | None]
"""Every plain number that is or was a candidate, and when it became the release (None: it is on Beta)."""


def promotions(activity: Mapping[str, object]) -> dict[str, datetime | None]:
    """The plain candidates in an answer of `sm status --activity`."""
    found: dict[str, datetime | None] = {}
    for row in map(dict_of, list_of(activity.get("releases"))):
        tag = str(row.get("tag") or "")
        ours = tag.startswith("v") and short_repo(str(row.get("repo") or "")) == "Core"
        version = core_version(tag[1:]) if ours else ""
        promoted = time_of(row.get("promoted_at"))
        if version and "rc" not in version and (promoted is not None or row.get("stage") == "candidate"):
            found[version] = promoted
    return found


def was_candidate(version: str, known: Promotions) -> bool:
    """A candidate now, or a release that was one."""
    return "rc" in version or version in known


def is_candidate(version: str, known: Promotions) -> bool:
    """A candidate that is not the release (yet)."""
    return "rc" in version or (version in known and known[version] is None)
