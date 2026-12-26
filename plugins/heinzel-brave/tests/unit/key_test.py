"""The key of Brave Search: from the person's hand into the keychain, and nowhere else."""

import pytest
from heinzel import Credentials

from heinzel_brave import BraveSearch, key_there
from heinzel_brave._module import KEY_PAGE
from tests.fixtures.brave_api import KEY
from tests.unit.search_test import Kept

pytestmark = pytest.mark.unit


def test_a_typed_key_is_kept_without_its_breaks_and_can_go_again():
    kept = Kept(None)
    search = BraveSearch(kept)
    assert search.service().key == "missing"
    search.keep_key(f" {KEY[:8]}\n{KEY[8:]} ")
    assert kept.key == KEY
    assert search.service().key == "kept"
    search.forget_key()
    assert search.service().key == "missing"


def test_the_service_says_what_it_costs_and_where_a_key_comes_from():
    said = BraveSearch(Kept()).service()
    assert (said.name, said.usd_each, said.key_page) == ("Brave Search", 0.005, KEY_PAGE)
    assert KEY not in said.model_dump_json()


def test_without_a_key_nothing_is_broken_and_no_request_is_made(api, make_kernel):
    [check] = key_there(make_kernel().resolve(Credentials))
    assert check.status == "up"
    assert "no key yet" in check.detail
    assert api.asked == []


def test_brave_s_own_variable_is_not_read(monkeypatch, make_kernel):
    monkeypatch.setenv("BRAVE_API_KEY", KEY)
    assert BraveSearch(make_kernel().resolve(Credentials)).service().key == "missing"
