"""A person's Google Drive as hz's `files`: find, read, make, change, move, trash and bring back (Core ADR 0248).

It works with Drive's narrow scope, which shows only the files hz made or the person picked for it; with the wide one
the same calls reach all of them. Nothing here shares a file or deletes one for good.
"""

import re
import tempfile
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, cast

import heinzel
from heinzel import HeinzelError

from heinzel_google._documents import (
    DOCS_GET,
    DOCUMENT,
    DRIVE_GET,
    DRIVE_LIST,
    EDITORS,
    KINDS,
    PRESENTATION,
    SHEETS_GET,
    SLIDES_GET,
    SPREADSHEET,
    GoogleDocuments,
    file_id_of,
    moment,
    one_line,
)
from heinzel_google._gws import SCOPE_REFUSED, GoogleSession, UnknownWriteError
from heinzel_google._markup import (
    Body,
    alike,
    held,
    listed,
    places,
    plain,
    seems_done,
    stands_already,
    way_back,
    written,
)

DRIVE: Final = "Google Drive"
DRIVE_CREATE: Final = ("drive", "files", "create")
DRIVE_UPDATE: Final = ("drive", "files", "update")
DOCS_CHANGE: Final = ("docs", "documents", "batchUpdate")
SLIDES_CHANGE: Final = ("slides", "presentations", "batchUpdate")
VALUES_GET: Final = ("sheets", "spreadsheets", "values", "get")
SHEETS_CHANGE: Final = ("sheets", "spreadsheets", "batchUpdate")
FOLDER: Final = "application/vnd.google-apps.folder"
PLAIN: Final = "text/plain"
_MIME: Final = {"document": DOCUMENT, "table": SPREADSHEET, "slides": PRESENTATION, "folder": FOLDER, "text": PLAIN}
_KIND: Final = {mime: kind for kind, mime in _MIME.items()}
_FIELDS: Final = (
    "id,name,mimeType,parents,modifiedTime,version,webViewLink,ownedByMe,shared,trashed,capabilities(canEdit),size"
)
_NUMBER: Final = re.compile(r"-?(?:0|[1-9]\d{0,14})(?:\.\d{1,10})?")
_MOST_TEXT: Final = 200_000
_MOST_ROWS: Final = 500
type Json = dict[str, Any]
type Cell = str | int | float | bool

# The adapter can be imported without the Files SDK. These local data models describe its
# inputs and outputs, but lack the visibility and fidelity guarantees needed for writes.
# With Files installed, the kernel requires its own classes in the method signatures.
if TYPE_CHECKING or not hasattr(heinzel, "Files"):
    from datetime import datetime
    from typing import Literal

    from pydantic import BaseModel, Field

    type _FileKind = Literal["document", "table", "slides", "text", "folder", "other"]

    class StoredFile(BaseModel):
        """The Drive metadata used to build and read a Core file."""

        ref: str
        title: str
        kind: _FileKind
        url: str
        folder: str | None
        updated_at: datetime | None
        revision: str
        mine: bool
        others: bool
        trashed: bool
        changeable: bool

    class FileContent(BaseModel):
        """The content returned for a Core file."""

        file: StoredFile
        text: str = ""
        rows: list[list[str]] = Field(default_factory=list[list[str]])
        cut: bool = False

    class FileDraft(BaseModel):
        """The fields read when creating a Drive file."""

        title: str
        kind: _FileKind
        folder: str | None = None
        text: str = ""
        rows: list[list[str]] = Field(default_factory=list[list[str]])

    class FileChange(BaseModel):
        """The fields read when making or undoing an edit."""

        title: str | None = None
        folder: str | None = None
        find: str = Field(default="", max_length=20_000)
        put: str | None = Field(default=None, max_length=60_000)
        at: str = ""
        rows: list[list[Cell]] = Field(default_factory=list[list[Cell]])
        sheet_id: int | None = None
        sheet_title: str = ""
        was: list[list[Cell]] = Field(default_factory=list[list[Cell]])
        exact: bool = False

    class FileChanged(BaseModel):
        """The edit result given back to Core."""

        file: StoredFile
        back: FileChange
else:
    # Core checks every named import in a captured package, including inactive branches.
    # Resolve the optional SDK models only after the Files contract is present.
    FileChange = heinzel.FileChange
    FileChanged = heinzel.FileChanged
    FileContent = heinzel.FileContent
    FileDraft = heinzel.FileDraft
    StoredFile = heinzel.StoredFile


