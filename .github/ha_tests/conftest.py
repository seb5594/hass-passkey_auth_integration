"""Keep useful performance values visible after Home Assistant warnings."""

from __future__ import annotations

import os

import pytest

from tests_support.performance_reporting import read_performance_metrics


@pytest.hookimpl(trylast=True)
def pytest_terminal_summary(terminalreporter, exitstatus, config) -> None:
    """Repeat measured values at the end so CI log truncation cannot hide them."""
    metrics = read_performance_metrics(os.environ.get("GITHUB_STEP_SUMMARY"))
    if not metrics:
        return

    terminalreporter.write_sep("-", "Performance measurements")
    for metric in metrics:
        terminalreporter.write_line(metric)
