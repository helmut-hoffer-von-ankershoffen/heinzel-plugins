"""Which sign-in reaches the Claude API: the stored key, else the profile of Anthropic's program `ant`.

The first one that is set is used, and both are named, so nobody has to guess who is billed. This module only looks
whether the profile's files are there. Anthropic's own package reads and renews them when a request is made.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from heinzel import Credentials

from heinzel_anthropic._module import API_KEY, AnthropicSettings
from heinzel_anthropic._words import NOT_SIGNED_IN

IGNORED_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
"""Variables Anthropic's own clients read; the plugin says that they are there and leaves them alone."""

Way = Literal["key", "profile"]


@dataclass(frozen=True, slots=True)
class Account:
    """What is set up now; `repr` never shows the key."""

    key: bool
    profile: str
    """The profile's name when `ant` has set it up, else empty."""
    ignored: tuple[str, ...] = ()
    """The variables that hold a key hz doesn't use."""

    @property
    def way(self) -> Way | None:
        """The sign-in in use: the key first, else the profile, else none."""
        if self.key:
            return "key"
        return "profile" if self.profile else None

    @property
    def sentence(self) -> str:
        """The state in plain words, for the option in Settings and for Doctor."""
        if self.way == "key":
            said = "Uses the API key from your keychain."
            if self.profile:
                said += f" The sign-in of ant ({self.profile}) is there too and is not used."
        elif self.way == "profile":
            said = f"Uses the sign-in of ant ({self.profile})."
        else:
            said = NOT_SIGNED_IN
        if self.ignored:
            said += f" {' and '.join(self.ignored)} is set here and is not used."
        return said


def profile_file(name: str) -> Path:
    """Where `ant` keeps what isn't secret about the profile `name`, as Anthropic's package finds it.

    Worked out here because importing that package takes seconds, too long for a state people wait for.
    """
    folder = os.environ.get("ANTHROPIC_CONFIG_DIR")
    return (Path(folder) if folder else Path.home() / ".config" / "anthropic") / "configs" / f"{name}.json"


def profile_there(name: str) -> bool:
    """Whether `ant` has set up the profile `name`; looks for the file and doesn't open it."""
    try:
        return profile_file(name).is_file()
    except (OSError, RuntimeError):  # RuntimeError: this process has no home folder
        return False


def account(settings: AnthropicSettings, credentials: Credentials) -> Account:
    """What is set up now, read afresh: a person may store a key in a terminal while hz runs.

    Raises:
        HeinzelError: If the keychain can't be read.
    """
    return Account(
        key=bool((credentials.get(API_KEY) or "").strip()),
        profile=settings.profile if profile_there(settings.profile) else "",
        ignored=tuple(name for name in IGNORED_KEYS if os.environ.get(name)),
    )
