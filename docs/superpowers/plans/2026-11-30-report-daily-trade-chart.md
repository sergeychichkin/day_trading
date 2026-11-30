# Daily Trade Chart Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans for native execution on the current branch, or superpowers:subagent-driven-development if selected. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an offline 5 min / 1 day switch with the viewer’s two daily panes and a full trade window for exit review.

**Architecture:** Extract the daily renderer for use by the viewer and report. Enrich the daily chart input from the already fingerprinted cache and embed it separately for lazy decoding. Keep timeframe and trade selection in the report controller.

**Tech stack:** Python, TOML, the existing bundled Lightweight Charts library, JavaScript, pytest and Playwright.

**Spec:** [Daily trade chart design](../specs/2026-11-30-report-daily-trade-chart-design.md)

## Global constraints

- Work on the current branch and preserve the existing local edits, configs, cache files and reports. Capture the initial worktree diff and baseline before implementation. Stage only this feature’s hunks if committing a file with pre-existing edits.
- The initial view is five-minute. The completed report works offline and creates and decodes the daily view on its first use.
- The daily window for a closed trade is 20 scheduled NYSE sessions before entry, the full holding period, and 40 scheduled NYSE sessions after exit. Display coverage shortfalls and gaps.
- Daily data and configurable daily EMA and ATR/Close SMA periods are for chart display. Use the same indicator calculations and pane behavior as the viewer.

## Review focus

- A prior snapshot can support a replay while missing chart-quality OHLCV or indicator metadata. It must still produce a usable five-minute report.
- Five-minute and daily chart instances must coexist without ID collisions. Opening the daily panes in a hidden container must size them correctly after switching.
- Selecting a trade in a different scenario must never attach stop events from the earlier scenario. A session-close exit uses the existing intraday candle anchor and the exact recorded execution time in details.
- Two stop changes on one session share a daily x-coordinate. Display only the final daily stop level and preserve each action’s exact time and value in details.
- A missing candle can coincide with a fill or a stop raise. Keep the execution detail and correct return navigation, and break the plotted stop line until the next usable candle.

### Task 1: Share the daily chart renderer

**Files:** create `equity_viewer/static/daily-chart.js` and a shared daily-pane markup fragment. Modify `equity_viewer/static/daily.js`, `daily.html`, `daily.css`, `equity_viewer/server.py`, and `tests/browser/test_equity_viewer_chart.py`. Keep shared static assets covered by existing package-data globs.

**Produces:** `createDailyChart(root, snapshot)` with `showMonth(month)`, `showRange(from, to, focusDate)`, and `setTradeOverlay(overlay)` operations. The snapshot contains `bars`, `missing_sessions`, `through`, and `settings` with `ema_period` and `atr_sma_period`. A local chart widget owns its legend, RID toggle, pane links and series. Keep the viewer’s current external IDs and CSS behavior. Use scoped elements and a separate ID prefix for the report instance.

- [x] Add a browser check that uses the shared renderer’s date-range operation to move both panes and verifies RID and ATR/Close hover values within the new window. Check the current viewer’s month navigation, singleton view and adjacent-sessions behavior through the existing tests.
- [x] Run the focused browser check and confirm the renderer interface is missing.
- [x] Extract the shared widget and load it through the existing viewer route. Keep the viewer’s fetch and month navigation in its controller. Implement an optional overlay with `fills` carrying `{date, price, side, selected}` and `stops` carrying `{date, stop}`; use the same `YYYY-MM-DD` dates as the candles. Draw price-aligned fill points and a step stop line. Expose the widget as a classic script so the standalone report can use it offline.
- [x] Run `.venv/Scripts/python -m pytest tests/test_equity_viewer_server.py tests/browser/test_equity_viewer_chart.py -q`. Review the user’s existing edits before committing any shared files.

### Task 2: Prepare and embed the daily chart snapshot

**Files:** `equity_backtest/backtest_5m.py`, `equity_backtest/report_5m.py`, `equity_backtest/static/report-5m.html`, `equity_viewer/indicators.py` if a shared adapter is necessary, and `tests/test_backtest_5m.py`.

**Consumes:** Task 1’s snapshot schema and shared assets. **Produces:** `daily_chart`, with the widget snapshot fields plus ordered `session_dates` covering the daily cache and the report’s requested trade-window edges. Store it in a separate `application/json` script element `report-daily-data`. Keep the existing `report-data` schema apart from the added chart settings.

