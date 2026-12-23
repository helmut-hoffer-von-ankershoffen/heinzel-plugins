"""A terminal picture keeps its character grid, so a table border is as wide as the table."""

import re

import pytest

from heinzel_plugin_tools import capture

pytestmark = pytest.mark.unit

EXPORT = (
    "<!DOCTYPE html><html><head><style>\nbody {\n    color: #d9d9d9;\n}\n</style></head><body>\n"
    '<pre style="font-family:Menlo,monospace"><code style="font-family:inherit">'
    '<span style="font-weight:bold">┏━━━┳━━━┓</span>\n┃ a ┃ b ┃\n└───┴───┘</code></pre>\n</body></html>'
)


def test_every_line_character_sits_in_a_cell_one_character_wide():
    document = capture.terminal_document(EXPORT, "hz tides")
    body = document.partition("<body>")[2]
    bare = re.sub(r'<b class="cell">.</b>', "", body)
    assert not re.search("[\u2500-\u259f]", bare), "a line character is left to the fallback font's own width"
    assert body.count('<b class="cell">') == len(re.findall("[\u2500-\u259f]", EXPORT))
    assert "b.cell{display:inline-block;width:1ch;overflow:hidden" in document


def test_the_picture_names_a_font_with_the_line_characters_and_the_command():
    document = capture.terminal_document(EXPORT, "hz <tides>")
    assert "'DejaVu Sans Mono'" in document
    assert "<p>hz &lt;tides&gt;</p>" in document
