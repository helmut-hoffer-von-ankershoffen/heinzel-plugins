"""Which part of an RC consumed the time? Only measure completed, unambiguous spans."""

from collections import Counter

from heinzel_sm import _connections, _flow, _flow_wire
from heinzel_sm._facts import Reading, dict_of, list_of, time_of, words
from heinzel_sm._models import FactoryConnection, FactoryFlow, FactoryMeasurement, FactoryTiming, PageRow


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


def within(whole: FactoryConnection, parts: list[FactoryTiming]) -> tuple[list[FactoryTiming], list[PageRow]]:
    """One population: a part keeps only samples of RCs the whole measured, each at most its own RC's whole.

    A sample of an RC without a measured whole cannot be checked and is not shown; a sample longer than its RC's
    whole means part and whole disagree. Each is said once per part, never hidden.
    """
    totals = {sample.label: sample.minutes for sample in whole.samples}
    kept: list[FactoryTiming] = []
    flags: list[PageRow] = []
    for part in parts:
        unchecked = [s for s in part.samples if s.label not in totals]
        longer = [s for s in part.samples if s.label in totals and round(s.minutes, 1) > round(totals[s.label], 1)]
        samples = [s for s in part.samples if s not in unchecked and s not in longer]
        if longer:
            said = ", ".join(f"{s.label} {words(s.minutes)} of {words(totals[s.label])}" for s in longer)
            flags.append(
                PageRow(
                    label=f"{part.label}: part and whole disagree",
                    value=f"{len(longer)} of {len(part.samples)} samples not shown ({said})",
                    tone="warn",
                )
            )
        if unchecked:
            flags.append(
                PageRow(
                    label=f"{part.label}: no measured whole",
                    value=f"{len(unchecked)} sample{'s' if len(unchecked) != 1 else ''} without a measured whole, "
                    "not shown",
                )
            )
        if samples:
            kept.append(part.model_copy(update=_connections.history(samples)))
    return kept, flags


def attach(
    connections: list[FactoryConnection], flow: FactoryFlow, releases: Reading, tickets: Reading
) -> list[FactoryConnection]:
    """Expose the drill-down on the same connection in the app, CLI and MCP."""
    found: list[FactoryConnection] = []
    for edge in connections:
        if edge.destination != "rcs":
            found.append(edge)
            continue
        parts, flags = within(edge, intervals(flow, releases, tickets))
        found.append(edge.model_copy(update={"intervals": parts, "facts": [*edge.facts, *flags]}))
    return found
