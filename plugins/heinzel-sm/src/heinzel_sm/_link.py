"""Cross-report links. A PR number alone never identifies a repository or a release."""

from collections import defaultdict

from heinzel_sm import _flow_wire as wire
from heinzel_sm._facts import Reading, dict_of, list_of
from heinzel_sm._models import FactoryBacklog, FactoryItem, FactoryStage
from heinzel_sm._pace import observations
from heinzel_sm._read import runner_gaps

type Key = tuple[str, int]


def merged(beads: FactoryBacklog, queue: Reading, prs: FactoryStage) -> FactoryBacklog:
    """Keep historical links separate from open PRs and from checkout assignments."""
    if not queue.usable:
        return beads
    opened = {(item.repo, item.pr) for item in prs.items}
    records: dict[Key, set[tuple[str, str]]] = defaultdict(set)
    for row in map(dict_of, list_of(queue.data.get("entries"))):
        values = wire.fields(row)
        repo, pr = values["repo"], values["pr"]
        if repo and pr and (repo, pr) not in opened:
            records[repo, pr].add((values["bead"], values["state"]))
    history: dict[str, list[str]] = defaultdict(list)
    for (repo, pr), rows in records.items():
        if len(rows) == 1:
            bead, state = next(iter(rows))
            if bead and state == "merged":
                history[bead].append(f"{repo}#{pr}")
    items = [item.model_copy(update={"merged_prs": history[item.id][:60]}) for item in beads.items]
    return beads.model_copy(update={"items": items})


def branches(prs: FactoryStage, runners: Reading | None, worktrees: FactoryStage) -> FactoryStage:
    """Attach the branch and its recorded bead only for an unambiguous checkout."""
    names: dict[Key, set[str]] = defaultdict(set)
    if runners and runners.usable and not runner_gaps(runners.data)[1]:
        for row in map(dict_of, list_of(runners.data.get("jobs_now"))):
            values = wire.fields(row)
            if values["repo"] and values["pr"] and values["branch"]:
                names[values["repo"], values["pr"]].add(values["branch"])
    for item in [*prs.items, *worktrees.items]:
        if item.repo and item.pr and item.branch:
            names[item.repo, item.pr].add(item.branch)
    items: list[FactoryItem] = []
    for item in prs.items:
        candidates = names.get((item.repo, item.pr or 0), set())
        if len(candidates) != 1:
            items.append(item)
            continue
        branch = next(iter(candidates))
        trees = [tree for tree in worktrees.items if tree.repo == item.repo and tree.branch == branch]
        unique = sum(repo == item.repo and branch in values for (repo, _), values in names.items()) == 1
        bead = item.bead
        if unique and len(trees) == 1 and trees[0].pr in (None, item.pr):
            bead = bead or trees[0].bead
        items.append(item.model_copy(update={"branch": branch, "bead": bead}))
    return prs.model_copy(update={"items": items})


def publications(tickets: Reading, goals: Reading | None) -> dict[str, Key]:
    """Cross-check a release metric's exact tag against the unique Core publishing repository."""
    if not tickets.usable or not goals or not goals.usable:
        return {}
    publications: dict[str, set[str]] = defaultdict(set)
    for row in map(dict_of, list_of(tickets.data.get("releases"))):
        repo = wire.fields(row)["repo"]
        if repo.endswith("/heinzel") and isinstance(row.get("tag"), str):
            publications[row["tag"]].add(repo)
    links: dict[str, set[Key]] = defaultdict(set)
    for row in map(dict_of, list_of(goals.data.get("releases"))):
        tag = row.get("tag")
        pr = wire.number(row.get("pr"))
        if not isinstance(tag, str) or not tag.startswith("v") or not pr:
            continue
        version = wire.version(tag[1:])
        if version and len(publications[tag]) == 1:
            repo = next(iter(publications[tag]))
            if "repo" not in row or row["repo"] == repo:
                links[version].add((repo, pr))
    return {version: next(iter(keys)) for version, keys in links.items() if len(keys) == 1}


def targets(prs: FactoryStage, versions: list[FactoryItem]) -> FactoryStage:
    """The release PR itself is a known link. No claim about other PRs merged before it."""
    links: dict[Key, set[str]] = defaultdict(set)
    for item in versions:
        if item.repo and item.pr:
            links[item.repo, item.pr].add(item.id)
    items: list[FactoryItem] = []
    for item in prs.items:
        matches = links.get((item.repo, item.pr or 0), set())
        target = next(iter(matches)) if len(matches) == 1 and not item.target else item.target
        items.append(item.model_copy(update={"target": target}))
    return prs.model_copy(update={"items": items})


def preceding_rc(tickets: Reading, finals: dict[str, FactoryItem], visible: set[str]) -> dict[str, FactoryItem]:
    """The same publication interval as the chart. This is chronology, not an assertion of identical builds."""
    seen, since = observations(tickets, tickets.cutoff)
    owners = {
        repo
        for row in map(dict_of, list_of(tickets.data.get("releases")))
        if (repo := wire.fields(row)["repo"]).endswith("/heinzel")
    }
    if since is None or len(owners) != 1:
        return finals
    result = finals.copy()
    for version, final in finals.items():
        if version not in seen:
            continue
        earlier = [v for v in seen if v.startswith(f"{version}rc") and seen[v] < seen[version]]
        if earlier:
            last = max(seen[v] for v in earlier)
            near = [v for v in earlier if seen[v] == last]
            if len(near) == 1 and near[0] in visible:
                result[version] = final.model_copy(update={"previous_rc": near[0]})
    return result
