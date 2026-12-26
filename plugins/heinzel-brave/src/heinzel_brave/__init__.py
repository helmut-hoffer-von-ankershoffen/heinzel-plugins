"""Brave Search for your Heinzels: they search the web on your own key."""

from heinzel import Check, Credentials, HeinzelError, Prompter, Status

from heinzel_brave._api import NAME, BraveSearch
from heinzel_brave._module import API_KEY, module

NO_KEY = "Brave Search has no key yet, so your Heinzels' own AI searches the web. Add one in Settings, Connectors."
USES_KEY = "Brave Search uses the key from your keychain."


@module.health
def key_there(credentials: Credentials) -> list[Check]:
    """Whether there is a key for Brave Search; no request is made. Without one nothing is broken."""
    kept = BraveSearch(credentials).service().key == "kept"
    return [Check(name="brave search", status=Status.UP, detail=USES_KEY if kept else NO_KEY)]


@module.setup(required=False)
def setup(prompter: Prompter, credentials: Credentials) -> None:
    """Add your Brave Search key; its account pays for what your Heinzels search."""
    search = BraveSearch(credentials)
    if search.service().key == "kept":
        prompter.say(USES_KEY)
        return
    if not prompter.confirm("Do you have a Brave Search key? You get one at api-dashboard.search.brave.com"):
        return
    try:
        search.keep_key(prompter.secret("Brave Search key"))
    except HeinzelError as error:
        prompter.say(str(error))


__all__ = ["API_KEY", "NAME", "BraveSearch", "key_there", "module", "setup"]