- [x] Add a runner test that compares report chart data and viewer enrichment with the same snapshot, including a missing session and nondefault indicator periods. Add a separate replay-valid legacy cache fixture with no chart metadata, an unusable OHLCV row and an invalid stored indicator. Assert a usable candle with an invalid stored field stays visible with that field blank, the unusable row becomes a reset gap, and accepted five-minute inputs and fingerprints match the existing replay. Include an empty chart dataset and invalid period settings.
- [x] Run the focused runner tests and confirm the daily payload or settings are missing.
- [x] Extract chart data from the same parsed daily snapshot used for replay and keep its existing fingerprint. Normalize chart-ready rows and calculate missing scheduled sessions from cache dates and valid cutoff metadata. Use the viewer enrichment for all derived indicator fields. Add positive integer `[chart].daily_ema_period = 50` and `[chart].daily_atr_sma_period = 60` defaults. Include the NYSE dates needed to count exactly 20 before and 40 after even when the daily cache is short.
- [x] Embed the shared daily widget assets and separate JSON in the report writer using the current script-escaping and offline packaging conventions. Preserve the five-minute report for payloads without daily data. Run `.venv/Scripts/python -m pytest tests/test_backtest_5m.py tests/test_equity_viewer_server.py -q` and check the serialized daily payload is separate and valid JSON.

### Task 3: Connect timeframe switching and trade review

**Files:** `equity_backtest/static/report-5m.html`, `report-5m.css`, `report-5m.js`, `tests/browser/test_report_5m.py`, `README.md`.

**Consumes:** Task 1’s widget interface, Task 2’s separate daily snapshot, and the existing trade and open-position records with `stop_adjustments`. Keep existing five-minute navigation as the sole path back to a selected fill.

- [x] Add browser coverage using a closed trade lasting over a month, an open position, and a session-close exit. Assert 20 dates before and 40 after using the NYSE calendar across a holiday. Verify both pane ranges, upper/lower overlays, and which fill is selected. Verify empty or truncated coverage and missing fill sessions, two stop adjustments on one date, and that a same-entry trade with a different exit clears selection after a scenario change.
- [x] Add an offline browser check that starts in 5 min with no daily chart instances or decoded daily payload. Toggle to 1 day and verify the RID toggle and synchronized panes. Then return to the exact intraday fill, including the final candle anchor for a session-close execution.
- [x] Run the focused browser tests and confirm the report timeframe interface is missing. Add the switch and initialize the shared widget on first daily use. Maintain the selected trade and fill in the report controller, keyed by entry number and entry and exit timestamps. Compute the full trade range from the daily session calendar and show available coverage. An open position ends its initial window at the report mark.
- [x] Build the overlay from the actual fill prices and effective stop history. Project the last effective stop on each session from entry through exit or report mark. Break at a missing daily candle and resume at the applicable value. List exact ET executions and adjustments in the daily trade details. Route the trade and fill buttons through the active timeframe and use the existing intraday path for order audit event links.
- [x] Document the switch, window and chart settings. Run `.venv/Scripts/python -m pytest -q`. Compare the five-minute scenarios, coverage, input fingerprints and benchmark with the baseline. Generate a fresh full SPY HTML at a separate path, open it offline, verify the 20/40 window on a long trade, and measure file size and initial load time. Run `git diff --check` and record the verification results.

## Verification

- Viewer and report browser tests cover two-pane range synchronization, the RID toggle, and daily history gaps. The independent review reproduced two legacy-cache edge cases. The report now preserves valid daily candles when the optional cutoff is out of range and blanks nonfinite derived values before encoding.
- The full pytest suite passed 403 tests. The IBKR history test emitted one dependency deprecation warning. `git diff --check` passed.
- The full SPY run matched the pre-feature scenarios, coverage, input fingerprints, and benchmark. The report at `output/SPY_5m_daily_trade_view.html` is 74,614,545 bytes. Offline Edge opened it in 2.56 seconds. The first daily switch took 3.89 seconds in the same check. The December 20, 2011 to April 9, 2012 trade showed all 20 prior and 40 following sessions, and the five-minute chart returned to the 09:30 ET exit.
