"""`message_person` on a fake Slack Web API: found by email, one DM, mentions neutralised (Core ADR 0185)."""

import pytest
from heinzel import HeinzelError

from heinzel_slack._chat import SlackChat
from heinzel_slack._people import REINSTALL, SlackPeople
from heinzel_slack._web import Web
from tests.conftest import DM, TEAM, FakeWeb

pytestmark = pytest.mark.integration


def people_on(fake: FakeWeb) -> SlackPeople:
    web = Web(fake, sleep=lambda _s: None)
    return SlackPeople(lambda: web, SlackChat(lambda: web, TEAM))


def found(user: dict[str, object]):
    return lambda _p: {"ok": True, "user": user}


def refused(code: str):
    def handler(_p):
        msg = f"Slack refused users.lookupByEmail ({code})"
        raise HeinzelError(msg)

    return handler


def test_the_person_found_by_email_gets_one_neutralised_line_in_a_dm():
    fake = FakeWeb({"users.lookupByEmail": found({"id": "U0ADA0001"})})

    sent = people_on(fake).message_person(" ada@example.com ", "I'm stuck in A <!here>, will be 3 min late for B.")

    assert sent is not None
    assert sent.channel == DM
    assert fake.made("users.lookupByEmail") == [{"email": "ada@example.com"}]
    assert fake.made("conversations.open") == [{"users": "U0ADA0001"}]
    (post,) = fake.made("chat.postMessage")
    assert post["channel"] == DM
    assert "<!here>" not in post["text"]
    assert post["text"].startswith("I'm stuck in A")


@pytest.mark.parametrize(
    "handler",
    [
        refused("users_not_found"),
        found({"id": "U0OLD0001", "deleted": True}),
        found({"id": "U0BOT0009", "is_bot": True}),
    ],
)
def test_nobody_found_sends_nothing(handler):
    fake = FakeWeb({"users.lookupByEmail": handler})

    assert people_on(fake).message_person("zed@example.com", "hi") is None
    assert fake.made("conversations.open") == []
    assert fake.made("chat.postMessage") == []


def test_an_app_without_the_email_scope_says_to_reinstall():
    fake = FakeWeb({"users.lookupByEmail": refused("missing_scope")})

    with pytest.raises(HeinzelError, match=r"needs Slack app reinstall \(scope users:read.email\)") as raised:
        people_on(fake).message_person("ada@example.com", "hi")

    assert str(raised.value) == REINSTALL
    assert fake.made("chat.postMessage") == []


@pytest.mark.parametrize(("email", "text"), [("not-an-address", "hi"), ("ada@example.com", "  ")])
def test_bad_input_is_refused_before_slack_is_asked(email, text):
    fake = FakeWeb()

    with pytest.raises(HeinzelError):
        people_on(fake).message_person(email, text)

    assert fake.calls == []


def test_a_dm_that_is_not_a_dm_is_never_posted_to():
    fake = FakeWeb(
        {
            "users.lookupByEmail": found({"id": "U0ADA0001"}),
            "conversations.open": lambda _p: {"ok": True, "channel": {"id": "C0CHAN0001"}},
        }
    )

    with pytest.raises(HeinzelError, match="refusing to post anywhere else"):
        people_on(fake).message_person("ada@example.com", "hi")

    assert fake.made("chat.postMessage") == []