def supports_file_writes() -> bool:
    """Whether Core checks complete content, folder visibility and worksheet identity on Undo."""
    return (
        "full_fidelity" in FileContent.model_fields
        and "all_children_visible" in StoredFile.model_fields
        and "sheet_id" in FileChange.model_fields
    )


def _require_file_writes() -> None:
    if not supports_file_writes():
        msg = "Update Heinzel before changing Google Drive files so it can safely take the change back."
        raise HeinzelError(msg)


class GoogleFiles:
    """Files in the person's Drive, by id or link."""

    def __init__(self, session: GoogleSession) -> None:
        """Build the adapter; the kernel injects the session."""
        self._session = session

    # Reading --------------------------------------------------------------------------------------------------------

    def find(self, query: str, limit: int, folder: str) -> list[StoredFile]:
        """Files whose name or text has `query`, the one changed last first; with `folder`, only those in it.

        Raises:
            HeinzelError: If the sign-in is missing or Google fails.
        """
        words, inside = " ".join(query.split())[:200], file_id_of(folder) if folder else ""
        try:
            found = self._search(words, inside, limit, whole=True)
        except HeinzelError as error:
            if not words or SCOPE_REFUSED not in str(error):
                raise
            found = self._search(words, inside, limit, whole=False)  # this sign-in shows names, not what is in them
        if not isinstance(found, list):
            msg = "Google Drive answered a search without a list of files."
            raise HeinzelError(msg)
        files = [_stored(each) for each in cast("list[Json]", found)]
        return sorted(files, key=lambda each: each.updated_at.timestamp() if each.updated_at else 0.0, reverse=True)

    def _search(self, words: str, folder: str, limit: int, *, whole: bool) -> object:
        asked = ["trashed = false"]
        if words:
            text = f" or fullText contains '{_quoted(words)}'" if whole else ""
            asked.append(f"(name contains '{_quoted(words)}'{text})")
        if folder:
            asked.append(f"'{folder}' in parents")
        params: dict[str, object] = {
            "q": " and ".join(asked),
            "pageSize": max(1, min(limit, 50)),
            "fields": f"files({_FIELDS})",
        }
        if not (words and whole):  # Google refuses an order beside a search in the text, and puts the best first then
            params["orderBy"] = "modifiedTime desc"
        return self._session.get(DRIVE, DRIVE_LIST, params, "a search of your files")[0].get("files")

    def look(self, ref: str) -> StoredFile:
        """One file without its content.

        Raises:
            HeinzelError: If it is no Drive file, or this sign-in can't see it.
        """
        file_id = file_id_of(ref)
        params: dict[str, object] = {"fileId": file_id, "fields": _FIELDS, "supportsAllDrives": True}
        return _stored(self._session.get(DRIVE, DRIVE_GET, params, f"file {file_id}")[0])

    def content(self, ref: str) -> FileContent:
        """One file with what is in it.

        Raises:
            HeinzelError: If it is a folder or of a kind hz can't read, or Google fails.
        """
        file = self.look(ref)
        if file.kind == "table":
            rows = self._cells(file, "")
            return FileContent(
                file=file,
                rows=[[str(cell) for cell in row] for row in rows[:_MOST_ROWS]],
                cut=len(rows) > _MOST_ROWS,
            )
        if file.kind == "text":
            text = self._download(file).decode("utf-8", errors="replace").replace("\r\n", "\n")
            return FileContent(file=file, text=text[:_MOST_TEXT], cut=len(text) > _MOST_TEXT)
        if file.kind in {"document", "slides"}:
            return FileContent(file=file, text=GoogleDocuments(self._session).read(file.ref).text)
        msg = f"“{file.title}” is {'a folder' if file.kind == 'folder' else 'a file hz cannot read'}."
        raise HeinzelError(msg)

    # Making ---------------------------------------------------------------------------------------------------------

    def make(self, draft: FileDraft) -> StoredFile:
        """Make a file or folder, preserving the created file if Google loses the reply while filling it.

        Raises:
            HeinzelError: If the sign-in lacks the right, or Google refuses.
        """
        _require_file_writes()
        body: Json = {"name": draft.title, "mimeType": _MIME[draft.kind]}
        if draft.folder:
            body["parents"] = [file_id_of(draft.folder)]
        params: dict[str, object] = {"fields": _FIELDS, "supportsAllDrives": True}
        subject = f"the new file {draft.title!r}"
        if draft.kind in {"document", "table"} and not (draft.folder or draft.text or draft.rows):
            return self._empty(body, subject)
        if draft.kind == "text":
            with tempfile.TemporaryDirectory(prefix="hz-") as folder:
                path = Path(folder) / "text"
                path.write_bytes(draft.text.encode())
                upload = ("--upload", str(path), "--upload-content-type", PLAIN)
                return _after_write(self._session.write(DRIVE, DRIVE_CREATE, params, body, subject, upload))
        file = _after_write(self._session.write(DRIVE, DRIVE_CREATE, params, body, subject))
        try:
            if draft.kind == "document" and draft.text:
                self._docs(file, written(draft.text, 1), "")
            elif draft.kind == "table" and draft.rows:
                rows = [[_typed(cell) for cell in line] for line in draft.rows]
                sheet_id, _ = self._sheet(file)
                self._insert_rows(file, sheet_id, 0, rows)
            elif draft.kind == "slides" and draft.text:
                self._fill_slides(file, draft.text)
            return self.look(file.ref) if draft.kind != "folder" else file
        except HeinzelError as exc:
            msg = "The file was created, but filling it may have happened only in part. Check it before retrying."
            raise HeinzelError(msg) from exc

    def _empty(self, body: Json, subject: str) -> StoredFile:
        """For an empty root file the create reply itself is the final receipt.

        Raises:
            HeinzelError: If Google refuses or one private, unchanged file cannot be identified.
        """
        marker = uuid.uuid4().hex
        body["appProperties"] = {"hzCreation": marker}
        fields = f"{_FIELDS},appProperties"
        params: Json = {"fields": fields, "supportsAllDrives": True}
        try:
            made = self._session.write(DRIVE, DRIVE_CREATE, params, body, subject)
        except UnknownWriteError:
            made = {}
        msg = "The write may have happened. Check Drive before trying again."
        if any(key in made and made[key] != value for key, value in body.items()):
            raise HeinzelError(msg)
        try:
            if _private_receipt(made, body) and (file := _stored(made)).revision:
                return file
            query = {
                "q": f"appProperties has {{ key='hzCreation' and value='{marker}' }}",
                "pageSize": 2,
                "fields": f"nextPageToken,incompleteSearch,files({fields})",
            }
            page = self._session.get(DRIVE, DRIVE_LIST, query, "the new file")[0]
            # A later revision could include someone else's edits. Never adopt it as the Undo baseline.
            found = _single_match(page)
            if (
                _private_receipt(found, body)
                and found.get("version") == "1"
                and all(found.get(key) == value for key, value in made.items())
            ):
                return _stored(found)
        except (HeinzelError, ValueError) as exc:
            raise HeinzelError(msg) from exc
        raise HeinzelError(msg)

    def _fill_slides(self, file: StoredFile, text: str) -> None:
        first = self._session.get("Google Slides", SLIDES_GET, {"presentationId": file.ref}, "the new slides")[0]
        requests: list[Json] = []
        for number, part in enumerate(re.split(r"(?m)^(?=# )", text)):
            if not part.strip():
                continue
            head, _, rest = part.partition("\n") if part.startswith("# ") else ("", "", part)
            slide, title, body = (f"hz{number:03d}{each}" for each in ("slide", "title", "body"))
            layout = {"predefinedLayout": "TITLE_AND_BODY"}
            places = [
                {"layoutPlaceholder": {"type": "TITLE", "index": 0}, "objectId": title},
                {"layoutPlaceholder": {"type": "BODY", "index": 0}, "objectId": body},
            ]
            made = {"objectId": slide, "slideLayoutReference": layout, "placeholderIdMappings": places}
            requests.append({"createSlide": made})
            for place, words in ((title, plain(head)), (body, plain(rest.strip()))):
                if words:
                    requests.append({"insertText": {"objectId": place, "text": words}})
        requests += [{"deleteObject": {"objectId": each["objectId"]}} for each in listed(first.get("slides"))]
        self._write("Google Slides", SLIDES_CHANGE, {"presentationId": file.ref}, {"requests": requests}, file)

    # Changing -------------------------------------------------------------------------------------------------------

    def change(self, ref: str, change: FileChange, revision: str) -> FileChanged:
        """Change a file: first what is in it, then its name and its folder.

        Raises:
            HeinzelError: If it was changed since `revision`, the passage is not there once, a cell holds a formula or
                something else than the change expects, or Google refuses.
        """
        _require_file_writes()
        file = self.look(ref)
        if revision and file.revision != revision:
            msg = f"“{file.title}” was changed meanwhile. Look at it again first."
            raise HeinzelError(msg)
        back: Json = {}
        changed = False
        try:
            if change.put is not None:
                back |= self._passage(file, change)
                changed = True
            if change.rows:
                back |= self._change_cells(file, change)
                changed = True
            if change.title is not None or change.folder is not None:
                params: dict[str, object] = {"fileId": file.ref, "fields": _FIELDS, "supportsAllDrives": True}
                if change.folder is not None:
                    params["addParents"] = file_id_of(change.folder) if change.folder else "root"
                    if file.folder:
                        params["removeParents"] = file.folder
                    back["folder"] = file.folder or ""
                body = {"name": change.title} if change.title is not None else {}
                if body:
                    back["title"] = file.title
                self._write(DRIVE, DRIVE_UPDATE, params, body, file)
            changed = True
            return FileChanged(file=self.look(file.ref), back=FileChange.model_validate(back))
        except HeinzelError as exc:
            if not changed:
                raise
            msg = "The change may have happened. Check the file before retrying."
            raise HeinzelError(msg) from exc

    def _passage(self, file: StoredFile, change: FileChange) -> Json:
        put = change.put or ""
        if file.kind == "document":
            return self._in_document(file, change, put)
        if file.kind == "text":
            return self._in_text(file, change, put)
        if file.kind == "slides" and change.find:
            return self._in_slides(file, change.find, put)
        msg = "In slides hz changes a passage that is there; for more slides, make a new file."
        if file.kind != "slides":
            msg = f"“{file.title}” holds no text hz can change."
        raise HeinzelError(msg)

    def _in_text(self, file: StoredFile, change: FileChange, put: str) -> Json:
        """Change a passage of a plain file; every other byte stays, also its line ends.

        Raises:
            HeinzelError: If it is not UTF-8, or the passage is not there.
        """
        try:
            text = self._download(file).decode("utf-8")
        except UnicodeDecodeError:
            msg = f"Nothing was done: “{file.title}” is not written in UTF-8, and hz would damage its other letters."
            raise HeinzelError(msg) from None
        find, at = change.find, len(text)
        if not change.exact:  # its own Undo names every line end as it is
            find, put = _with_ends_of(text, find), _with_ends_of(text, put if find or not text else f"\n{put}")
        if find or change.exact:
            at = _only_place(text, find, put, change)
        now = text[:at] + put + text[at + len(find) :]
        back = _back(way_back(now, at, put, find), now, change)
        self._upload(file, now)
        return back

    def _in_document(self, file: StoredFile, change: FileChange, put: str) -> Json:
        data = self._session.get("Google Docs", DOCS_GET, {"documentId": file.ref}, f"document {file.title!r}")[0]
        body, revision = Body(data), str(data.get("revisionId") or "")
        there = body.text.removesuffix("\n")  # nobody can write after the last line break, which every document keeps
        if not change.find and not change.exact:
            end = max(body.end - 1, 1)
            empty = not body.text.strip()
            requests = [] if empty else [{"insertText": {"location": {"index": end}, "text": "\n"}}]
            new = plain(put) if empty else f"\n{plain(put)}"
            back = _back(way_back(there + new, len(there), new, "", (0, len(there + new))), there + new, change)
            self._docs(file, [*requests, *written(put, end if empty else end + 1)], revision)
            return back
        # Its own Undo names the words exactly as they stand there; a model copies them with the marks it read.
        find = change.find if change.exact or change.find in body.text else plain(change.find)
        new = put if change.exact else plain(put)
        at = _only_place(body.text if find else there, find, new, change)
        first, last = alike(find, new)  # what stays keeps its looks
        start, end = at + first, at + len(find) - last
        if not body.whole(start, end):
            msg = "Nothing was done: a picture or the boundary of a cell is in this passage. Name one beside it."
            raise HeinzelError(msg)
        now = body.text[:at] + new + body.text[at + len(find) :]
        low, high = body.edges(at, at + len(find))
        back = _back(way_back(now, at, new, find, (low, high - len(find) + len(new))), now, change)
        requests = list[Json]()
        if start < end:
            gone = {"startIndex": body.index(start), "endIndex": body.after(end)}
            requests.append({"deleteContentRange": {"range": gone}})
        if words := new[first : len(new) - last]:
            requests.append({"insertText": {"location": {"index": body.index(start)}, "text": words}})
        if requests:
            self._docs(file, requests, revision)
        return back

    def _in_slides(self, file: StoredFile, find: str, put: str) -> Json:
        data = self._session.get("Google Slides", SLIDES_GET, {"presentationId": file.ref}, f"{file.title!r}")[0]
        texts = [
            "".join(str(held(part.get("textRun")).get("content") or "") for part in listed(text.get("textElements")))
            for slide in listed(data.get("slides"))
            for element in listed(slide.get("pageElements"))
            if (text := held(held(element.get("shape")).get("text")))
        ]
        if (there := sum(each.count(find) for each in texts)) != 1:
            _one(there)
        if any(put in each for each in texts) or not put:
            msg = "hz could not take this back afterwards: choose a passage whose new words are not in the slides yet."
            raise HeinzelError(msg)
        swap = {"replaceAllText": {"containsText": {"text": find, "matchCase": True}, "replaceText": put}}
        guard = {"requiredRevisionId": data["revisionId"]} if data.get("revisionId") else {}
        body = {"requests": [swap], "writeControl": guard}
        self._write("Google Slides", SLIDES_CHANGE, {"presentationId": file.ref}, body, file)
        return {"find": put, "put": find}

    def _change_cells(self, file: StoredFile, change: FileChange) -> Json:
        if file.kind != "table":
            msg = f"“{file.title}” is no table."
            raise HeinzelError(msg)
        if "sheet_id" not in FileChange.model_fields or (change.exact and change.sheet_id is None):
            msg = "This edit has no saved worksheet identity. Open the sheet to verify the intended cells."
            raise HeinzelError(msg)
        sheet_id, sheet = self._sheet(file, change.sheet_id)
        if change.sheet_title and change.sheet_title != sheet:
            msg = "The original worksheet has changed. Its cells were left alone."
            raise HeinzelError(msg)
        there = self._cells(file, sheet)
        column, row = _cell(change.at) if change.at else (0, len(there) + 1)
        width = max(1, *map(len, change.rows))
        old = [
            [
                there[at][each] if at < len(there) and each < len(there[at]) else ""
                for each in range(column, column + width)
            ]
            for at in range(row - 1, row - 1 + len(change.rows))
        ]
        if any(isinstance(cell, str) and cell.startswith("=") for line in old for cell in line):
            msg = "One of these cells holds a formula, and hz does not write over those. Name other cells."
            raise HeinzelError(msg)
        if change.was and not _same_cells(old, change.was):
            msg = "These cells were changed since, so they stay as they are now."
            raise HeinzelError(msg)
        rows = [[*line, *[""] * (width - len(line))] for line in change.rows]
        values = rows if change.exact else [[_typed(cell) for cell in line] for line in rows]
        if change.at:
            self._replace_cells(
                file, (sheet_id, column, row - 1), (old, values), undo=change.exact and bool(change.was)
            )
        else:
            if any(cell != "" and not _literal(cell) for line in values for cell in line):
                msg = "This row cannot be safely undone. Append plain words or edit it in Google Sheets."
                raise HeinzelError(msg)
            if sum(cell != "" for line in values for cell in line) != 1:
                msg = "Append one nonempty cell. Google cannot take back several cells together if one changes."
                raise HeinzelError(msg)
            self._insert_rows(file, sheet_id, row - 1, values)
        return {
            "at": f"{_letters(column)}{row}",
            "rows": old,
            "was": values,
            "exact": True,
            "sheet_id": sheet_id,
            "sheet_title": sheet,
        }

    def trash(self, ref: str) -> StoredFile:
        """Put it into the trash, where Google keeps it for thirty days.

        Raises:
            HeinzelError: If it belongs to somebody else, or Google refuses.
        """
        return self._trashed(ref, gone=True)

    def untrash(self, ref: str) -> StoredFile:
        """Bring it back from the trash.

        Raises:
            HeinzelError: If it is gone for good, or Google refuses.
        """
        return self._trashed(ref, gone=False)

    # Google ---------------------------------------------------------------------------------------------------------

    def _trashed(self, ref: str, *, gone: bool) -> StoredFile:
        _require_file_writes()
        file = self.look(ref)
        if not file.mine:
            msg = f"“{file.title}” belongs to somebody else, so it stays where it is."
            raise HeinzelError(msg)
        params: dict[str, object] = {"fileId": file.ref, "fields": _FIELDS, "supportsAllDrives": True}
        return _after_write(self._write(DRIVE, DRIVE_UPDATE, params, {"trashed": gone}, file))

    def _write(  # noqa: PLR0913, PLR0917 - the request, and the file it is about
        self,
        api: str,
        command: Sequence[str],
        params: dict[str, object],
        body: Json,
        file: StoredFile,
        extra: Sequence[str] = (),
    ) -> Json:
        return self._session.write(api, command, params, body, f"“{file.title}”", extra)

    def _docs(self, file: StoredFile, requests: list[Json], revision: str) -> None:
        body: Json = {"requests": requests}
        if revision:  # nobody may have written in between: every index here is from that version
            body["writeControl"] = {"requiredRevisionId": revision}
        self._write("Google Docs", DOCS_CHANGE, {"documentId": file.ref}, body, file)

    def _sheet(self, file: StoredFile, wanted: int | None = None) -> tuple[int, str]:
        params: dict[str, object] = {
            "spreadsheetId": file.ref,
            "fields": "sheets(properties(sheetId,title,sheetType))",
        }
        data = self._session.get("Google Sheets", SHEETS_GET, params, f"table {file.title!r}")[0]
        for sheet in listed(data.get("sheets")):
            about = held(sheet.get("properties"))
            sheet_id, name = about.get("sheetId"), about.get("title")
            if (
                about.get("sheetType", "GRID") == "GRID"
                and type(sheet_id) is int
                and isinstance(name, str)
                and name
                and (wanted is None or wanted == sheet_id)
            ):
                return sheet_id, name
        msg = f"“{file.title}” has no matching worksheet with a verified identity."
        raise HeinzelError(msg)

    def _cells(self, file: StoredFile, sheet: str) -> list[list[Any]]:
        title = sheet or self._sheet(file)[1]
        params: dict[str, object] = {
            "spreadsheetId": file.ref,
            "range": "'" + title.replace("'", "''") + "'",
            "valueRenderOption": "FORMULA" if sheet else "FORMATTED_VALUE",
        }
        values = self._session.get("Google Sheets", VALUES_GET, params, f"table {file.title!r}")[0].get("values")
        return cast("list[list[Any]]", values) if isinstance(values, list) else []

    def _insert_rows(self, file: StoredFile, sheet: int, row: int, values: list[list[Cell]]) -> None:
        # The cells written by this request are created in the same atomic batch. Concurrent rows survive.
        span = {"sheetId": sheet, "dimension": "ROWS", "startIndex": row, "endIndex": row + len(values)}
        start = {"sheetId": sheet, "rowIndex": row, "columnIndex": 0}
        rows = [{"values": [{"userEnteredValue": _cell_value(cell)} for cell in line]} for line in values]
        requests = [
            {"insertDimension": {"range": span}},
            {"updateCells": {"start": start, "rows": rows, "fields": "userEnteredValue"}},
        ]
        self._write("Google Sheets", SHEETS_CHANGE, {"spreadsheetId": file.ref}, {"requests": requests}, file)

    def _replace_cells(
        self,
        file: StoredFile,
        origin: tuple[int, int, int],
        change: tuple[list[list[Cell]], list[list[Cell]]],
        *,
        undo: bool,
    ) -> None:
        sheet, column, row = origin
        old, values = change
        requests: list[Json] = []
        for dy, (was, becomes) in enumerate(zip(old, values, strict=True)):
            for dx, (before, after) in enumerate(zip(was, becomes, strict=True)):
                if type(before) is type(after) and before == after:
                    continue
                if not _literal(before) or not (_literal(after) or (undo and after == "")):
                    msg = "Google cannot conditionally replace this cell and keep its type. Edit it in Sheets."
                    raise HeinzelError(msg)
                area = {
                    "sheetId": sheet,
                    "startRowIndex": row + dy,
                    "endRowIndex": row + dy + 1,
                    "startColumnIndex": column + dx,
                    "endColumnIndex": column + dx + 1,
                }
                requests.append(
                    {
                        "findReplace": {
                            "find": before,
                            "replacement": after,
                            "matchCase": True,
                            "matchEntireCell": True,
                            "searchByRegex": False,
                            "includeFormulas": False,
                            "range": area,
                        }
                    }
                )
        if not requests:
            return
        if len(requests) != 1:
            msg = "Change one cell at a time. Google cannot conditionally replace several cells together."
            raise HeinzelError(msg)
        answer = self._write("Google Sheets", SHEETS_CHANGE, {"spreadsheetId": file.ref}, {"requests": requests}, file)
        replies = listed(answer.get("replies"))
        counts = [held(reply.get("findReplace")).get("occurrencesChanged", 0) for reply in replies]
        if len(counts) != len(requests) or any(type(c) is not int or c not in (0, 1) for c in counts):
            msg = "The edit may have happened. Check the affected cells before retrying."
            raise HeinzelError(msg)
        if not any(counts):
            msg = "These cells were changed since. The matching values were no longer there."
            raise HeinzelError(msg)

    def _download(self, file: StoredFile) -> bytes:
        with tempfile.TemporaryDirectory(prefix="hz-") as folder:
            path = Path(folder) / "text"
            params: dict[str, object] = {"fileId": file.ref, "alt": "media", "supportsAllDrives": True}
            self._session.write(DRIVE, DRIVE_GET, params, None, f"“{file.title}”", ("--output", str(path)))
            if not path.is_file():
                msg = "Google did not return the file content. Read it again before changing it."
                raise HeinzelError(msg)
            return path.read_bytes()

    def _upload(self, file: StoredFile, text: str) -> None:
        with tempfile.TemporaryDirectory(prefix="hz-") as folder:
            path = Path(folder) / "text"
            path.write_bytes(text.encode())
            asked: dict[str, object] = {"fileId": file.ref, "fields": "mimeType", "supportsAllDrives": True}
            kind = str(self._session.get(DRIVE, DRIVE_GET, asked, f"“{file.title}”")[0].get("mimeType") or PLAIN)
            params: dict[str, object] = {"fileId": file.ref, "fields": "id", "supportsAllDrives": True}
            upload = ("--upload", str(path), "--upload-content-type", kind)  # a CSV stays one
            self._write(DRIVE, DRIVE_UPDATE, params, {}, file, upload)


