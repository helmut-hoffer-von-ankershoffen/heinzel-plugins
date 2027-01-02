"""The Google Calendar adapter of the `calendar` capability (ADR 0028), read and write.

Events come from Calendar API v3 through `gws calendar events list` with `singleEvents=true`
(recurrences expanded) and `showDeleted=true` (cancelled occurrences included), paged by `nextPageToken`. People become
`Participant`s: a display name and an email, nothing else; meeting rooms and other resources are not attendees. The
email is the join key the protocol defines; the workflow packet builder drops it before anything reaches an agent's
prompt (ADR 0028), and nothing this plugin shows besides the capability carries it.

`conference_id` is in the meeting tool's notation, so a `Meeting` with the same id and an overlapping time is the
event's meeting: a Zoom meeting number, found in the conferencing data, the location or the description, else a Meet
code. Conference links lose their query and fragment, which hold passcodes.

Free and busy times come from `gws calendar freebusy query`. Writes to the selected calendar (primary by default) use
`events insert`, `patch` and `delete` (ADR 0042), invitations and updates sent when the draft says so (`sendUpdates`).
Only an organizer or a guest with editing rights can change an event. Invitations are answered by
setting the user's own attendee entry. Event ids are checked before they reach `gws`, so none can name another path.

Each event carries its `kind` from Google's `eventType` (focus time, out of office, working location, birthday, from
Gmail, else a regular one); a working location keeps its place in `location`, and on a Core with `working_location`
(0.9.77) also as home, an office or a named place. `set_working_location` sets the whole day's place: it patches the
day's all-day working-location entry, or inserts one (`calendar.events`, the scope every write needs). Google Tasks due
in the window come from Tasks API v1 as all-day events of kind `task`, when the sign-in allows reading tasks; else they
are skipped and that is logged once. A Core whose `Event` has no `kind` gets neither the kind nor the tasks.

An event's color, on a Core with `color` (0.9.77), is its label's color (`eventLabelId`, the calendar's
`labelProperties`, Google's custom colors) or its classic color (`colorId`, the `colors` endpoint), as `#rrggbb` with
the label's or the color's name. Both definitions are read only when an event has a color, cached per sign-in for an
hour, and need no scope beyond reading; a failed read leaves events uncolored, logged once.

On a Core with `ical_uid` (0.9.79), each event also carries Google's `iCalUID` and, for an occurrence of a recurring
event, its `originalStartTime`, so that Core shows a meeting several of the user's calendars hold once.

`event` reads one event of the primary calendar by its id: a Core that knows it asks it before it answers an invitation
too far ahead for its window, and says so when that has moved. An older Core never calls it.
"""

import hashlib
import html
import json
import logging
import re
import time as clock
import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, Literal, TypeAlias, TypeGuard, cast
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import heinzel
from heinzel import (
    RESPONSES,
    Event,
    EventCancellation,
    EventChange,
    EventDraft,
    FreeBusy,
    HeinzelError,
    Participant,
    TimeSpan,
    Window,
    clean_text,
    free_busy_people,
)

from heinzel_google import _series
from heinzel_google._gws import GoogleSession, UnknownWriteError

CALENDARS = ("calendar", "calendarList", "list")
EVENTS = ("calendar", "events", "list")
TASKLISTS = ("tasks", "tasklists", "list")
TASKS = ("tasks", "tasks", "list")
TASKS_API = "Google Tasks"
GET = ("calendar", "events", "get")
INSERT = ("calendar", "events", "insert")
PATCH = ("calendar", "events", "patch")
DELETE = ("calendar", "events", "delete")
FREEBUSY = ("calendar", "freebusy", "query")
COLORS = ("calendar", "colors", "get")
CALENDAR_GET = ("calendar", "calendars", "get")
API = "Google Calendar"
_EVENT_ID = re.compile(r"^[A-Za-z0-9_-]{1,1024}$")
"""Google's event ids: base32hex, an occurrence's `_<time>Z` suffix; nothing that could name another path."""
_CALENDAR_ID = re.compile(r"[a-zA-Z0-9_.+@#=\-]{1,1024}")
_CALENDAR_TITLE_LIMIT = 256  # CalendarSource's display limit; the opaque ID has its own limit.
_READABLE = frozenset({"reader", "writer", "writerWithoutPrivateAccess", "owner"})
_ZOOM = re.compile(r"https://(?:[a-z0-9-]+\.)?zoom\.us/(?:j|my|w)/([0-9]{9,11})\b", re.IGNORECASE)
_MEET = re.compile(r"^[a-z]{3}-[a-z]{4}-[a-z]{3}$")
_EVENT_LINK = ("https://www.google.com/calendar/", "https://calendar.google.com/")
_CONFERENCE_HOSTS = frozenset({"meet.google.com", "zoom.us", "teams.microsoft.com", "teams.live.com"})
_CONFERENCE_DOMAINS = (".zoom.us", ".webex.com")
_HOST = re.compile(r"^[a-z0-9.-]+$")
MAX_TEXT = 100_000
"""Characters of a location or description searched for a Zoom link."""
MAX_LOCATION = 300
"""Characters of a location kept on an `Event`."""
MAX_PEOPLE = 49
"""People one free/busy question asks about besides the user: Google answers at most 50 calendars at once."""
_ANSWERS: dict[str, Literal["accepted", "declined", "tentative", "pending"]] = {
    "accepted": "accepted",
    "declined": "declined",
    "tentative": "tentative",
    "needsAction": "pending",
}
"""Google's `responseStatus` in the protocol's words; anything else is `pending`."""

