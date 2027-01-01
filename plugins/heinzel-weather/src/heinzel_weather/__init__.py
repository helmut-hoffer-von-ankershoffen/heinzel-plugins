"""Weather where you are, keyless from Open-Meteo (or OpenWeather with your key): now, the hours, the days, a heads-up.

`hz weather` is the weather now at your primary location, `hz weather show [LOCATION]` adds the next hours, days and
alerts, `hz weather forecast` the days. Each is a CLI command, an MCP tool and a REST endpoint. The daemon runs the
`watch` job, which records a notice when rain starts within the hour, the temperature swings or an alert is issued.
`hz weather info` names the provider and the attribution its data asks for (Open-Meteo: CC BY 4.0).

The web app gets the weather as data (ADR 0056): a footer and sidebar status item with the temperature and sky, a
compact Today card with current conditions, and a forecast card with the dressed Heinzelmännchen and the next three
days. `hz weather conditions` also says what the Heinzelmännchen wears for it (an umbrella, sunglasses, a scarf): the
`accessories` of its avatar.
"""

import inspect
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Annotated, Any

from heinzel import (
    Avatar,
    ChartPoint,
    ChartRange,
    ChartWidget,
    Check,
    ConfigEditor,
    Credentials,
    DetailLine,
    GraphicRow,
    GraphicWidget,
    HeinzelError,
    Kernel,
    Navigate,
    NavSettings,
    Notifications,
    Prompter,
    Status,
    StatusItem,
    WidgetAction,
)
from heinzel import __version__ as heinzel_version
from pydantic import Field, JsonValue
from rich.console import Group
from rich.table import Table
from rich.text import Text

from heinzel_weather._conditions import ui_icon, units_for_locale
from heinzel_weather._models import (
    Alert,
    Condition,
    Conditions,
    Day,
    Forecast,
    Hour,
    Info,
    Now,
    Observation,
    PageState,
    Provider,
    Report,
    Signals,
    UiWeather,
    Units,
    Watched,
    WeatherPage,
    WeatherSettings,
)
from heinzel_weather._module import API_KEY, FALLBACK_VARIABLE, module
from heinzel_weather._service import MAX_DAYS, WeatherService

SETTINGS = Navigate(path="/?settings=weather")
"""Where a person sets the place: this plugin's section of Settings, never a command typed into a terminal."""
module.settings(WeatherSettings)
module.service(WeatherService)
module.skill(Path(__file__).parent / "skills")
ROUTE = "/plugins/weather/forecast"
"""The weather page's own route in the main area, like every other page; never a side panel."""
PAGE = Navigate(path=ROUTE)
"""The weather page: the sidebar item and the footer item open it; Settings stay behind the page's place button."""
module.nav(
    "weather",
    title="Weather",
    icon="cloud-sun",
    settings=NavSettings(sections=("weather",), group="preferences"),
    sidebar=PAGE,
)
module.view(
    Path(__file__).parent / "views",
    abi=1,
    name="forecast",
    source="page",
    slot="page",
    route=ROUTE,
    title="Weather",
    fallback="Weather is unavailable here; run hz weather show for the text view.",
    refresh=300,
)
MAX_TEXT = 80
"""The longest text of a status item or a widget title (ADR 0056)."""
FORECAST_DAYS = 3
"""How many of the next days the Today card shows, from tomorrow."""
CHART_HOURS = 24
"""How many hours the Today chart spans."""
RAINY = 0.5
"""The chance of rain from which the chart says rain is likely."""
Location = Annotated[
    str | None,
    Field(
        description='A place such as "Lisbon, PT" or coordinates such as "38.72,-9.14"; your primary one if left out.'
    ),
]
Days = Annotated[int, Field(ge=1, le=MAX_DAYS, description="How many days, from today.")]


def _now_line(now: Now) -> Text:
    unit = now.units.degree
    return Text(
        f"{now.icon}  {now.temperature:.0f}{unit} {now.description} in {now.location} "
        f"(feels like {now.feels_like:.0f}{unit}; today {now.low:.0f} to {now.high:.0f}{unit}, "
        f"{round(now.rain_chance * 100)}% rain)"
    )


