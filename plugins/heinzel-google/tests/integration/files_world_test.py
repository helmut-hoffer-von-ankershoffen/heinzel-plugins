"""Drive, Docs, Sheets and Slides against a Google that remembers, with thirty files in it."""

import pytest
from heinzel import HeinzelError

from heinzel_google import GoogleSettings
from heinzel_google._files import GoogleFiles
from heinzel_google._gws import GoogleSession
from tests.support.google_runner import ADAPTER_WRITES, CAN_WRITE, HAS_FILES, World, needs_file_writes

if HAS_FILES:
    from heinzel import FileChange, FileDraft
else:
    from heinzel_google._files import FileChange, FileDraft

pytestmark = pytest.mark.integration

LIST = "# Tax papers 🧾\nBring **all** of it:\n- [ ] Pay slips\n- [ ] Rent"


@pytest.fixture
def world(tmp_path) -> World:
    return World(tmp_path / "google")


@pytest.fixture
def host_drive(world, gws_path) -> GoogleFiles:
    return GoogleFiles(GoogleSession(GoogleSettings(gws_path=gws_path), world))


@pytest.fixture
def drive(host_drive, file_adapter_models) -> GoogleFiles:
    return host_drive


def make(drive: GoogleFiles, kind: str, **more):
    return drive.make(FileDraft(title="Taxes", kind=kind, **more))


def stands(world: World, ref: str, what: str = "text"):
    return world.state["files"][ref][what]


@needs_file_writes
def test_a_folder_with_a_checklist_and_a_table_is_made_and_found_again(drive, world):
    folder = make(drive, "folder")
    sheet = make(drive, "document", folder=folder.ref, text=LIST)
    table = make(drive, "table", folder=folder.ref, rows=[["What", "Euro"], ["Rent", "900"], ["Tag", "=1+1"]])
    assert stands(world, sheet.ref) == "Tax papers 🧾\nBring all of it:\nPay slips\nRent\n"
    styles = stands(world, sheet.ref, "styles")
    assert ["createParagraphBullets", "BULLET_CHECKBOX", "Pay slips\nRent"] in styles
    assert ["updateParagraphStyle", {"namedStyleType": "HEADING_1"}, "Tax papers 🧾"] in styles
    assert ["updateTextStyle", "bold", "all"] in styles
    assert stands(world, table.ref, "rows") == [["What", "Euro"], ["Rent", 900], ["Tag", "=1+1"]]
    assert [each.ref for each in drive.find("", 10, folder.ref)] == [table.ref, sheet.ref]
    assert (folder.kind, sheet.mine, sheet.others) == ("folder", True, False)


@needs_file_writes
def test_a_formula_in_a_new_cell_goes_in_as_words(drive, world):
    make(drive, "table", rows=[["=IMPORTDATA(1)"]])
    batches = [each for each in world.runs if "batchUpdate" in each]
    assert '"stringValue":"=IMPORTDATA(1)"' in " ".join(batches[-1])


@pytest.mark.parametrize("kind", ["document", "text"])
@needs_file_writes
def test_a_passage_is_added_replaced_and_removed_and_each_comes_back(drive, world, kind):
    file = make(drive, kind, text="Pay slips 🧾\nRent\nChoir")
    was = stands(world, file.ref)
    for change in (
        FileChange(put="Insurance"),
        FileChange(find="Rent", put="Rent, paid"),
        FileChange(find="Rent\n", put=""),
    ):
        done = drive.change(file.ref, change, "")
        assert stands(world, file.ref) != was
        drive.change(file.ref, done.back, "")
        assert stands(world, file.ref) == was


@needs_file_writes
def test_a_passage_that_is_there_twice_or_not_at_all_is_not_guessed(drive):
    file = make(drive, "document", text="Rent\nRent")
    with pytest.raises(HeinzelError, match="stands there 2 times"):
        drive.change(file.ref, FileChange(find="Rent", put="Choir"), "")
    with pytest.raises(HeinzelError, match="does not stand there"):
        drive.change(file.ref, FileChange(find="Gym", put="Choir"), "")


