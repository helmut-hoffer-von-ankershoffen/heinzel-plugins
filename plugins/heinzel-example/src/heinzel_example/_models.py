"""Models returned by the plugin's operations."""

from typing import ClassVar

from heinzel import ModuleSettings
from pydantic import BaseModel, Field


class ExampleAbout(BaseModel):
    """What this plugin is and where it runs."""

    plugin: str = Field(description="Distribution name of the plugin.")
    version: str = Field(description="Installed version of the plugin.")
    heinzel_version: str = Field(description="Version of the Heinzelmännchen it runs in.")
    modules: list[str] = Field(description="Qualified names of the modules the plugin provides.")


class ExampleGreeting(BaseModel):
    """A greeting."""

    text: str


class ExampleSettings(ModuleSettings):
    """Settings of the plugin: its table in the `hz` config files, or `HZ_<PLUGIN>__<FIELD>` variables."""

    greeting: str = Field(default="Hello", description="How `hello` greets.")

    allowed_in_project: ClassVar[frozenset[str]] = frozenset({"greeting"})
    """What a project's hz.toml, which someone else may control, sets: never a program, path, address or limit."""
