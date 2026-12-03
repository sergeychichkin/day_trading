# Stock Earnings Chart Dividers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show stock earnings announcement dates on both offline report price charts.

**Architecture:** Load the local stock archive's date-only earnings CSV and embed the dates once in the report payload. Each chart maps those dates to its own rendered candles and draws a yellow divider on an isolated scale.

**Tech Stack:** Python, CSV, offline JavaScript, Lightweight Charts, pytest, Playwright.

**Spec:** [Earnings dividers on stock report charts](../specs/2026-12-03-earnings-chart-dividers-design.md)

## Global Constraints

- Use announcement dates. Never infer release time or shift the divider to a market-reaction date.
- The five-minute divider is at the first rendered regular-session candle on the match; the daily divider is on the matching daily candle.
- Use a single **Earnings** toggle, enabled by default when dates can be plotted.
- Stock earnings annotations are local and offline. Replay inputs, accounting and strategy rules retain their behavior.

## Review Focus

- Stock caches published in nested recovery directories still find the ticker's CSV in the local stock archive.
- Missing files, invalid rows, and duplicate dates cannot break a backtest. ETFs do not gain a toggle.
- A Saturday announcement or missing candle does not insert a synthetic candle or appear on the next session.
- Toggle state survives switching between daily and five-minute views and month or trade navigation.
- Earnings dividers do not affect the price scale, volume, or trade overlays.

### Task 1: Supply local announcement dates

**Files:** `equity_backtest/report_data.py`, `equity_backtest/backtest_5m.py`, `tests/test_backtest_5m.py`.

**Interfaces:** `stock_earnings_dates(intraday_cache: Path, ticker: str) -> list[str]` in `report_data.py` returns sorted, unique ISO announcement dates. The report payload receives `earnings_dates: list[str]`.

- [x] Add `test_report_uses_local_stock_earnings_dates` with a stock cache under `data/stock_history/<recovery>/...` and an `earnings/<ticker>.csv` under a sibling archive. Assert the report payload contains the unique valid dates verbatim, ignores malformed rows, and has no announcement dates if the CSV is missing or the cache is in `etf_history`.
- [x] Run the new test and confirm the current payload has no earnings data.
- [x] Find the `stock_history` ancestor of the selected intraday cache. Read its local `*/earnings/<ticker>.csv` files with an `earnings_date` header. Reuse the existing report date parser, deduplicate dates, and treat missing or unreadable archives as unavailable. Add the resulting list to the payload outside strategy simulation. Keep the report writer's existing embedded JSON path.
- [x] Run the focused Python test and confirm it passes.

### Task 2: Render and document the offline control

**Files:** `equity_backtest/static/report-5m.html`, `equity_backtest/static/report-5m.js`, `equity_backtest/static/daily-chart.js`, `tests/browser/test_report_5m.py`, `README.md`.

**Interfaces:** Extend `createDailyChart(root, snapshot, earningsDates = [])` with `setEarningsVisible(visible)`. The report's existing chart toolbar owns the `#show-earnings` checkbox and the shared visibility state.

- [x] Add `test_report_marks_earnings_announcement_dates_offline`. Supply a matching session, a weekend date and a date missing from one chart. Capture the series data and assert that each chart uses only its matching candles (the five-minute time is the first candle's timestamp), a shared toggle disables both layers, and both remain disabled after navigating and switching timeframes. Assert earnings series use an isolated scale and do not alter candle or trade series. Add a no-dates check for the hidden toggle. Run the browser checks red.
- [x] Add the toggle to the shared report toolbar. Reuse the existing Lightweight Charts histogram API to draw translucent yellow dividers (`rgba(253, 224, 71, 0.28)`) on separate hidden scales beneath candles. Refresh divider data whenever the relevant candle data changes, including in the intraday trade window. Initialize a lazily created daily chart with the current toggle state. Do not add chart time points for missing candles.
- [x] Update README with the local CSV source, the two date placements, and how the toggle and missing dates behave. The separate input document is no longer in the repository.
- [x] Run the focused offline browser tests, `python -m pytest -q`, `node --check` on both scripts, and `git diff --check`. Generate an AAPL report in a separate output path and verify that a known earnings date has a divider on both charts; check an ETF report has no Earnings toggle.

**Review and verification:** Availability uses the same trade window as navigation, so an otherwise unreachable context candle cannot expose an ineffective checkbox. The regression covers trade navigation with Earnings off and a report whose dates cannot be plotted. The final suite passed all 453 tests. The offline AAPL report rendered both dividers for November 2, 2026, and the QQQ report had no Earnings control.