@needs_file_writes
def test_cells_are_written_and_come_back_unless_somebody_wrote_there_since(drive, world):
    file = make(drive, "table", rows=[["What", "Euro"], ["Rent", "Due"]])
    below = drive.change(file.ref, FileChange(rows=[["", "Unpaid"]]), file.revision)
    cell = drive.change(file.ref, FileChange(at="B2", rows=[["Paid"]]), "")
    assert stands(world, file.ref, "rows") == [["What", "Euro"], ["Rent", "Paid"], ["", "Unpaid"]]
    drive.change(file.ref, cell.back, "")
    drive.change(file.ref, FileChange(at="B3", rows=[["Pending"]]), "")
    with pytest.raises(HeinzelError, match="changed since"):
        drive.change(file.ref, below.back, "")
    assert stands(world, file.ref, "rows") == [["What", "Euro"], ["Rent", "Due"], ["", "Pending"]]


def test_a_cell_with_a_formula_is_not_written_over(drive):
    (budget,) = drive.find("Budget 2027", 5, None)
    with pytest.raises(HeinzelError, match="holds a formula" if ADAPTER_WRITES else "Update Heinzel"):
        drive.change(budget.ref, FileChange(at="B4", rows=[["1"]]), "")


@needs_file_writes
def test_slides_are_made_and_a_passage_in_them_changes_and_comes_back(drive, world):
    file = make(drive, "slides", text="# Hello\nFirst\n# Bye\nLast")
    slides = stands(world, file.ref, "slides")
    assert [list(each["texts"].values()) for each in slides] == [["Hello", "First"], ["Bye", "Last"]]
    done = drive.change(file.ref, FileChange(find="First", put="Second"), "")
    drive.change(file.ref, done.back, "")
    assert stands(world, file.ref, "slides") == slides


@needs_file_writes
def test_a_file_is_renamed_moved_trashed_and_brought_back(drive, world):
    folder, file = make(drive, "folder"), make(drive, "document", text="Rent")
    done = drive.change(file.ref, FileChange(title="Old", folder=folder.ref), file.revision)
    assert (done.file.title, done.file.folder) == ("Old", folder.ref)
    drive.change(file.ref, done.back, "")
    assert drive.look(file.ref).title == "Taxes"
    assert drive.trash(file.ref).trashed
    assert file.ref not in {each.ref for each in drive.find("Taxes", 10, None)}
    assert not drive.untrash(file.ref).trashed


@needs_file_writes
def test_a_file_changed_meanwhile_or_of_somebody_else_stays(drive):
    file = make(drive, "document", text="Rent")
    drive.change(file.ref, FileChange(put="Choir"), "")
    with pytest.raises(HeinzelError, match="changed meanwhile"):
        drive.change(file.ref, FileChange(put="Gym"), file.revision)
    (theirs,) = drive.find("Birch plan", 5, None)
    assert not theirs.changeable
    with pytest.raises(HeinzelError, match="belongs to somebody else"):
        drive.trash(theirs.ref)


def test_two_files_with_one_name_are_both_found_and_text_is_searched(drive):
    assert [each.title for each in drive.find("Larch plan", 10, None)] == ["Larch plan", "Larch plan"]
    (found,) = drive.find("every trash", 10, None)
    assert drive.look(found.ref).title == "Larch notes"
    assert "every file into the trash" in drive.content(found.ref).text


@pytest.mark.parametrize(("fault", "said"), [("signed-out", "Sign in again"), ("away", "dns error")])
def test_when_google_refuses_the_reason_is_said(drive, world, fault, said):
    world.fault(fault)
    with pytest.raises(HeinzelError, match=said):
        drive.find("Larch", 5, None)
    if ADAPTER_WRITES:
        with pytest.raises(HeinzelError, match=said):
            make(drive, "folder")


