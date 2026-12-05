"""Helpers for keeping CI performance measurements easy to inspect."""

from __future__ import annotations

import os
from pathlib import Path

_PERFORMANCE_PREFIXES = (
    "ChallengeStore burst:",
    "Core-only login-flow baseline p95=",
    "Passkey performance:",
)


def report_performance_metric(message: str) -> None:
    """Print a metric and persist it in the GitHub Actions job summary."""
    print(message)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as summary:
            summary.write(f"{message}\n")


def read_performance_metrics(summary_path: str | os.PathLike[str] | None) -> list[str]:
    """Return the performance lines that should also appear in the pytest log."""
    if not summary_path:
        return []

    try:
        lines = Path(summary_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []

    return [line for line in lines if line.startswith(_PERFORMANCE_PREFIXES)]
