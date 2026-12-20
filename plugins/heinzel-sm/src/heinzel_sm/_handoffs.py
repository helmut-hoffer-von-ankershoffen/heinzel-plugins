"""Pair recorded worktree assignments and PR openings without exposing private join keys."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from heinzel_sm import _flow_wire as wire
from heinzel_sm._facts import Reading, dict_of, list_of, short_repo, time_of
from heinzel_sm._models import FactoryItem, FactoryStage

type Interval = tuple[str, datetime, datetime]
type Key = tuple[str, int]
type Starts = dict[str, tuple[str, datetime]]


@dataclass(frozen=True)
class Opening:
    """One exact match, shared by the cross-stage links and the chart."""

    identity: Key
    bead: str
    span: Interval


def _assignments(work: Reading) -> tuple[list[Interval], Starts]:
    rows = list(map(wire.assignment, list_of(work.data.get("assignments"))))
    beads = Counter(row["bead"] for row in rows)
    keys = Counter(row["branch_key"] for row in rows)
    assigned: list[Interval] = []
    starts: Starts = {}
    for row in rows:
        bead = row["bead"]
        start = time_of(row["created_at"])
        end = time_of(row["assigned_at"])
        if not (bead and beads[bead] == 1 and start and end and start <= end <= work.cutoff):
            continue
        assigned.append((bead, start, end))
        key = row["branch_key"]
        if key and keys[key] == 1:
            starts[key] = bead, end
    return assigned, starts


def _queue_beads(queue: Reading) -> dict[Key, set[str]]:
    """Only explicit bead claims on the same repository and PR can veto a match."""
    links: dict[Key, set[str]] = defaultdict(set)
    if queue.usable:
        for row in map(dict_of, list_of(queue.data.get("entries"))):
            fields = wire.fields(row)
            if fields["repo"] and fields["pr"] and row.get("bead") not in (None, ""):
                links[fields["repo"], fields["pr"]].add(fields["bead"])
    return links


def _identity(row: dict[str, Any]) -> Key:
    return wire.fields(row)["repo"], wire.number(row.get("number")) or 0


def _openings(starts: Starts, activity: Reading, queue: Reading, cutoff: datetime) -> list[Opening]:
    prs = dict_of(activity.data.get("prs"))
    rows = [dict_of(row) for name in ("open_list", "merged_list") for row in list_of(prs.get(name))]
    keys = Counter(wire.branch_key(row.get("branch_key")) for row in rows)
    identities = Counter(map(_identity, rows))
    links = _queue_beads(queue)
    opened: list[Opening] = []
    for row in rows:
        key = wire.branch_key(row.get("branch_key"))
        if key not in starts or keys[key] != 1:
            continue
        bead, start = starts[key]
        repo, pr = identity = _identity(row)
        if not repo or not pr or identities[identity] != 1 or links[identity] - {bead}:
            continue
        if row.get("bead") not in (None, "", bead):
            continue
        end = time_of(wire.stamp(row.get("opened_at")))
        merged = time_of(wire.stamp(row.get("merged_at")))
        if end and start <= end <= cutoff and (merged is None or end <= merged):
            opened.append(Opening(identity, bead, (f"{short_repo(repo)} #{pr}", start, end)))
    return opened


def intervals(work: Reading | None, activity: Reading, queue: Reading) -> tuple[list[Interval], list[Opening]]:
    """Assignment is independently measurable even when the branch or activity is unknown."""
    if not work or not work.usable:
        return [], []
    assigned, starts = _assignments(work)
    if not starts or not activity.usable:
        return assigned, []
    return assigned, _openings(starts, activity, queue, min(work.cutoff, activity.cutoff))


def related_prs(stage: FactoryStage, worktrees: FactoryStage, matches: list[Opening]) -> FactoryStage:
    """An assignment can identify the bead of an open PR, even if its raw branch name is private."""
    if not matches:
        return stage
    links = {match.identity: match.bead for match in matches}
    items: list[FactoryItem] = []
    for item in stage.items:
        bead = links.get((item.repo, item.pr or 0))
        trees = [tree for tree in worktrees.items if tree.bead == bead]
        if bead and not item.bead and len(trees) == 1:
            tree = trees[0]
            if (
                tree.repo in ("", item.repo)
                and tree.pr in (None, item.pr)
                and (not tree.branch or not item.branch or tree.branch == item.branch)
            ):
                items.append(item.model_copy(update={"bead": bead}))
                continue
        items.append(item)
    return stage.model_copy(update={"items": items})