MAX_DESCRIPTION = 2000
"""Characters of an invitation's notes kept on an `Event` (calendar contract 2)."""
MAX_ROOMS = 8
_PRIVATE = frozenset({"private", "confidential"})
"""Google's `visibility` values that mark an event private; its notes are never passed on."""
_BREAKS = re.compile(r"<\s*(?:br\s*/?|/p|/div|/ul|/ol|/h[1-6]|/tr)\s*>", re.IGNORECASE)
_BULLET = re.compile(r"<\s*li\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")
_MARKED = re.compile(r"<[a-zA-Z/][^>]*>|&(?:#\d+|\w+);")
"""What makes the notes of an event HTML and no plain text."""
_OPEN_DAY = "https://calendar.google.com/calendar/r"
"""The Google Calendar web app; `/r/day/Y/M/D` and `/r/week/Y/M/D` open that day or the week around it."""
_KINDS = {
    "outOfOffice": "out_of_office",
    "focusTime": "focus_time",
    "workingLocation": "working_location",
    "birthday": "birthday",
    "fromGmail": "from_gmail",
}
"""Google's `eventType` in the protocol's `kind`; anything else (`default`, a new type) is `default`."""
_PLACES = {"homeOffice": "home", "officeLocation": "office", "customLocation": "custom"}
"""Google's `workingLocationProperties.type` in the protocol's `WorkingLocation.type`."""
_GOOGLE_PLACES = {value: key for key, value in _PLACES.items()}
MAX_PLACE = 100
"""Characters of a working location's or a color's label kept (Core's `MAX_PLACE`)."""
_PRIVATE_ADDRESS = ("@gmail.com", "@googlemail.com")
"""How the main calendar of a private Google account ends; those have no working locations."""
_NO_PLACES = "not an enterprise account"
"""Google's refusal, whatever the address: "Organizer is not an enterprise account, or does not have ..."."""
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_COLOR_NAMES = {
    "1": "Lavender",
    "2": "Sage",
    "3": "Grape",
    "4": "Flamingo",
    "5": "Banana",
    "6": "Tangerine",
    "7": "Peacock",
    "8": "Graphite",
    "9": "Blueberry",
    "10": "Basil",
    "11": "Tomato",
}
"""The names Google Calendar shows for its eleven classic event colors; the `colors` endpoint gives only the hex."""
COLORS_TTL = 3600.0
"""Seconds the color definitions of one sign-in are kept."""
_TASK_LINK = ("https://tasks.google.com/",)
_TASK_KIND: dict[str, Any] = {"kind": "task"}
_LOG = logging.getLogger(__name__)

type Json = dict[str, Any]


def _kinds() -> bool:
    """Whether Core's `Event` has `kind` (Core 0.9.75 on); older Cores get neither kinds nor tasks."""
    return "kind" in Event.model_fields


def _knows(field: str) -> bool:
    """Whether the installed Core's `Event` has `field` (`working_location` and `color` from Core 0.9.77)."""
    return field in Event.model_fields


def _label(value: object) -> str | None:
    """A label as one line of at most `MAX_PLACE` characters; none when empty."""
    if not isinstance(value, str):
        return None
    return " ".join(clean_text(value).split())[:MAX_PLACE].strip() or None


def _working_location(item: Json) -> dict[str, Any] | None:
    """Core's `WorkingLocation` of a working-location event: home, an office (its label) or a named place.

    A custom place without a label takes the event's title; none when Google names no type it knows.
    """
    where = _object(item.get("workingLocationProperties"))
    kind = _PLACES.get(str(where.get("type") or ""))
    if kind is None:
        kind = next((value for key, value in _PLACES.items() if key in where), None)
    if kind is None:
        return None
    if kind == "home":
        return {"type": "home", "label": None}
    label = _label(_object(where.get(_GOOGLE_PLACES[kind])).get("label"))
    if kind == "custom":
        label = label or _label(item.get("summary"))
        if label is None:
            return None
    return {"type": kind, "label": label}


Place: TypeAlias = Any  # noqa: UP040 - a run-time name, rebound below
"""Core's `WorkingLocation` (0.9.77) where it exists, so the signature is the protocol's; anything before."""
if not TYPE_CHECKING:
    Place = getattr(heinzel, "WorkingLocation", Any)

type Colors = dict[str, tuple[str, str | None]]
"""Color definitions by key: `color:<colorId>` and `label:<eventLabelId>`, each as `#rrggbb` and its name."""


def _color(item: Json, colors: Colors) -> dict[str, Any]:
    """The event's `color` and `color_label`: its label's color first (it supersedes `colorId`), else its color."""
    for key in (f"label:{item.get('eventLabelId') or ''}", f"color:{item.get('colorId') or ''}"):
        if key.endswith(":") or key not in colors:
            continue
        hex_color, name = colors[key]
        return {"color": hex_color.lower(), "color_label": name}
    return {}


def _place(item: Json) -> str:
    """Where a working-location event says the user works: at home, an office's label or a custom label."""
    where = _object(item.get("workingLocationProperties"))
    if "homeOffice" in where:
        return "Home"
    for key in ("officeLocation", "customLocation"):
        label = _object(where.get(key)).get("label")
        if isinstance(label, str) and label.strip():
            return label
    return ""


def _object(value: object) -> Json:
    return cast("Json", value) if isinstance(value, dict) else {}


def _objects(value: object) -> list[Json]:
    if not isinstance(value, list):
        return []
    return [cast("Json", item) for item in cast("list[object]", value) if isinstance(item, dict)]


def _valid_calendar_id(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and value not in {".", ".."} and _CALENDAR_ID.fullmatch(value) is not None


def _bounds(window: Window) -> tuple[datetime, datetime]:
    if window.since > window.until:
        msg = f"The window starts ({window.since.isoformat()}) after it ends ({window.until.isoformat()})."
        raise HeinzelError(msg)
    return window.since.astimezone(UTC), window.until.astimezone(UTC)


def _zone(name: object) -> ZoneInfo | None:
    try:
        return ZoneInfo(str(name)) if isinstance(name, str) and name else None
    except (ZoneInfoNotFoundError, ValueError):
        return None


def _when(value: object, zone: ZoneInfo | None) -> tuple[datetime, bool] | None:
    """A start or end, and whether it is all-day: `dateTime`, or `date` as midnight in the calendar's zone (or UTC)."""
    point = _object(value)
    try:
        if isinstance(stamp := point.get("dateTime"), str):
            parsed = datetime.fromisoformat(stamp)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=_zone(point.get("timeZone")) or zone or UTC)
            return parsed, False
        if isinstance(day := point.get("date"), str):
            return datetime.combine(date.fromisoformat(day), time(), tzinfo=zone or UTC), True
    except ValueError:
        return None
    return None


def _person(value: Json) -> Participant:
    name = value.get("displayName")
    email = value.get("email")
    return Participant(
        name=" ".join(clean_text(str(name)).split()) if name and "@" not in str(name) else None,  # no address
        email=" ".join(clean_text(str(email)).split()) or None if email else None,
    )


def _invitee(value: Json) -> Participant:
    """A guest with the answer Google reports; a plain `Participant` on a core before calendar contract 2."""
    person = _person(value)
    invitee = getattr(heinzel, "Invitee", None)
    if invitee is None:
        return person
    answer = value.get("responseStatus")
    return cast(
        "Participant",
        invitee(
            name=person.name,
            email=person.email,
            response=_ANSWERS.get(str(answer)) if answer is not None else None,
            optional=value.get("optional") is True,
        ),
    )


