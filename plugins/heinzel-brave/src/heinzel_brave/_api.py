"""Brave Search as hz's `web-search`: the words go to Brave, and pages with their passages come back.

It asks for Brave's "LLM context": it costs the same as a plain search and brings the parts of the pages that matter, so
a Heinzel mostly needs no second look. Nothing of an answer is kept here, for Brave forbids to store it.
"""

import re
from datetime import UTC, datetime
from typing import cast

from heinzel import Credentials, HeinzelError, SearchService, WebResult, WebSearchError

from heinzel_brave._client import CONTEXT, Fault, ask
from heinzel_brave._module import API_KEY, KEY_PAGE, module

NAME = "brave-search"
USD = 0.005
"""$5 for 1,000 searches (brave.com/search/api, read on 26 December 2026)."""
MOST_CHARACTERS, MOST_WORDS = 600, 75
TOKENS = 4096
"""How much of the pages comes back, about 16,000 characters; hz gives a Heinzel no more."""
_THERE = (
    "AR AU AT BE BR CA CL DK FI FR DE GR HK IN ID IT JP KR MY MX NL NZ NO CN PL PT PH RU SA ZA ES SE CH TW TR GB US"
)
COUNTRIES = frozenset(_THERE.split())
"""The ones Brave knows; for any other it would refuse the whole search, so then it searches everywhere."""
_SAME = (
    "ar eu bn bg ca hr cs da nl en et fi fr gl de el gu he hi hu is it ja kn ko lv lt ms ml mr nb pl pa ro ru sr sk sl "
    "es sv ta te th tr uk vi"
)
LANGUAGES = {each: each for each in _SAME.split()} | {"zh": "zh-hans", "pt": "pt-pt", "no": "nb"}
"""Two letters as Brave writes them; for any other it would refuse, so then it searches without."""


@module.provides("web-search", modes={"read"}, hosts=["api.search.brave.com"], name=NAME)
class BraveSearch:
    """Brave Search on the person's own key."""

    title = "Brave Search"

    def __init__(self, credentials: Credentials) -> None:
        """Read the key from `credentials` for each search: a person may change it while hz runs."""
        self._credentials = credentials
        self._left: int | None = None

    def service(self) -> SearchService:
        """Who it is, and whether it has its key; asks nobody."""
        try:
            kept = bool(self._key())
        except HeinzelError:  # a keychain that is locked now
            kept = False
        return SearchService(
            name="Brave Search",
            key="kept" if kept else "missing",
            key_page=KEY_PAGE,
            usd_each=USD,
            left=self._left if kept else None,
        )

    def keep_key(self, key: str) -> None:
        """Keep the key a person typed in Settings in the keychain."""
        self._credentials.set(API_KEY, "".join(key.split()))  # copied from a page, it may have a break in it
        self._left = None

    def forget_key(self) -> None:
        """Remove the key from the keychain."""
        self._credentials.delete(API_KEY)
        self._left = None

    def search(self, words: str, count: int, country: str, language: str, since: str) -> list[WebResult]:
        """The pages Brave has for these words, the best first.

        Raises:
            WebSearchError: If Brave did not search.
        """
        missing: Fault = "no-key"
        if not (key := self._key()):
            raise WebSearchError(missing)
        asked = {"q": _short(words), "maximum_number_of_tokens": str(TOKENS), "country": "ALL"}
        asked["count"] = asked["maximum_number_of_urls"] = str(min(max(count, 1), 50))
        if country.upper() in COUNTRIES:
            asked["country"] = country.upper()
        if known := LANGUAGES.get(language.lower()):
            asked["search_lang"] = known
        if re.fullmatch(r"\d{4}-\d\d-\d\d", since):
            asked["freshness"] = f"{since}to{datetime.now(UTC):%Y-%m-%d}"
        said, self._left = ask(CONTEXT, asked, key)
        return results(said)

    def _key(self) -> str:
        return (self._credentials.get(API_KEY) or "").strip()


def _short(words: str) -> str:
    """As much of the words as Brave takes."""
    return " ".join(words.split()[:MOST_WORDS])[:MOST_CHARACTERS]


def _fields(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def results(said: dict[str, object]) -> list[WebResult]:
    """The pages in an answer of Brave.

    Raises:
        WebSearchError: If it has not the form of one: that is no empty web.
    """
    pages, sources = _fields(said.get("grounding")).get("generic"), _fields(said.get("sources"))
    if not isinstance(pages, list):
        broken: Fault = "no-answer"
        raise WebSearchError(broken)
    found = list[WebResult]()
    for each in map(_fields, cast("list[object]", pages)):
        address = each.get("url")
        if not isinstance(address, str):
            continue
        source, passages = _fields(sources.get(address)), each.get("snippets")
        age, texts = source.get("age"), cast("list[object]", passages) if isinstance(passages, list) else []
        dates = [str(day) for day in cast("list[object]", age)] if isinstance(age, list) else []
        found.append(
            WebResult(
                title=str(each.get("title") or source.get("title") or ""),
                address=address,
                text=str(source.get("snippet") or ""),
                passages=[text for text in texts if isinstance(text, str)],
                age=dates[1] if len(dates) > 1 else "",  # the second of its four forms is 2026-12-31
            )
        )
    return found
