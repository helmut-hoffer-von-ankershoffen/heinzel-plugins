"""Previews: small, made once, kept beside the picture, and never larger than the picture itself."""

import struct
import sys
import zlib

import pytest

from heinzel_issues._previews import BYTES, SIPS, WIDTH, lacks, make, preview_of, shown

pytestmark = pytest.mark.unit


def png(path, width, height):
    """A picture of noise, which no format makes small."""
    import random

    noise = random.Random(7)  # noqa: S311 - a picture, no secret
    lines = b"".join(b"\0" + noise.randbytes(3 * width) for _ in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(lines)) + chunk(b"IEND", b"")
    )
    return path


@pytest.fixture
def sips(tmp_path):
    """A stand-in that writes as many bytes as the width it is asked for allows."""
    program = tmp_path / "sips"
    program.write_text(
        f"#!{sys.executable}\nimport sys\nfrom pathlib import Path\na = sys.argv\n"
        "if '-g' in a:\n    print(a[-1]); print('  pixelWidth: 1800')\nelse:\n"
        "    width = int(a[a.index('--resampleWidth') + 1])\n"
        "    Path(a[-1]).write_bytes(b'\\xff\\xd8\\xff' + b'x' * width * 80)\n"
        "    Path(a[-1]).parent.joinpath('asked').open('a').write(f'{width}\\n')\n"
    )
    program.chmod(0o755)
    return program


def test_a_preview_is_made_once_and_shown_instead_of_the_picture(tmp_path, sips):
    picture = png(tmp_path / "shot.png", 300, 100)
    assert lacks(picture)
    assert shown(picture) is None  # the picture itself never travels
    assert make(picture, sips)
    assert make(picture, sips)
    assert (tmp_path / "asked").read_text().split() == ["900", "900", "640"]  # until one is small enough, once
    assert preview_of(picture).stat().st_size <= BYTES
    assert shown(picture).startswith("data:image/jpeg;base64,/9j/")
    assert not lacks(picture)


def test_a_small_picture_is_shown_as_it_is(tmp_path):
    picture = png(tmp_path / "icon.png", 40, 40)
    assert make(picture)
    assert not preview_of(picture).exists()
    assert shown(picture).startswith("data:image/png;base64,")


def test_without_the_program_or_a_picture_there_is_no_preview(tmp_path):
    picture = png(tmp_path / "shot.png", 300, 100)
    assert not make(picture, tmp_path / "nowhere")
    broken = tmp_path / "broken"
    broken.write_text("#!/bin/sh\nexit 1\n")
    broken.chmod(0o755)
    assert not make(picture, broken)
    text = tmp_path / "log.txt"
    text.write_text("hello")
    assert not make(text)
    assert not lacks(text)
    assert shown(text) is shown(tmp_path / "gone.png") is None


@pytest.mark.skipif(not SIPS.exists(), reason="only macOS has sips")
def test_macos_makes_a_preview_no_wider_and_no_larger_than_allowed(tmp_path):
    picture = png(tmp_path / "shot.png", 1400, 500)
    if make(picture):  # noise may be too much even for the smallest try
        content = preview_of(picture).read_bytes()
        assert len(content) <= BYTES
    plain = tmp_path / "plain.png"
    lines = (b"\0" + b"\x40\x80\x40" * 2000) * 800
    head = struct.pack(">IIBBBBB", 2000, 800, 8, 2, 0, 0, 0)
    chunks = [(b"IHDR", head), (b"IDAT", zlib.compress(lines, 0)), (b"IEND", b"")]
    body = b"".join(
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data)) for kind, data in chunks
    )
    plain.write_bytes(b"\x89PNG\r\n\x1a\n" + body)
    assert make(plain)
    content = preview_of(plain).read_bytes()
    at = content.index(b"\xff\xc0")
    height, width = struct.unpack(">HH", content[at + 5 : at + 9])
    assert (width, height) == (WIDTH, WIDTH * 800 // 2000)
