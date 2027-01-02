# Changelog

## 0.5.6

Ask a Heinzel for the answer to everything. It reads the same number as Today and the Example footer pane.

## 0.5.5

The example shows plugin authors how to name what a project's `hz.toml` may set (`allowed_in_project`). It may set
`greeting`.

## 0.5.4

The Today widget opens the Example pane from an Open button in its corner (`detail`, Heinzel 0.9.78 and later; older cores show no button). The README and the widget's docstring show plugin authors how a widget declares its detail page.

## 0.5.3

Requires Python 3.15; relocked.

## 0.5.2

Relock opentelemetry-api to 1.45.2 (CVE-2026-126360).

## 0.5.1

Relock for Heinzel Core 0.9.40 (its AI extra adds pyjwt) and refresh the gallery.

## 0.5.0

Add a footer icon that opens an Example pane showing the value 42 big, the same value as the Today widget. The README
explains how a plugin contributes a footer pane.

## 0.4.0

Move this plugin to its independent repository project for the Heinzel 0.9 plugin contract.
Own its dependencies, tests and artifacts; consume public contracts without concrete provider dependencies.

Earlier history: the heinzel repository before 0.9.
