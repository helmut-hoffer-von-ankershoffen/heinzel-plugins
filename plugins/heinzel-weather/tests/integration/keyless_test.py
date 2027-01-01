"""The plugin through hz's real heads with its default provider: Open-Meteo, no key, the recorded Lisbon answers."""

import json
from datetime import UTC, date, datetime
from functools import wraps

import pytest

from heinzel_weather import WeatherService

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def open_meteo(monkeypatch, meteo):
    """No provider, no key, no OPENWEATHER_API_KEY: only the default, with the network replaced."""
    requests = []
    monkeypatch.setattr(WeatherService, "transport", meteo(requests))
    monkeypatch.setenv("HZ_WEATHER__LOCATIONS", '["Lisbon, PT"]')
    monkeypatch.setenv("HZ_WEATHER__UNITS", "metric")
    monkeypatch.delenv("OPENWEATHER_API_KEY", raising=False)
    monkeypatch.delenv("HZ_CREDENTIAL_WEATHER_API_KEY", raising=False)
    initialize = WeatherService.__init__

    @wraps(initialize)
    def fixed_clock(self, *args, **kwargs):
        initialize(self, *args, **kwargs)
        self.clock = lambda: datetime(2026, 10, 26, 10, 0, tzinfo=UTC)

    monkeypatch.setattr(WeatherService, "__init__", fixed_clock)
    return requests


def test_hz_weather_works_without_a_key(hz):
    now = hz("weather").json
    assert now["location"] == "Lisbon, PT"
    assert now["temperature"] == 12.4
    assert hz("weather", "forecast", "--days", "3").json["days"][2]["description"] == "partly cloudy"


def test_doctor_asks_for_no_key_with_the_default_provider(hz):
    checks = hz("system", "doctor").json["checks"]["weather"]
    assert [(check["name"], check["status"]) for check in checks] == [("locations", "up")]


def test_info_shows_the_attribution(hz):
    info = hz("weather", "info").json
    assert info["provider"] == "open-meteo"
    assert info["keyless"] is True
    assert "Open-Meteo.com (CC BY 4.0)" in info["attribution"]
    assert "Open-Meteo" not in hz("weather", "conditions", json=False).output


def test_the_web_app_gets_a_status_item_and_widgets_as_data(hz, open_meteo):
    listed = {item["id"]: item for item in hz("system", "ui", "list").json}
    assert {"weather:weather-now", "weather:weather-today"} <= set(listed)
    assert "weather:forecast-today" not in listed  # merged into the one weather card
    item = hz("system", "ui", "status").json
    now = next(entry for entry in item if entry["id"] == "weather:weather-now")
    assert now["item"]["text"].startswith("12°C Lisbon, PT")
    assert now["item"]["detail"][0]["text"].startswith("Mainly clear · Lisbon, PT")
    assert not any("Open-Meteo" in line["text"] for line in now["item"]["detail"])  # credited on the page instead
    widgets = {entry["id"]: entry["widget"] for entry in hz("system", "ui", "widgets").json}
    graphic = widgets["weather:weather-today"]
    assert (graphic["kind"], graphic["value"], graphic["size"]) == ("graphic", "12°C", "medium")
    assert "weather:weather-compact" not in widgets
    assert len([request for request in open_meteo if request.url.path == "/v1/forecast"]) == 1
    assert graphic["caption"] == "mainly clear"
    assert graphic["avatar"] == {"accessories": ["umbrella"]}
    assert graphic["detail"].startswith("Feels like ")
    days = hz("weather", "conditions").json["days"][1:4]  # the next days, from tomorrow
    assert [row["label"] for row in graphic["rows"]] == [date.fromisoformat(day["day"]).strftime("%a") for day in days]
    assert graphic["rows"]
    assert all(row["icon"] and row["icon_label"] for row in graphic["rows"])
    assert not any("Open-Meteo" in json.dumps(row) for row in graphic["rows"])
    page = hz("weather", "page").json  # the attribution the page's info button shows
    assert "Open-Meteo.com (CC BY 4.0)" in page["attribution"]


