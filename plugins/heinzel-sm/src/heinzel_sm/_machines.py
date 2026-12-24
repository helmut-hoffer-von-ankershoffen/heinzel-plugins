"""The Machines tab: the hosts and their VMs, what coordinates them, what went live where, and how fast hz answers."""

from pydantic import BaseModel, ConfigDict, Field

from heinzel_sm._models import ControlPlane, Event, Page, Source, plugin_version
from heinzel_sm._performance import Performance


class MachinesPage(BaseModel):
    """Four former tabs (Runners, Fleet, Deployments, Performance) as the parts of one page."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    runners: Page = Field(description="Hosts, VMs, jobs and waits.")
    fleet: ControlPlane = Field(description="What coordinates them, and whether each part answers.")
    events: list[Event] = Field(default_factory=list[Event], description="What went live or failed, newest first.")
    event_sources: list[Source] = Field(default_factory=list[Source])
    performance: Performance = Field(description="How fast hz answers per host, its memory and CPU.")
    plugin_version: str = Field(default_factory=plugin_version)
