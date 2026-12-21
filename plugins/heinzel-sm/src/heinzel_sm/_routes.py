"""The one route table of the sm pages: tab slugs, labels and the old slugs that redirect.

Slugs and words follow the sm glossary: one word per concept, the tab label is the page title.
"""

TABS = ("overview", "issues", "pull-requests", "releases", "deployments", "runners", "fleet", "performance")
"""The tab slugs in the order of the sm glossary; each is the tab's web route under `/plugins/sm/`."""
TITLES = {
    "overview": "Overview",
    "issues": "Issues",
    "pull-requests": "Pull requests",
    "releases": "Releases",
    "deployments": "Deployments",
    "runners": "Runners",
    "fleet": "Fleet",
    "performance": "Performance",
}
"""The tab label, also the page title."""
RENAMED = {"queue": "pull-requests", "activity": "issues", "events": "deployments", "control": "fleet"}
"""Old tab slug -> its new one; the old route stays registered as a redirect for one minor release."""
ROUTES = {name: f"/plugins/sm/{name}" for name in (*TABS, *RENAMED)}
"""Every page route, the old slugs included; a Today card's Open button goes to its own tab."""
