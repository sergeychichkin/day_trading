# Five-minute Entry 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the high-volume Entry 2 setup to the five-minute managed-stop replay and identify each trade by entry number in the report.

**Architecture:** Extend the existing chronological replay with two independent setup states that share the existing order and position lifecycle. Pass the chart's volume SMA sequence to the replay and carry the winning entry number through its order, position, trade and audit events.

**Tech Stack:** Python 3.13, TOML, pytest, Playwright and the standalone HTML report.

**Spec:** [Five-minute backtester Entry 2](../specs/2026-11-28-five-minute-entry2-design.md)

## Global Constraints

- Work on the current branch. Use verified local inputs and keep the replay and report offline.
- One account, one working entry order and one open position. Entry 1 wins a same-bear tie between valid submissions.
- Entry 2 defaults to 10:30 a.m.–2:30 p.m. New York candle starts, Volume Ratio strictly above 5, and separate 0.25 ATR buffers for the entry and protective stop.
- Orders activate on the next regular-session bar and expire before the next NYSE session's 9:35 a.m. candle can fill them. Use the existing sizing, execution and Exits 3–5.
- Entry 2 participates in the managed-stop replay. Existing configs without an enabled Entry 2 and the optional legacy comparisons stay Entry 1 only.
- Preserve the existing volume legend edits and the local Entry 1 report when generating the combined report.

## Review Focus

- An overnight order that fills and stops out on the first candle blocks signals on that candle. Pre-open expiry leaves the candle at expiry eligible.
- An invalid Entry 1 stop on a tied bear leaves a valid Entry 2 order eligible.
- A later setup can use the current day's full range, including bars seen while an earlier trade or order occupied the account.
- An opening stop raise on an Entry 2 position carried from yesterday retains its exit source and entry number through the trade record.
- A prior close with 19 volume observations can complete the next day's first SMA. The report and replay use the same value even when the ratio displayed to two decimals rounds to `5.00×`.

## Task 1 — Replay and order lifecycle

- **Modify** `equity_backtest/replay_5m.py` and `tests/test_replay_5m.py`.
- **Consumes** aligned five-minute bars, ATR and chart volume averages, the current account and exchange calendar, and existing exit configuration.
- **Produces** `Entry2Settings(enabled=False, start_time=time(10, 30), end_time=time(14, 30), min_volume_ratio=5.0, entry_atr_buffer=0.25, stop_atr_buffer=0.25)`. Extend `replay_day` with optional keyword `entry2: Entry2Settings | None` and `volume_averages: Sequence[float | None] | None`. Add the integer field `entry_number` to `OrderEvent`, `PendingEntry`, `OpenPosition` and `Trade`, with Entry 1 defaults for existing callers. Keep `DayResult.completed_trades` a chronological tuple and preserve existing single-trade access.

- [ ] Before editing replay code, record the existing SPY Entry 1 payload by running the current CLI with `--config config/SPY.toml` and a new explicit report path in a temporary directory. Retain the embedded `report-data` for Task 2 and record the hash of the existing default SPY report for Task 3.
- [ ] Add `test_entry2_volume_and_bear_window`. Test both window endpoints, one candle outside each endpoint, a doji before the bear, and a confirming bear starting after 14:30. With 19 prior observations of 15 and current volume 95, assert no signal at exactly 5. Add volume 95.01 and assert it qualifies even though the ratio rounds to 5.00. Test missing and zero SMA.
- [ ] Add `test_entry2_order_uses_bear_close_range_and_atr`. Use session high 105, low 96 and bear ATR 1.01, and assert `trigger == 105.26` and `stop == 95.74` with a 0.01 tick. Place more extreme prices after the bear and verify the order stays fixed. Compare shares and budget with the existing sizing routine and assert the bear candle cannot fill the order.
- [ ] Add `test_entry_priority_and_fresh_setups` and `test_entry2_overnight_occupancy_and_exit_source`. Cover Entry 1 first, Entry 2 first, valid tie, invalid Entry 1 stop on a tie, a fresh setup after an Entry 2 validation rejection, an open position, an order pending, and a later eligible candle after release. Assert an occupied exit or rejection candle produces no signal. Use a Friday order that fills Monday at 09:30 or expires before the 09:35 bar can fill it. Assert a later Entry 2 setup uses session extremes from before the release. Verify the Entry 2 identity and Exit 3–5 stop-source handling on carried trades.
- [ ] Run `.\.venv\Scripts\python.exe -m pytest tests/test_replay_5m.py -q` and verify the new tests fail for missing Entry 2 support.
- [ ] Implement the two setup states in `replay_day`. Track the session range from the regular-session open and step past any candle occupied by an exit or working-order rejection. Evaluate only completed, eligible candles and discard competing unfinished setups when an order is accepted. Reuse `_size`, `_fill_entry`, `_advance`, `_finish` and existing stop validation and calendar handling. Keep Entry 1's existing one-attempt rules. Resume Entry 2 scanning from a later fresh bull within its window when eligible. Accumulate completed trades and realized equity in chronological order before sizing the next order.
- [ ] Rerun `tests/test_replay_5m.py`. Confirm the full file passes and any updated Entry 1 assertion reflects only the approved occupancy rule. Commit the replay change and its tests.

