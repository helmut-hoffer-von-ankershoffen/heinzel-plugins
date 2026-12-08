"""The worked example exercises public contributions without core test sources or sibling plugins."""

import inspect
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from heinzel import Module, NoticeKind, Notifications, StatusLet, ViewLet, WidgetLet

from heinzel_example import PAGE, module, notify, sample, status, today

pytestmark = pytest.mark.unit


def test_example_value_owns_its_status_and_today_widget():
    assert sample() == 42
    assert status(sample()).effect.path == "/?panel=example:inspector"
    assert today(sample()).value == "42"
    [view] = [let for let in module.lets if isinstance(let, ViewLet)]
    assert view.files
    assert view.source == "sample"


def test_footer_icon_opens_the_example_pane_with_the_value():
    item = status(sample())
    [let] = [let for let in module.lets if isinstance(let, StatusLet)]
    assert dict(let.slots) == {"footer": True, "sidebar": True}
    assert item.icon == "star"
    assert item.detail[0].text == "Example"
    assert item.effect.path == "/?panel=example:inspector"
    [view] = [let for let in module.lets if isinstance(let, ViewLet)]
    assert view.title == "Example"
    assert view.source == "sample"


@pytest.mark.parametrize("enabled", [True, False])
def test_plugin_notice_uses_the_shared_notification_policy(enabled):
    notifications = Mock(spec=Notifications)
    notifications.emit.return_value = SimpleNamespace(title="Example is ready") if enabled else None
    assert notify(notifications) == ("Example is ready" if enabled else "Notifications are disabled")
    assert notifications.emit.call_args.args[0] is NoticeKind.PLUGIN


def test_the_today_widget_opens_the_example_pane_where_the_core_knows_detail_pages():
    [let] = [let for let in module.lets if isinstance(let, WidgetLet)]
    if "detail" in inspect.signature(Module.widget).parameters:
        assert let.detail is not None
        assert let.detail.path == PAGE == status(sample()).effect.path
    else:  # a core before 0.9.78: no detail page, and the widget still loads
        assert not hasattr(let, "detail")
