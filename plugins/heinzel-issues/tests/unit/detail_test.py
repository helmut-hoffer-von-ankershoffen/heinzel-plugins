"""The Issues card opens the Issues page."""

import inspect

import pytest
from heinzel import Module, WidgetLet

from heinzel_issues import module

pytestmark = pytest.mark.unit
KNOWN = "detail" in inspect.signature(Module.widget).parameters
"""Whether this core knows detail pages (Heinzel 0.9.77 and later)."""


def test_the_issues_card_opens_the_issues_page():
    lets = {let.name: let for let in module.lets if isinstance(let, WidgetLet)}
    for name, path in {"today": "/?panel=issues:requests"}.items():
        if KNOWN:
            assert lets[name].detail is not None
            assert lets[name].detail.path == path
        else:  # an older core: no Open button, and the widget still loads
            assert not hasattr(lets[name], "detail")
