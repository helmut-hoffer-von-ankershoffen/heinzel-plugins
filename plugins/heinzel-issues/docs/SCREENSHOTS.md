# Screenshot gallery

From the collection root, run `make screenshots NAME=heinzel-issues OPEN=1`.
Review the [contact sheet](assets/screenshots/index.html) before committing.
The [definition](screenshot-definition.json) describes the real UI and CLI captures.
`make screenshots-check NAME=heinzel-issues` verifies freshness offline.

Captures use a temporary fictional profile without connected accounts and a made-up tracker: `screenshot_fixture.py`
writes the two files sm would write (`tracker.json`, `flow.json`) into a temporary folder and fixes the clock at
10:00 on 8 November 2026; no Beads database is read or written.
See the [author guide](../../../docs/SCREENSHOT_AUTHORING.md) for human and agent commands.
