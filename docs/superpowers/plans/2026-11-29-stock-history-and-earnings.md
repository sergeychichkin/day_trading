# Stock History and Earnings Dates Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans for native execution or superpowers:subagent-driven-development if selected. Use the current branch and track steps with checkboxes.

**Goal:** Collect and audit Yahoo daily prices, Yahoo earnings announcement dates and TWS five-minute bars for the approved 20 stocks.

**Architecture:** Extend the existing preset-driven acquisition entry point and archive conventions. The stock preset freezes its own roster and cutoff in a new run directory. Yahoo earnings are independently resumable and join the same audit manifest as daily prices and TWS bars.

**Tech stack:** Python, `yfinance`, `ib_async`, SQLite, pytest and the repository exchange calendar.

**Spec:** `docs/superpowers/specs/2026-11-29-stock-history-and-earnings-design.md`

## Global constraints

- Use QCOM, GOOGL, MSFT, ORCL, INTC, CSCO, AMZN, AAPL, NVDA, TSLA, META, AVGO, AMD, MU, NFLX, JPM, WMT, JNJ, XOM and PG in that order.
- Freeze January 1, 2007 as the floor and the latest completed NYSE session as the common cutoff. Keep later listing dates and evidence separate from vendor gaps. Use GOOGL Class A throughout and preserve any documented contract-history boundary.
- Keep the original ETF command and existing run manifests usable. Use `data/stock_history/<run-id>` for stock runs and keep data artifacts out of Git. Work on the current branch.
- Collect native TWS regular-session five-minute `TRADES` bars. Preserve sources and per-attempt evidence. Keep the later Sierra pass and any earnings-based strategy changes out of scope.

## Review focus

- An existing ETF manifest has no preset field. Its original roster and directory must still resume.
- A stock run cannot silently resume with a different roster, cutoff, contract or provider option.
- Yahoo can return dates past the cutoff, duplicate dates, older pages in an unexpected order, repeated pages, or no table. Keep evidence and describe partial coverage.
- Completing TWS does not seal a stock run before the earnings stage has recorded its outcomes. Recovery can regenerate date files from archived pages without fetching them again.
- A price-basis conflict may break continuity after a split or contract transition. Report it with source evidence and publish only the latest verified uninterrupted range.

### Task 1. Stock preset and price acquisition routing

**Files:** `equity_backtest/acquire_history.py`, `.gitignore` if needed, `tests/test_acquire_history.py`.

**Interface:** `--preset stocks` selects a frozen 20-symbol manifest and the stock run directory. The omitted preset retains ETF behavior. Collectors and audit consume the manifest roster. `--stage daily|intraday|audit` retain their existing behavior for each preset.

- [x] Add `test_stock_preset_and_legacy_etf_resume` and `test_stock_resume_rejects_scope_changes`. Assert the exact roster and GOOGL identity, a later documented listing date, path confinement to the selected preset, the frozen cutoff, and compatibility with an ETF manifest without a preset field.
- [x] Run `python -m pytest -q tests/test_acquire_history.py` and confirm the new preset assertions fail.
- [x] Add the preset, freeze its inputs and pass the manifest roster to the daily, TWS and audit loops. Reuse the existing transport, price-basis check and replay publisher. Verify start dates from issuer, exchange or SEC records where the stock began trading after the floor. Record a validated contract transition in the coverage evidence when it limits provider history.
- [x] Re-run `python -m pytest -q tests/test_acquire_history.py`. Verify the new tests and existing ETF cases pass.

### Task 2. Earnings pages, date CSVs and run sealing

**Files:** `equity_backtest/earnings_history.py`, `equity_backtest/acquire_history.py`, `tests/test_earnings_history.py`, `tests/test_acquire_history.py`.

**Interface:** `collect_earnings(archive, tickers, floor, through) -> None` saves per-symbol `earnings/<ticker>.csv` with the single column `earnings_date` and a coverage summary. `--stage earnings` runs it independently for stocks and the stock `all` stage includes it. The stock audit hashes the date artifacts and includes each ticker’s earnings coverage.

- [x] Add `test_historical_dates_filter_and_deduplicate`, `test_pages_resume_and_stop_on_repeat`, `test_missing_or_failed_yahoo_page_records_partial_coverage` and `test_stock_audit_waits_for_earnings_outcomes`. Assert exact sorted dates in the requested window, omission of identifiable estimates and upcoming rows, no repeated request after a durable page, truthful terminal statuses, and no seal before all ticker outcomes are recorded.
- [x] Run `python -m pytest -q tests/test_earnings_history.py tests/test_acquire_history.py` and confirm the new tests fail.
- [x] Implement the earnings stage with the installed `Ticker.get_earnings_dates(limit=100, offset=...)` interface. Normalize Yahoo’s date in its reported calendar context without inferring a release time. Archive page dates, identifying metadata, request arguments and outcomes. Advance until reaching the floor or an evidenced boundary such as an empty or repeated page. Retain older failed-page evidence and distinguish a provider response with no table from verified historical completeness. Rebuild the output from archived pages and record count, first date, last date and stop reason for each ticker. Publish the stock seal only after all three dataset stages have recorded outcomes.
- [x] Re-run the targeted tests, then the full suite with `python -m pytest -q`.

### Task 3. Live collection, audit and documentation

**Files:** `docs/etf-history-acquisition.md`, `docs/stock-coverage-<cutoff>.md`, and run artifacts under `data/stock_history/`.

- [x] Probe Yahoo earnings for GOOGL and one later listing, plus a bounded TWS sample. Record Yahoo page shape and outcomes, the actual local TWS endpoint, qualified identity, timestamp grid and volume units. Keep the provider settings explicit in the run manifest.
- [ ] Start the stock run with `python -m equity_backtest.acquire_history --preset stocks --run-dir data/stock_history/<run-id> --port 7497 --volume-unit shares`, using the verified local port and unit. Monitor and resume from its archive if interrupted. Keep terminal provider outcomes and continue through the roster.
- [ ] Reconcile all 20 daily, earnings and intraday rows against the frozen scope. Validate date CSV counts, bounds and uniqueness, the missing-slot ledger, the complete verified-block inventory and the published replay configs with the existing offline verifier. Verify the pre-existing files against their recorded hashes and disclose any observed drift.
- [ ] Write the dated coverage report with all 20 tickers, actual date coverage and provider limitations, verified replay ranges and links to the gap and block ledgers. Verify links and run `git diff --check`.
