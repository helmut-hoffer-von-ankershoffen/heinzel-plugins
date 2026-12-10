"""The Timezones card and the World clock section open the clock in the sidebar."""

import inspect

import pytest
from heinzel import Module, WidgetLet

from heinzel_clock import module

pytestmark = pytest.mark.unit
KNOWN = "detail" in inspect.signature(Module.widget).parameters
"""Whether this core knows detail pages (Heinzel 0.9.78 and later)."""


def test_the_clock_widgets_open_the_world_clock():
    lets = {let.name: let for let in module.lets if isinstance(let, WidgetLet)}
    for name, path in {"at-work": "/?panel=clock:world-clock", "zones": "/?panel=clock:world-clock"}.items():
        if KNOWN:
            assert lets[name].detail is not None
            assert lets[name].detail.path == path
        else:  # an older core: no Open button, and the widget still loads
            assert not hasattr(lets[name], "detail")