class GoogleFileReads:
    """The read-only Files surface for a Core that cannot safely apply Undo."""

    def __init__(self, session: GoogleSession) -> None:
        self._files = GoogleFiles(session)

    def find(self, query: str, limit: int, folder: str) -> list[StoredFile]:
        """Find files in the chosen folder."""
        return self._files.find(query, limit, folder)

    def look(self, ref: str) -> StoredFile:
        """Read a file's metadata."""
        return self._files.look(ref)

    def content(self, ref: str) -> FileContent:
        """Read a file's content."""
        return self._files.content(ref)


def _cell_value(cell: Cell) -> Json:
    if isinstance(cell, bool):
        return {"boolValue": cell}
    if isinstance(cell, (int, float)):
        return {"numberValue": cell}
    return {"stringValue": cell}


def _literal(cell: Cell) -> bool:
    # Google find/replace compares text. Numeric, boolean, formula and blank matches cannot guard an exact typed value.
    return (
        isinstance(cell, str)
        and bool(cell)
        and cell[0].isalpha()
        and all(letter.isalpha() or letter == " " for letter in cell)
        and cell.casefold() not in {"true", "false"}
    )


def _single_match(page: Json) -> Json:
    """Even a malformed second result makes a match ambiguous."""
    files = page.get("files")
    if page.get("incompleteSearch") is not False or "nextPageToken" in page or not isinstance(files, list):
        return {}
    items = cast("list[object]", files)
    return held(items[0]) if len(items) == 1 else {}


