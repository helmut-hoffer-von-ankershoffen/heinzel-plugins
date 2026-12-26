"""Searching with Brave: what is asked, what comes back, and what never leaves (the key, the words)."""

import http.client
import ssl

import pytest
from heinzel import WebSearchError

from heinzel_brave import BraveSearch, _client
from tests.fixtures.brave_api import FOUND, KEY, PAGE, error

pytestmark = pytest.mark.unit


class Kept:
    """A keychain in memory."""

    def __init__(self, key=KEY):
        self.key = key

    def get(self, _credential):
        return self.key

    def set(self, _credential, value):
        self.key = value

    def delete(self, _credential):
        self.key = None


def find(words="larch", count=10, country="", language="", since="", kept=None):  # noqa: PLR0913, PLR0917 - what a search takes
    return BraveSearch(kept or Kept()).search(words, count, country, language, since)


def test_a_page_comes_back_with_its_passages(api):
    [page] = find()
    assert (page.title, page.address, page.text, page.age) == ("Larches", PAGE, "All about larches.", "2026-12-01")
    assert page.passages == ["A larch drops its needles.", "It grows."]
    [(path, query, headers)] = api.asked
    assert path == "/res/v1/llm/context"
    assert query["q"] == "larch"
    assert query["count"] == "10"
    assert headers["X-Subscription-Token"] == KEY
    assert KEY not in str(query)


def test_country_language_and_day_go_as_brave_writes_them(api):
    find(country="de", language="no", since="2026-12-01")
    query = api.asked[0][1]
    assert (query["country"], query["search_lang"]) == ("DE", "nb")
    assert query["freshness"].startswith("2026-12-01to20")


def test_what_brave_would_refuse_is_left_out(api):
    find(words=" ".join(["larch"] * 90), count=99, country="XX", language="xx", since="last week")
    query = api.asked[0][1]
    assert len(query["q"].split()) == 75
    assert query["count"] == "50"
    assert query["country"] == "ALL"
    assert not {"search_lang", "freshness"} & query.keys()


@pytest.mark.parametrize(
    ("answer", "fault"),
    [
        (error(422, "SUBSCRIPTION_TOKEN_INVALID"), "key-refused"),
        (error(403, "SUBSCRIPTION_NOT_FOUND"), "key-refused"),
        (error(402, "CREDIT_EXHAUSTED"), "used-up"),
        (error(402, "USAGE_LIMIT_EXCEEDED"), "used-up"),
        (error(429, "QUOTA_LIMITED"), "used-up"),
        (error(422, "VALIDATION"), "no-answer"),
        ((500, FOUND, {}), "no-answer"),
        ((200, b"<html>", {}), "no-answer"),
        ((200, [], {}), "no-answer"),
        ((200, {"grounding": {}}, {}), "no-answer"),
        ((200, b"x" * (_client.MOST_BYTES + 1), {}), "no-answer"),
    ],
)
def test_an_error_is_one_word_and_never_an_empty_web(api, answer, fault):
    api.answers = [answer]
    with pytest.raises(WebSearchError) as said:
        find("a private word")
    assert said.value.fault == fault
    assert len(api.asked) == 1
    assert KEY not in repr(said.value)
    assert "private" not in repr(said.value)


def test_too_fast_is_tried_once_more(api):
    api.answers = [error(429, "RATE_LIMITED")]
    assert len(find()) == 1
    api.answers = [error(429, "RATE_LIMITED")] * 3
    with pytest.raises(WebSearchError) as said:
        find()
    assert said.value.fault == "too-often"
    assert len(api.asked) == 4


def test_a_redirect_takes_the_key_nowhere(api):
    api.answers = [(302, {}, {"Location": f"http://127.0.0.1:{api.port}/elsewhere"})]
    with pytest.raises(WebSearchError):
        find()
    assert [path for path, *_ in api.asked] == ["/res/v1/llm/context"]


def test_no_network_is_no_answer(monkeypatch):
    monkeypatch.setattr(_client, "connection", lambda: http.client.HTTPConnection("127.0.0.1", 1, timeout=1))
    with pytest.raises(WebSearchError) as said:
        find()
    assert said.value.fault == "no-answer"


def test_the_empty_web_is_empty(api):
    api.answers = [(200, {"grounding": {"generic": [], "map": []}, "sources": {}}, {})]
    assert find() == []


def test_what_is_left_this_month_is_the_second_number(api):
    search = BraveSearch(Kept())
    assert search.service().left is None
    search.search("larch", 5, "", "", "")
    assert search.service().left == 14321
    api.headers = {"X-RateLimit-Limit": "50, 0", "X-RateLimit-Remaining": "49, 0"}
    search.search("larch", 5, "", "", "")
    assert search.service().left is None  # a plan without a limit a month says 0


def test_a_key_that_is_none_never_leaves(api):
    for key, fault in ((None, "no-key"), ("  ", "no-key"), ("two\r\nX-Other: lines", "key-refused")):
        with pytest.raises(WebSearchError) as said:
            find(kept=Kept(key))
        assert said.value.fault == fault
    assert api.asked == []


def test_the_real_line_is_tls_to_brave_whatever_the_variables_say(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("SSL_CERT_FILE", "/nowhere")
    line = _client.connection()
    assert isinstance(line, http.client.HTTPSConnection)
    assert (line.host, line.port) == ("api.search.brave.com", 443)
    context = line._context
    assert context.check_hostname
    assert context.verify_mode is ssl.CERT_REQUIRED
