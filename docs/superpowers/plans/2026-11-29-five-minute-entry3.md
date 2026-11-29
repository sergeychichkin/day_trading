# Five-minute Entry 3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans for native execution on the current branch, or superpowers:subagent-driven-development if selected. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add configurable Entry 3 to the five-minute backtester and document how to run and interpret it.

**Architecture:** Compute the completed daily setup in the runner and pass it to the existing shared order engine. Reuse entry identity on orders and positions to select the applicable exit rules. Show the existing standalone and Combined account replays through the offline report selector.

**Tech Stack:** Python 3.13, TOML, existing daily and intraday caches, pytest, Playwright, offline JavaScript report.

**Spec:** [Five-minute Entry 3 design](../specs/2026-11-29-five-minute-entry3-design.md)

## Global Constraints

- Work on the current branch and preserve the input caches and existing reports.
- Entry 3 is opt-in. Default EMA period is 20, ATR/Close SMA period is 60, and entry ATR multiplier is 0.25. Wilder ATR period is 20 on both timeframes.
- Only the completed preceding NYSE session can qualify the daily setup. Today's opening price and opening candle low impose no setup filter.
- One attempt per session, next regular-bar activation, and expiry at 9:35 a.m. ET the next NYSE session. In Combined, take the first valid submission in entry-number order.
- Entry 3 uses the initial protective stop and enabled Exits 4 and 5. Existing entries retain their exit rules. Legacy exit comparisons run Entry 1 alone.

## Review Focus

- A constant, nonzero ATR/Close series is exactly at the threshold. The average must include the same session and equality must fail.
- A missing day resets both indicators. An unchanged EMA retains its previous color, and a neutral-to-green transition does not qualify.
- A selected replay may start at the publication boundary. Verify the prior open from retained bars when available and record those bars in replay provenance.
- If the rounded Daily Upper is at or above the trigger on the first eligible bear, reject that attempt. A later bear does not retry it.
- An overnight Entry 3 fill must retain entry identity through a later holding-day exit check. It can raise its stop through Exit 4 or 5, but cannot queue an Exit 3 raise.

## File Map

- `equity_backtest/replay_5m.py` owns Entry 3 settings and the qualified prior-session record, order processing and exit routing.
- `equity_backtest/backtest_5m.py` owns TOML validation, daily indicators and level validation, case construction, data provenance and output naming.
- `equity_backtest/static/report-5m.js` owns the Entry selector, summary and execution text. `README.md` documents the configuration, rules and report.
- `tests/test_replay_5m.py`, `tests/test_backtest_5m.py`, and `tests/browser/test_report_5m.py` cover the engine, runner and report respectively.

### Task 1: Entry 3 order and position lifecycle

**Consumes:** Existing `EntrySettings`, `_prepare_entry`, `_fill_entry`, `_size` and `StopCandidate`.

**Produces:** Frozen `Entry3Settings(enabled=False, ema_period=20, atr_sma_period=60, entry_atr_buffer=0.25)` and `Entry3Prior(signal_time: int, upper: float, atr_close_ratio: float)`. Extend `replay_day` with optional `entry3: Entry3Settings | None` and `entry3_prior: Entry3Prior | None` keyword arguments. Use the prior daily close timestamp for `signal_time` and bear bar start timestamp for `bear_time`.

- [x] Add `test_entry3_opening_bear_below_prior_upper` using `tape`. Use an opening bear with high `104`, low `99`, prior Upper `100.009` and ATR `2`. Assert the submitted Entry 3 trigger is `104.50`, stop is `100.00`, shares equal `_size(104.50, 100.00, equity, account)[0]`, and the next bar is the earliest fill.
- [x] Add `test_entry3_invalid_stop_consumes_attempt` with rounded stop equal to trigger and a later bear with a higher session high. Assert exactly one Entry 3 rejection with `invalid_stop` and no submission.
- [x] Parameterize `test_entry3_waits_for_shared_account` over earlier valid and rejected Entry 1 or 2 attempts. Assert the lowest-numbered valid order wins a tie, a rejected attempt permits the next entry on the same candle, and Entry 3 can take a later bear once an earlier order or position resolves. The bar that began occupied cannot submit after a fill rejection or exit.
- [x] Add `test_entry3_overnight_lifecycle`. Use a final-bar bear with holiday or weekend adjacency. Assert the opening bar of the next NYSE session can fill, a high touch starting at 9:35 cannot, and entry number 3 survives a fill and subsequent stop execution. Parameterize a carried Entry 3 position over opening stop candidates from source 4 and 5. Assert each can raise the stop and a qualifying Exit 3 candle on holding day 3 queues no raise.
- [x] Run `python -m pytest tests/test_replay_5m.py -k entry3 -q`. Confirm the new cases fail at the missing Entry 3 interface or expected behavior.
- [x] Integrate Entry 3 into `replay_day` with the same `_prepare_entry` and subsequent fill path. Allow an Entry 3 bear to be evaluated outside the Entry 1 bull window. Consume its attempt only when `_prepare_entry` is called. Track its skips separately and use entry identity for gap rejection. Emit an Entry 3 qualification event carrying the prior timestamp, Daily Upper and ATR/Close ratio. Check `position.entry_number` before constructing an Exit 3 level for a carried position.
- [x] Run `python -m pytest tests/test_replay_5m.py -q` and commit the replay and tests once green.

