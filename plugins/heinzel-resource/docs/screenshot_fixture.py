"""Deterministic fictional machine data for documentation capture only."""

import runpy
import sys
from datetime import UTC, datetime

from heinzel_resource import ResourceService, Resources


def sample(self):
    return Resources(
        hostname="demo-workstation",
        sampled_at=datetime(2026, 10, 31, 10, tzinfo=UTC),
        cpu_percent=36,
        memory_percent=62,
        memory_used_bytes=int(9.9 * 1024**3),
        memory_total_bytes=16 * 1024**3,
        disk_free_bytes=212 * 1000**3,
        disk_total_bytes=500 * 1000**3,
        load_1m=0.65,
        logical_cores=8,
        problems=[],
    )


ResourceService.sample = sample
sys.argv = ["hz", *sys.argv[1:]]
runpy.run_module("heinzel", run_name="__main__")