def _hours(hours: list[Hour], unit: str) -> Table:
    table = Table(title="Next hours", title_justify="left")
    for column in ("Time", "Temp", "Rain", "Sky"):
        table.add_column(column)
    for hour in hours:
        rain = f"{round(hour.rain_chance * 100)}%"
        table.add_row(  # Text, never markup: the descriptions come from OpenWeather
            Text(hour.at.strftime("%H:%M")),
            Text(f"{hour.temperature:.0f}{unit}"),
            Text(rain),
            Text(hour.description),
        )
    return table


def _days(days: list[Day], unit: str) -> Table:
    table = Table(title="Days", title_justify="left")
    for column in ("Day", "Low", "High", "Rain", "Sky"):
        table.add_column(column)
    for day in days:
        table.add_row(
            Text(day.day.strftime("%a %d %b")),
            Text(f"{day.low:.0f}{unit}"),
            Text(f"{day.high:.0f}{unit}"),
            Text(f"{round(day.rain_chance * 100)}%"),
            Text(day.description),
        )
    return table


def _alerts(alerts: list[Alert]) -> list[Text]:
    return [
        Text(f"⚠ {alert.event}, {alert.start:%a %H:%M} to {alert.end:%a %H:%M} ({alert.sender})", style="bold")
        for alert in alerts
    ]


def _render_report(report: Report) -> Group:
    unit = report.now.units.degree
    return Group(_now_line(report.now), *_alerts(report.alerts), _hours(report.hours, unit), _days(report.days, unit))


def _render_forecast(forecast: Forecast) -> Group:
    return Group(Text(f"{forecast.location}"), _days(forecast.days, forecast.units.degree))


def _weather_status(value: UiWeather) -> StatusItem:
    conditions = value.conditions
    now = conditions.now
    if now is None:
        return StatusItem(text="Set a location", icon="cloud", tone="warn", effect=SETTINGS)
    detail = [
        DetailLine(text=f"{now.description.capitalize()} · {now.location}"),
        DetailLine(text=f"Feels like {now.feels_like:.0f}{now.units.degree}"),
        DetailLine(
            text=f"Today {now.low:.0f} to {now.high:.0f}{now.units.degree} · {round(now.rain_chance * 100)}% rain"
        ),
    ]
    if conditions.guessed:
        detail.append(DetailLine(text="Place guessed from your time zone; set yours in Settings", tone="warn"))
    if value.stale:
        detail.append(DetailLine(text="Showing the last observation; refresh failed", tone="warn"))
    return StatusItem(
        text=f"{now.temperature:.0f}{now.units.degree} {now.location}{' · stale' if value.stale else ''}",
        tone="warn" if value.stale else "neutral",
        icon=ui_icon(now.condition),
        detail=detail,
        effect=PAGE,
        actions=[WidgetAction(label="Change place", icon="cloud", effect=SETTINGS)],
    )


def _degrees(value: float) -> int:
    return round(value) + 0  # never "-0"


def _day_row(day: Day, degree: str) -> GraphicRow:
    sky = day.description.capitalize()
    rain = f"{round(day.rain_chance * 100)}% rain"
    return GraphicRow(
        label=f"{day.day:%a}",
        value=f"{_degrees(day.low)} to {_degrees(day.high)}{degree}",
        icon=ui_icon(day.condition),
        icon_label=sky[:MAX_TEXT],
        detail=rain,
        hint=sky[:MAX_TEXT],  # the sky in words as the tooltip; the rain chance is on the row already
    )


def _weather_caption(now: Now, *, stale: bool) -> str:
    age = " · last observation" if stale else ""
    return f"{now.description[:24]}{age}"


def _weather_card(value: UiWeather) -> GraphicWidget | None:
    """Show the dressed figure, the temperature now, what it feels like and the next three days."""
    conditions = value.conditions
    now = conditions.now
    if now is None:
        return None
    if value.compact_today:
        return GraphicWidget(
            label=f"Weather now in {now.location}"[:MAX_TEXT],
            value=f"{_degrees(now.temperature)}{now.units.degree}",
            caption=_weather_caption(now, stale=value.stale),
            size="small",
        )
    degree = now.units.degree
    worn = f" · wearing {', '.join(conditions.accessories)}" if conditions.accessories else ""
    return GraphicWidget(
        label=f"Weather in {now.location}"[:MAX_TEXT],
        value=f"{_degrees(now.temperature)}{degree}",
        caption=_weather_caption(now, stale=value.stale),
        detail=f"Feels like {_degrees(now.feels_like)}{degree}{worn}",
        avatar=Avatar(accessories=conditions.accessories),
        rows=[_day_row(day, degree) for day in conditions.days[1 : 1 + FORECAST_DAYS]],
        size="medium",
    )