### Task 2: Config, prior daily setup and scenario construction

**Consumes:** Task 1 settings, prior record and replay parameters, existing NYSE session iterator, daily snapshot and verified intraday bars.

**Produces:** `BacktestSettings.entry3` and `BacktestSettings.managed_entry3`. Extend `_daily_context(daily, end, rules, tick_size, *, entry3: Entry3Settings | None = None)` with optional completed prior-session Entry 3 facts in the returned daily context. Use those facts plus the preceding verified open when available to construct `Entry3Prior` for `replay_day`.

- [x] Add `test_entry3_config_and_scenarios` for absent, disabled and enabled sections, invalid boolean, nonpositive or noninteger periods, and negative or nonfinite buffer. Assert `entry1`, `entry3`, `trailing_stop` with Entry 2 disabled and `entry1`, `entry2`, `entry3`, `trailing_stop` with Entry 2 enabled. Assert the Combined numbers are `[1, 3]` and `[1, 2, 3]` respectively, and the default filename uses the corresponding entry numbers.
- [x] Add `test_entry3_daily_qualification` using contiguous daily OHLC fixtures and short configured periods after Wilder warmup. Assert a ratio below one qualifies only on a red-to-green day. Assert equality, rising without a flip, neutral-to-green, a missing day and an unwarmed or zero SMA fail. Include an unchanged EMA between a red day and a green day and assert the flat EMA retains red. Shift the cutoff to prove today's daily close cannot move the signal.
- [x] Add `test_entry3_prior_at_publication_boundary` following the retained-bar pattern in `test_runner_entry2_prior_at_publication_boundary`. Assert the retained prior session can supply the Upper validation input, a mismatch disqualifies, and any verified retained bars used for Entry 3 appear in coverage and the intraday hash. Assert a valid daily Upper is sufficient if the prior intraday open is unavailable. Compare overlapping replay dates where both runs have equivalent account state.
- [x] Run `python -m pytest tests/test_backtest_5m.py -k entry3 -q` and confirm the new tests fail at the missing TOML or runner support.
- [x] Add `_settings_entry3(data)` using the existing table, numeric and positive-integer validators. Use the same managed-mode gate as Entry 2. In a managed run, apply whichever of `[exits].exit4` and `[exits].exit5` are enabled to Entry 3 and always apply its protective stop.
- [x] Maintain the Entry 3 rolling normalized ATR values and configurable EMA in `_daily_context` during its chronological walk. Reuse the Wilder value already calculated there. Compare the normalized ATR to the rolling sum via strict cross-multiplication of exact representations of the computed percentage values, avoiding a summation artifact at equality. Calculate the EMA with the chart's SMA seed and direction rules. Keep all Entry 3 working values out of other entry filters and Exit 5's existing EMA20 rules.
- [x] Validate the Upper against its own daily open, using `_levels` with the verified prior intraday open when available. Wire the qualification into managed replay cases. Record retained input roles without double-hashing bars. Exclude temporary exact-arithmetic types from JSON, and add the configured Entry 3 parameters to the report payload. Build the default output name from enabled managed entry numbers. Preserve the prior case and output naming when Entry 3 is off.
- [x] Run `python -m pytest tests/test_backtest_5m.py tests/test_replay_5m.py -q` and commit the runner and tests once green.

### Task 3: Report, usage docs and integration checks

**Consumes:** Entry 3 settings and `entry_numbers` in the existing report payload. Uses the current `entry_number` fields in the audit and trade records.

- [x] Add `test_entry3_report_selects_standalone_and_combined` in `tests/browser/test_report_5m.py`. Use an Entry 3 enabled fixture with Entry 2 disabled. Assert the dropdown opens on Combined, offers Entry 1 and Entry 3, and switches to Entry 3 trades and equity. Assert Entry 3 execution text describes its own rules and has no Exit 3 summary. Add a fixture with both enabled and assert all four views appear.
- [x] Run `python -m pytest tests/browser/test_report_5m.py -k entry3 -q` and confirm it fails because the selector recognizes Entry 2 only or Entry 3 execution text is missing.
- [x] Generalize comparison detection to managed cases with more than one entry. Use the active case's `entry_numbers` to show Entry 3 configuration and execution rules. In Combined, describe priority and state which entries use Exit 3. Keep the existing numeric Entry column and order lifecycle overlays working for all configured entries.
- [x] Update `README.md` with a runnable `[entry3]` TOML example, defaults, the daily filters, opening-bear eligibility, sizing, expiry, applicable exits, and the report views and filenames. Show that `exit4 = true` and `exit5 = true` enable both daily stop reviews. Align the included SPY config description with the current `config/SPY.toml`.
- [x] Run `python -m pytest -q`. Compare an Entry 3 disabled replay against the pre-change baseline for cases, trades, stops, coverage and fingerprints. Generate a SPY report with Entry 3 in a temporary config and a fresh explicit output path when the local caches are available. Open it offline and verify the selector, audit and exit descriptions. Run `git diff --check` and commit the report and documentation changes after verification.

## Verification

- Full suite passed 329 tests. The offline SPY report for 2020-01-02 through 2021-03-31 showed all four entry selections and the Entry 3 qualification audit.
- With Entry 3 disabled, SPY scenarios, coverage, fingerprints and benchmark matched the pre-change run for 2008-05-05 through 2021-03-31.
- Independent review approved the feature with no actionable findings.
