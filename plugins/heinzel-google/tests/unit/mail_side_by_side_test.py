"""Mails are read a few at a time: the same answers, limits and errors as one after the other, only sooner."""

import json
import threading
import time
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta

import pytest
from heinzel import HeinzelError, Window

from heinzel_google import Gmail, GoogleSession, GoogleSettings, Process, _mail
from heinzel_google._gws import GwsSignInError

pytestmark = pytest.mark.unit

LIST = ("gmail", "users", "messages", "list")
GET = ("gmail", "users", "messages", "get")
LABELS = ("gmail", "users", "labels", "list")
MONDAY = datetime(2026, 10, 19, tzinfo=UTC)
WEEK = Window(since=MONDAY, until=MONDAY + timedelta(days=7))
RUN = ContextVar("run", default="nobody")


def mail(message_id: str, minute: int = 0, **payload: object) -> dict[str, object]:
    came = MONDAY + timedelta(minutes=minute)
    headers = [{"name": "From", "value": "Zoe <zoe@example.com>"}, {"name": "Subject", "value": message_id}]
    return {
        "id": message_id,
        "labelIds": ["INBOX"],
        "internalDate": str(int(came.timestamp() * 1000)),
        "payload": {"mimeType": "text/plain", "headers": headers, "body": {"data": "SGVsbG8"}, **payload},
    }


def refused(code: int) -> Process:
    return Process(1, json.dumps({"error": {"code": code, "message": f"no {code}"}}).encode())


@pytest.fixture
def mailbox(fake_gws, gws_path, monkeypatch):
    """A mailbox of `size` mails; what each read does first is `mailbox.before[id]`, and how many ran at once."""

    class Mailbox:
        before: dict[str, object] = {}  # noqa: RUF012 - one per test
        going = 0
        most = 0
        threads: set[int] = set()  # noqa: RUF012 - one per test
        runs: list[str] = []  # noqa: RUF012 - one per test
        gws = fake_gws

        def fill(self, size: int) -> None:
            fake_gws.json(LABELS, {"labels": [{"id": "INBOX", "name": "INBOX"}]})
            fake_gws.json(LIST, {"messages": [{"id": f"m{i}"} for i in range(size)]})
            for i in range(size):
                fake_gws.json(GET, mail(f"m{i}", minute=i), item=f"m{i}")

        @property
        def read(self) -> list[str]:
            return [r.params["id"] for r in fake_gws.runs if r.command == GET]

    box = Mailbox()
    box.before, box.threads, box.runs = {}, set(), []
    lock = threading.Lock()
    answer = type(fake_gws).run

    def run(self, executable, arguments, timeout):
        asked = arguments[: len(GET)] == list(GET)
        if not asked:
            return answer(self, executable, arguments, timeout)
        with lock:
            box.going += 1
            box.most = max(box.most, box.going)
            box.threads.add(threading.get_ident())
            box.runs.append(RUN.get())
        try:
            before = box.before.get(json.loads(arguments[arguments.index("--params") + 1])["id"])
            if before is not None:
                before()
            return answer(self, executable, arguments, timeout)
        finally:
            with lock:
                box.going -= 1

    monkeypatch.setattr(type(fake_gws), "run", run)
    box.gmail = Gmail(GoogleSession(GoogleSettings(gws_path=gws_path), fake_gws))
    return box


def test_six_mails_are_read_at_a_time_and_never_more(mailbox):
    mailbox.fill(30)
    together = threading.Barrier(6, timeout=5)  # passes only once six reads wait in it
    mailbox.before = {f"m{i}": together.wait for i in range(30)}
    assert [m.id for m in mailbox.gmail.messages("", WEEK)] == [f"m{i}" for i in range(30)]
    assert mailbox.most == 6
    assert sorted(mailbox.read) == sorted(f"m{i}" for i in range(30))  # each once


