# Five-minute Entry 4 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans for native execution on the current branch, or superpowers:subagent-driven-development if selected. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Entry 4 as a selectable replay with Entry 3’s execution rules and a prior-session fast-versus-slow EMA filter.

**Architecture:** Calculate the new daily signal in the existing chronological daily pass. Share Entry 3’s order preparation and account lifecycle with Entry 4. Keep separate entry identity in the replay, report and audit.

**Tech Stack:** Python, TOML, pytest and the offline JavaScript report.

**Spec:** [Five-minute Entry 4 design](../specs/2026-11-29-five-minute-entry4-design.md)

## Global Constraints

- Work on `main`. Preserve the existing SPY entry settings, input caches and report files.
- Entry 4 uses only completed prior-session data for both EMA checks. The fast EMA must turn red to green and finish strictly above the slow EMA on that session.
- Entry 4 shares `[entry3].start_time`, `entry_atr_buffer`, and `next_day_entry`, including when Entry 3 is disabled. It uses Exits 4 and 5 as configured and the same protective stop as Entry 3.
- Each standalone selects only that entry and starts with the configured balance. Combined shares one account and tries entries in number order.

## Review Focus

- A fast EMA can turn green while already above the slow EMA. An EMA crossover does not substitute for a color turn.
- Changing today’s daily close cannot affect today’s order. A gap or invalid row resets both EMAs, and a slow EMA still warming up cannot qualify.
- Entry 4 must respect Entry 3’s order settings even if Entry 3 is disabled or when the replay selects Entry 4 alone.
- A valid Entry 3 submission wins an account tie, and Entry 4 can still use a later eligible bear after the account frees up. A rejection does not reserve the account. When both attempts use the same invalid stop inputs, both rejections must be attributed correctly.
- Entry 4’s fills carry entry identity and stop settings through both expiry modes. On subsequent holding days it can use Exits 4 and 5 and must skip Exit 3.

### Task 1: Shared order and exit path

**Files:** `equity_backtest/replay_5m.py`, `tests/test_replay_5m.py`.

**Produces:** `Entry4Settings(enabled=False, fast_ema_period=20, slow_ema_period=50)` and `Entry4Prior(signal_time, upper, high, fast_ema, slow_ema)`. Add optional `entry4_prior` and `entry4_order_rules: Entry3Settings | None` keyword arguments to `replay_day`. Passing the latter enables Entry 4 in managed mode and supplies shared execution settings. Its `enabled` flag governs Entry 3 only.

- [x] Add `test_entry4_shares_entry3_order_rules`. Supply a qualifying prior setup and shared settings with `start_time=14:30`, `entry_atr_buffer=0.25`, and `enabled=False`. Assert an earlier bear cannot submit, the higher published prior daily high or Daily Upper can set the trigger, and the lower Daily Lower or prior Upper sets the rounded stop and share count. Parameterize `next_day_entry` and assert the exact expiry or carried fill as applicable.
- [x] Add `test_entry4_shared_account_priority` and expand carried-position tests. On a bear where both qualify, assert Entry 3 submits first and Entry 4 can use a later free bear. With the order-session Daily Lower missing, assert both entries record their own rejection. Assert an Entry 4 position cannot produce an Exit 3 adjustment on holding day 3 and can receive an Exit 4 or 5 raise.
- [x] Run `.venv/Scripts/python -m pytest tests/test_replay_5m.py -k entry4 -q` and confirm the new cases fail at the missing interface or behavior.
- [x] Extract the shared Entries 3 and 4 submission logic from `replay_day`, including audit event, stop selection, `trigger_floor`, and `next_day_entry`. Evaluate ready entries in number order and consume each attempt only when it tries to submit. Preserve Entry 3’s skip reason and audit values. Add optional prior fast and slow EMA values to `OrderEvent`. Apply only daily stop raises to carried Entry 4 positions. Use the existing sizing and fill model.
- [x] Run `.venv/Scripts/python -m pytest tests/test_replay_5m.py -q` and commit the replay and tests when green.

### Task 2: Daily qualification and settings

**Files:** `equity_backtest/backtest_5m.py`, `config/SPY.toml`, `tests/test_backtest_5m.py`.

**Consumes:** Task 1’s settings, prior record and replay arguments. **Produces:** `BacktestSettings.entry4`, managed scenario 4, and optional numeric `prior_fast_ema` and `prior_slow_ema` in serialized events.

