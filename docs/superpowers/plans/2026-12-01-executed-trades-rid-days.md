# Daily RID Days Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans for native implementation or superpowers:subagent-driven-development if selected. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Executed Trades Log chart controls with a sortable Daily RID Days column while preserving fill navigation.

**Architecture:** Expose the existing RID streak from shared daily enrichment. Join the streak to each trade by `prior_daily.date`, then display it from the ordinary report data so the daily chart still loads on demand.

**Tech Stack:** Python, standalone HTML and JavaScript, pytest and Playwright.

**Spec:** [Daily RID Days design](../specs/2026-12-01-executed-trades-rid-days-design.md)

## Global Constraints

- Work on the current branch and preserve existing local edits. Stage only isolated feature hunks if committing shared files.
- Use the viewer’s strict one-cent RID rule and 25-session range limit. Range starts and resets show `0`. Missing or unusable reference candles show `—`.
- Keep changes to report data and presentation. Preserve simulation decisions, output metrics, input fingerprints, and offline operation.

## Review Focus

- Exactly one cent from either bound resets the streak. A range that reaches 25 sessions has 24 qualifying closes before the reset.
- A missing daily candle resets the following usable candle to zero. The missing session itself yields no value.
- An overnight fill or Entry 3/4 trade uses the reference date already present in `prior_daily`.
- Zero sorts as a number and missing values sort last in both directions. Existing payloads without the new field remain usable.
- Exit link activation must bypass the row’s entry handler and follow the selected timeframe. Row entry navigation remains available by mouse and keyboard.

### Task 1. Attach the RID streak to closed trades

**Files:** `equity_viewer/indicators.py`, `equity_backtest/backtest_5m.py`, `tests/test_equity_viewer_server.py`, `tests/test_backtest_5m.py`.

**Interfaces:** `enrich(...)` emits `rid_days: int` on each usable bar. Each closed trade’s ordinary payload contains `daily_rid_days: int | None`.

- [x] Extend the viewer RID tests to assert `0, 1, 2` on uninterrupted sessions, `0` for exact buffer boundaries and outside closes, `24` on the last session of a full range, and `0` both on the range limit reset and on the first usable session after a gap.
- [x] Add a runner regression test for an overnight fill. Assert `trade["daily_rid_days"]` matches the enriched bar keyed by `trade["prior_daily"]["date"]` and differs from the fill-date reading. Test `None` with a missing or unusable chart candle on the reference date. Use existing Entry 3/4 reference-date fixtures to verify their signal association.
- [x] Run `.venv/Scripts/python -m pytest tests/test_equity_viewer_server.py tests/test_backtest_5m.py -k 'rid or daily_chart' -q` and observe the missing RID fields.
- [x] In `enrich`, publish `rid_age - 1` using the existing RID state. In `run`, build a date lookup once from the enriched daily chart snapshot, then populate `daily_rid_days` from each trade’s existing `prior_daily.date`. Keep the daily chart data separately embedded.
- [x] Run `.venv/Scripts/python -m pytest tests/test_equity_viewer_server.py tests/test_backtest_5m.py -q` and confirm the runner and viewer tests pass.

### Task 2. Replace the controls and document the report

**Files:** `equity_backtest/static/report-5m.html`, `equity_backtest/static/report-5m.js`, `equity_backtest/static/report-5m.css` if needed for the link, `tests/browser/test_report_5m.py`, `README.md`.

**Interfaces:** `drawTradeLog()` reads `trade.daily_rid_days`. Entry row activation reuses `jumpTrade(trade, false)` and the exit time link reuses `jumpTrade(trade, true)`.

- [x] Extend the browser sort check with readings `0`, `2`, `10`, and a missing field. Assert the two numeric sort orders and `—` last in both. Assert that the old Chart header and its two buttons are gone, then exercise row entry and exit time navigation in both timeframes, including keyboard activation. Update existing browser locators to use the new navigation while keeping their assertions on range, labels and exact fill times.
- [x] Run `.venv/Scripts/python -m pytest tests/browser/test_report_5m.py -k 'trade_log_sorts or daily_long_trade' -q` and observe the missing column and exit link.
- [x] Replace the Chart heading and cells with the sortable RID count. Use `??` for the missing value so `0` is visible. Make the exit timestamp a link and stop its click from bubbling to the row. Preserve entry activation by clicking the row and allow Enter when the row itself has focus. Explain the column and navigation in the README and report text.
- [x] Run `.venv/Scripts/python -m pytest -q` and `git diff --check`. Regenerate `output/SPY_5m_daily_trade_view.html`, verify the new column and fill navigation offline, and compare the SPY simulation results ignoring the new display field. Record the results here. Commit isolated feature changes only where they can be staged without including earlier edits.

## Verification

- The runner and viewer suite passed 145 tests. The full suite passed 406 tests with one IBKR dependency deprecation warning. Git whitespace checks passed.
- Offline Edge verified RID sorting and both entry and exit navigation in each timeframe on the regenerated SPY report. Scenarios, coverage, benchmark, and input fingerprints matched the baseline after omitting the new display field.
- The independent review found no issues.
