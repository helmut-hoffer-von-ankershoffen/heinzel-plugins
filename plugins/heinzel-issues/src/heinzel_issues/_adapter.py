"""The way in from everywhere in Heinzel: what is suggested there is filed here (core's `tracker`, ADR 0141).

Core's "Suggest a change" uses it. It takes what a person wrote and a picture, adds a note, and says how that person's
suggestions stand. It can do no more: claiming, moving and closing belong to the page and to whoever does the work.
"""

import contextlib
from collections.abc import Generator, Iterable, Mapping, Sequence
from datetime import datetime
from importlib.metadata import version
from typing import Any

from heinzel import Attachment as FileRef
from heinzel import HeinzelError, Issue, Window

from heinzel_issues._beads import UNNAMED, author, authored, checked_label
from heinzel_issues._board import Facts, Item, items_of, short
from heinzel_issues._contract import Attachment, TrackerError
from heinzel_issues._copy import PATIENCE, Copy
from heinzel_issues._export import Flow, moment
from heinzel_issues._news import LOOKED_BACK
from heinzel_issues._outbox import Write, changed
from heinzel_issues._previews import kind_of, make, preview_of
from heinzel_issues._rows import labels_of, objects, text_of
from heinzel_issues._schema import Kind, for_person, vocabulary
from heinzel_issues._service import MAX_TEXT, NOT_SET_UP, PAGE, IssuesService
from heinzel_issues._words import ATTACHMENT_NOTE, FROM_HZ, plain, stamped

NAMING = 8
"""Seconds a suggestion waits at most for the tracker to say how its ids begin; hardly ever, for it is asked before."""
PICTURE_LIMIT = 3 * 1024 * 1024
"""Bytes a picture may have at most, as core promises."""
TITLE_LIMIT = 200
KINDS: Mapping[str, Kind] = {"bug": "bug", "feature": "feature"}
"""The types a suggestion comes with."""
CHECKED = frozenset({"review", "checks", "queue"})
"""The stations at which the work is done and somebody or something looks at it."""
NOT_PLANNED = "not planned"
"""Closed, and not done: core reads only `closed` as done."""
NOT_SAVED = "not saved"
"""The tracker refused it after the person had gone on; it is closed for core, so that the person hears of it."""


