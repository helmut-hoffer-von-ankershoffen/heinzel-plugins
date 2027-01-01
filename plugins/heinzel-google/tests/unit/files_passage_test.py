"""Where a changed passage of a document stands, and the change that takes it back: beside cells, pictures and signs."""

import itertools

import pytest
from heinzel import HeinzelError

from heinzel_google._files import GoogleFiles
from heinzel_google._markup import alike, places, stands_already, way_back
from tests.support.google_runner import ADAPTER_WRITES, HAS_FILES, needs_file_writes

if HAS_FILES:
    from heinzel import FileChange
else:
    from heinzel_google._files import FileChange

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("file_adapter_models")]

PAPER = "1paperPaperPaperPaper"


class Paper:
    """One document whose parts have a gap between them, as the cells of a table and pictures do in Google's."""

    def __init__(self, *parts: str) -> None:
        self.parts = [part.encode("utf-16-le") for part in parts]

    @property
    def text(self) -> list[str]:
        return [part.decode("utf-16-le") for part in self.parts]

    def _starts(self) -> list[int]:
        found, at = [], 1
        for part in self.parts:
            found.append(at)
            at += len(part) // 2 + 2
        return found

    def get(self, _api, command, _params, _subject):
        if command[0] == "drive":
            mime = "application/vnd.google-apps.document"
            return {"id": PAPER, "name": "Plan", "mimeType": mime, "capabilities": {"canEdit": True}}, 0
        content = [
            {
                "endIndex": at + len(part) // 2,
                "paragraph": {"elements": [{"startIndex": at, "textRun": {"content": part.decode("utf-16-le")}}]},
            }
            for at, part in zip(self._starts(), self.parts, strict=True)
        ]
        return {"body": {"content": content}}, 0

    def write(self, _api, _command, _params, body, _subject, _extra=()):
        for request in body["requests"]:
            ((what, how),) = request.items()
            first = how["location"]["index"] if what == "insertText" else how["range"]["startIndex"]
            last = first if what == "insertText" else how["range"]["endIndex"]
            starts = self._starts()
            at = max(n for n, start in enumerate(starts) if start <= first)
            part, start = self.parts[at], starts[at]
            assert last <= start + len(part) // 2 - (what != "insertText" and part.endswith(b"\n\0")), "past the cell"
            assert first < start + len(part) // 2, "behind the last line break"
            new = how["text"].encode("utf-16-le") if what == "insertText" else b""
            self.parts[at] = part[: 2 * (first - start)] + new + part[2 * (last - start) :]
        return {}


@pytest.mark.parametrize(
    ("parts", "find", "put"),
    [
        (("Rent\nEnd\n", "Choir\n", "\n"), "\nEnd", ""),
        (("Choir\n", "Rent\nEnd\n", "\n"), "Rent\n", ""),
        (("Rent\n", "Choir\n", "\n"), "Rent", "Rent\nEnd"),
        (("Rent\nEnd\n", "Choir\n", "\n"), "Rent\nEnd", "Rent"),
        (("Rent\n", "Gym\n", "Rent and more\n"), "Gym", "Rent"),
        (("See ", " here\n", "\n"), "here", "there"),
        (("Bread\n",), "Bread", "Bread\n"),
        (("Family \U0001f468\u200d\U0001f469 x\n",), "\U0001f468\u200d\U0001f469", "\U0001f468\u200d\U0001f467"),
        (("\U0001f1e9\U0001f1ea e\u0301\n",), "\U0001f1e9\U0001f1ea e\u0301", "\U0001f1e9\U0001f1f0 e\u0300"),
    ],
)
@needs_file_writes
def test_a_change_beside_a_cell_or_a_picture_is_taken_back_in_its_own_place(parts, find, put):
    paper = Paper(*parts)
    drive = GoogleFiles(paper)
    done = drive.change(PAPER, FileChange(find=find, put=put), "")
    assert paper.text != list(parts)
    drive.change(PAPER, done.back, "")
    assert paper.text == list(parts)


@pytest.mark.parametrize(("text", "find", "put"), [("Milk\n\n", "k\n", "k"), ("Gym\n\n", "Gym\n", "Gym")])
def test_what_undo_would_take_for_done_already_is_not_done(text, find, put):
    paper = Paper(text)
    with pytest.raises(HeinzelError, match="could not take" if ADAPTER_WRITES else "Update Heinzel"):
        GoogleFiles(paper).change(PAPER, FileChange(find=find, put=put), "")
    assert paper.text == [text]