## Task 2 — Config and runner

- **Modify** `equity_backtest/backtest_5m.py`, `config/SPY.toml` and `tests/test_backtest_5m.py`.
- **Consumes** Task 1's `Entry2Settings`, `replay_day` keywords and `entry_number` records.
- **Produces** `BacktestSettings.entry2: Entry2Settings`, serialized settings under `settings.entry2`, effective entry numbers per scenario, and `entry_number` on entry-related events, trades, open positions and pending orders.

- [ ] Add `test_entry2_config_and_default_output` to cover a missing section, an enabled section with defaults, custom TOML times, a reversed or off-grid window, and invalid numeric or boolean values. Assert a combined default uses `<TICKER>_5m_entry1_entry2_<start>_<end>.html`, and the original Entry 1 default still applies when Entry 2 is disabled or the managed-stop scenario is off.
- [ ] Add `test_runner_entry2_uses_chart_sma_and_managed_exits`. Use `replay_files` with an Entry 2 market sequence. Test the retained prior-session SMA seed, missing per-session Upper or Lower, shared-stop processing, identity at cutoff, and Entry 1-only legacy scenarios. Compare Entry 1-only trades, events, cash and coverage with the baseline, allowing metadata additions and the approved occupied-candle differences.
- [ ] Run `.\.venv\Scripts\python.exe -m pytest tests/test_backtest_5m.py -q` and verify the new tests fail for missing config and runner support.
- [ ] Implement `[entry2]` parsing with the existing five-minute New York time grid and numeric validation patterns. Require finite nonnegative threshold and buffers and validate `enabled` as a boolean. Pass the existing `_volume_averages` result through to `replay_day` only when Entry 2 is active. Serialize the entry identity and settings, keep the daily snapshot contract, enable Entry 2 in `config/SPY.toml`, and choose the combined filename only for a combined run.
- [ ] Rerun `tests/test_backtest_5m.py` and commit the runner, config and tests once they pass.

## Task 3 — Offline report and docs

- **Modify** `equity_backtest/report_5m.py`, `equity_backtest/static/report-5m.html`, `equity_backtest/static/report-5m.js`, `tests/browser/test_report_5m.py` and `README.md`. Adjust `equity_backtest/static/report-5m.css` only if an existing selector relies on trade-column positions.
- **Consumes** the runner's `entry_number` and scenario settings.
- **Produces** a sortable first trade-log column headed `Entry` with values `1` and `2`, Entry 2 labels in the audit and cutoff states, and the documented SPY config and replay command.

- [ ] Extend the existing browser sorting coverage to assert the first column header is exactly `Entry`, rows show numeric `1` and `2`, and sorting works in both directions without breaking chart controls. Assert an Entry 2 audit event and cutoff state are labeled, the report shows effective settings, and the volume-ratio legend still works. Update index-based assertions to identify the intended column after insertion.
- [ ] Run `.\.venv\Scripts\python.exe -m pytest tests/browser/test_report_5m.py -q` and verify the new assertions fail before editing the report.
- [ ] Prepend `<th data-sort="entry_number">Entry</th>` and the numeric cell to every trade row. Use the existing numeric sort and default missing identities in older payloads to Entry 1. Show enabled entry settings per scenario and identify Entry 2 in audit, cutoff and chart context. Update the README rules, settings, priority, expiry and filename.
- [ ] Run `.\.venv\Scripts\python.exe -m pytest -q`. Generate the combined SPY report with `.\.venv\Scripts\python.exe -m equity_backtest.backtest_5m --config config/SPY.toml` and smoke-test the resulting HTML offline. Verify the first trade-log column, both entry numbers when trades exist for both, and chart legend. Verify the existing Entry 1 report was preserved. Review the final diff and commit the report and docs changes without including unrelated edits.