def _temperature_chart(value: UiWeather) -> ChartWidget | None:
    """The next hours as a line with rain-chance bars, today's range and a now marker; none without two hours."""
    now = value.conditions.now
    seen: set[str] = set()
    hours: list[tuple[str, Hour]] = []
    for hour in value.conditions.hours[:CHART_HOURS]:
        label = hour.at.strftime("%Y-%m-%dT%H:%M")
        if label not in seen:  # a clock change repeats an hour; the axis needs distinct labels
            seen.add(label)
            hours.append((label, hour))
    if now is None or len(hours) < 2:  # noqa: PLR2004
        return None
    degree = now.units.degree
    temperatures = [round(hour.temperature) + 0 for _, hour in hours]
    rainy = next((label[11:] for label, hour in hours if hour.rain_chance >= RAINY), None)
    rain = f"; rain likely from {rainy}" if rainy else "; little rain"
    summary = (
        f"{now.location}: {round(now.temperature) + 0}{degree} now, {min(temperatures)} to {max(temperatures)}{degree} "
        f"over the next {len(hours)} hours{rain}."
    )
    return ChartWidget(
        title=f"Temperature and rain, next {len(hours)} hours"[:MAX_TEXT],
        summary=summary,
        unit=degree,
        series=[ChartPoint(at=label, value=hour.temperature) for label, hour in hours],
        bars=[min(max(hour.rain_chance, 0.0), 1.0) for _, hour in hours],
        bars_label="Rain chance",
        range=ChartRange(low=min(now.low, now.high), high=max(now.low, now.high)),
        now=hours[0][0],
        size="medium",
    )


@module.operation(audience="everyday")
def ui(service: WeatherService) -> UiWeather:
    """Return the shared cached observation for the app's status and Today card."""
    return service.ui_weather()


@module.operation(audience="expert")
def page(service: WeatherService) -> WeatherPage:
    """Return what the weather page shows: now, the next 24 hours, the next 7 days and alerts, or why not."""
    return service.page()


@module.operation
def observe(service: WeatherService) -> Observation:
    """Read the shared 15-minute weather evidence and candidate changes without emitting notices.

    Raises:
        HeinzelError: If no prior observation exists and the provider or required credentials are unavailable.
    """
    return service.observation()


def _menu_bar_options() -> dict[str, Any]:
    """Show a widget in the menu bar window, on a core that knows `menu_bar` (0.9.73); older cores get nothing.

    The same core check gives each card the weather page as its detail page (`detail`, 0.9.78): the card's Open button
    goes there. Older cores show no Open button.
    """
    known = inspect.signature(module.widget).parameters
    return {key: value for key, value in {"menu_bar": "medium", "detail": ROUTE}.items() if key in known}


@module.status(source="ui", name="weather-now", refresh="15m", slots={"footer": True, "sidebar": True})
def current_weather(value: UiWeather) -> StatusItem:
    """Show the current condition and temperature in the footer and sidebar."""
    return _weather_status(value)


@module.widget(source="ui", name="weather-today", refresh="15m", replaces=("forecast-today",), **_menu_bar_options())
def today_weather(value: UiWeather) -> GraphicWidget | None:
    """Show current conditions on Today, with the three-day forecast unless compact mode is on."""
    return _weather_card(value)


@module.widget(source="ui", name="temperature-today", refresh="15m", **_menu_bar_options())
def temperature_today(value: UiWeather) -> ChartWidget | None:
    """Show the temperature over the next hours with the chance of rain, and a marker for now."""
    return _temperature_chart(value)


@module.operation(render=_now_line, audience="everyday")
def weather(service: WeatherService) -> Now:
    """Show the weather now at your primary location, with today's high, low and chance of rain.

    Raises:
        HeinzelError: If no location is set, the selected provider needs a key, or the provider fails.
    """
    return service.now()


@module.operation(render=_render_report, audience="everyday")
def show(service: WeatherService, location: Location = None) -> Report:
    """Show the weather now, the next 12 hours, the next 5 days and any severe weather alerts.

    Raises:
        HeinzelError: If no location is set, the place is unknown, the selected provider needs a key,
            or the provider fails.
    """
    return service.report(location)