def _rooms(item: Json) -> list[str]:
    """The rooms and other resources of the event by display name, those that declined left out."""
    names: list[str] = []
    for guest in _objects(item.get("attendees")):
        name = " ".join(clean_text(str(guest.get("displayName") or "")).split())
        if guest.get("resource") is True and name and guest.get("responseStatus") != "declined" and name not in names:
            names.append(name)
    return names[:MAX_ROOMS]


def _plain(text: object) -> str | None:
    """An invitation's notes as plain text: Google sends HTML; tags go, line breaks and list items stay."""
    if not isinstance(text, str):
        return None
    marked = _BULLET.sub("\n- ", _BREAKS.sub("\n", text.replace("\r\n", "\n")))
    lines = [" ".join(clean_text(line).split()) for line in html.unescape(_TAG.sub("", marked)).split("\n")]
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return body[:MAX_DESCRIPTION].rstrip() or None


def _with_end(raw: object, instead: str, now: str) -> str:
    """The notes as Google holds them, with `now` in the place of `instead` at their end and all before it untouched.

    Without `instead`, `now` goes on a line of its own below them; without `now`, that line goes again.

    Raises:
        HeinzelError: If they don't end with `instead`.
    """
    there = raw if isinstance(raw, str) else ""
    old = next((each for each in (instead, _as_html(instead)) if there.endswith(each)), None)
    if old is None:
        msg = (
            "Nothing was done: the notes of this event hold more than Heinzel can show, such as formatting or a link, "
            "or were changed since. Change them in Google Calendar itself."
        )
        raise HeinzelError(msg)
    before = there[: len(there) - len(old)]
    marked = _MARKED.search(before) is not None
    if not now:
        return before.removesuffix("<br>" if before.endswith("<br>") else "\n")
    between = "" if instead or not before else "<br>" if marked else "\n"
    return before + between + (_as_html(now) if marked else now)


def _as_html(text: str) -> str:
    return html.escape(text, quote=False).replace("\n", "<br>")


def _link(url: object) -> str | None:
    """A conferencing link without query or fragment (where passcodes live), or None.

    Anyone can put an event on a calendar, so only the conferencing services' own hosts count, over https, in one
    piece without whitespace or backslashes (which browsers read as a slash, so a host "evil.example", backslash,
    ".zoom.us" goes to evil.example); a host is letters, digits, dots and hyphens only. A malformed URL is no link.
    """
    if not isinstance(url, str):
        return None
    bare = url.split("#", 1)[0].split("?", 1)[0]
    if not bare.isprintable() or " " in bare or "\\" in bare:
        return None
    try:
        parts = urlsplit(bare)
        port = parts.port
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username or port or not _HOST.fullmatch(host):
        return None
    if host in _CONFERENCE_HOSTS or host.endswith(_CONFERENCE_DOMAINS):
        return bare
    return None


def _conference(item: Json) -> tuple[str | None, str | None]:
    """The conference id in the meeting tool's notation and the link to join, from the conferencing data first."""
    data = _object(item.get("conferenceData"))
    entries = _objects(data.get("entryPoints"))
    video: Json = next((e for e in entries if e.get("entryPointType") == "video"), cast("Json", {}))
    places = [str(video.get("uri") or ""), str(item.get("location") or "")[:MAX_TEXT]]
    places.append(str(item.get("description") or "")[:MAX_TEXT])
    for place in places:
        if found := _ZOOM.search(place):
            return found.group(1), f"https://zoom.us/j/{found.group(1)}"
    meet = data.get("conferenceId")
    if isinstance(meet, str) and _MEET.fullmatch(meet):
        return meet, _link(video.get("uri")) or _link(item.get("hangoutLink"))
    return None, _link(video.get("uri")) or _link(item.get("hangoutLink"))


def _event(item: Json, zone: ZoneInfo | None, colors: Colors | None = None) -> Event | None:
    """One occurrence; None if it has no id or no time at all. `colors` resolves its color, when the Core takes one."""
    event_id = item.get("id")
    if not isinstance(event_id, str) or not event_id:
        return None
    start = _when(item.get("start"), zone) or _when(item.get("originalStartTime"), zone)
    if start is None:
        return None
    end = _when(item.get("end"), zone)
    # A cancelled occurrence may carry only its original start: it then lasts no time at all.
    finish = end[0] if end is not None else start[0]
    attendees = [_invitee(a) for a in _objects(item.get("attendees")) if a.get("resource") is not True]
    organizer = _object(item.get("organizer"))
    conference_id, conference_url = _conference(item)
    link = item.get("htmlLink")
    you = next((a for a in _objects(item.get("attendees")) if a.get("self") is True), None)
    kind = _KINDS.get(str(item.get("eventType") or "default"), "default")
    place = str(item.get("location") or "") or (_place(item) if kind == "working_location" else "")
    location = " ".join(clean_text(place).split())[:MAX_LOCATION]
    extra: dict[str, Any] = {"kind": kind} if _kinds() else {}
    if kind == "working_location" and _knows("working_location"):
        extra["working_location"] = _working_location(item)
    if colors and _knows("color"):
        extra |= _color(item, colors)
    if _knows("timezone") and not start[1]:
        # Its own zone decides whether 00:00 to 00:00 is a whole day: the event's, else the calendar's.
        own = _zone(_object(item.get("start")).get("timeZone")) or zone
        extra["timezone"] = None if own is None else own.key
    if _knows("free"):
        extra["free"] = item.get("transparency") == "transparent"
    extra |= _identity(item, zone)
    return Event(
        **_contract_two(item),
        id=clean_text(event_id),
        title=" ".join(clean_text(str(item.get("summary") or "(no title)")).split()),
        start=start[0],
        end=max(finish, start[0]),
        all_day=start[1],
        organizer=_person(organizer) if organizer else None,
        attendees=attendees,
        status=clean_text(str(item.get("status") or "confirmed")),
        conference_id=conference_id,
        conference_url=conference_url,
        url=link
        if isinstance(link, str) and link.startswith(_EVENT_LINK) and link.isprintable() and " " not in link
        else None,
        location=location or None,
        response=_ANSWERS.get(str(you.get("responseStatus")), "pending") if you is not None else None,
        organized_by_user=organizer.get("self") is True,
        **extra,
    )


