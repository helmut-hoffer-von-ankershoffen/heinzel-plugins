"""Small copies of the pictures sent with a report, made once and kept beside them.

The page shows these; the picture itself never travels. macOS brings the program that makes them (`sips`). Where it is
missing, a picture that is small enough by itself is shown and any other is only named.
"""

import base64
import subprocess
from pathlib import Path

WIDTH = 900
"""Pixels a preview is wide at most."""
BYTES = 60_000
"""Bytes a preview has at most."""
SIPS = Path("/usr/bin/sips")
TRIES = ((WIDTH, 65), (WIDTH, 40), (640, 45), (480, 35))
"""Width and quality, until one fits."""
KINDS = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"))
ENDING = ".preview.jpg"


def kind_of(content: bytes) -> str | None:
    """The media type of a PNG or JPEG; None for anything else."""
    return next((kind for magic, kind in KINDS if content.startswith(magic)), None)


def preview_of(path: Path) -> Path:
    """Where the preview of the picture `path` is kept."""
    return path.with_name(path.name + ENDING)


def _head(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(32)


def is_picture(path: Path) -> bool:
    """Whether the file is a PNG or a JPEG, by what it begins with."""
    try:
        return kind_of(_head(path)) is not None
    except OSError:
        return False


def _fits(path: Path) -> bool:
    """Whether a picture can be shown as it is: light, and as a PNG not wider than a preview."""
    try:
        head, size = _head(path), path.stat().st_size
    except OSError:
        return False
    if size > BYTES or kind_of(head) is None:
        return False
    return kind_of(head) != "image/png" or int.from_bytes(head[16:20]) <= WIDTH


def lacks(path: Path) -> bool:
    """Whether a file is a picture that cannot be shown yet."""
    return is_picture(path) and not preview_of(path).exists() and not _fits(path)


def make(path: Path, program: Path = SIPS) -> bool:
    """Make the preview of `path` unless there is one or none is needed; whether the picture can be shown now."""
    target = preview_of(path)
    if target.exists() or _fits(path):
        return True
    if not is_picture(path) or not program.exists():
        return False
    draft = target.with_name("." + target.name)

    def sips(*asked: str) -> str:
        return subprocess.run(  # noqa: S603 - a fixed program and argument list, no shell
            [str(program), *asked], capture_output=True, text=True, timeout=20, check=True
        ).stdout

    try:
        wide = int(sips("-g", "pixelWidth", str(path)).rsplit(":", 1)[-1])
        for limit, quality in TRIES:
            width = str(min(limit, wide))  # a small picture is never drawn larger
            jpeg = ("-s", "format", "jpeg", "-s", "formatOptions", str(quality), "--resampleWidth", width)
            sips(*jpeg, str(path), "--out", str(draft))
            if draft.stat().st_size <= BYTES:
                draft.replace(target)
                return True
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    finally:
        draft.unlink(missing_ok=True)
    return False


def shown(path: Path) -> str | None:
    """The picture as the page shows it, as a data address; None when there is no preview of it."""
    source = preview_of(path) if preview_of(path).exists() else path if _fits(path) else None
    if source is None:
        return None
    try:
        content = source.read_bytes()
    except OSError:
        return None
    kind = kind_of(content)
    return f"data:{kind};base64,{base64.b64encode(content).decode('ascii')}" if kind else None
