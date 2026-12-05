"""Tests for CI performance metric reporting."""

from __future__ import annotations

from tests_support.performance_reporting import (
    read_performance_metrics,
    report_performance_metric,
)


def test_performance_metric_is_printed_without_github_actions(
    monkeypatch, capsys
) -> None:
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    report_performance_metric("login-flow p95=1.25 ms")

    assert capsys.readouterr().out == "login-flow p95=1.25 ms\n"


def test_performance_metric_is_added_to_github_actions_summary(
    tmp_path, monkeypatch, capsys
) -> None:
    summary_path = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_path))

    report_performance_metric("login-flow p95=1.25 ms")

    assert capsys.readouterr().out == "login-flow p95=1.25 ms\n"
    assert summary_path.read_text(encoding="utf-8") == "login-flow p95=1.25 ms\n"


def test_performance_summary_reader_selects_only_measurements(tmp_path) -> None:
    summary_path = tmp_path / "summary.md"
    summary_path.write_text(
        "general workflow note\n"
        "Core-only login-flow baseline p95=1.25 ms\n"
        "Passkey performance: setup p95=0.75 ms\n",
        encoding="utf-8",
    )

    assert read_performance_metrics(summary_path) == [
        "Core-only login-flow baseline p95=1.25 ms",
        "Passkey performance: setup p95=0.75 ms",
    ]


def test_performance_summary_reader_handles_missing_file(tmp_path) -> None:
    assert read_performance_metrics(tmp_path / "missing.md") == []
