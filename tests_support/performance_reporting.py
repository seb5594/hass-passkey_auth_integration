"""Helpers for keeping CI performance measurements easy to inspect."""

from __future__ import annotations

import os
from pathlib import Path


def report_performance_metric(message: str) -> None:
    """Print a metric and persist it in the GitHub Actions job summary."""
    print(message)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as summary:
            summary.write(f"{message}\n")
