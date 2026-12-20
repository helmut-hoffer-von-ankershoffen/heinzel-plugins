"""Which part of an RC consumed the time? Only measure completed, unambiguous spans."""

from collections import Counter

from heinzel_sm import _connections, _flow, _flow_wire
from heinzel_sm._facts import Reading, dict_of, list_of, time_of
from heinzel_sm._models import FactoryConnection, FactoryFlow, FactoryMeasurement, FactoryTiming


def intervals(flow: FactoryFlow, releases: Reading, tickets: Reading) -> list[FactoryTiming]:
    """Reuse the same local PR and tag records as the board, without querying any service."""
    records = _flow.handoffs(releases)
    claims = Counter(row.pr for row in records)
    owners = {(item.id, item.pr): item.repo for item in flow.rcs.items if item.pr and item.repo}
    preparation: list[FactoryMeasurement] = []
    review: list[FactoryMeasurement] = []
    publication: list[FactoryMeasurement] = []
    activity = list_of(tickets.data.get("releases")) if tickets.usable else []
    for row in records:
        if claims[row.pr] != 1:
            continue
        name, tag, opened = row.version, row.handed_off_at, row.pr_opened_at
        if row.requested_at:
            preparation.append(_connections.measure(name, row.requested_at, opened))
        review.append(_connections.measure(name, opened, tag))
        repo = owners.get((name, row.pr))
        matches = [
            entry
            for entry in map(dict_of, activity)
            if entry.get("tag") == f"v{name}" and _flow_wire.fields(entry)["repo"].endswith("/heinzel")
        ]
        if len(matches) == 1 and repo and matches[0].get("repo") == repo:
            published = time_of(matches[0].get("published_at"))
            if published and tag <= published <= tickets.cutoff:
                publication.append(_connections.measure(name, tag, published))
    local = releases.answer.read_at
    spans = [
        ("Request → PR opened", "Preparation before the release PR opened.", preparation, local),
        ("PR opened → tag", "Includes release checks, merge wait and tag handoff.", review, local),
        (
            "Tag → GitHub",
            "From tag handoff to confirmed GitHub publication.",
            publication,
            min(local, tickets.answer.read_at),
        ),
    ]
    return [
        FactoryTiming(label=label, note=note, read_at=sampled, **_connections.history(samples))
        for label, note, samples, sampled in spans
        if samples
    ]


def attach(
    connections: list[FactoryConnection], flow: FactoryFlow, releases: Reading, tickets: Reading
) -> list[FactoryConnection]:
    """Expose the drill-down on the same connection in the app, CLI and MCP."""
    return [
        edge.model_copy(update={"intervals": intervals(flow, releases, tickets)}) if edge.destination == "rcs" else edge
        for edge in connections
    ]
