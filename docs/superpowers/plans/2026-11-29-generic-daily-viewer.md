# Generic Daily Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Launch an offline daily viewer for one U.S.-listed stock or ETF, with the requested ratios, EMA overlay and synchronized volatility pane.

**Architecture:** `equity_viewer.daily` publishes the existing daily snapshot format. `equity_viewer.indicators` enriches cached data only for the viewer; `equity_viewer.server` serves it on localhost. The new browser page uses two synchronized charts with the existing bundled library; legacy SPY commands and routes keep their behavior.

**Tech Stack:** Python 3.13, Yahoo Finance via yfinance, pandas-market-calendars, standard-library HTTP server, Lightweight Charts 4.1.1, pytest and Playwright.

**Spec:** [Generic U.S. equity daily viewer](../specs/2026-11-29-generic-daily-viewer-design.md)

## Global Constraints

- Public package and commands use `equity_viewer`; require `--ticker` for the new commands and run one ticker per server. U.S.-listed stocks and ETFs only; use Yahoo ticker spelling for class shares.
- Both commands support `--cache` and default to `data/<lowercase-ticker>_daily.json`. Use completed U.S. regular sessions and existing unadjusted-for-dividends data.
- Leave the five-minute backtester, its snapshot format, and the old SPY commands/routes unchanged. No new chart dependency.
- Daily Wilder ATR(20), Volume SMA(20), default volatility SMA(60), default added EMA(50), and existing EMA(20). Positive integer `--atr-sma-period` and `--ema-period` affect only the viewer.

## Review Focus

- Late IPO and partial refresh: exclude prelisting dates; reject losing rows already installed.
- Foreign or wrong-kind instruments and wrong cache ticker: refuse to write or serve mislabeled data.
- Warmup across month boundaries or scheduled holidays versus actual missing sessions: retain continuity only for the former.
- Flat candles, zero-volume histories and insufficient warmup: display unavailable ratios as a dash, without suppressing legitimate zero ATR/Close %.
- A singleton month with no ATR warmup: both panes retain the same date and restore the same neighbors when context is requested.

---

### Task 1: Generic ticker and snapshot refresh

**Files:** Create `equity_viewer/__init__.py`, `equity_viewer/daily.py`, `tests/test_equity_viewer_daily.py`; modify `pyproject.toml`.

**Interfaces:** `normalize_ticker(value: str) -> str`; `cache_path(ticker: str) -> Path`; `load_snapshot(path: Path, ticker: str) -> dict`; `refresh(path: Path, now: datetime, *, ticker: str, download: Callable | None = None) -> dict`. The injected downloader takes `(ticker, start, through)` and returns `(frame, metadata)`; dates are `date`, frame has Yahoo OHLCV columns, and metadata includes `exchangeTimezoneName`, `exchangeName`, and `instrumentType`. `load_snapshot` raises `FileNotFoundError` for absent cache and `ValueError` for malformed or mismatched records.

- [ ] Add `test_refresh_stock_and_etf` with parametrized `("AAPL", "NMS", "EQUITY")` and `("SPY", "PCX", "ETF")` metadata and `America/New_York`. Assert normalized ticker is passed to the provider, saved schema is `yahoo-daily-v1`, and only the gap between the first available bar and `through` (including any tail) is reported. Assert `cache_path("BRK-B") == Path("data/brk-b_daily.json")`.
- [ ] Add `test_reject_non_us_or_non_equity`, `test_refresh_preserves_different_ticker_or_omitted_day`, and `test_load_snapshot_identity`. Assert LSE and index metadata are rejected, conflicting identity and a missing previously cached day leave installed bytes unchanged, and an untagged SPY snapshot is accepted for SPY but not AAPL. Check stale candidate and empty provider results leave installed bytes unchanged.
- [ ] Run `python -m pytest tests/test_equity_viewer_daily.py -q`; expect RED because the generic module is missing.
- [ ] Implement the interfaces and `main() -> int` with required `--ticker` and optional `--cache`. Use the existing calendar, OHLCV validation, snapshot generation and atomic publication logic as shared helpers; any additions at the shared boundary default to existing SPY behavior. Validate existing identity within the publication lock. For production data request `yfinance.Ticker(ticker).history` with daily regular-session, `auto_adjust=False`, and an exclusive end one day past `through`; validate Yahoo U.S. listing metadata and `EQUITY`/`ETF` before publication, not merely a USD currency. Accept Yahoo hyphenated ticker symbols and reject exchange suffixes and path separators.
- [ ] Include `equity_viewer*` in the setuptools package finder. Run `python -m pytest tests/test_equity_viewer_daily.py tests/test_spy_daily.py tests/test_acquire_history.py -q`; expect zero failures. Commit the task-owned files.

### Task 2: Local viewer data API and indicator calculations

**Files:** Create `equity_viewer/indicators.py`, `equity_viewer/server.py`, `tests/test_equity_viewer_server.py`; modify `pyproject.toml` for `equity_viewer = ["static/*"]`.