def _identity(item: Json, zone: ZoneInfo | None) -> dict[str, Any]:
    """What names the event in every calendar that holds it, for a Core that shows it once (Core 0.9.79 on).

    `iCalUID` is the same in each copy; an occurrence of a recurring event adds its `originalStartTime`.
    """
    fields: dict[str, Any] = {}
    uid = item.get("iCalUID")
    if _knows("ical_uid") and isinstance(uid, str) and uid:
        fields["ical_uid"] = uid
    original = _when(item.get("originalStartTime"), zone)
    if _knows("original_start") and original is not None:
        fields["original_start"] = original[0]
    series = item.get("recurringEventId")
    if _knows("series") and isinstance(series, str) and _EVENT_ID.fullmatch(series):
        fields["series"] = series
    return fields


def _task(item: Json, zone: ZoneInfo | None) -> Event | None:
    """One open task with a due date, as an all-day event of kind `task` on that date; None otherwise.

    Google keeps only the date of a task's due time (as midnight UTC), so the date is the day in the calendar's zone.
    """
    task_id = item.get("id")
    due = item.get("due")
    if not isinstance(task_id, str) or not task_id or not isinstance(due, str) or item.get("status") == "completed":
        return None
    if item.get("deleted") is True or item.get("hidden") is True:
        return None
    try:
        day = datetime.fromisoformat(due).date()
    except ValueError:
        return None
    start = datetime.combine(day, time(), tzinfo=zone or UTC)
    link = item.get("webViewLink")
    return Event(
        id=f"task:{clean_text(task_id)}",  # no Calendar event id: writes refuse it
        title=" ".join(clean_text(str(item.get("title") or "(no title)")).split()),
        start=start,
        end=start + timedelta(days=1),
        all_day=True,
        url=link
        if isinstance(link, str) and link.startswith(_TASK_LINK) and link.isprintable() and " " not in link
        else None,
        organized_by_user=True,
        **_TASK_KIND,  # only asked for when Core's Event has `kind`
    )


def _ymd(day: date) -> str:
    return f"{day.year}/{day.month}/{day.day}"


def _contract_two(item: Json) -> dict[str, Any]:
    """The optional fields of calendar contract 2, only those the installed core's `Event` knows.

    A private or confidential event passes no notes and says so in `withheld`.
    """
    known = heinzel.Event.model_fields
    private = item.get("visibility") in _PRIVATE
    fields: dict[str, Any] = {}
    if "rooms" in known:
        fields["rooms"] = _rooms(item)
    if "description" in known and not private:
        fields["description"] = _plain(item.get("description"))
    if "private" in known:
        fields["private"] = private
    if "withheld" in known and private:
        fields["withheld"] = ["description"]
    return fields


