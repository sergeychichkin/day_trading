"""Shared assets for the daily viewer and offline replay report."""

from pathlib import Path


DAILY_STATIC = Path(__file__).with_name("static")


def daily_chart_markup(prefix: str = "") -> str:
    return (DAILY_STATIC / "daily-chart.html").read_text(encoding="utf-8").replace("{{PREFIX}}", prefix)
