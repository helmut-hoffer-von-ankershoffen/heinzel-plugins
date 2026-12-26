"""The module and its credential, apart from `__init__` so the parts can name them without a cycle."""

from heinzel import Module

KEY_PAGE = "https://api-dashboard.search.brave.com/app/keys"
"""Where a person makes a key, after they have chosen a plan."""

module = Module("brave", "Brave Search for your Heinzels: they search the web on your own key.")

API_KEY = module.credential(
    "api-key",
    purpose="Brave Search API key, from api-dashboard.search.brave.com under API keys; its account pays for searches",
    required=False,  # without it the Heinzels' own AI searches, and the rest of hz works
)
"""Read from the keychain, never from `BRAVE_API_KEY`: that variable is often set for another program."""