class GoogleCalendar:
    """Reads the signed-in user's Google calendars and writes to their primary calendar."""

    def __init__(self, session: GoogleSession) -> None:
        """Read and write the account of `session`."""
        self._session = session
        self._tasks_logged = False
        self._colors_logged = False
        self._colors: dict[str, tuple[float, Colors]] = {}  # by "palette" or "labels:<calendar>", for `_account`
        self._account = 0  # the sign-in the cached colors belong to
        self._placeless: int | None = None  # the sign-in whose account can't have working locations

    def events(self, window: Window) -> list[Event]:
        """The user's events that overlap `window`, recurrences expanded, cancelled ones included, by start.

        Raises:
            HeinzelError: If the window is malformed, the sign-in is missing, Google fails, or the window holds more
                than the adapter reads at once (narrow it).
        """
        return self.events_for("primary", window)

    def web(self, days: list[date]) -> Any:  # noqa: ANN401 - `CalendarWeb` exists from core 0.9.73
        """The web app's day views for `days` and the week view of the first one; none on a core before contract 2."""
        made = getattr(heinzel, "CalendarWeb", None)
        if made is None or not days:
            return None
        return made(
            label=API,
            week=f"{_OPEN_DAY}/week/{_ymd(days[0])}",
            days={day: f"{_OPEN_DAY}/day/{_ymd(day)}" for day in days},
        )

    def calendars(self) -> list[heinzel.CalendarSource]:
        """List calendars for which Google allows reading events.

        Raises:
            HeinzelError: Google could not list the calendars.
        """
        params = {
            "minAccessRole": "reader",
            "showHidden": True,
            "fields": "nextPageToken,items(id,summary,summaryOverride,primary,accessRole,deleted,timeZone)",
        }
        calendars: dict[str, heinzel.CalendarSource] = {}
        for items, _ in self._session.pages(API, CALENDARS, params, "your calendar list", "items"):
            for raw in items:
                item = _object(raw)
                identifier = item.get("id")
                if not _valid_calendar_id(identifier):
                    continue
                role = item.get("accessRole")
                if item.get("deleted") is True or not isinstance(role, str) or role not in _READABLE:
                    continue
                if item.get("primary") is True and identifier.lower().endswith(_PRIVATE_ADDRESS):
                    self._placeless = self._session.signed_in_at()
                name = item.get("summaryOverride") or item.get("summary")
                title = clean_text(name).strip() if isinstance(name, str) else ""
                extra: dict[str, Any] = {}
                if "writable" in heinzel.CalendarSource.model_fields:
                    extra["writable"] = role in {"writer", "owner"}
                    zone = _zone(item.get("timeZone"))
                    extra["timezone"] = zone.key if zone else None
                calendars.setdefault(
                    identifier,
                    heinzel.CalendarSource(
                        id=identifier,
                        title=(title or identifier)[:_CALENDAR_TITLE_LIMIT],
                        primary=item.get("primary") is True,
                        **extra,
                    ),
                )
        return sorted(
            calendars.values(), key=lambda calendar: (not calendar.primary, calendar.title.casefold(), calendar.id)
        )

    def private_calendar(self, calendar: str) -> bool:
        """Whether Google lists a single access rule, naming the owner of the primary calendar.

        A missing scope, missing page or unreadable rule leaves the sharing unverified.

        Raises:
            HeinzelError: If the calendar id is malformed or Google refuses the read.
        """
        self._check_calendar(calendar)
        owner = False
        params = {"calendarId": calendar, "fields": "nextPageToken,items(role,scope)", "showDeleted": False}
        for rules, page in self._session.pages(API, ("calendar", "acl", "list"), params, "calendar sharing", "items"):
            if not isinstance(page.get("items"), list) or len(rules) != len(page["items"]):
                return False
            for rule in rules:
                scope = _object(rule.get("scope"))
                if rule.get("role") != "owner" or scope.get("type") != "user" or scope.get("value") != calendar:
                    return False
                owner = True
        return owner

    def has_working_locations(self) -> bool:
        """Whether this account can have working locations: not a private one, and not one Google refused one for.

        Known from the calendar list and from Google's last refusal, for the present sign-in; asks Google nothing.
        """
        return self._placeless is None or self._placeless != self._session.signed_in_at()

    def events_for(self, calendar: str, window: Window) -> list[Event]:
        """Read events from the specified Google calendar using the normal bounded event reader.

        Raises:
            HeinzelError: The ID or window is malformed, or Google refuses the calendar read.
        """
        if not _valid_calendar_id(calendar):
            msg = "That Google calendar has an invalid identifier."
            raise HeinzelError(msg)
        since, until = _bounds(window)
        if since == until:
            return []
        params: dict[str, object] = {
            "calendarId": calendar,
            "timeMin": since.isoformat().replace("+00:00", "Z"),
            "timeMax": until.isoformat().replace("+00:00", "Z"),
            "singleEvents": True,
            "showDeleted": True,
            "maxResults": 250,
        }
        found: dict[str, Event] = {}  # by id: an edit between two pages may shift an occurrence
        pages = self._session.pages("Google Calendar", EVENTS, params, "the calendar in that window", "items")
        zone: ZoneInfo | None = None
        read: list[Json] = []
        for items, page in pages:
            zone = _zone(page.get("timeZone")) or zone  # the calendar's zone, for all-day events
            read += items
        colors = self._colors_for(calendar, read)
        for item in read:
            event = _event(item, zone, colors)
            if event is not None and event.start < until and (event.end > since or event.start >= since):
                found.setdefault(event.id, event)
        if _kinds() and calendar == "primary":  # tasks belong to the user, not to each calendar
            for event in self._tasks(since, until, zone):
                if event.start < until and event.end > since:
                    found.setdefault(event.id, event)
        return sorted(found.values(), key=lambda e: (e.start, e.end, e.id))

    def event(self, event: str) -> Event | None:
        """Read one entry of the primary calendar."""
        return self.event_for(event)

    def event_for(self, event: str, *, calendar: str = "primary") -> Event | None:
        """`event` as the selected calendar has it now, in one request; None when nothing of it is left.

        A cancelled one comes with that status, as in `events`; a series' own id is None, since it is no occurrence.

        Raises:
            HeinzelError: If the id is malformed, the sign-in is missing, or Google fails or knows no such event.
        """
        item = self._item(event, calendar)
        return None if item.get("recurrence") else _event(item, None)

    def _colors_for(self, calendar: str, items: list[Json]) -> Colors:
        """The color definitions `items` use, read once an hour per sign-in; none on a Core without `color`.

        A read that fails leaves the events uncolored (logged once), so colors never break the calendar.
        """
        wanted = [
            key
            for key, field in (("palette", "colorId"), (f"labels:{calendar}", "eventLabelId"))
            if any(item.get(field) for item in items)
        ]
        if not wanted or not _knows("color"):
            return {}
        account = self._session.signed_in_at()
        if account != self._account:
            self._colors, self._account = {}, account
        found: Colors = {}
        for key in wanted:
            held = self._colors.get(key)
            if held is None or clock.monotonic() - held[0] > COLORS_TTL:
                held = (clock.monotonic(), self._read_colors(key))
                self._colors[key] = held
            found |= held[1]
        return found

    def _read_colors(self, key: str) -> Colors:
        """Google's classic event colors (`palette`), or one calendar's event labels (`labels:<calendar>`)."""
        try:
            if key == "palette":
                answer, _ = self._session.get(API, COLORS, {}, "your calendar colors")
                palette: Colors = {}
                for color_id, raw in _object(answer.get("event")).items():
                    background = str(_object(raw).get("background"))
                    if _HEX.fullmatch(background):
                        palette[f"color:{color_id}"] = (background, _COLOR_NAMES.get(color_id))
                return palette
            calendar = key.removeprefix("labels:")
            answer, _ = self._session.get(API, CALENDAR_GET, {"calendarId": calendar}, "your event labels")
            labels = _objects(_object(answer.get("labelProperties")).get("eventLabels"))
            return {
                f"label:{label.get('id')}": (str(label.get("backgroundColor")), _label(label.get("name")))
                for label in labels
                if label.get("id") and _HEX.fullmatch(str(label.get("backgroundColor")))
            }
        except (HeinzelError, OSError, ValueError) as exc:  # colors never break the calendar
            if not self._colors_logged:
                self._colors_logged = True
                _LOG.info("Google Calendar colors are not shown: %s", exc)
            return {}

    def _tasks(self, since: datetime, until: datetime, zone: ZoneInfo | None) -> list[Event]:
        """Open Google Tasks due within the window, from every task list; none if the sign-in can't read tasks.

        The plugin's sign-in doesn't ask for Tasks' scope; one that has it (or a later one that adds it) shows tasks.
        Any refusal skips them, logged once per adapter, so tasks never break the calendar.
        """
        # Due dates are midnight UTC: start the question at the first day's midnight, a day early for zones east.
        params: dict[str, object] = {
            "dueMin": _stamp(datetime.combine(since.date() - timedelta(days=1), time(), tzinfo=UTC)),
            "dueMax": _stamp(until + timedelta(days=1)),
            "showCompleted": False,
            "showDeleted": False,
            "showHidden": False,
            "maxResults": 100,
        }
        found: list[Event] = []
        try:
            for lists, _ in self._session.pages(TASKS_API, TASKLISTS, {"maxResults": 100}, "your task lists", "items"):
                for tasklist in lists:
                    list_id = tasklist.get("id")
                    if not isinstance(list_id, str) or not list_id:
                        continue
                    asked = {**params, "tasklist": list_id}
                    for items, _ in self._session.pages(TASKS_API, TASKS, asked, "your tasks in that window", "items"):
                        found += [t for item in items if (t := _task(item, zone)) is not None]
        except (HeinzelError, OSError, ValueError) as exc:  # tasks never break the calendar
            if not self._tasks_logged:
                self._tasks_logged = True
                _LOG.info("Google Tasks are not shown in the calendar: %s", exc)
            return []
        return found

    def free_busy(self, people: str, window: Window) -> list[FreeBusy]:
        """When the user and `people` (comma-separated addresses) are busy within `window`; the user first.

        Raises:
            HeinzelError: If an address or the window is malformed, the sign-in fails, or Google refuses.
        """
        since, until = _bounds(window)
        try:
            asked = free_busy_people(people)
        except ValueError as exc:
            msg = f"Ask about people by address, comma-separated, e.g. ada@example.com,bo@example.com: {exc}."
            raise HeinzelError(msg) from None
        if len(asked) > MAX_PEOPLE:
            msg = f"Ask about at most {MAX_PEOPLE} people at once; Google answers 50 calendars, yours included."
            raise HeinzelError(msg)
        if since == until:
            return [FreeBusy(who=Participant()), *(FreeBusy(who=Participant(email=a)) for a in asked)]
        body: dict[str, object] = {
            "timeMin": _stamp(since),
            "timeMax": _stamp(until),
            "items": [{"id": "primary"}, *({"id": a} for a in asked)],
        }
        answer, _ = self._session.get(API, FREEBUSY, {}, "free and busy times", body=body)
        calendars = _object(answer.get("calendars"))
        found = [_busy(Participant(), _object(calendars.get("primary")), since, until)]
        found += [_busy(Participant(email=a), _object(calendars.get(a)), since, until) for a in asked]
        return found

    def create_event(self, event: EventDraft, *, repeat: str | None = None) -> Event:
        """Put an entry or a series into the primary calendar."""
        return self.create_event_for(event, repeat=repeat)

    def create_event_for(self, event: EventDraft, *, repeat: str | None = None, calendar: str = "primary") -> Event:
        """Put `event` in the selected calendar, the user organizing it, inviting its attendees if it says so.

        With `repeat`, one RFC 5545 rule, it is a series, and its first occurrence comes back.

        Raises:
            HeinzelError: If the sign-in lacks the write scope (the message names the sign-in), or Google refuses.
        """
        self._check_calendar(calendar)
        # Core supplies one operation id per deliberate creation. Older clients get stable replay semantics.
        operation = getattr(event, "request_key", "") or event.model_dump(mode="json")
        encoded = json.dumps([calendar, repeat, operation], sort_keys=True, separators=(",", ":")).encode()
        event_id = hashlib.sha256(encoded).hexdigest()
        body: dict[str, object] = {
            "id": event_id,
            "summary": event.title,
            **_times(event.start, event.end, all_day=event.all_day),
        }
        if calendar != "primary" and not event.attendees:
            body["visibility"] = "private"
        if event.attendees:
            body["attendees"] = [{"email": a} for a in event.attendees]
        if event.location:
            body["location"] = event.location
        if event.description:
            body["description"] = event.description
        params: dict[str, object] = {"calendarId": calendar, "sendUpdates": "all" if event.notify else "none"}
        if event.conference:
            params["conferenceDataVersion"] = 1
            body["conferenceData"] = {
                "createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}
            }
        if repeat:
            body |= {"recurrence": _series.rule(repeat), **_series.with_zone(_part(body), event.start)}
            if body.get("visibility") == "private" and not event.notify and not event.conference:
                body["extendedProperties"] = {"private": {"hzCreation": uuid.uuid4().hex}}
        made = self._insert(params, body, event.title)
        if "extendedProperties" in body:
            return self._private_series(calendar, event_id, made, body)
        if not repeat:
            return self._written(made)
        return self._written(_series.first_from(self._session, str(made.get("id") or body["id"]), calendar=calendar))

    def _insert(self, params: Json, body: Json, title: str) -> Json:
        try:
            return self._session.write(API, INSERT, params, body, f"the new event {title!r}")
        except UnknownWriteError:
            if "extendedProperties" not in body:
                raise
            return {}
        except HeinzelError as exc:
            if not any(marker in str(exc).casefold() for marker in ("already exists", "duplicate", "409")):
                raise
            msg = "This calendar entry may have happened already. Check the calendar before trying again."
            raise HeinzelError(msg) from exc

    def _private_series(self, calendar: str, event_id: str, made: Json, body: Json) -> Event:
        """Get the first occurrence of this insert, even if Google lost one answer.

        Raises:
            HeinzelError: If refused, or if the original series cannot be confirmed.
        """
        msg = "The write may have happened. Check the calendar before trying again."
        try:
            if made.get("id", event_id) == event_id and "extendedProperties" not in made:
                made = self._item(event_id, calendar)
        except HeinzelError as exc:
            raise HeinzelError(msg) from exc
        if made.get("id") != event_id or not _series.matches_creation(made, body):
            raise HeinzelError(msg)
        try:
            first = _series.first_from(self._session, event_id, calendar=calendar)
        except HeinzelError:
            first = _series.first_from(self._session, event_id, calendar=calendar)
        if (
            first.get("recurringEventId") != event_id
            or not _EVENT_ID.fullmatch(str(first.get("id", "")))
            or not _series.matches_creation(first, body, occurrence=True)
        ):
            raise HeinzelError(msg)
        return self._written(first)

    def update_event(
        self,
        event: str,
        change: EventChange,
        *,
        series: bool = False,
        all_day: bool | None = None,
        notes_end: str | None = None,
    ) -> Event:
        """Change one entry or its series in the primary calendar."""
        return self.update_event_for(event, change, series=series, all_day=all_day, notes_end=notes_end)

    def update_event_for(  # noqa: PLR0913 - calendar contract keywords
        self,
        event: str,
        change: EventChange,
        *,
        series: bool = False,
        all_day: bool | None = None,
        notes_end: str | None = None,
        calendar: str = "primary",
    ) -> Event:
        """Change `event` as `change` says, if the user organizes it or its guests may change it.

        `series` changes every occurrence of its series; `all_day` turns times into whole days or back. With
        `notes_end` the new notes take only the place of these words at the end of the old ones: what stands before
        them, formatting and all that an `Event` does not show, stays.

        A new start without an end keeps the event's length; new attendees keep the answers of those who stay, and
        rooms stay booked.

        Raises:
            HeinzelError: If the id is malformed, the event is not the user's to change, the times don't fit, the
                sign-in lacks the write scope, or Google refuses.
        """
        item = self._item(event, calendar)
        current = self._current(item, event)
        if not (current.organized_by_user or item.get("guestsCanModify") is True):
            msg = f"You don't organize {current.title!r}: ask its organizer to change it, or answer it instead."
            raise HeinzelError(msg)
        whole = item.get("recurringEventId") if series else None
        held = self._item(whole, calendar) if isinstance(whole, str) else item
        body: dict[str, object] = {}
        if change.title is not None:
            body["summary"] = change.title
        if change.location is not None:
            body["location"] = change.location
        if change.description is not None:
            keep = notes_end is not None
            body["description"] = (
                _with_end(held.get("description"), notes_end or "", change.description) if keep else change.description
            )
        if change.start is not None or change.end is not None:
            start = change.start or current.start
            end = change.end or (start + (current.end - current.start) if change.start is not None else current.end)
            if end <= start:
                msg = f"{current.title!r} would end ({end.isoformat()}) before it starts ({start.isoformat()})."
                raise HeinzelError(msg)
            body |= _times(start, end, all_day=current.all_day if all_day is None else all_day)
            if all_day is not None and all_day != current.all_day:  # a patch keeps what it does not name
                gone = {"dateTime": None, "timeZone": None} if all_day else {"date": None}
                body |= {key: {**gone, **_object(body[key])} for key in ("start", "end")}
        if change.attendees is not None:
            body["attendees"] = _attendees(_objects(item.get("attendees")), change.attendees)
        if isinstance(whole, str):
            _series.check_guests(item, held)
            _series.stands_like(item, held, body)
            return self._change_series(whole, held, item, change, body, all_day=all_day, calendar=calendar)
        params = {"calendarId": calendar, "eventId": event, "sendUpdates": "all" if change.notify else "none"}
        return self._written(self._session.write(API, PATCH, params, body, f"event {current.title!r}"))

    def _change_series(  # noqa: PLR0913 - the series, its occurrence, and what of it is new
        self,
        series: str,
        held: Json,
        item: Json,
        change: EventChange,
        body: dict[str, object],
        *,
        all_day: bool | None,
        calendar: str,
    ) -> Event:
        """Change a whole series as one of its occurrences was to change, and return that occurrence as it is then.

        It moves from where the series had put that occurrence: one that was moved by itself says nothing of the rest.

        Raises:
            HeinzelError: If it would become one of whole days or lose its rule, or Google refuses.
        """
        current = self._current(item, str(item.get("id")))
        if all_day is not None and all_day != current.all_day:
            msg = "A series stays one of times or one of whole days; cancel it and put it in anew."
            raise HeinzelError(msg)
        since = current.start
        if "start" in body or "end" in body:
            since = change.start or current.start
            end = change.end or since + (current.end - current.start)
            put = _when(item.get("originalStartTime"), None)
            by = _series.shift(held, put[0] if put is not None else current.start, since)
            longer = (end - since) - (current.end - current.start)
            body |= _series.moved(held, by, longer)
        params = {"calendarId": calendar, "eventId": series, "sendUpdates": "all" if change.notify else "none"}
        self._session.write(API, PATCH, params, body, f"the series {current.title!r}")
        return self._written(_series.first_from(self._session, series, since, calendar=calendar))

    def cancel_event(self, event: str, notify: bool, *, series: bool = False) -> EventCancellation:
        """Cancel an entry or its series in the primary calendar."""
        return self.cancel_event_for(event, notify, series=series)

    def cancel_event_for(
        self, event: str, notify: bool, *, series: bool = False, calendar: str = "primary"
    ) -> EventCancellation:
        """Cancel `event` for everyone, if the user organizes it; tell the attendees if `notify`.

        `series` cancels every occurrence of its series; the id that comes back names the series then.

        Raises:
            HeinzelError: If the id is malformed, the user doesn't organize the event (answer it with `declined`
                instead), the sign-in lacks the write scope, or Google refuses.
        """
        item = self._item(event, calendar)
        current = self._current(item, event)
        if not current.organized_by_user:
            msg = f"You don't organize {current.title!r}, so you can't cancel it for everyone: decline it instead."
            raise HeinzelError(msg)
        whole = item.get("recurringEventId") if series else None
        if isinstance(whole, str):
            _series.check_guests(item, self._item(whole, calendar))
        gone = whole if isinstance(whole, str) else event
        params = {"calendarId": calendar, "eventId": gone, "sendUpdates": "all" if notify else "none"}
        self._session.write(API, DELETE, params, None, f"event {current.title!r}")
        return EventCancellation(id=gone, notified=notify)

    def restore_event(self, event: str) -> Event:
        """Restore an entry of the primary calendar."""
        return self.restore_event_for(event)

    def restore_event_for(self, event: str, *, calendar: str = "primary") -> Event:
        """Bring back an event or a series that was cancelled, as it was; nobody is told.

        Google keeps a cancelled event for some time, and `confirmed` makes it one of the calendar again.

        Raises:
            HeinzelError: If the id is malformed, it is somebody else's, it is not cancelled or Google has dropped it,
                the sign-in lacks the write scope, or Google refuses.
        """
        item = self._item(event, calendar)
        if _object(item.get("organizer")).get("self") is not True:
            msg = "Only its organizer may restore a cancelled event."
            raise HeinzelError(msg)
        if item.get("status") != "cancelled":
            msg = "This event is not cancelled, so there is nothing to bring back."
            raise HeinzelError(msg)
        params = {"calendarId": calendar, "eventId": event, "sendUpdates": "none"}
        back = self._session.write(API, PATCH, params, {"status": "confirmed"}, "the cancelled event")
        return self._written(
            _series.first_from(self._session, event, calendar=calendar) if back.get("recurrence") else back
        )

    def respond(self, event: str, response: str) -> Event:
        """Answer the invitation to `event` with `response` (`accepted`, `declined`, `tentative`); its organizer hears.

        Raises:
            HeinzelError: If the id or answer is malformed, the user is not invited, the sign-in lacks the write scope,
                or Google refuses.
        """
        if response not in RESPONSES:
            msg = f"Answer with one of {', '.join(RESPONSES)}, not {clean_text(response)[:40]!r}."
            raise HeinzelError(msg)
        item = self._item(event)
        current = self._current(item, event)
        attendees = _objects(item.get("attendees"))
        if not any(a.get("self") is True for a in attendees):
            msg = f"You are not among the guests of {current.title!r}, so there is no invitation to answer."
            raise HeinzelError(msg)
        if item.get("attendeesOmitted") is True:  # the list is only yours: sending it back would drop the others
            attendees = [a for a in attendees if a.get("self") is True]
        body = {"attendees": [{**a, "responseStatus": response} if a.get("self") is True else a for a in attendees]}
        params = {"calendarId": "primary", "eventId": event, "sendUpdates": "all"}
        return self._written(self._session.write(API, PATCH, params, body, f"event {current.title!r}"))

    def set_working_location(self, day: date, location: Place) -> Event:
        """Make `location` (home, an office or a named place) the working location of the whole of `day`.

        The day's all-day working-location entry in the primary calendar is changed, or one is added when there is
        none; part-day entries stay as they are.

        Raises:
            HeinzelError: If the place is malformed, the account can't have one, the sign-in lacks the write scope, or
                Google refuses.
        """
        kind = getattr(location, "type", None)
        label = _label(getattr(location, "label", None)) if kind != "home" else None
        if kind not in _GOOGLE_PLACES or (kind == "custom" and label is None):
            msg = "Say where you work: home, an office, or a place you name."
            raise HeinzelError(msg)
        google = _GOOGLE_PLACES[kind]
        place = {} if kind == "home" else ({"label": label} if label else {})
        summary = label or ("Home" if kind == "home" else "Office")
        current = self._day_location(day)
        if current is not None:
            others = {key: None for key in _PLACES if key != google}  # patch: clear the place it had
            body: dict[str, object] = {
                "summary": summary,
                "workingLocationProperties": {"type": google, google: place, **others},
            }
            params = {"calendarId": "primary", "eventId": current}
            return self._written(self._write_place(PATCH, params, body, day))
        body = {
            "id": uuid.uuid4().hex,  # a retried insert is refused as a duplicate, never doubled
            "eventType": "workingLocation",
            "summary": summary,
            "visibility": "public",
            "transparency": "transparent",
            "start": {"date": day.isoformat()},
            "end": {"date": (day + timedelta(days=1)).isoformat()},
            "workingLocationProperties": {"type": google, google: place},
        }
        return self._written(self._write_place(INSERT, {"calendarId": "primary"}, body, day))

    def _write_place(
        self, command: tuple[str, ...], params: Mapping[str, object], body: dict[str, object], day: date
    ) -> Json:
        """Write a working location, remembering an account that can't have one.

        Raises:
            HeinzelError: In plain words if the account can't have one; else as the session's `write` does.
        """
        try:
            return self._session.write(API, command, params, body, f"your working location on {day}")
        except HeinzelError as exc:
            if _NO_PLACES not in str(exc):
                raise
        self._placeless = self._session.signed_in_at()
        msg = (
            "Google has no working locations for this account: they are for work and school accounts whose "
            "administrator has them switched on. Nothing was changed."
        )
        raise HeinzelError(msg)

    def _day_location(self, day: date) -> str | None:
        """The id of `day`'s all-day working-location entry (an occurrence of a weekly one too); none without one."""
        params: dict[str, object] = {
            "calendarId": "primary",
            "eventTypes": "workingLocation",
            "timeMin": _stamp(datetime.combine(day - timedelta(days=1), time(), tzinfo=UTC)),
            "timeMax": _stamp(datetime.combine(day + timedelta(days=2), time(), tzinfo=UTC)),
            "singleEvents": True,
            "maxResults": 50,
        }
        for items, _ in self._session.pages(API, EVENTS, params, f"your working location on {day}", "items"):
            for item in items:
                event_id = item.get("id")
                if (
                    item.get("eventType") == "workingLocation"
                    and item.get("status") != "cancelled"
                    and _object(item.get("start")).get("date") == day.isoformat()
                    and isinstance(event_id, str)
                    and _EVENT_ID.fullmatch(event_id)
                ):
                    return event_id
        return None

    @staticmethod
    def _check_calendar(calendar: str) -> None:
        """Check the exact source id before it reaches Google.

        Raises:
            HeinzelError: If the calendar identifier is malformed.
        """
        if not _valid_calendar_id(calendar):
            msg = "That Google calendar has an invalid identifier."
            raise HeinzelError(msg)

    def _item(self, event: str, calendar: str = "primary") -> Json:
        self._check_calendar(calendar)
        if not _EVENT_ID.fullmatch(event):
            msg = f"{clean_text(event)[:100]!r} is not a Google Calendar event id; `hz calendar` lists them."
            raise HeinzelError(msg)
        return self._session.get(API, GET, {"calendarId": calendar, "eventId": event}, f"event {event}")[0]

    @staticmethod
    def _current(item: Json, event: str) -> Event:
        found = _event(item, None)
        if found is None or found.status == "cancelled":
            msg = f"Google Calendar has no event {event} any more; `hz calendar` lists the current ones."
            raise HeinzelError(msg)
        if item.get("recurrence"):  # a series' own id: a write would change every occurrence, for everyone
            msg = f"{event} is a recurring series, not one occurrence; `hz calendar` lists each occurrence's id."
            raise HeinzelError(msg)
        return found

    @staticmethod
    def _written(item: Json) -> Event:
        found = _event(item, None)
        if found is None:
            msg = "The change may have happened. Google's answer lacks the event's id or time. Check the calendar."
            raise HeinzelError(msg)
        return found


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _times(start: datetime, end: datetime, *, all_day: bool) -> dict[str, object]:
    """Google's `start` and `end`: dates for an all-day event (in the times' own zone), else instants."""
    if all_day:
        last = end.date() if end.timetz() == time(tzinfo=end.tzinfo) else end.date() + timedelta(days=1)
        return {"start": {"date": start.date().isoformat()}, "end": {"date": max(last, start.date()).isoformat()}}
    return {"start": {"dateTime": start.isoformat()}, "end": {"dateTime": end.isoformat()}}


