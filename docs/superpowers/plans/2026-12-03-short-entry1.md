# Short Entry 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run a short-only mirror of Entry 1 and its configured exits using independent ticker settings and the existing verified market data.

**Architecture:** Carry explicit direction through the runner and order state, and reuse the existing order lifecycle, account accounting, and report. Compute directional levels and prices from the original market data; keep the long path and legacy report compatibility intact.

**Tech Stack:** Python, Decimal/Fraction arithmetic, TOML, Lightweight Charts, pytest, Playwright.

**Spec:** [Short-only Entry 1 backtest](../specs/2026-12-03-short-entry1-design.md)

## Global Constraints

- Keep the existing long command, ticker TOMLs, and results compatible. Short files are standalone and use `config/short/`.
- Short mode supports only Entry 1, the initial buy-to-cover stop, and the approved mirrored exit rules.
- Keep the backtest offline. Do not download or change market data. Do not model borrow availability, borrow fees, short-sale restrictions, or margin calls.
- All test configuration comes from test-owned fixtures, not editable ticker TOMLs.

## Review Focus

- A short breakdown can fail confirmation on equality then recover on a later bull only if the original setup has not already ended.
- Short fills, opening gaps, and ambiguous same-bar stops must move P&L in the right direction and keep costs nonnegative.
- A short stop improvement must never raise the cover stop; ties and timing match the long engine.
- First-run short generation uses the selected ticker's cache paths, including SPY and nested stock caches, but does not copy its long settings.
- The HTML must label sell-entry and buy-to-cover events correctly and keep trade navigation, earnings, and report output independent of the long report.

### Task 1: Mirror Entry 1 and the execution engine

**Files:** `equity_backtest/replay_5m.py`, `tests/test_replay_5m.py`.

**Interfaces:** Define `Direction = Literal["long", "short"]`. Append `direction: Direction = "long"` to `PendingEntry` and `OpenPosition`. Extend `replay_day(...)` with keyword arguments `direction: Direction = "long"` and `prior_uppers: tuple[float | None, float | None] = (None, None)`. In short mode the existing `session_lower` argument is the breakout reference, and `upper` is the initial stop reference. Preserve the argument meanings for long callers.

- [ ] Capture current SPY and AAPL long results before implementation for a later regression comparison. Capture coverage, scenarios, benchmarks, trades, entry breakdowns, and events using the current local configs read-only.
- [ ] Add `test_short_entry1_requires_strict_vwap_and_first_bull` to verify a bearish breakout, same-candle VWAP confirmation, a qualifying bullish pullback, rejection on VWAP equality, mirrored tick rounding, and the expected next-bar activation and 09:35 next-NYSE-session expiry. Run the test and confirm it fails before short support.
- [ ] Add `test_short_fill_costs_and_ambiguity` with unit-level short orders: a 200-share position with a 100 trigger, 105 stop, 99 raw opening fill and 0.01 slippage per side covers at 105.01, realizes -$1,206 after $2 fees, and records $200 entry gap and $4 slippage. Include a gap through a carried cover stop, an ambiguous intrabar entry/cover, profitable signed P&L and MFE/MAE, and positive share sizes within the gross exposure cap. Run the tests red.
- [ ] Implement directional Entry 1 selection, trigger and initial stop rounding, and order state. Reuse the existing timing and lifecycle. Apply adverse slippage by side; use the exposure cap without adding short-sale proceeds to equity or buying power. Reject nonpositive execution prices consistently.
- [ ] Add `test_short_exit3_lowers_cover_stop_on_next_bar` and `test_short_stop_selection_preserves_ties`: mirror the previous-session limit, holding-day window and eligibility; select the lowest tightening proposal, choose the lower exit number on equal proposals, and retain the previous source on an unchanged stop. Parameterize the existing legacy-exit checks with short cover cases at the correct close/next open. Verify these fail before implementing their directional behavior.
- [ ] Implement directional protective-stop touch, stop improvement, and legacy cover behavior in the shared engine. Run `python -m pytest tests/test_replay_5m.py -q`.

### Task 2: Connect short settings, daily exits, and the runner