class Suggestions:
    """Issues as the tracker of what is suggested in Heinzel, through the same copy and outbox as the page."""

    unsupported = frozenset({"claim", "transition", "close"})

    def __init__(self, service: IssuesService) -> None:
        """Read and write nothing yet."""
        self._service = service

    def create(  # noqa: PLR0913 - core's contract
        self,
        project: str,
        title: str,
        body: str,
        reporter: str,
        labels: list[str],
        *,
        fields: Mapping[str, str] | None = None,
    ) -> Issue:
        """File a suggestion of `reporter`, labelled `project` and `labels`, as a report sent through Issues is.

        It is on this computer when this returns, and in the tracker, or on its way there while that is in use.

        Raises:
            HeinzelError: If Issues is not set up, a label, field or text cannot be used, or the tracker refuses it.
        """
        with _plainly():
            copy = self._copy()
            named, text = " ".join(plain(title).split()), plain(body).strip()
            if not named or len(named) > TITLE_LIMIT or len(text) > MAX_TEXT:
                msg = f"A suggestion needs a title (at most {TITLE_LIMIT} characters) and at most {MAX_TEXT} of text."
                raise TrackerError(msg)
            words = vocabulary(self._service.settings.beads.path)
            filing = for_person(words, text, _kind(fields or {}, labels), None, None)
            if (key := copy.new_key()).startswith(UNNAMED):  # core follows it by this id, so it is worth a moment
                copy.learn(limit=NAMING)
                key = copy.new_key()
            if key.startswith(UNNAMED):  # nobody would ever hear of it, nor find its picture
                raise TrackerError("The tracker does not answer. Nothing was sent; send it again in a moment.")
            write = Write(
                key=key,
                what="create",
                at=self._service.clock(),
                actor=author("human", reporter),
                title=named,
                text=text,
                labels=_checked([project, *labels, *self._service.settings.beads.labels, *filing.labels]),
                fields=filing.fields(),
            )
            result = self._service.carry(copy, write)
            return self._issue(copy, result.row or changed({}, write))

    def attach(self, key: str, name: str, data: bytes, media_type: str, actor: str) -> FileRef:  # noqa: ARG002, PLR0913, PLR0917 - core's contract; what the picture is, its own bytes say
        """Keep a picture beside the database, privately, and name it in the notes of `actor`'s suggestion.

        Raises:
            HeinzelError: If it is no PNG or JPEG of at most 3 MB, `actor` sent no such suggestion, or it is refused.
        """
        with _plainly():
            kind = kind_of(data)
            if kind is None or len(data) > PICTURE_LIMIT:
                raise TrackerError("A picture has to be a PNG or a JPEG of at most 3 MB.")
            copy = self._copy()
            key = text_of(self._own(copy, key, actor), "id")
            ref = copy.tracker.save_attachment(key, Attachment(name=name, content=data))
            path = copy.tracker.folder / ref
            make(path)
            try:
                self._append(copy, key, f"{ATTACHMENT_NOTE}{ref}", actor)
            except TrackerError:
                preview_of(path).unlink(missing_ok=True)
                path.unlink(missing_ok=True)
                raise
            return FileRef(name=path.name, media_type=kind, size=len(data), ref=ref)

    def note(self, key: str, text: str, actor: str) -> Issue:
        """Add a note to `actor`'s suggestion.

        Raises:
            HeinzelError: If the note is empty or too long, `actor` sent no such suggestion, or it is refused.
        """
        with _plainly():
            said = plain(text).strip()
            if not said or len(said) > MAX_TEXT:
                msg = f"A note needs a text of at most {MAX_TEXT} characters."
                raise TrackerError(msg)
            copy = self._copy()
            row = self._own(copy, key, actor)
            write = self._append(copy, text_of(row, "id"), stamped(said, self._service.clock()), actor)
            return self._issue(copy, write.row or changed(row, write))

    def issues_updated(self, project: str, window: Window) -> list[Issue]:
        """What was sent for `project` and changed within `window`, oldest first: also when it got into a version.

        Raises:
            HeinzelError: If Issues is not set up, or neither the tracker nor a copy of it can be read.
        """
        with _plainly():
            copy = self._copy()
            export, flow = copy.read()
            rows = [row for row in copy.laid_over(export)[0] if _is_ours(row) and project in labels_of(row)]
            found = self._issues(copy, rows, flow)
            inside = [issue for issue in found if window.since <= issue.updated_at < window.until]
            return sorted(inside, key=lambda issue: issue.updated_at)

    def _copy(self) -> Copy:
        self._service.refresh()
        if not self._service.enabled:
            msg = f"{NOT_SET_UP} Open Issues on the connected Mac and set up a tracker."
            raise TrackerError(msg)
        return self._service.copy()

    @staticmethod
    def _own(copy: Copy, key: str, actor: str) -> Mapping[str, Any]:
        """The suggestion `key` that `actor` sent; someone else's, other work and an unknown id read the same.

        Raises:
            TrackerError: If there is none.
        """
        row = copy.sent(key)  # one just sent is found while the tracker is in use
        if row is None:
            found = copy.look(key)
            row = found[0] if found else None
        if row is None or not _is_ours(row) or not authored(row.get("created_by"), actor):
            msg = f"There is no item {key}."
            raise TrackerError(msg)
        return row

    def _append(self, copy: Copy, key: str, text: str, actor: str) -> Write:
        write = Write(key=key, what="note", at=self._service.clock(), actor=author("human", actor), text=text)
        # What waits already waits for a tracker that is in use: nobody has to wait for that twice.
        return self._service.carry(copy, write, 0 if copy.outbox.waits else PATIENCE)

    def _issue(self, copy: Copy, row: Mapping[str, Any]) -> Issue:
        (issue,) = self._issues(copy, [row], None)
        return issue

    def _issues(self, copy: Copy, rows: Sequence[Mapping[str, Any]], flow: Flow | None) -> Iterable[Issue]:
        facts = Facts(
            rows=rows,
            now=self._service.clock(),
            flow=flow,
            running=version("heinzel"),
            release=self._service.released(lambda _row: True),
        )
        refused = {
            write.key: write for _, write in copy.outbox.all() if write.what == "create" and write.state == "failed"
        }
        steps = {short(key): step for key, step in flow.items.items()} if flow else {}
        known, noticed = {text_of(row, "id"): row for row in rows}, self._service.noticed()
        for item in items_of(facts, LOOKED_BACK):
            moved = _moved(steps.get(short(item.id), {}))
            if item.id in noticed:  # it may have been closed elsewhere long before that was seen here
                moved.append(noticed[item.id])
            yield self._told(item, known[item.id], moved, refused.get(item.id))

    @staticmethod
    def _told(item: Item, row: Mapping[str, Any], moved: Sequence[datetime], refused: Write | None) -> Issue:
        is_done, refused_at = item.group == "done", refused.ended_at if refused else None
        # What was done, or why not; a core before 0.9.99 has no place for it.
        outcome = (refused.problem if refused else item.outcome) or None
        known: dict[str, Any] = {"outcome": outcome} if "outcome" in Issue.model_fields else {}
        closed_at = refused_at or (item.since if is_done else None)
        times = [item.asked_at, moment(row.get("updated_at")), closed_at, *moved]
        return Issue(
            key=item.id,
            title=item.title,
            url=f"{PAGE}?report={item.id}",
            state=NOT_SAVED if refused_at else _state(item),
            updated_at=max(at for at in times if at),
            assignee=text_of(row, "assignee") or None,
            labels=item.labels,
            created_at=item.asked_at,
            closed_at=closed_at,
            reporter=text_of(row, "created_by") or None,
            released_in=item.version if is_done else None,
            **known,
        )