def _private_receipt(item: Json, body: Json) -> bool:
    """Check both the opaque creation marker and the privacy of the returned file."""
    return (
        all(item.get(key) == value for key, value in body.items())
        and item.get("ownedByMe") is True
        and item.get("shared") is False
        and item.get("trashed") is False
        and held(item.get("capabilities")).get("canEdit") is True
        and isinstance(item.get("id"), str)
        and item["id"] == file_id_of(item["id"])
    )


def _after_write(item: Json) -> StoredFile:
    """Read Google's acknowledgement of a write.

    Raises:
        HeinzelError: If it sent no usable file record after accepting the write.
    """
    try:
        return _stored(item)
    except (HeinzelError, ValueError) as exc:
        msg = "The write may have happened. Google returned no usable file record. Check Drive before retrying."
        raise HeinzelError(msg) from exc


def _stored(item: Json) -> StoredFile:
    """What hz keeps of a file.

    Raises:
        HeinzelError: If Google named none.
    """
    file_id, mime = item.get("id"), str(item.get("mimeType"))
    if not isinstance(file_id, str) or not file_id:
        msg = "Google Drive answered without a file."
        raise HeinzelError(msg)
    kind = _KIND.get(mime, "text" if mime.startswith("text/") else "other")
    editor = EDITORS.get(KINDS.get(mime, ""))
    parents = item.get("parents")
    changed = moment(item.get("modifiedTime"))
    return StoredFile(
        ref=file_id,
        title=one_line(item.get("name")) or "Untitled",
        kind=cast("Any", kind),
        url=f"{editor}{file_id}/edit" if editor else f"https://drive.google.com/{_place(kind)}/{file_id}",
        folder=str(cast("list[object]", parents)[0]) if isinstance(parents, list) and parents else None,
        updated_at=changed,
        revision=f"v{item['version']}"
        if str(item.get("version", "")).isascii() and str(item.get("version", "")).isdecimal()
        else "",
        mine=item.get("ownedByMe") is True,
        others=item.get("shared") is not False,
        trashed=item.get("trashed") is True,
        changeable=held(item.get("capabilities")).get("canEdit") is True,
    )


