# Changelog

## 0.2.0

One page with tabs: Releases, Queue, Activity, Runners, Beads and Chat (a placeholder); each card opens its tab. New
Activity card and tab with a 14-day chart. The Runners tab adds VM hosts, job history with waits, and the 7-day speed
gain. The Beads tab lists, searches, filters and shows beads, and creates, comments, reprioritises and closes them
through four `sm work` commands, each confirmed first. `sm.remote` runs sm on another Mac over ssh. The uvx fallback
now adds `steuermaschine-heinzel`. The default runner label is `heinzel-mac`.

## 0.1.0

First release: Heinzel releases, merge queue and CI runner cards with their detail pages, read from steuermaschine's
JSON output, read only, cached for a minute. A missing or signed-out `sm` or `gh` is a readable card.