def _state(item: Item) -> str:
    """How it stands in the usual words of trackers; core says them as a person would."""
    if item.group == "done":
        return NOT_PLANNED if item.where == "not_planned" else "closed"
    if item.group == "next":
        return "deferred" if item.status == "deferred" else "open"
    if item.stuck:
        return "blocked"
    return "in_review" if item.station in CHECKED else "in_progress"


def _is_ours(row: Mapping[str, Any]) -> bool:
    """Whether an item was suggested in Heinzel; other work in the same database is never touched or told."""
    return FROM_HZ in labels_of(row)


def _moved(step: Mapping[str, Any]) -> list[datetime]:
    """When it came to where it is, and to every station before."""
    said = [step.get("since"), *(entry.get("at") for entry in objects(step.get("trail")))]
    return [at for value in said if (at := moment(value))]


def _kind(fields: Mapping[str, str], labels: Sequence[str]) -> Kind:
    if unknown := sorted(set(fields) - {"type"}):
        msg = f"Issues takes no field {', '.join(unknown)}; it takes type."
        raise TrackerError(msg)
    given = fields.get("type") or ("bug" if "bug" in labels else "feature")
    if given not in KINDS:
        msg = f"A suggestion is a bug or a feature, not {given!r}."
        raise TrackerError(msg)
    return KINDS[given]


def _checked(labels: Sequence[str]) -> list[str]:
    try:
        return [checked_label(label) for label in dict.fromkeys(labels)]
    except ValueError as error:
        msg = f"That label cannot be used: {error}."
        raise TrackerError(msg) from None


@contextlib.contextmanager
def _plainly() -> Generator[None]:
    """What Issues says when something fails, as the error core shows.

    Raises:
        HeinzelError: With the same words.
    """
    try:
        yield
    except TrackerError as error:
        raise HeinzelError(str(error)) from None
