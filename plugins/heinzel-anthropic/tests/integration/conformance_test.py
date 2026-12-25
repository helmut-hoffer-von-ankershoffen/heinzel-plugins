"""hz's own conformance checks, with one request through the first model."""

import pytest

from heinzel_anthropic import NAME, module

pytestmark = pytest.mark.integration


def test_conforms(hz_conformance, api, stored_key):
    hz_conformance(module, live_request=True)
    assert api.refusals == []


def test_hz_offers_it_as_an_ai_access_option_with_its_host(make_kernel, api, stored_key):
    kernel = make_kernel(builtins=True, anthropic=module)
    assert kernel.offers_ai_models(NAME)