@pytest.mark.parametrize("was", [12345.67, 1234.5678, 0.1 + 0.2, 1e-12, 46000, True, "0012", "12", "TRUE", ""])
@needs_file_writes
def test_a_typed_cell_is_preserved_when_google_cannot_conditionally_replace_it(drive, world, was):
    file = make(drive, "table", rows=[["What", "Euro"], ["Rent", "1"]])
    world.edit("files", file.ref, rows=[["What", "Euro"], ["Rent", was]])
    with pytest.raises(HeinzelError, match="conditionally replace"):
        drive.change(file.ref, FileChange(at="B2", rows=[["New"]]), "")
    cell = stands(world, file.ref, "rows")[1][1]
    assert (type(cell), cell) == (type(was), was)


@needs_file_writes
def test_an_append_without_a_type_safe_undo_preserves_existing_rows(drive, world):
    file = make(drive, "table", rows=[["What", "Euro"]])
    with pytest.raises(HeinzelError, match="safely undone"):
        drive.change(file.ref, FileChange(rows=[["Cost", "90"]]), "")
    assert stands(world, file.ref, "rows") == [["What", "Euro"]]


@needs_file_writes
def test_a_text_file_that_is_not_utf_8_is_left_alone(drive, world):
    file = make(drive, "text", text="x")
    world.edit("files", file.ref, text="K\u00e4se\nM\u00fcll\nRent", encoding="latin-1")
    with pytest.raises(HeinzelError, match="not written in UTF-8"):
        drive.change(file.ref, FileChange(find="Rent", put="Gym"), "")
    assert stands(world, file.ref) == "K\u00e4se\nM\u00fcll\nRent"
    assert not [each for each in world.runs if "--upload" in each and "update" in each]


@pytest.mark.parametrize("text", ["a\r\nb\r\nRent\r\nend\r\n", "a\r\nb\nRent\r\nend", "\ufeffa\nRent\nend"])
@pytest.mark.parametrize(
    "change", [{"find": "Rent\nend", "put": "Gym\nnew"}, {"find": "Rent", "put": ""}, {"put": "x\ny"}]
)
@needs_file_writes
def test_every_other_byte_of_a_text_file_stays(drive, world, text, change):
    file = make(drive, "text", text=text)
    if "\r\nb\nRent\r\n" in text and "\n" in change.get("find", ""):
        with pytest.raises(HeinzelError, match="does not stand there"):  # it mixes its line ends: nothing is guessed
            drive.change(file.ref, FileChange(**change), "")
        return
    done = drive.change(file.ref, FileChange(**change), "")
    now = stands(world, file.ref)
    assert now != text
    assert now.startswith(text[: text.index("Rent")])
    if text.count("\n") == text.count("\r\n"):
        assert now.count("\n") == now.count("\r\n")
    assert "\r" not in drive.content(file.ref).text
    drive.change(file.ref, done.back, "")
    assert stands(world, file.ref) == text


@needs_file_writes
def test_a_csv_file_stays_one(drive, world):
    file = make(drive, "text", text="a,b\n1,2")
    world.edit("files", file.ref, mimeType="text/csv")
    drive.change(file.ref, FileChange(find="1,2", put="3,4"), "")
    assert stands(world, file.ref, "mimeType") == "text/csv"


def test_a_sign_in_without_the_right_to_make_files_names_that_right(drive, world):
    world.fault("no-right")
    reason = "allow “Change your Docs, Sheets, Slides and Drive files”" if ADAPTER_WRITES else "Update Heinzel"
    with pytest.raises(HeinzelError, match=reason) as refused:
        make(drive, "folder")
    assert "calendar" not in str(refused.value)


