"""hz's own conformance checks, and that hz finds the plugin's search."""

import pytest

from heinzel_brave import NAME, module

pytestmark = pytest.mark.integration


def test_conforms(hz_conformance):
    hz_conformance(module)


def test_hz_takes_it_as_the_search_service(make_kernel, stored_key):
    source = make_kernel().web_search()
    assert source is not None
    assert (source.name, source.distribution) == (NAME, "heinzel-brave")
    assert source.adapter.service().key == "kept"
