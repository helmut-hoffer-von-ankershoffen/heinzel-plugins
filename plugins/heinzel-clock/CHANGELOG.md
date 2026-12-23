# Changelog

## 0.9.20

The Timezones card on Today shows the right minute at all times (Heinzel 0.9.99rc33 and later).

## 0.9.19

A project's `hz.toml` may still set `zones` and `working_hours` once Heinzel takes from such a file only what a
plugin allows.

## 0.9.18

The World clock toolbar tooltip identifies its badge as the number of time zones currently in working hours on Heinzel versions that support badge labels.

## 0.9.17

The Today widget "Timezones" and the menu bar's World clock open the world clock in the sidebar from an Open button in their corner (Heinzel 0.9.78 and later; older cores show no button).

## 0.9.16

Every zone in the Today widget "Timezones" and in the World clock list now says how much of its working day is left, your own included, instead of "you": `3:20 h work left`, `Work in 1:10 h`, `After work` or `Weekend` on the card, `3 h 20 min of work left` or `Work starts in 1 h 10 min` in the list. Your own zone is the first row on the card, the others follow by offset; a zone's offset to yours moved into its tooltip.

## 0.9.15

The World clock is a section of the menu bar window: a new list widget "World clock" with one line per zone (eight at most, primary first), its time ticking, whether it is a working time there, and a click that opens the World clock. It is not on Today. Cores before 0.9.73 show the time without ticking and keep the list off the menu bar window.

## 0.9.14

Make the Today widget "Timezones" pleasant to read: your own time large with your city and the common hours, then each zone with a Day or Night icon, its time, its offset and a 24-hour strip of working, free and night hours across your day, with where now is. When a zone's work starts or ends is in its tooltip. The card holds five zones and counts the rest; it no longer opens the World clock on click (the sidebar and the footer clock still do). Requires Heinzel 0.9.59.

## 0.9.13

Rename the Today widget "Zones at work now" to "Timezones" and make it useful: a headline with how many zones work now and when everyone overlaps next (or which zone starts next), then one row per zone sorted by UTC offset with its local time, the weekday when it differs from yours, its offset from you and a Working, Off or Night state in words. Weekends, daylight saving time and the date line are taken into account. Every line fits the narrowest Today card.

## 0.9.12

Package the World Clock view once when building a wheel from a source snapshot.

## 0.9.11

Requires Python 3.15; relocked.

## 0.9.10

Use the clock icon for World Clock navigation, the sidebar ticker, the footer clock and the action: the globe now means the browser. This replaces the globe icon of 0.9.6.

## 0.9.9

Relock opentelemetry-api to 1.45.2 (CVE-2026-126360).

## 0.9.8

Relock for Heinzel Core 0.9.40 (its AI extra adds pyjwt). The gallery hovers the Today region (Core 0.9.40 keeps the Today heading screen-reader only) and shows the two time checks as CLI scenes.

## 0.9.7

Show "Edit time zones" as a pane action and highlight city rows on hover instead of underlining them.

## 0.9.6

Use the globe icon consistently for World Clock navigation.

## 0.9.5

Require Heinzel 0.9.16 as the supported standard-app installation and plugin-change baseline.
Refresh the dependency lock, including the pinned uv runtime, and the source-bound gallery.

## 0.9.4

Keep the footer clock visible on narrow screens by requesting priority through the core footer contract.
Requires Heinzel 0.9.15 or later.

## 0.9.3

Show the Primary designation and working, sleeping, or off-duty icons in the clock pane.
Show each city's workday countdown in the sidebar and keep globe markers visible through night shading.
Preserve host switch colors when loading the clock view. Older hosts retain the Primary designation as text.

## 0.9.1

Move this plugin to its independent repository project for the Heinzel 0.9.1 plugin contract.
Own its dependencies, tests and artifacts; consume public contracts without concrete provider dependencies.

Earlier history: the heinzel repository before 0.9.