def _place(kind: str) -> str:
    return "drive/folders" if kind == "folder" else "file/d"


def _quoted(words: str) -> str:
    return words.replace("\\", "\\\\").replace("'", "\\'")


def _one(there: int) -> None:
    """Refuse a passage that is not there, or there more than once.

    Raises:
        HeinzelError: If so.
    """
    if there == 0:
        msg = "This passage does not stand there any more. Read the file and copy it word for word."
        raise HeinzelError(msg)
    if there > 1:
        msg = f"This passage stands there {there} times. Name a longer one that is there once."
        raise HeinzelError(msg)


def _only_place(text: str, find: str, put: str, change: FileChange) -> int:
    """Where the one passage stands that a change is about.

    Raises:
        HeinzelError: If it is not there once, or the change takes one back and that was done already.
    """
    if not find:  # taking back that all of it was taken out
        if text:
            msg = "Somebody wrote in it since, so it stays as it is now."
            raise HeinzelError(msg)
        return 0
    there = places(text, find)
    _one(len(there))
    if change.exact and stands_already(text, there[0], find, put):
        msg = "This was taken back already."
        raise HeinzelError(msg)
    return there[0]


def _back(back: Json | None, now: str, change: FileChange) -> Json:
    """The change that takes `change` back, made before anything is written; `now` is the text after it.

    Raises:
        HeinzelError: If there is none, or it would be refused later. Undo itself is not refused for the latter.
    """
    if back is None or (not change.exact and seems_done(now, back)):
        msg = "Nothing was done: hz could not take this back afterwards. Change it in parts, or in the file itself."
        raise HeinzelError(msg)
    return back


