"""The channels are Dev, Beta and Stable. The word that named Dev before fails this test when it comes back.

The word itself stays free where it means something else: an edge case, the edge of a chart, an edge of a graph."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD = re.compile(
    r"""["'`]edge["'`]|\bEDGE\b|EDGE_|\bedge(-v|-channel|\.yml|\.json|-build|-release)|\bedge:\s*["']|["']Edge["']"""
    r"|\b(select|to|from|is)_edge\b|\b[Ee]dge[ _](channel|release|build|app|core|sdk|SDK|pointer|tag|version|Mac)",
)
HISTORY = ("CHANGELOG.md", "pnpm-lock.yaml", "channel_words_test.py")


def test_the_old_channel_word_does_not_come_back():
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],  # noqa: S607 - the repository's own Git
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    found = []
    for name in listed.stdout.splitlines():
        path = ROOT / name
        if name.endswith(HISTORY) or "vendor" in name or not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        found += [f"{name}:{number}" for number, line in enumerate(lines, 1) if OLD.search(line)]
    assert found == []