@pytest.mark.parametrize("gone", ["Head\n", "Rent\n", "\nEnd"])
@needs_file_writes
def test_a_passage_taken_out_of_a_document_comes_back_beside_untouched_words(drive, world, gone):
    file = make(drive, "document", text="# Head\nRent\nEnd")
    was, runs = stands(world, file.ref), len(world.runs)
    done = drive.change(file.ref, FileChange(find=gone, put=""), "")
    drive.change(file.ref, done.back, "")
    assert stands(world, file.ref) == was
    assert sum("deleteContentRange" in str(each) for each in world.runs[runs:]) == 1


@pytest.mark.parametrize("kind", ["text", "document"])
@needs_file_writes
def test_undo_right_passage(drive, world, kind):
    file = make(drive, kind, text="Mon: Rent\nTue: Gym\nWed: Choir")
    was = stands(world, file.ref)
    done = drive.change(file.ref, FileChange(find="Rent", put="Gym"), "")
    assert stands(world, file.ref).startswith("Mon: Gym\nTue: Gym")
    kept = FileChange.model_validate_json(done.back.model_dump_json())  # as the journal of Core keeps it
    drive.change(file.ref, kept, "")
    assert stands(world, file.ref) == was


@pytest.mark.parametrize("kind", ["text", "document"])
@pytest.mark.parametrize(
    "change",
    [
        {"find": "Rent", "put": "Gym"},
        {"find": "Rent", "put": "Rent, paid"},
        {"find": "\nTue: Rent", "put": ""},
        {"find": "Mon: Gym\n", "put": ""},
        {"find": "Mon: Gym\nTue: Rent", "put": ""},
        {"put": "Wed: Gym"},
    ],
)
@needs_file_writes
def test_a_passage_twice_in_the_documents_undo_after_a_late_answer(drive, world, kind, change):
    file = make(drive, kind, text="Mon: Gym\nTue: Rent")
    was = stands(world, file.ref)
    done = drive.change(file.ref, FileChange(**change), "")
    drive.change(file.ref, done.back, "")
    assert stands(world, file.ref) == was
    with pytest.raises(HeinzelError, match=r"taken back already|not stand there any more|wrote in it since"):
        drive.change(file.ref, done.back, "")
    assert stands(world, file.ref) == was


@pytest.mark.parametrize("kind", ["text", "document"])
@needs_file_writes
def test_undo_after_the_person_rewrote_it(drive, world, kind):
    file = make(drive, kind, text="Mon: Gym\nTue: Rent")
    done = drive.change(file.ref, FileChange(find="Rent", put="Gym"), "")
    drive.change(file.ref, FileChange(find="Tue: Gym", put="Tue: Choir"), "")
    was = stands(world, file.ref)
    with pytest.raises(HeinzelError, match="does not stand there any more"):
        drive.change(file.ref, done.back, "")
    assert stands(world, file.ref) == was


@pytest.mark.parametrize(("kind", "since"), [("text", "Choir"), ("document", "Choir\n")])
@needs_file_writes
def test_what_was_written_into_an_emptied_file_since_stays(drive, world, kind, since):
    file = make(drive, kind, text="Rent")
    done = drive.change(file.ref, FileChange(find="Rent", put=""), "")
    world.edit("files", file.ref, text=since)
    with pytest.raises(HeinzelError, match="wrote in it since"):
        drive.change(file.ref, done.back, "")
    assert stands(world, file.ref) == since


@needs_file_writes
def test_undo_gives_back_words_that_look_like_marks(drive, world):
    file = make(drive, "document", text="Plan")
    world.edit("files", file.ref, text="1. Rent\n**all** of it\n- Gym\n")
    done = drive.change(file.ref, FileChange(find="all", put="most"), "")
    drive.change(file.ref, done.back, "")
    assert stands(world, file.ref) == "1. Rent\n**all** of it\n- Gym\n"