def _part(body: Mapping[str, object]) -> dict[str, object]:
    return {key: body[key] for key in ("start", "end")}


def _attendees(current: list[Json], wanted: list[str]) -> list[Json]:
    """The attendee entries for `wanted`: those who stay keep their entry and answer; rooms and the user stay."""
    by_email = {str(a.get("email") or "").lower(): a for a in current}
    kept = [a for a in current if a.get("resource") is True or a.get("self") is True]
    return kept + [by_email.get(email, {"email": email}) for email in wanted if by_email.get(email) not in kept]


def _busy(who: Participant, calendar: Json, since: datetime, until: datetime) -> FreeBusy:
    """One calendar's busy spans within `[since, until)`; unknown when Google reports an error or nothing for it."""
    if not calendar or _objects(calendar.get("errors")):
        return FreeBusy(who=who, known=False)
    spans: list[TimeSpan] = []
    for entry in _objects(calendar.get("busy")):
        try:
            start = datetime.fromisoformat(str(entry.get("start"))).astimezone(UTC)
            end = datetime.fromisoformat(str(entry.get("end"))).astimezone(UTC)
        except ValueError:
            continue
        start, end = max(start, since), min(end, until)
        if start < end:
            spans.append(TimeSpan(start=start, end=end))
    return FreeBusy(who=who, busy=sorted(spans, key=lambda span: span.start))


EVENT_ID_PATTERN = _EVENT_ID
