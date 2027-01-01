"""Simple Markdown as requests to Google Docs, and where a passage stands in one.

Docs counts in UTF-16 units, so an emoji is two; every index here does too.
"""

import re
import unicodedata
from typing import Any, Final, cast

type Json = dict[str, Any]

_LINE: Final = re.compile(
    r"^(?:(?P<head>#{1,4}) +|(?P<tick>[-*] \[[ xX]\]) +|(?P<point>[-*•]) +|(?P<number>\d{1,3}[.)]) +)?(?P<text>.*)$"
)
_BULLETS: Final = {
    "tick": "BULLET_CHECKBOX",
    "point": "BULLET_DISC_CIRCLE_SQUARE",
    "number": "NUMBERED_DECIMAL_ALPHA_ROMAN",
}
_BOLD: Final = re.compile(r"\*\*(?P<bold>[^*\n]+)\*\*")
_JOINS: Final = "\u200d"
_HANGS: Final = (
    range(0x1F1E6, 0x1F200),  # regional indicators
    range(0x1F3FB, 0x1F400),  # skin tones
    range(0xE0020, 0xE0080),  # tag characters
)
"""Unicode code points that stay with the preceding sign."""
_AROUND: Final = (20, 80, 400, 2000, 9000)
"""How many signs on each side of a changed passage its Undo names; more only where fewer do not say which one."""
_LONGEST_FIND: Final = 20_000
_LONGEST_PUT: Final = 60_000
"""What a `FileChange` holds."""


def held(value: object) -> Json:
    """An object of an answer, empty when Google left it out."""
    return cast("Json", value) if isinstance(value, dict) else {}


def listed(value: object) -> list[Json]:
    """The objects in a list of an answer, none when Google left it out."""
    there = cast("list[object]", value) if isinstance(value, list) else []
    return [cast("Json", each) for each in there if isinstance(each, dict)]


def units(text: str) -> int:
    """How long Google counts `text`."""
    return len(text.encode("utf-16-le")) // 2


def _bare(line: str) -> tuple[str, str]:
    """The kind of a line and its words without the marks."""
    found = cast("re.Match[str]", _LINE.match(line))
    kind = next((name for name in ("head", "tick", "point", "number") if found[name]), "")
    return (f"HEADING_{len(found['head'])}" if kind == "head" else kind), found["text"]


def plain(markdown: str) -> str:
    """The words as they stand in the document, where headings and points are no characters."""
    return _BOLD.sub(lambda found: found["bold"], "\n".join(_bare(line)[1] for line in markdown.split("\n")))


def written(markdown: str, at: int) -> list[Json]:
    """The requests that put `markdown` at index `at`, where a paragraph begins."""
    lines = [_bare(line) for line in markdown.split("\n")]
    text = plain(markdown)
    requests: list[Json] = [{"insertText": {"location": {"index": at}, "text": text}}]
    here, bullets = at, list[tuple[str, int, int]]()
    for kind, words in lines:
        end = here + units(_BOLD.sub(lambda found: found["bold"], words))
        span = {"startIndex": here, "endIndex": max(end, here + 1)}
        style = kind if kind.startswith("HEADING") else "NORMAL_TEXT"
        requests.append(
            {
                "updateParagraphStyle": {
                    "range": span,
                    "paragraphStyle": {"namedStyleType": style},
                    "fields": "namedStyleType",
                }
            }
        )
        if kind in _BULLETS:
            if bullets and bullets[-1][0] == kind and bullets[-1][2] == here - 1:
                bullets[-1] = (kind, bullets[-1][1], end)
            else:
                bullets.append((kind, here, end))
        for bold in _BOLD.finditer(words):
            start = here + units(_BOLD.sub(lambda found: found["bold"], words[: bold.start()]))
            thick = {"startIndex": start, "endIndex": start + units(bold["bold"])}
            requests.append({"updateTextStyle": {"range": thick, "textStyle": {"bold": True}, "fields": "bold"}})
        here = end + 1
    requests += [
        {
            "createParagraphBullets": {
                "range": {"startIndex": start, "endIndex": max(end, start + 1)},
                "bulletPreset": _BULLETS[kind],
            }
        }
        for kind, start, end in bullets
    ]
    return requests


