"""Show how a Heinzelmännchen plugin is built.

A Heinzelmännchen plugin, discovered through the `heinzel.modules` entry point in pyproject.toml. Every package
below it that declares `module = Module(...)` becomes a submodule (see `hello/`).
"""

import inspect
from pathlib import Path
from typing import Any

from heinzel import DetailLine, MetricWidget, Module, Navigate, NoticeKind, Notifications, StatusItem

from heinzel_example._models import ExampleAbout, ExampleSettings
from heinzel_example._service import ExampleService

module = Module("example", "Show how a Heinzelmännchen plugin is built.")
PAGE = "/?panel=example:inspector"
"""This plugin's page: the Example pane, which the footer icon, the sidebar item and the Today widget all open."""
module.settings(ExampleSettings)
module.service(ExampleService)


@module.operation
def info(service: ExampleService) -> ExampleAbout:
    """Show this plugin's version, the Heinzelmännchen it runs on and the modules it brings."""
    return service.about()


@module.info
def system_info(service: ExampleService) -> ExampleAbout:
    """Contribute this plugin's details to `hz system info`."""
    return service.about()


__all__ = ["ExampleAbout", "ExampleService", "ExampleSettings", "module"]


@module.operation(audience="everyday")
def sample() -> int:
    """Read the answer to everything, shown on Today and in the Example footer pane."""
    return 42


@module.operation(read_only=False)
def notify(notifications: Notifications) -> str:
    """Send an example notice after the ordinary operation confirmation."""
    notice = notifications.emit(
        NoticeKind.PLUGIN, "Example is ready", route="/", command="hz example sample", key="example:ready"
    )
    return notice.title if notice else "Notifications are disabled"


@module.status(source="sample", order=700, slots={"footer": True, "sidebar": True})
def status(value: int) -> StatusItem:
    """Contribute the footer icon and the sidebar item; a click opens the Example pane (the view below)."""
    return StatusItem(
        text=f"Example: {value}",
        icon="star",
        detail=[DetailLine(text="Example")],
        effect=Navigate(path=PAGE),
    )


def _detail_options() -> dict[str, Any]:
    """`detail=PAGE` for `module.widget`, on a core that knows it (Heinzel 0.9.78 and later).

    `detail` names the page a Today card opens: the card shows an Open button (an arrow) in its top-right corner, left
    of Hide, and a click or Enter goes there. Any in-app path works: a panel (`/?panel=<module>:<view>`), a plugin page
    (`/plugins/<module>/<view>`) or a core page (`/doctor`). Leave it out when the widget has no page: the card then
    has no Open button. An older core refuses the argument, so ask its signature first.
    """
    return {"detail": PAGE} if "detail" in inspect.signature(Module.widget).parameters else {}


@module.widget(source="sample", order=700, **_detail_options())
def today(value: int) -> MetricWidget:
    """Contribute a Today widget without a core change; its Open button opens the Example pane (`detail`)."""
    return MetricWidget(label="Example value", value=str(value))


module.action("inspect", label="Example", icon="star", effect=Navigate(path=PAGE), order=700)
module.nav(title="Example", icon="star", sidebar=Navigate(path=PAGE), order=700)
module.view(
    Path(__file__).parent / "views",
    abi=1,
    name="inspector",
    source="sample",
    title="Example",
    fallback="Run hz example sample to read the value.",
    order=700,
)
