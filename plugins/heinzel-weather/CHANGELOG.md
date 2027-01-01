# Changelog

## 0.8.0

Choose Compact Today in Weather settings for a one-square view of the current temperature and sky. The default
two-square view includes the next three days. Your existing card keeps its place and shows when readings are stale.

## 0.7.2

A project's `hz.toml` may set `units` once Heinzel takes from such a file only what a plugin allows. Places, provider
and notices stay your own.

## 0.7.1

"Weather today" and "Temperature today" open the weather page from an Open button in their corner (Heinzel 0.9.78 and later; older cores show no button).

## 0.7.0

The two weather widgets, "Weather today" and "Temperature today", can be shown as sections of the menu bar window (Heinzel 0.9.73 and later; older cores ignore this).

## 0.6.0

Today shows one weather card instead of two: the Heinzel dressed for the weather, the temperature now, the sky, what it feels like and what it wears, and the next three days (low to high, rain chance, an icon with the sky in words, which is also its tooltip). On a phone the days wrap under the figure. If you had hidden or shown the old forecast card, the one card keeps that choice. The footer and sidebar temperature stay as they were. Needs Heinzel Core 0.9.59.

## 0.5.9

Package the Weather forecast view once when building a wheel from a source snapshot.

## 0.5.8

A newer weather notice replaces the older one for the same place and type: "Rain in Berlin, DE from 02:00" replaces "from 00:00". Alerts of different types stay separate. Needs Heinzel Core 0.9.56.

## 0.5.7

Requires Python 3.15; relocked.

## 0.5.6

The Weather page opens in the main area like every other page (`/plugins/weather/forecast`), not as a side panel: the sidebar item and the footer temperature go there. As a page it has one top heading and no close button. The data credit (Open-Meteo, CC BY 4.0) stays behind its info button on the page and now fits on a phone screen; the hourly strip can be scrolled with the keyboard.

Relock: opentelemetry-api 1.45.2 (CVE-2026-126360).

## 0.5.5

Relock for Heinzel Core 0.9.40 (its AI extra adds pyjwt) and refresh the gallery.

## 0.5.4

No data credit in the footer, on Today, in the chart or in the command output. The credit stays on the Weather page (info button with the link), in the README and in `hz weather info`.

## 0.5.3

A chart on Today: the temperature over the next 24 hours as a line, the chance of rain as bars, today's range as a band and a marker for now, with a text summary and a table of values for screen readers. Needs Heinzelmännchen 0.9.29.

## 0.5.2

The OpenWeather API key is optional: with the default provider (Open-Meteo) Heinzelmännchen is no longer reported as degraded for a key it does not need, and no notification is posted. With OpenWeather and no key, the weather health check still asks for it.

## 0.5.1

The data credit (Open-Meteo, CC BY 4.0) is shown once, behind the info button on the Weather page, with its link; it is gone from the footer pane, the Today cards and the notifications. The Weather page build script runs only a fixed set of pnpm commands.

## 0.5.0

Weather has its own page: the sidebar item and the footer temperature open it instead of Settings. It shows the temperature, sky, feels like, wind, humidity and rain, the next 24 hours, the next 7 days, alerts, and when the data was updated, in Celsius and km/h (Fahrenheit and mph by locale). A small button in its header changes the place in Settings. Without a place, or while the provider cannot be reached, it says so in words with one button. The data credit (Open-Meteo, CC BY 4.0) is one info button on the page with the link, no longer a line in the footer pane and on the Today card. Needs Heinzelmännchen 0.9.16 or later.

## 0.4.1

Set the place in Settings: "Set a location" and the sidebar open Settings > Weather instead of typing a command into a terminal, and the city of your time zone is used until a place is set.

## 0.4.0

Move this plugin to its independent repository project for the Heinzel 0.9 plugin contract.
Own its dependencies, tests and artifacts; consume public contracts without concrete provider dependencies.

Earlier history: the heinzel repository before 0.9.
