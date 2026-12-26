"""A small made-up flow for the tests of the views: three changes and two test versions."""

from heinzel_sm._flow_page import document

USUAL = {"asked": 60, "building": 40, "review": 15, "checks": 90, "queue": 10, "main": 30, "candidate": 45}


def at(clock, day=15):
    return f"2026-01-{day:02d}T{clock}:00Z"


def change(key, *trail, **more):
    steps = [{"station": station, "at": moment} for station, moment in trail]
    row = dict.fromkeys(("stuck", "bead", "branch", "pr", "sha", "version", "worker", "priority", "asked_by"))
    return row | {
        "key": key, "title": f"Change {key}", "kind": "feature", "repo": "core",
        "station": steps[-1]["station"], "since": steps[-1]["at"], "trail": steps,
    } | more  # fmt: skip


def flow(*items, **more):
    names = ("asked", "building", "review", "checks", "queue", "main", "candidate", "released")
    stations = [
        {
            "id": name, "title": name.capitalize(), "count": sum(item["station"] == name for item in items),
            "oldest_minutes": None, "median_minutes": USUAL.get(name), "median_before": USUAL.get(name), "left": 9,
        }
        for name in names
    ]  # fmt: skip
    data = {
        "as_of": at("10:00"), "since": at("10:00", 14), "stations": stations, "items": list(items), "workers": [],
        "candidates": [], "hours": [], "measures": {}, "slowest": {"station": "checks", "share": 0.31}, "gaps": [],
    } | more  # fmt: skip
    return data | {"items": ready(data)}


def ready(data):
    """The changes with the time from which each can be used, as the page adds it; the rest stays as sm sent it."""
    trains = [{"at": at("10:00"), **{key: value for key, value in one.items() if value}} for one in data["candidates"]]
    known = document({"format": 1} | data | {"candidates": trains, "workers": [], "measures": {}, "slowest": None})
    assert known is not None
    found = {item.key: item.ready and item.ready.strftime("%Y-%m-%dT%H:%M:%SZ") for item in known.items}
    return [item | {"ready": found.get(item["key"])} for item in data["items"]]


BUG = change(
    "bug", ("asked", at("07:00")), ("building", at("07:30")), ("checks", at("08:00")), ("building", at("08:20")),
    ("checks", at("08:30")), kind="bug", title="The tray loses its icon", pr=41, stuck="a test failed twice",
    asked_by="owner", bead="demo-1", branch="fix/tray",
)  # fmt: skip
MOVED = change(
    "moved", ("asked", at("06:00")), ("building", at("06:30")), ("checks", at("07:00")), ("queue", at("07:40")),
    ("main", at("07:50")), ("candidate", at("08:00")), ("main", at("08:30")), ("candidate", at("09:00")),
    ("released", at("09:40")), version="1.5.0rc8", asked_by="agent",
)  # fmt: skip
IDEA = change("idea", ("asked", at("09:00")), asked_by="agent", kind="chore")
TRAINS = [
    {"version": "1.5.0rc7", "state": "rejected", "began": at("08:00"), "at": at("08:30"), "holds": ["moved"]},
    {"version": "1.5.0rc8", "state": "accepted", "began": at("09:00"), "at": at("09:40"), "holds": ["moved"]},
]
