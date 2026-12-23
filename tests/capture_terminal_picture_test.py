"""A terminal picture is drawn in a font that is certain to have the line characters at one character's width."""

import base64
import re

import pytest

from heinzel_plugin_tools import capture, privacy

pytestmark = pytest.mark.unit

EXPORT = (
    "<!DOCTYPE html><html><head><style>\nbody {\n    color: #d9d9d9;\n}\n</style></head><body>\n"
    '<pre style="font-family:Menlo,monospace"><code style="font-family:inherit">'
    "\u250f\u2501\u2501\u2533\u2501\u2501\u2513\n\u2503a \u2503b \u2503</code></pre>\n</body></html>"
)


class Page:
    def __init__(self, widths):
        self.widths = widths

    def evaluate(self, script):
        assert "document.fonts.ready" in script
        return self.widths


def test_the_picture_carries_dejavu_sans_mono_and_names_it_first():
    document = capture.terminal_document(EXPORT, "hz <tides>")
    face = re.search(r"@font-face\{font-family:'DejaVu Sans Mono';[^}]*base64,([A-Za-z0-9+/=]+)\)", document)
    assert face, "the font is not inside the picture"
    assert base64.b64decode(face.group(1)) == (capture._FONT_FILE).read_bytes()
    assert "font-family:'DejaVu Sans Mono',monospace!important" in document
    assert "<p>hz &lt;tides&gt;</p>" in document


def test_a_font_with_the_line_characters_at_one_letter_width_passes():
    capture.check_terminal_font(Page({"M": 9.6, "\u2501": 9.6, "\u2513": 9.6, "\u2517": 9.6}))


@pytest.mark.parametrize("widths", [{"M": 9.6, "\u2501": 19.2, "\u2513": 9.6, "\u2517": 9.6}, {}, None])
def test_a_font_without_them_stops_with_a_sentence(widths):
    with pytest.raises(privacy.CaptureError, match=r"table borders would be wider than their table; DejaVu Sans Mono"):
        capture.check_terminal_font(Page(widths))
