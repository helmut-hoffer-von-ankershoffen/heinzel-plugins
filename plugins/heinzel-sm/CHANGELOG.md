# Changelog

## 0.3.0

The plugin calls the local sm on every Mac: the settings `sm.remote` and `sm.hosts` and all ssh are gone. The Queue card
and tab show the ETA (whole queue and per pull request) and the stats; the Runners tab shows every Mac of
`config/hosts.toml` with its availability and reason, and the jobs of both labels `heinzel-mac` and `heinzel-mac-ci`;
Queue and Runners show this Mac's role ("This Mac: Air · CI runner · driver: Mini"). The Beads tab and its four write
operations are removed: Heinzel's issues go through the Tracker plugin (heinzel-issues), and the plugin writes nothing.
Needs an sm with `eta`, `stats`, `this_host` and per-host `availability` in its JSON; an older sm shows what it has.

## 0.2.1

The package summary names what the plugin does since 0.2.0: activity, beads and confirmed bead writes, not read only.

## 0.2.0

One page with tabs: Releases, Queue, Activity, Runners, Beads and Chat (a placeholder); each card opens its tab. New
Activity card and tab with a 14-day chart. The Runners tab adds VM hosts, job history with waits, and the 7-day speed
gain. The Beads tab lists, searches, filters and shows beads, and creates, comments, reprioritises and closes them
through four `sm work` commands, each confirmed first. Snapshots: `hz sm producer-install` runs the read-only sm
commands once a minute on the driving Mac and writes them to files; every card shows its age and turns stale after
five minutes; other Macs read the files with `sm.remote` over ssh and need no gh. The uvx fallback
now adds `steuermaschine-heinzel`. The default runner label is `heinzel-mac`.

## 0.1.0

First release: Heinzel releases, merge queue and CI runner cards with their detail pages, read from steuermaschine's
JSON output, read only, cached for a minute. A missing or signed-out `sm` or `gh` is a readable card.
