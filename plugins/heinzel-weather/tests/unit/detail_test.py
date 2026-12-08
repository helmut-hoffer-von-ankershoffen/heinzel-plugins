"""Both weather cards open the weather page from their Open button."""

import inspect

import pytest
from heinzel import Module, WidgetLet

from heinzel_weather import module

pytestmark = pytest.mark.unit
KNOWN = "detail" in inspect.signature(Module.widget).parameters
"""Whether this core knows detail pages (Heinzel 0.9.77 and later)."""


def test_the_weather_cards_open_the_weather_page():
    lets = {let.name: let for let in module.lets if isinstance(let, WidgetLet)}
    for name, path in {
        "weather-today": "/plugins/weather/forecast",
        "temperature-today": "/plugins/weather/forecast",
    }.items():
        if KNOWN:
            assert lets[name].detail is not None
            assert lets[name].detail.path == path
        else:  # an older core: no Open button, and the widget still loads
            assert not hasattr(lets[name], "detail")
