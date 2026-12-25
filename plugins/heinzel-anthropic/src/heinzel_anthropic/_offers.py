"""The Claude models on offer: one for each of hz's levels."""

from typing import Any

from heinzel import ModelOffer

_COMMON: dict[str, Any] = {
    "context_window": 1_000_000,
    "efforts": ["low", "medium", "high", "xhigh", "max"],
    "thinking": "adaptive",
}

OFFERS = [
    ModelOffer(
        id="claude-sonnet-5-6",
        title="Claude Sonnet 5.6",
        description="For everyday work: a good answer in good time.",
        level="medium",
        **_COMMON,
    ),
    ModelOffer(
        id="claude-opus-5-6",
        title="Claude Opus 5.6",
        description="For hard work that needs care. Costs the most.",
        level="high",
        **_COMMON,
    ),
    ModelOffer(
        id="claude-haiku-5-5",
        title="Claude Haiku 5.5",
        description="For short, simple tasks. Fastest, and costs the least.",
        level="low",
        **_COMMON,
    ),
]
"""The first one runs when nobody chose a model or a level."""