@pytest.mark.parametrize("kind", ["text", "document"])
@needs_file_writes
def test_what_hz_could_not_take_back_is_not_done(drive, world, kind):
    file = make(drive, kind, text="Rent")
    was = stands(world, file.ref)
    with pytest.raises(HeinzelError, match="Change it in parts"):
        drive.change(file.ref, FileChange(put="x" * 30_000), "")
    assert stands(world, file.ref) == was


@needs_file_writes
def test_missing_download_never_becomes_an_empty_original(drive, world, monkeypatch):
    file = drive.make(FileDraft(kind="text", title="Original", text="Keep this."))
    write = drive._session.write

    def missing(api, command, params, *args, **kwargs):
        if params.get("alt") == "media":
            return {}
        return write(api, command, params, *args, **kwargs)

    monkeypatch.setattr(drive._session, "write", missing)
    with pytest.raises(HeinzelError, match="did not return the file content"):
        drive.change(file.ref, FileChange(put=" added"), file.revision)
    assert not any(ask[:3] == ["drive", "files", "update"] for ask in world.state["asked"])


@needs_file_writes
def test_a_failed_final_read_after_create_or_edit_is_not_safe_to_retry(drive, world, monkeypatch):
    look = drive.look
    files_at_start = set(world.state["files"])

    def offline(*_):
        msg = "Google could not complete the read."
        raise HeinzelError(msg)

    with monkeypatch.context() as patch:
        patch.setattr(drive, "look", offline)
        with pytest.raises(HeinzelError, match="may have happened"):
            make(drive, "document", text="First")
    [created] = set(world.state["files"]) - files_at_start
    first = look(created)

    def after_change(ref):
        return offline() if "Second" in stands(world, ref) else look(ref)

    monkeypatch.setattr(drive, "look", after_change)
    with pytest.raises(HeinzelError, match="may have happened"):
        drive.change(created, FileChange(put="Second"), first.revision)
    assert stands(world, created).count("Second") == 1


@pytest.mark.parametrize(
    "change",
    [
        {"at": "A1", "rows": [[""]]},
        {"at": "A1", "rows": [["Changed", "Another"]]},
        {"rows": [["Changed", "Another"]]},
    ],
)
@needs_file_writes
def test_unsupported_changes_are_refused_before_any_sheet_write(drive, world, change):
    file = make(drive, "table", rows=[["Old", "Other"]])
    sent = len([call for call in world.runs if "batchUpdate" in call])
    with pytest.raises(HeinzelError):
        drive.change(file.ref, FileChange(**change), "")
    assert len([call for call in world.runs if "batchUpdate" in call]) == sent
    assert stands(world, file.ref, "rows") == [["Old", "Other"]]


@needs_file_writes
def test_an_appended_single_word_has_a_safe_clear_for_undo(drive, world):
    file = make(drive, "table", rows=[["First"]])
    appended = drive.change(file.ref, FileChange(rows=[["Second"]]), "")
    drive.change(file.ref, appended.back, "")
    assert stands(world, file.ref, "rows") == [["First"], [""]]


@pytest.mark.skipif(CAN_WRITE, reason="exercises the older, read-only Files contract")
def test_read_only_core_refuses_every_direct_mutation_before_calling_google(host_drive, world):
    drive = host_drive
    with pytest.raises(HeinzelError, match="Update Heinzel"):
        drive.make(FileDraft(kind="document", title="Example"))
    with pytest.raises(HeinzelError, match="Update Heinzel"):
        drive.change("fixture-file", FileChange(title="Other"), "")
    with pytest.raises(HeinzelError, match="Update Heinzel"):
        drive.trash("fixture-file")
    with pytest.raises(HeinzelError, match="Update Heinzel"):
        drive.untrash("fixture-file")
    assert world.runs == []