**Files:** `equity_backtest/backtest_5m.py`, `config/short/common.toml`, `tests/test_backtest_5m.py`.

**Interfaces:** Append `direction: Direction = "long"` to `BacktestSettings`. The top-level TOML accepts `direction = "short"`. A positional short run resolves `config/short/<TICKER>.toml`. An explicit `--config` uses its declared direction; if `--short` is also supplied, the file must declare short. Emit `direction: "short"` in the short report payload. Add `prior_uppers` to short chart-session diagnostics while preserving `prior_lowers` for long runs.

- [ ] Add `test_short_cli_has_independent_settings_and_paths` with a temporary short template and test-owned ticker files. Assert first run copies the short template without changing the long config, pins the same data as an existing ticker file, and uses `_<short>_` naming (literal `_short_`). Verify the no-ticker `--short` route resolves SPY, missing or invalid templates create no files, an explicit long config is rejected with `--short`, and Entries 2–5 cannot run in a short TOML. Run the tests red.
- [ ] Add `test_short_runner_mirrors_daily_exit_proposals` with completed daily fixtures: Exit 4 triggers after the third bull and Exit 5 after a red-to-green turn; both use highest high plus configured ATR and round up at the next NYSE open. Cover a missing session resetting the streak and a disabled exit making no proposal. Add runner checks `test_short_rid_filter_uses_previous_session` and `test_short_open_position_mark_has_directional_pnl`. Run the new tests red.
- [ ] Add short CLI/config handling and an independent template with Entry 1 and the approved exit switches. For known tickers, reuse validated identity fields and cache paths from an existing ticker TOML without copying its strategy values. For other tickers use existing local bundle discovery. Resolve relative paths against the short file; preserve existing atomic first-run behavior.
- [ ] Make `_daily_context(..., direction: Direction = "long")` compute direction-specific streak and stop proposals. Reuse the two-session prior-level/open validation for Daily Upper in short Exit 3, retain the same Entry 1 RID filter, and use signed short mark-to-market P&L. Pass direction through the runner and report payload.
- [ ] Run `python -m pytest tests/test_backtest_5m.py tests/test_replay_5m.py -q`. Compare current long replay results with the pre-change snapshot; inspect any difference beyond additive direction metadata.

### Task 3: Identify short orders and fills in the report and documentation

**Files:** `equity_backtest/report_5m.py`, `equity_backtest/static/report-5m.html`, `equity_backtest/static/report-5m.js`, `tests/browser/test_report_5m.py`, `README.md`.

**Interfaces:** Absent payload `direction` means long. For `direction: "short"`, use **Short** in the report heading and summary, **Sell stop** for entry orders, and **Buy to cover** for exit fills. Keep existing chart prices in actual positive price units.

- [ ] Add `test_short_offline_report_labels_sell_and_cover` with a short run payload containing a closed trade and a stop adjustment. Assert the short heading, sell-stop line, cover markers, lowered-stop explanation, and trade navigation on both price charts. In a cutoff view assert pending sell-stop and open-short labels. Run the browser test red.
- [ ] Render the direction-aware order, trade and stop descriptions using the existing report and charts. Keep the long labels and the earnings overlays. Update the README with `AAPL --short`, the short settings path and template, the mirrored entry and exit rules, and the borrow/margin modeling assumptions.
- [ ] Run `python -m pytest -q`, JavaScript syntax checks, and `git diff --check`. Use an actual AAPL replay to verify short config generation and the offline report without overwriting the existing long report. Recheck unchanged long results.

## Implementation verification

All three tasks were implemented and verified. The review regressions cover exact sell-stop tick rounding, unrepresentable daily stop proposals, the distinction between an opening-price mismatch and a missing cover-stop reference, and directional gap-cost wording.

- Full SPY and AAPL long replay scenarios, coverage, benchmarks, and fingerprints matched their pre-change snapshots exactly.
- A first-run AAPL short invocation generated `config/short/AAPL.toml`. Its full offline report covered 2007-01-03 through 2026-11-27 and showed 120 closed trades and -$26,780.52 realized net P&L. Both chart views and the earnings control were verified.
- Final suite: 469 passed. JavaScript syntax checks and `git diff --check` passed.