- [x] Add `test_entry4_daily_qualification` with short periods and controlled closes. For example, after a run of `100`, append `104, 103, 102.8, 104` with periods 2 and 3. Assert the last session turns green while fast was already above slow on the preceding session. Assert equality when periods match, rising without a flip, a slow average still warming up, and a missing or invalid daily row all fail. Change the order session’s daily close and assert its prior signal is identical. Include enabled Entry 3 with a distinct EMA period and check its prior signal against the Entry 3-only run.
- [x] Add `test_entry4_configuration_and_replay` with `[entry3].enabled=false`, an explicit later start and same-day expiry, and `[entry4].enabled=true`. Assert the setting values, case IDs `entry1`, `entry4`, `trailing_stop`, Combined entry numbers `[1, 4]`, a qualifying Entry 4 submission under the inherited settings, and no Entry 3 events. Verify absent `[entry4]`, invalid periods, and mixed Entry 3/4 scenarios. Reuse the retained-boundary fixture structure to check a valid prior open consultation and fingerprint role without double-counting bars.
- [x] Run `.venv/Scripts/python -m pytest tests/test_backtest_5m.py -k entry4 -q` and confirm the tests fail for the missing configuration or runner support.
- [x] Add `[entry4]` to TOML parsing with positive integer periods and an explicit boolean. Add the section immediately after `[entry3]` in `config/SPY.toml` with `enabled = false`, `fast_ema_period = 20` and `slow_ema_period = 50`.
- [x] Extend `_daily_context(..., entry4: Entry4Settings | None = None)`. Share the existing EMA update logic with Entry 3 while keeping independent state when periods differ. Use the same seed and update order. On qualifying Entry 4 days, retain `entry4_signal_time`, `entry4_fast_ema`, and `entry4_slow_ema` in the next session’s prior data. Keep the existing Exit 5 trigger and Entry 3 ATR ratio intact.
- [x] Validate the prior Upper and high with the same runner data as Entry 3. Use the same previous-open check and record `entry4_prior_open_check` for retained bars used in qualification. Wire standalone and Combined cases and default output names through `managed_entries`. Pass Entry 3’s execution settings to eligible Entry 4 cases, and use the bear date to attach the correct prior daily stats to Entry 4 trades. Omit unset new audit fields from serialized events.
- [x] Run `.venv/Scripts/python -m pytest tests/test_backtest_5m.py tests/test_replay_5m.py -q` and commit the verified config and runner changes.

### Task 3: Report, docs and integration

**Files:** `equity_backtest/static/report-5m.js`, `README.md`, `tests/browser/test_report_5m.py`.

- [x] Add `test_entry4_report_selects_standalone_and_combined` for Entry 4 with Entry 3 disabled and with both enabled. Verify the report opens on Combined, the Entry 4 selection shows its own trade rows and equity, and its audit includes both prior EMA values. Assert that the displayed execution rules use the shared start time and expiry, cite Exits 4 and 5, and omit Exits 3 and Entry 3’s daily volatility condition in the standalone Entry 4 view.
- [x] Run `.venv/Scripts/python -m pytest tests/browser/test_report_5m.py -k entry4 -q` and confirm it fails at the missing report behavior.
- [x] Extend the Entry selector to recognize Entry 4 even when Entry 2 and Entry 3 are off. Add Entry 4’s daily EMA summary and color-turn explanation. Reuse the Entry 3 order-rule text and scope the Exit 3 summary to Entries 1 and 2. Show both EMA values in Entry 4’s audit. Keep older report data readable without Entry 4 settings.
- [x] Add the opt-in example to the README and explain the relationship to `[entry3]`. Document the strict EMA checks, shared order parameters, and separate Entry 4 report view.
- [x] Run `.venv/Scripts/python -m pytest -q`. Compare a disabled Entry 4 SPY replay with a pre-change baseline. Generate a fresh SPY verification report using a temporary config with Entry 4 enabled and verify its audit and selector offline. Run `git diff --check` and commit the report and documentation changes after verification.

## Verification

- All 377 tests passed after the independent review fix for exact EMA equality across different periods.
- With Entry 4 disabled, the SPY scenario payloads, benchmark, coverage and input fingerprints matched the pre-change replay from 2008-05-05 through 2026-11-24.
- The temporary SPY report with Entry 4 enabled opened offline and showed 48 standalone Entry 4 trades, all five selections, both prior daily EMA values in the audit, and the inherited 14:30 ET start and same-session expiry.