@pytest.mark.parametrize("kind", ["document", "table"])
@needs_file_writes
def test_confirmed_empty_create_uses_only_the_direct_receipt(drive, world, kind):
    before = set(world.state["files"])
    receipt = make(drive, kind)
    [created] = set(world.state["files"]) - before
    assert receipt.ref == created
    assert receipt.mine
    assert not receipt.others
    assert receipt.changeable
    assert receipt.revision
    assert [ask[2] for ask in world.state["asked"]] == ["create"]


@pytest.mark.parametrize("kind", ["document", "table"])
@pytest.mark.parametrize("failure", [None, 503])
@needs_file_writes
def test_lost_empty_create_cannot_adopt_another_account_or_repeat(drive, world, monkeypatch, kind, failure):
    from heinzel_google._gws import Process

    before = set(world.state["files"])
    run = world.run

    def late(executable, arguments, timeout):
        result = run(executable, arguments, timeout)
        if arguments[:3] == ["drive", "files", "create"]:
            if failure:
                return Process(1, b'{"error":{"code":503,"reason":"rateLimitExceeded"}}')
            return Process(None, b"")
        return result

    def switched(*_):
        [created] = set(world.state["files"]) - before
        other = {"parents": ["otherfolder"], "owners": [{"emailAddress": "other@example.test"}], "version": "1"}
        return {"files": [world.state["files"][created] | other], "incompleteSearch": False}, 1

    monkeypatch.setattr(world, "run", late)
    monkeypatch.setattr(drive._session, "get", switched)
    with pytest.raises(HeinzelError, match="may have happened"):
        make(drive, kind)
    assert len(set(world.state["files"]) - before) == 1
    assert [ask[2] for ask in world.state["asked"]] == ["create"]


@pytest.mark.parametrize(
    "change",
    [
        {"ownedByMe": False},
        {"shared": True},
        {"trashed": True},
        {"capabilities": {}},
        {"version": ""},
        {"name": "Different"},
        {"mimeType": "text/plain"},
        {"id": "bad/id"},
        {"shared": None},
    ],
)
@needs_file_writes
def test_uncertain_drive_recovery_never_adopts_another_or_changed_file(drive, monkeypatch, change):
    write = drive._session.write

    def changed(*args):
        return write(*args) | change

    monkeypatch.setattr(drive._session, "write", changed)
    with pytest.raises(HeinzelError, match="may have happened"):
        make(drive, "table")


@pytest.mark.parametrize("extra", [{"incompleteSearch": True}, {"nextPageToken": "more"}, {}, None])
@needs_file_writes
def test_lost_drive_receipt_needs_one_complete_match(drive, world, monkeypatch, extra):
    created = {}
    write = drive._session.write

    def missing(*args):
        created.update(write(*args))
        return {}

    def read(*_):
        if extra is None:
            msg = "Offline"
            raise HeinzelError(msg)
        return {"files": [created] if extra else [created, created], "incompleteSearch": False} | extra, 1

    monkeypatch.setattr(drive._session, "write", missing)
    monkeypatch.setattr(drive._session, "get", read)
    with pytest.raises(HeinzelError, match="may have happened"):
        make(drive, "document")
    assert len(world.state["asked"]) == 1


@needs_file_writes
def test_refused_create_does_not_trigger_a_search(drive, world):
    world.fault("no-right")
    with pytest.raises(HeinzelError, match="refused"):
        make(drive, "table")
    assert [ask[:3] for ask in world.state["asked"]] == [["drive", "files", "create"]]


@pytest.mark.parametrize("wrong", [{"id": "different123"}, {"name": "another"}, {"shared": True}])
@needs_file_writes
def test_conflicting_drive_acknowledgement_is_never_replaced(drive, world, monkeypatch, wrong):
    write = drive._session.write

    def incomplete(*args):
        write(*args)
        return wrong

    monkeypatch.setattr(drive._session, "write", incomplete)
    with pytest.raises(HeinzelError, match="may have happened"):
        make(drive, "table")
    assert [ask[2] for ask in world.state["asked"]].count("create") == 1