def test_a_passage_with_a_picture_in_it_stays():
    paper = Paper("Rent ", " Gym\n")
    with pytest.raises(
        HeinzelError, match="a picture or the boundary of a cell" if ADAPTER_WRITES else "Update Heinzel"
    ):
        GoogleFiles(paper).change(PAPER, FileChange(find="Rent  Gym", put="Choir"), "")
    assert paper.text == ["Rent ", " Gym\n"]


def test_every_small_change_of_a_text_that_repeats_itself_comes_back_once_or_is_refused():
    signs, some = "ab\n", itertools.product
    texts = ["".join(each) for size in range(1, 6) for each in some(signs, repeat=size)]
    puts = ["", *signs, "ab", "a\n", "\nb"]
    spans = [(text, first, last) for text in texts for first in range(len(text)) for last in range(first, len(text))]
    for (text, first, last), put in some(spans, puts):
        find = text[first : last + 1]
        if places(text, find) != [first]:
            continue
        now = text[:first] + put + text[first + len(find) :]
        back = way_back(now, first, put, find)
        assert back is not None
        if not back["find"]:
            assert not now
            continue
        (at,) = places(now, back["find"])
        assert now == text or not stands_already(now, at, back["find"], back["put"]), (text, find, put)
        assert now[:at] + back["put"] + now[at + len(back["find"]) :] == text
        if now != text and (again := places(text, back["find"])):
            assert len(again) > 1 or stands_already(text, again[0], back["find"], back["put"]), (text, find, put)


@needs_file_writes
def test_sheet_undo_uses_the_same_tab_after_reorder_and_preserves_a_racing_edit():
    class Sheets:
        def __init__(self):
            self.order = [17, 26]
            self.names = {17: "January", 26: "February"}
            self.cells = {17: "Original", 26: "Edited"}
            self.intervening = ""

        def get(self, api, command, params, subject):
            if api == "Google Drive":
                return (
                    {
                        "id": "fixture_sheet_00001",
                        "name": "Fixture",
                        "mimeType": "application/vnd.google-apps.spreadsheet",
                        "version": "1",
                        "ownedByMe": True,
                        "shared": False,
                    },
                    {},
                )
            if command[-1] == "get" and "range" not in params:
                return (
                    {"sheets": [{"properties": {"sheetId": tab, "title": self.names[tab]}} for tab in self.order]},
                    {},
                )
            tab = next(tab for tab, name in self.names.items() if params["range"] == f"'{name}'")
            return ({"values": [[self.cells[tab]]]}, {})

        def write(self, api, command, params, body, *rest):
            assert not rest[-1]
            assert command[-1] == "batchUpdate"
            (request,) = body["requests"]
            swap = request["findReplace"]
            tab = swap["range"]["sheetId"]
            if self.intervening:
                self.cells[tab] = self.intervening
            matches = self.cells[tab] == swap["find"]
            if matches:
                self.cells[tab] = swap["replacement"]
            return {"replies": [{"findReplace": {"occurrencesChanged": int(matches)}}]}

    sheets = Sheets()
    drive = GoogleFiles(sheets)
    file = "fixture_sheet_00001"
    done = drive.change(file, FileChange(at="A1", rows=[["Edited"]]), "")
    sheets.order.reverse()
    drive.change(file, done.back, "")
    assert sheets.cells == {17: "Original", 26: "Edited"}
    sheets.order.reverse()
    sheets.intervening = "Changed by another person"
    with pytest.raises(HeinzelError, match="changed since"):
        drive.change(file, FileChange(at="A1", rows=[["Next"]]), "")
    assert sheets.cells == {17: "Changed by another person", 26: "Edited"}


def test_a_core_without_folder_visibility_can_never_send_a_google_files_write(monkeypatch):
    from unittest.mock import Mock

    import heinzel_google._files as files

    monkeypatch.setattr(files, "StoredFile", Mock(model_fields={}))
    session = Mock()
    drive = GoogleFiles(session)
    assert not files.supports_file_writes()
    with pytest.raises(HeinzelError, match="Update Heinzel"):
        drive.trash("a_folder_with_hidden_children")
    session.write.assert_not_called()


@pytest.mark.parametrize(("start", "end"), [(0x1F1E6, 0x1F1FF), (0x1F3FB, 0x1F3FF), (0xE0020, 0xE007F)])
def test_a_document_edit_keeps_each_unicode_range_together(start, end):
    for point in (start, end):
        assert alike("x" + chr(point), "xy") == (0, 0)
    for point in (start - 1, end + 1):
        assert alike("x" + chr(point), "xy") == (1, 0)


def test_a_joiner_keeps_both_neighbors_in_a_document_edit():
    assert alike("x\u200dy", "xz") == (0, 0)
    assert alike("x\u200dy", "x\u200dz") == (0, 0)
