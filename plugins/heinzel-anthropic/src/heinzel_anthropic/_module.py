"""The module, its settings and its credential, apart from `__init__` so the parts can name them without a cycle."""

import urllib.parse
from typing import ClassVar

from heinzel import Module, ModuleSettings
from pydantic import Field, field_validator

ADDRESS = "https://api.anthropic.com"
"""Where the Claude API is."""
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})

module = Module("anthropic", "Claude for your Heinzels, through the Claude API.")

API_KEY = module.credential(
    "api-key",
    purpose="Claude API key, from platform.claude.com under API keys; what your Heinzels use is billed to its account",
    required=False,  # without it the option says so, and the rest of hz works
)
"""Read from the keychain, never from `ANTHROPIC_API_KEY`: that variable is often set for another program."""


@module.settings
class AnthropicSettings(ModuleSettings):
    """Where the Claude API is. Only the person decides it, never a project's `hz.toml`."""

    ignored_in_project: ClassVar[frozenset[str]] = frozenset({"base_url"})

    base_url: str = Field(
        default=ADDRESS,
        title="Address of the Claude API",
        description="Anthropic's own address, or a server on this computer for a test. No other address gets your key.",
        json_schema_extra={"x-expert": True},
    )

    @field_validator("base_url")
    @classmethod
    def _own_or_here(cls, value: str) -> str:
        """Anthropic's address or this computer: a key must not go anywhere else.

        Raises:
            ValueError: If it is another address.
        """
        address = value.rstrip("/")
        parts = urllib.parse.urlsplit(address)
        here = parts.scheme == "http" and parts.hostname in LOOPBACK and parts.username is None
        if address != ADDRESS and not here:
            msg = f"use {ADDRESS}, or http://127.0.0.1:<port> for a test"
            raise ValueError(msg)
        return address

    @property
    def local(self) -> bool:
        """Whether the address is a server on this computer."""
        return self.base_url != ADDRESS