def _cell(at: str) -> tuple[int, int]:
    """Column, counted from 0, and row, counted from 1."""
    letters = at.rstrip("0123456789")
    column = 0
    for each in letters:
        column = column * 26 + ord(each) - 64
    return column - 1, int(at[len(letters) :])


def _letters(column: int) -> str:
    said, left = "", column + 1
    while left:
        left, last = divmod(left - 1, 26)
        said = chr(65 + last) + said
    return said


def _with_ends_of(text: str, passage: str) -> str:
    """`passage` with the line ends of `text`; a file that mixes them is taken as it is."""
    if "\r\n" not in text or text.count("\n") != text.count("\r\n"):
        return passage
    return passage.replace("\r\n", "\n").replace("\n", "\r\n")


def _same_cells(there: list[list[Cell]], wanted: Sequence[Sequence[Cell]]) -> bool:
    """Whether cells hold just these values; a ticked box is no 1, and the words 12 are no number."""
    return [[(isinstance(cell, bool), cell) for cell in line] for line in there] == [
        [(isinstance(cell, bool), cell) for cell in line] for line in wanted
    ]


def _typed(cell: Cell) -> Cell:
    """A plain number as one, so that a sum counts it; everything else stays the words it is."""
    if not isinstance(cell, str) or not _NUMBER.fullmatch(cell):
        return cell
    return float(cell) if "." in cell else int(cell)


__all__ = ["FOLDER", "GoogleFiles"]