@module.operation(render=_render_forecast)
def forecast(service: WeatherService, location: Location = None, days: Days = 5) -> Forecast:
    """Show the next days: high, low, chance of rain and the sky.

    Raises:
        HeinzelError: If no location is set, the place is unknown, the selected provider needs a key,
            or the provider fails.
    """
    return service.forecast(location, days)


@module.operation
def signals(service: WeatherService) -> Signals:
    """Show what a theme can follow: the weather now in one word, and today's sunrise and sunset.

    Raises:
        HeinzelError: If no location is set, the selected provider needs a key, or the provider fails.
    """
    return service.signals()


def _conditions_line(result: Conditions) -> Text:
    if result.now is None:
        return Text("No place is set: choose one in Settings > Weather.")
    worn = f" Wearing: {', '.join(result.accessories)}." if result.accessories else ""
    return Text(f"{_now_line(result.now)}{worn}")


@module.operation(render=_conditions_line, audience="expert")
def conditions(service: WeatherService) -> Conditions:
    """Show the weather now, the next days and what the Heinzelmännchen wears, or that a place is still to be set.

    Raises:
        HeinzelError: If the provider fails.
    """
    return service.conditions()


@module.operation(audience="expert")
def info(service: WeatherService) -> Info:
    """Show this plugin's version, the Heinzelmännchen it runs on, where the weather comes from and its attribution."""
    try:
        own = version("heinzel-weather")
    except PackageNotFoundError:
        own = "unknown"
    return service.info(own, heinzel_version)


@module.job(schedule="*/5 * * * *", name="watch", timeout="2m")
def watch(service: WeatherService, kernel: Kernel) -> JsonValue:
    """Check the forecast every `weather.refresh_minutes`; notice rain within the hour, a swing, a severe alert."""
    notifications = kernel.resolve(Notifications) if kernel.provides(Notifications) else None
    return service.watch(notifications).model_dump(mode="json")


@module.health
def ready(service: WeatherService, settings: WeatherSettings, credentials: Credentials) -> list[Check]:
    """A location is set, and an API key if the provider is OpenWeather; nothing is asked of the provider."""
    checks: list[Check] = []
    if settings.locations:
        detail = f"{', '.join(settings.locations)} in {service.units.value} units"
        checks.append(Check(name="locations", status=Status.UP, detail=detail))
    elif service.guessed:
        detail = f"{service.places[0]}, guessed from your time zone; set yours in Settings > Weather"
        checks.append(Check(name="locations", status=Status.UP, detail=detail))
    else:
        checks.append(Check(name="locations", status=Status.DEGRADED, detail="none set", fix="hz setup weather"))
    if not service.ready():
        checks.append(credentials.attention(API_KEY, f"no OpenWeather API key stored, nor {FALLBACK_VARIABLE} set"))
    return checks


@module.setup(required=False)
def setup(settings: WeatherSettings, prompter: Prompter, editor: ConfigEditor, credentials: Credentials) -> None:
    """Pick the places you want the weather for, the units and the provider, and an OpenWeather key if you use it."""
    default = ", ".join(settings.locations) or "Berlin, DE"
    answer = prompter.text("Places, yours first, separated by ';' (a city and country, or lat,lon)", default=default)
    places = [place.strip() for place in answer.replace(";", "\n").splitlines() if place.strip()]
    if answer == default and settings.locations:
        places = list(settings.locations)
    local = units_for_locale()
    units = prompter.choice("Units", [unit.value for unit in Units], default=(settings.units or local).value)
    provider = prompter.choice("Provider", [p.value for p in Provider], default=settings.provider.value)
    if (
        provider == Provider.OPENWEATHER
        and not credentials.has(API_KEY)
        and prompter.confirm("Store an OpenWeather API key now?")
    ):
        try:
            credentials.set(API_KEY, prompter.secret("OpenWeather API key"))
        except HeinzelError as error:
            prompter.say(str(error))
    path = editor.write("weather.locations", places)
    if settings.units is not None or units != local.value:  # unset follows the locale
        editor.write("weather.units", units)
    if provider != settings.provider.value:
        editor.write("weather.provider", provider)
    prompter.say(f"Saved to {path}.")


__all__ = [
    "Alert",
    "Condition",
    "Conditions",
    "Day",
    "Forecast",
    "Hour",
    "Info",
    "Now",
    "Observation",
    "PageState",
    "Provider",
    "Report",
    "Signals",
    "Units",
    "Watched",
    "WeatherPage",
    "WeatherService",
    "WeatherSettings",
    "module",
]