**Interfaces:** Consume `normalize_ticker`, `cache_path`, and `load_snapshot` from Task 1. Produce `enrich(snapshot: dict, *, ema_period: int = 50, atr_sma_period: int = 60) -> dict` and `make_server(port: int, *, ticker: str, cache: Path | None = None, ema_period: int = 50, atr_sma_period: int = 60) -> ThreadingHTTPServer`. `/api/daily` returns the snapshot plus `ticker`, `settings: {"ema_period": int, "atr_sma_period": int}`, and additional per-bar `volume_ratio`, `atr_close_pct`, `body_atr20`, `atr_close_sma`, `extra_ema` values (JSON numbers or `null`). An absent snapshot returns the selected ticker/settings with `bars: []`, `missing_sessions: []`, and `through: null`. An explicitly selected path is returned as `cache_override: str | null` to show the matching refresh command. A bad cache returns a JSON error, never bars labeled with the other ticker.

- [ ] Add `test_indicator_formulas_and_window_boundaries` with 80 synthetic consecutive trading sessions at O/H/L/C `98/102/98/100`, volume `100`. Assert `volume_ratio == 1`, `atr_close_pct == 4`, and `body_atr20 == 0.5` at the 20th bar; ATR SMA first equals `4` on bar 79; extra EMA first equals `100` on bar 50 and a later change follows the EMA recurrence. With periods `3` and `2`, assert EMA starts on bar 3 and ATR SMA on bar 21.
- [ ] Add `test_indicators_reset_at_missing_session_not_holiday`, `test_flat_zero_denominators`, and `test_api_serves_custom_settings_read_only`. Assert no warmup reset crossing a weekend/month or holiday, but a listed gap resets the rolling windows; flat zero-volume data has `atr_close_pct == 0`, `body_atr20 is None`, and `volume_ratio is None`. Assert API ticker/settings, same cache bytes after requests, absent cache response, wrong cache rejection, and nonpositive period rejection.
- [ ] Run `python -m pytest tests/test_equity_viewer_server.py -q`; expect RED because the generic API/calculations are missing.
- [ ] Implement `enrich` without editing the input, using `equity_backtest.execution.WilderATR`, the stored `volume_sma_20`, and the snapshot's `missing_sessions` to reset the new windows. Implement the localhost server and `main() -> None` with required ticker, optional cache, port default `8765`, and the two period flags. Register `/` → `/daily`, `/daily`, `/static/daily.js`, `/static/daily.css`, the existing base viewer stylesheet, the bundled chart library and `/api/daily`; Task 3 supplies the new assets. Keep existing localhost response headers.
- [ ] Run `python -m pytest tests/test_equity_viewer_server.py tests/test_spy_server.py -q`; expect zero failures. Commit the task-owned files.

### Task 3: Render both panes and document the viewer

**Files:** Create `equity_viewer/static/daily.html`, `equity_viewer/static/daily.js`, `equity_viewer/static/daily.css`, `tests/browser/test_equity_viewer_chart.py`; modify `README.md`, `qqq_viewer/EGM.md`, and `equity_backtest/static/vendor/EGM.md`.

**Interfaces:** Consume Task 2's HTTP payload and routes. Use `#chart` for price, `#volatility-chart` for the lower pane, `#month` for month selection and `#session-context` for singleton context. Expose the new ratio legend values as `#legend-volume_ratio`, `#legend-atr_close_pct`, and `#legend-body_atr20`.

- [ ] Add `test_daily_viewer_legend_and_series` and `test_two_panes_track_range_and_singleton`. Start the test API on port `0` using a tagged AAPL fixture with enough preceding bars for default warmup and one later singleton without warmup. Assert the ticker and configured EMA/SMA labels, ratio values, removed raw volume legend labels, retained volume series, separate percent scale, and both chart date ranges. Move the pointer in each pane and assert that the shared legend tracks its date; set or pan the range in each chart and assert the peer follows. Select the singleton then toggle context; verify matched ranges even when no volatility data is plotted. Verify the empty message shows the selected ticker and `equity_viewer.daily --ticker AAPL`.
- [ ] Run `python -m pytest tests/browser/test_equity_viewer_chart.py -q`; expect RED because the page assets are absent.
- [ ] Implement the generic page based on the existing month/coverage behavior. Keep the price-pane volume histogram and SMA. Align chart scale widths and synchronize logical ranges in both directions without feedback loops. Give both volatility series whitespace points on price dates without ATR data so they keep the same logical index; split valid line runs at gaps to avoid connecting across them. Subscribe hover from either pane to the shared legend and show `—` for null fields.
- [ ] Update the README and component notes with the new commands, URLs, cache paths/flags, formulas, periods, gap handling and SPY compatibility. Include a U.S. stock and ETF example. Do not change legacy data-maintenance instructions.
- [ ] Run `python -m pytest -q`; expect zero failures, including old SPY and five-minute browser suites. Run installed-module `--help` for both new commands; expect help to name `equity_viewer` and the documented options. Commit the task-owned files.
