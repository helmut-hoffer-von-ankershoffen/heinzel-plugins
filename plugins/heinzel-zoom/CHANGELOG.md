# Changelog

## 0.9.5

Requires Heinzelmännchen 0.9.59; its tests read a failed command with `heinzel.testing.cli_error_message`. Relocked.

## 0.9.4

Requires Python 3.15; relocked.

## 0.9.3

Relock against Core 0.9.40, which adds uv to the Core runtime dependencies.

## 0.9.2

Relock opentelemetry-api to 1.45.2 (CVE-2026-126360).

## 0.9.1

Move this plugin to its independent repository project for the Heinzel 0.9.1 plugin contract.
Own its dependencies, tests and artifacts; consume public contracts without concrete provider dependencies.

Earlier history: the heinzel repository before 0.9.
