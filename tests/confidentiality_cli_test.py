"""Revision scanning cannot turn an operand into a Git option."""

import os
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_confidentiality.py"


def test_revision_option_cannot_write_a_file(tmp_path):
    destination = tmp_path / "injected-output"
    result = subprocess.run(  # noqa: S603 - fixed fixture commands in a temporary repository
        [sys.executable, str(SCRIPT), f"--messages=--output={destination}"],
        cwd=tmp_path,
        env={
            **{key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
            "CONFIDENTIAL_TERMS": "fictional-sensitive-marker",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 2
    assert "not a Git option" in result.stderr
    assert not destination.exists()


def test_commit_range_still_scans_messages(tmp_path):
    def git(*arguments):
        return subprocess.run(  # noqa: S603 - fixed fixture commands in a temporary repository
            [str(shutil.which("git")), *arguments],
            cwd=tmp_path,
            env={key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()

    git("init", "--quiet", "--initial-branch=main")
    git("config", "user.name", "Example Author")
    git("config", "user.email", "author@example.test")
    git("-c", "commit.gpgsign=false", "commit", "--quiet", "--allow-empty", "-m", "Initial")
    previous = git("rev-parse", "HEAD")
    git("-c", "commit.gpgsign=false", "commit", "--quiet", "--allow-empty", "-m", "Contains fictional-sensitive-marker")
    result = subprocess.run(  # noqa: S603 - fixed fixture commands in a temporary repository
        [sys.executable, str(SCRIPT), "--messages", f"{previous}..HEAD"],
        cwd=tmp_path,
        env={
            **{key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
            "CONFIDENTIAL_TERMS": "fictional-sensitive-marker",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 1
    assert "confidential term #1" in result.stderr
    assert "fictional-sensitive-marker" not in result.stderr


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(pixels: bytes, *, before: bytes = b"", after: bytes = b"") -> bytes:
    head = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    return b"\x89PNG\r\n\x1a\n" + head + before + chunk(b"IDAT", pixels) + chunk(b"IEND", b"") + after


def stored(raw: bytes) -> bytes:
    """A zlib stream that keeps its bytes as they are, so a word stands in the packed pixels as if by chance."""
    return zlib.compress(raw, 0)


WORD = b"\x00zorb\x01"
TOLD = "[" + "zorb" + "]"


@pytest.mark.parametrize(
    ("content", "is_found"),
    [
        (png(stored(WORD)), False),
        (png(stored(WORD * 400_000)), False),  # more than one step of unpacking
        (png(zlib.compress(b"\x00" * 5_000_000)), False),
        (png(stored(b"\x00"), before=chunk(b"tEXt", b"Comment\x00" + TOLD.encode())), True),
        (png(stored(b"\x00"), before=chunk(b"zTXt", b"Comment\x00\x00" + zlib.compress(TOLD.encode() * 9))), True),
        (
            png(stored(b"\x00"), before=chunk(b"iTXt", b"Title\x00\x01\x00en\x00\x00" + zlib.compress(TOLD.encode()))),
            True,
        ),
        (png(stored(b"\x00"), before=chunk(b"iTXt", b"Title\x00\x00\x00en\x00\x00" + TOLD.encode())), True),
        (png(stored(b"\x00"), before=chunk(b"zorb", b"")), True),
        (png(stored(b"\x00"), after=TOLD.encode()), True),
        (png(stored(b"\x00") + WORD), True),  # something behind the pixels
        (png(WORD), True),  # no pixels at all
        (png(stored(WORD))[:-20], True),  # cut off
        (b"\x89PNG\r\n\x1a\n" + WORD, True),
        (b"\x00\x01" + WORD, True),  # another binary file
    ],
)
def test_of_a_picture_only_what_can_be_read_is_checked(tmp_path, content, is_found):
    picture = tmp_path / "picture.png"
    picture.write_bytes(content)
    result = subprocess.run(  # noqa: S603 - the script under test on a fixture file
        [sys.executable, str(SCRIPT), str(picture)],
        cwd=tmp_path,
        env={**os.environ, "CONFIDENTIAL_TERMS": "zorb"},
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == int(is_found), result.stderr
    assert "zorb" not in result.stderr