class Body:
    """The text of a document with the index of every character."""

    def __init__(self, document: Json) -> None:
        """Take it from what `documents.get` answers."""
        self.text, self._at, self.end = "", list[int](), 1
        self._walk(listed(held(document.get("body")).get("content")))

    def _walk(self, content: list[Json]) -> None:
        for element in content:
            self.end = max(self.end, int(element.get("endIndex") or 0))
            for part in listed(held(element.get("paragraph")).get("elements")):
                self._add(int(part.get("startIndex") or 0), str(held(part.get("textRun")).get("content") or ""))
            for row in listed(held(element.get("table")).get("tableRows")):
                for cell in listed(row.get("tableCells")):
                    self._walk(listed(cell.get("content")))

    def _add(self, start: int, text: str) -> None:
        for char in text:
            self._at.append(start)
            start += units(char)
        self.text += text

    def after(self, at: int) -> int:
        """The index behind the sign before place `at` of `text`."""
        return self._at[at - 1] + units(self.text[at - 1]) if at else 1

    def index(self, at: int) -> int:
        """The index of place `at` of `text`: that of the sign there, or behind the last one."""
        return self._at[at] if at < len(self._at) else self.after(at)

    def whole(self, start: int, end: int) -> bool:
        """Whether nothing but text stands between two places: no picture, and no end of a cell."""
        return start == end or self.after(end) - self.index(start) == units(self.text[start:end])

    def edges(self, start: int, end: int) -> tuple[int, int]:
        """How far text without a gap reaches around two places, without the line break that ends it for good."""
        first, last = start, end
        while first and self.after(first) == self.index(first):
            first -= 1
        while last < len(self.text) and self.after(last) == self.index(last):
            last += 1
        return first, last - 1 if last > end and self.text[last - 1] == "\n" else last


def places(text: str, passage: str) -> list[int]:
    """Every place at which `passage` stands in `text`, also where two of them overlap."""
    found = list[int]()
    at = text.find(passage) if passage else -1
    while at >= 0:
        found.append(at)
        at = text.find(passage, at + 1)
    return found


def _hangs(text: str, at: int) -> bool:
    """Whether the sign at `at` belongs to the one before it, so that nothing goes between them."""
    if not 0 < at < len(text):
        return False
    sign = text[at]
    return (
        _JOINS in (text[at - 1], sign)
        or any(ord(sign) in group for group in _HANGS)
        or unicodedata.category(sign)[0] == "M"
    )


def _shared(one: str, other: str) -> int:
    """With how many same signs two texts begin."""
    pairs = enumerate(zip(one, other, strict=False))
    return next((at for at, (a, b) in pairs if a != b), min(len(one), len(other)))


def alike(old: str, new: str) -> tuple[int, int]:
    """How many signs at the start and at the end two passages have in common: these stay as they are, looks and all."""
    first = _shared(old, new)
    while _hangs(old, first) or _hangs(new, first):
        first -= 1
    last = _shared(old[first:][::-1], new[first:][::-1])
    while last and (_hangs(old, len(old) - last) or _hangs(new, len(new) - last)):
        last -= 1
    return first, last


def way_back(now: str, at: int, new: str, old: str, edges: tuple[int, int] | None = None) -> Json | None:
    """The change that puts `old` where `new` stands, at `at` of `now`; none if no `FileChange` can say it.

    It names what stands around the place too. So it fits there and nowhere else, and no more once somebody wrote
    there or it was done. `edges`, of a document: how far the text around it reaches without a gap.
    One that would be taken for done already is the last choice (`seems_done`).
    """
    was, end = now[:at] + old + now[at + len(new) :], at + len(new)
    if not (now.removesuffix("\n") if edges else now):  # a document always keeps its last line break
        return {"find": "", "put": old, "exact": True} if len(old) <= _LONGEST_PUT else None
    again: Json | None = None
    doubted: Json | None = None
    for low, high in ((0, len(now)), *([edges] if edges else [])):
        for length in _AROUND:
            start = max(low, at - length)
            before, after = now[start:at], now[end : min(high, end + length)]
            find, put = f"{before}{new}{after}", f"{before}{old}{after}"
            if len(find) > _LONGEST_FIND or len(put) > _LONGEST_PUT:
                break
            first, last = alike(find, put)
            # Beside a cell of a table the same words fit on both sides of it: then only what is inside counts.
            strays = (
                edges is not None and high == len(now) and not at <= start + first <= start + len(find) - last <= end
            )
            if strays or places(now, find) != [start]:
                continue
            change: Json = {"find": find, "put": put, "exact": True}
            if now != was and seems_done(now, change):
                doubted = doubted or change
                continue
            if not places(was, find):
                return change
            again = again or change
    return again or doubted


def stands_already(text: str, at: int, find: str, put: str) -> bool:
    """Whether what a change would make of `find` at `at` stands there: then it was done before."""
    return any(at >= each and text.startswith(put, at - each) for each in places(put, find))


def seems_done(text: str, change: Json) -> bool:
    """Whether `change` of `text` would be refused as done before, although it was not."""
    find, put = str(change["find"]), str(change["put"])
    return bool(find) and find != put and stands_already(text, text.find(find), find, put)


__all__ = [
    "Body",
    "alike",
    "held",
    "listed",
    "places",
    "plain",
    "seems_done",
    "stands_already",
    "units",
    "way_back",
    "written",
]