def test_compact_weather_stays_in_the_existing_today_slot(hz, open_meteo, monkeypatch):
    monkeypatch.setenv("HZ_WEATHER__COMPACT_TODAY", "true")
    widgets = [row for row in hz("system", "ui", "widgets").json if row["id"].startswith("weather:")]
    assert sorted(row["id"] for row in widgets) == ["weather:temperature-today", "weather:weather-today"]
    compact = next(row["widget"] for row in widgets if row["id"] == "weather:weather-today")
    assert (compact["size"], compact["value"], compact["caption"]) == ("small", "12°C", "mainly clear")
    assert not compact.get("rows")
    assert len([request for request in open_meteo if request.url.path == "/v1/forecast"]) == 1


def test_no_card_pane_or_chart_names_the_data_provider_while_the_about_data_does(hz):
    """The credit lives once, in the About data (the page's info button and `hz weather info`), never on a card."""
    shown = [
        entry
        for command in (("system", "ui", "status"), ("system", "ui", "widgets"), ("system", "ui", "list"))
        for entry in hz(*command).json
        if entry["id"].startswith("weather:")
    ]
    expected = {"weather:weather-now", "weather:weather-today", "weather:temperature-today"}
    assert {entry["id"] for entry in shown} >= expected
    for entry in shown:
        text = json.dumps(entry).lower()
        assert "open-meteo" not in text, entry["id"]
        assert "cc by" not in text, entry["id"]
        assert "weather data by" not in text, entry["id"]
    assert "Open-Meteo.com (CC BY 4.0)" in hz("weather", "page").json["attribution"]
    assert "Open-Meteo.com (CC BY 4.0)" in hz("weather", "info").json["attribution"]


def test_a_place_to_set_instead_of_an_error(hz, monkeypatch):
    monkeypatch.delenv("HZ_WEATHER__LOCATIONS")
    assert hz("weather", "conditions").json["needs_location"] is True
    item = next(entry for entry in hz("system", "ui", "status").json if entry["id"] == "weather:weather-now")
    assert item["item"]["text"] == "Set a location"


@pytest.mark.parametrize("operation", [(), ("show",), ("forecast",), ("signals",)])
def test_weather_results_keep_the_source_with_the_data(hz, operation):
    result = hz("weather", *operation).json
    source = result["now"] if operation == ("show",) else result
    assert "Open-Meteo.com (CC BY 4.0)" in source["attribution"]


@pytest.mark.parametrize("operation", [(), ("show",), ("forecast",)])
def test_rendered_weather_carries_no_data_credit(hz, operation):
    assert "Open-Meteo" not in hz("weather", *operation, json=False).output


def test_the_optional_key_never_degrades_health_with_the_default_provider(hz):
    checks = hz("system", "doctor").json["checks"]
    every = [check for group in checks.values() for check in group]
    key = [check for check in every if check["name"] == "credential weather/api-key"]
    assert [check["status"] for check in key] == ["up"]  # declared, optional: reported, never a degraded health
    assert {check["status"] for check in checks["weather"]} == {"up"}


def test_a_person_who_hid_the_old_forecast_card_keeps_the_one_weather_card_hidden(hz):
    """`forecast-today` merged into `weather-today`: the choice carries over, so no card returns or doubles."""
    hz("system", "ui", "hide", "weather:forecast-today", "--slot", "today")
    listed = {item["id"]: item for item in hz("system", "ui", "list").json}
    assert "weather:forecast-today" not in listed
    assert listed["weather:weather-today"]["slots"]["today"] is False
    hz("system", "ui", "show", "weather:forecast-today", "--slot", "today")  # the old id still works
    listed = {item["id"]: item for item in hz("system", "ui", "list").json}
    assert listed["weather:weather-today"]["slots"]["today"] is True
    shown = [entry["id"] for entry in hz("system", "ui", "widgets").json if entry["id"].startswith("weather:")]
    assert shown.count("weather:weather-today") == 1
