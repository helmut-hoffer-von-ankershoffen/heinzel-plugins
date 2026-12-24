"""The one route table of the sm pages: tab slugs, labels and the old slugs that redirect.

Slugs and words follow the sm glossary: one word per concept, the tab label is the page title.
"""

TABS = ("flow", "issues", "pull-requests", "releases", "machines")
"""The tab slugs in their order; each is the tab's web route under `/plugins/sm/`."""
TITLES = {
    "flow": "Flow",
    "issues": "Issues",
    "pull-requests": "Pull requests",
    "releases": "Releases",
    "machines": "Machines",
}
"""The tab label, also the page title."""
RENAMED = {
    "overview": "flow",
    "deployments": "machines",
    "runners": "machines",
    "fleet": "machines",
    "performance": "machines",
    "queue": "pull-requests",
    "activity": "issues",
    "events": "machines",
    "control": "machines",
}
"""Old tab slug -> its new one; the old route stays registered as a redirect, so a bookmark still opens."""
ROUTES = {name: f"/plugins/sm/{name}" for name in (*TABS, *RENAMED)}
"""Every page route, the old slugs included; a Today card's Open button goes to its own tab."""
