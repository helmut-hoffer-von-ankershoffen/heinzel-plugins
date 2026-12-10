"""Settings: the `[slack]` table of the `hz` config files, or `HZ_SLACK__<FIELD>`."""

from pathlib import Path
from typing import ClassVar

from heinzel import ModuleSettings
from pydantic import Field


class SlackSettings(ModuleSettings):
    """Whose Slack this is, and how long a draft may wait for a yes.

    All of it is ignored in a project hz.toml: a repository must not choose whose direct message receives your drafts.
    """

    bot_enabled: bool | None = Field(
        default=None,
        description="Enable the Slack bot channel; false disables it independently of reviewed links. "
        "When unset, an owner, workspace or either stored bot token keeps existing bot setup active.",
    )

    cli_path: Path | None = Field(default=None, description="Exact native SlackCLI executable for reviewed links.")
    cli_profile: str = Field(
        default="",
        max_length=128,
        pattern=r"^[A-Za-z0-9_.:@-]*$",
        description="Exact stored file-backed SlackCLI profile key for reviewed links.",
    )

    owner: str = Field(
        default="",
        pattern=r"^([UW][A-Z0-9]{6,20})?$",
        title="Your Slack member ID",
        description="Your member ID in the workspace (profile, three dots, Copy member ID), like U01ABCDEF. "
        "Drafts and notices go to your direct message with the app, and only your click approves.",
        examples=["U01ABCDEF"],
    )
    team: str = Field(
        default="",
        pattern=r"^(T[A-Z0-9]{6,20})?$",
        title="Workspace ID",
        description="Required before posting: workspace ID the app must belong to (like T01ABCDEF).",
    )
    client_id: str = Field(
        default="",
        pattern=r"^([0-9]{3,20}\.[0-9]{3,20})?$",
        title="App Client ID",
        description="Client ID of your Slack app (Basic Information, App Credentials), like 1234567890.1234567890. "
        "Needed to sign in to Slack from Heinzel; its Client Secret is stored with "
        "`hz system credential set client-secret --service slack`.",
        examples=["1234567890.1234567890"],
        json_schema_extra={"x-expert": True},
    )
    redirect_port: int = Field(
        default=8749,
        ge=1024,
        le=65535,
        title="Sign-in return port",
        description="Port on this computer that Slack's sign-in returns to, as http://localhost:PORT/auth/slack. "
        "The same address must be a Redirect URL of your Slack app.",
        json_schema_extra={"x-expert": True},
    )
    approval_minutes: int = Field(
        default=240,
        ge=1,
        le=10_080,
        title="Time to answer",
        description="How long a shared draft can be approved or declined; after that it expires.",
        json_schema_extra={"x-unit": "minutes"},
    )
    timeout: float = Field(
        default=30.0,
        gt=0,
        le=120,
        title="Time limit",
        description="How long to wait for each Slack call.",
        json_schema_extra={"x-expert": True, "x-unit": "seconds"},
    )

    poll_seconds: float = Field(
        default=3.0,
        ge=1,
        le=60,
        title="Reply check interval",
        description="While a question waits, how often to look for a typed reply in its thread.",
        json_schema_extra={"x-expert": True, "x-unit": "seconds"},
    )

    ignored_in_project: ClassVar[frozenset[str]] = frozenset(
        {
            "owner",
            "team",
            "approval_minutes",
            "timeout",
            "cli_path",
            "cli_profile",
            "bot_enabled",
            "poll_seconds",
            "client_id",
            "redirect_port",
        }
    )