def test_the_first_error_is_the_first_in_the_list_whichever_came_first(mailbox):
    mailbox.fill(60)
    later_failed = threading.Event()
    mailbox.before = {"m1": lambda: later_failed.wait(5), "m3": later_failed.set}
    mailbox.gws.on(GET, refused(500), item="m1")
    mailbox.gws.on(GET, refused(404), item="m3")
    with pytest.raises(HeinzelError, match="message m1"):
        mailbox.gmail.messages("", WEEK)
    assert mailbox.going == 0  # nothing of ours still runs after the answer


def test_an_error_ends_the_reading_of_the_rest(mailbox):
    mailbox.fill(60)
    mailbox.before = {f"m{i}": lambda: time.sleep(0.02) for i in range(1, 60)}
    mailbox.gws.on(GET, refused(404), item="m0")
    with pytest.raises(HeinzelError, match="message m0"):
        mailbox.gmail.messages("", WEEK)
    assert len(mailbox.read) < 30


def test_each_read_keeps_the_run_it_belongs_to(mailbox):
    mailbox.fill(8)
    token = RUN.set("run 7")
    try:
        mailbox.gmail.messages("", WEEK)
    finally:
        RUN.reset(token)
    assert set(mailbox.runs) == {"run 7"}


def test_a_connection_that_reads_one_at_a_time_reads_in_the_callers_own_thread(mailbox):
    mailbox.fill(8)
    mailbox.gws.at_once = 1
    assert len(mailbox.gmail.messages("", WEEK)) == 8
    assert (mailbox.most, mailbox.threads) == (1, {threading.get_ident()})
    assert mailbox.read == [f"m{i}" for i in range(8)]


def test_several_texts_come_in_the_order_asked_six_at_a_time(mailbox):
    mailbox.fill(12)
    together = threading.Barrier(6, timeout=5)
    mailbox.before = {f"m{i}": together.wait for i in range(12)}
    asked = [f"m{i}" for i in reversed(range(12))]
    found = mailbox.gmail.read_several([*asked, "m3"], 60)
    assert [(c.message.id, c.text) for c in found] == [(i, "Hello") for i in asked]
    assert mailbox.most == 6
    assert [r.command for r in mailbox.gws.runs].count(LABELS) == 1


def test_a_text_that_cannot_be_read_is_left_out_and_none_at_all_is_an_error(mailbox):
    mailbox.fill(4)
    mailbox.gws.on(GET, refused(404), item="m1")
    mailbox.gws.json(GET, mail("m2") | {"labelIds": ["TRASH"]}, item="m2")
    assert [c.message.id for c in mailbox.gmail.read_several(["m0", "m1", "m2", "../x", "m3"], 60)] == ["m0", "m3"]
    with pytest.raises(HeinzelError, match="no message m1"):
        mailbox.gmail.read_several(["m1", "m2"], 60)
    assert mailbox.gmail.read_several([], 60) == []


def test_a_sign_in_that_ended_is_an_error_whatever_was_read(mailbox):
    mailbox.fill(3)
    mailbox.gws.on(GET, refused(401), item="m2")
    with pytest.raises(GwsSignInError):
        mailbox.gmail.read_several(["m0", "m1", "m2"], 60)


def test_texts_not_begun_in_the_time_given_are_left_out(mailbox, monkeypatch):
    mailbox.fill(20)
    mailbox.gws.at_once = 1
    clock = [100.0]
    monkeypatch.setattr(_mail.time, "monotonic", lambda: clock[0])

    def slow() -> None:
        clock[0] += 10.0

    mailbox.before = {f"m{i}": slow for i in range(20)}
    found = mailbox.gmail.read_several([f"m{i}" for i in range(20)], 25)
    assert [c.message.id for c in found] == ["m0", "m1", "m2"]


def test_too_many_texts_at_once_are_refused(mailbox):
    with pytest.raises(HeinzelError, match="at most 200"):
        mailbox.gmail.read_several([f"m{i}" for i in range(201)], 60)
    assert mailbox.gws.runs == []
