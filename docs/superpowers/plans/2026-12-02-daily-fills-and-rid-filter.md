# Daily Report Fills and Entry 3/4 RID Filter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show all active-scenario fills in the daily report chart and let Entries 3 and 4 independently limit the daily signal's RID count.

**Architecture:** Build the existing enriched report snapshot once, early enough to use its RID lookup in replay eligibility. Feed all scenario fills to the existing daily chart overlay while keeping selected-trade stops and details scoped to the selection.

**Tech Stack:** Python dataclasses and TOML, standalone JavaScript, Lightweight Charts, pytest, Playwright.

**Spec:** [Daily fills and RID filter design](../specs/2026-12-02-daily-fills-and-rid-filter-design.md)

## Global Constraints

- Each limit defaults to `24` and accepts nonnegative integers, including `0`. A count must be greater than the limit to disqualify the signal.
- Use the displayed RID count on the completed daily signal candle. Preserve eligibility without a reading.
- Keep the daily report offline and lazily initialized. Preserve the selected-trade review window, stop history and exact five-minute navigation.

## Review Focus

- A signal and its next session can have different RID readings: only the signal reading governs eligibility.
- Missing chart-ready OHLCV can leave an otherwise valid replay signal without a reading: preserve eligibility.
- Changing Entry 3's limit must leave Entry 4's default at `24`; invalid types must not coerce to integers.
- An open trade contributes one entry and no exit, and two fills on one candle must both be sent to the overlay.
- Scenario changes must remove the previous scenario's fills; selecting a trade must keep other current fills visible.

### Task 1: Filter daily signals and document the settings

**Files:** `equity_backtest/replay_5m.py`, `equity_backtest/backtest_5m.py`, `tests/test_backtest_5m.py`, `README.md`.

**Interfaces:** `Entry3Settings.max_days_in_rid_range: int` and `Entry4Settings.max_days_in_rid_range: int`, both `24` by default. `run(...)` uses the existing `daily_report_snapshot(...)` and its ISO date → `rid_days` lookup for eligibility and the trade log.

- [x] Extend the Entry 3 and Entry 4 replay fixtures to verify their qualifying Friday candle has a positive RID count. For each entry, run with limits `reading - 1`, `reading`, and `24`: assert no signals/orders for the first and the same qualifying events for the latter two. Give the following order session a different reading and remove volume from the Friday candle in a separate case; assert a limit of `0` then preserves the existing signal. Verify TOML accepts `0`, rejects `-1`, `1.5`, and `true`, and that omitting Entry 4's limit leaves it at `24` even when Entry 3 uses `0`.
- [x] Run `python -m pytest tests/test_backtest_5m.py -q`; verify the added assertions fail because the setting or gate is missing.
- [x] Add and validate both settings. In `run`, build the existing snapshot and RID lookup after the replay's optional tail is known and before iterating `days`. At the `Entry3Prior` and `Entry4Prior` construction sites, use `stats["date"]` to look up the signal candle and skip construction for the entry whose limit is exceeded. Reuse the lookup for `daily_rid_days`. Update both README TOML examples and explain signal date, equality, missing readings and the `24` default.
- [x] Run `python -m pytest tests/test_backtest_5m.py -q`; expect all tests to pass.

### Task 2: Show all scenario fills on the daily chart

**Files:** `equity_backtest/static/report-5m.js`, `equity_viewer/static/daily-chart.js`, `tests/browser/test_report_5m.py`, `README.md`.

**Interfaces:** `dailyChart.setTradeOverlay({fills, stops})` retains the fill shape `{date, price, side, selected, label?}`; `fills` now includes all active-scenario fills. Use only the selected trade's own fills in its details.

- [x] Add an offline browser regression using the existing chart-series instrumentation. Assert that before selection the daily overlay contains entries and exits from multiple closed trades, including a same-session entry and exit, and one open entry. Select a row and assert its fill is emphasized, stop history appears, and other fills remain. Change scenarios and assert only the new scenario's fills remain. Include a fill missing its daily candle and assert it is not plotted on another date.
- [x] Run `python -m pytest tests/browser/test_report_5m.py -k daily -q`; verify the new test fails because unselected fills are absent.
- [x] Gather fills from `active.trades` and `active.open_position` on the daily draw paths. Keep the selected fill's label and emphasis and avoid duplicate markers for the selection. In the overlay, batch unconnected price points by side and same-date slot to keep the number of chart series bounded by same-session overlap rather than trade history length. Continue filtering to plotted dates. Update the README's daily chart paragraph.
- [x] Run `python -m pytest tests/browser/test_report_5m.py -q`; expect all tests to pass.
- [x] Run `python -m pytest -q` and `git diff --check`; report the results.

Final review found that same-session fills at an identical price could cover one another. The daily chart now adds separate directional arrows when price dots coincide, and the offline browser regression covers both arrows and their removal on a scenario change.
