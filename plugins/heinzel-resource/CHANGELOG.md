# Changelog

## 0.1.11

The Today card and the footer answer at once: CPU usage comes from the time between two readings, without a 0.1 s wait.
The figure covers the last 5 seconds or a little more, or the time since the previous reading when readings are rarer.
Until there is a second reading, CPU says "no value yet", never 0.

## 0.1.10

The Today card, the footer and the Doctor show the same CPU figure: the average of the last 5 seconds, not one 100 ms snapshot.

## 0.1.9

The Computer resources card opens the Doctor from an Open button in its corner (Heinzel 0.9.78 and later; older cores show no button).

## 0.1.8

The Today card shows the machine's name, CPU, memory used, disk free and load with core count, coloured by the worst
of them. Disk free space also appears in the footer, the command and its JSON, together with memory used and total.
Requires Heinzel 0.9.59.

## 0.1.7

Requires Python 3.15; relocked.

## 0.1.6

Relock opentelemetry-api to 1.45.2 (CVE-2026-126360).

## 0.1.5

Relock for Heinzel Core 0.9.40 (its AI extra adds pyjwt) and refresh the gallery.

## 0.1.4

The footer pane lists the four readings only, without the explanation of the load bar.

## 0.1.3

Clarify where to find machine resource readings in the app.

## 0.1.2

Require Heinzel 0.9.16 as the supported standard-app installation and plugin-change baseline.
Refresh the dependency lock, including the pinned uv runtime, and the source-bound gallery.
