"""What is there for a person on the first page: what only he can do, and what each of his Macs runs.

How the day goes stands in `_first`, because every tab says it.
"""

from collections.abc import Sequence

from heinzel_sm._first import needs
from heinzel_sm._models import ChannelNow, MacNow, Problem, Today
from heinzel_sm._performance import PerformanceHost


def macs(hosts: Sequence[PerformanceHost]) -> list[MacNow]:
    """The Macs whose version is known."""
    return [
        MacNow(
            name=one.host[:1].upper() + one.host[1:],
            version=one.version,
            channel=one.channel,
            at=one.sampled_at,
            updates=one.updates.itself,
        )
        for one in hosts
        if one.version
    ]


def build(problems: Sequence[Problem | None], macs: Sequence[MacNow], channels: Sequence[ChannelNow]) -> Today:
    """The answers of the first page that no other tab gives."""
    return Today(
        needs=needs(problems),
        macs=list(macs),
        stable=next((one for one in channels if one.name == "Stable" and one.version), None),
    )
