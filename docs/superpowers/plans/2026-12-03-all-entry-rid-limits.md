# Daily RID Limits for All Entries Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give each of the five entry rules an independently configurable daily RID limit.

**Architecture:** Reuse the runner's existing daily RID readings and calendar. Gate new setups at the runner boundary and let the existing order engine handle orders already submitted.

**Tech Stack:** Python, TOML, pytest.

**Spec:** [Daily RID limit for all five entries](../specs/2026-12-03-all-entry-rid-limits-design.md)

## Global Constraints

- Default and explicit SPY value: `max_days_in_rid_range = 24` in all five entry tables.
- Use an inclusive nonnegative integer limit; allow missing readings.
- Work on `main` and preserve the user's other SPY settings and existing reports.

## Review Focus

- A replay starting after a weekend or holiday still uses the immediately preceding NYSE session; a missing reading must not fall back to a stale one.
- Entry 5 must use the signal candle's reading, even where the prior reading would yield a different decision.
- A higher RID reading on a fill day must not cancel an already-working order.
- Entry 1 must use the same filter in managed and legacy replays.
- Existing TOMLs that omit the new settings and the SPY replay with explicit `24` should retain their behavior.

### Task 1: Add and enforce per-entry limits

**Files:** `equity_backtest/replay_5m.py` (entry dataclasses), `equity_backtest/backtest_5m.py` (validation, replay gating and settings payload), `tests/test_backtest_5m.py` (config and runner regressions), `config/SPY.toml`, and `README.md`.

**Interfaces:** Append `max_days_in_rid_range: int = 24` to `EntrySettings`, `Entry2Settings`, and `Entry5Settings`. Keep the fields in `Entry3Settings` and `Entry4Settings`. Each TOML table owns its value. The replay's order interfaces stay the same.

- [x] Extend the existing config tests to all five entries. Assert omitted values are `24`, each table can set `0` independently, and `-1`, `1.5`, `true` and `"1"` are rejected with `entryN.max_days_in_rid_range` in the error.
- [x] Extend the existing Entry 3/4 RID regressions with viable Entry 1, 2 and 5 setups. For a RID reading of `1`, assert submission at limit `1` and no submission or fill at limit `0`. Use a first replay day after a holiday or weekend with a preceding reading of `1` and a different current-day reading for Entry 1 and Entry 2. Verify Entry 1 under managed and legacy exits. For Entry 5, put the reading of `1` on the signal day and `0` on the prior day. Cover a missing prior reading that leaves a viable Entry 1 setup eligible and an already-submitted order that fills despite a higher reading on its fill day.
- [x] Run `python -m pytest tests/test_backtest_5m.py -k 'rid_limit' -q` and confirm the new cases fail for missing settings or filtering.
- [x] Extract the existing parser check into `_validate_rid_limit(values: dict, name: str) -> None` and use it for all five tables. Preserve omitted defaults and serialize the new values alongside the entry settings.
- [x] In `run()`, use the daily NYSE calendar to identify the previous session even on the first replay day. Use its RID reading to gate Entry 1's `entry1_enabled` and Entry 2's qualified prior before calling `replay_day()`. Keep Entry 3/4 on their existing completed signal references. Gate preparation of an Entry 5 order on the current signal-day reading. Use the inclusive comparison and allow missing readings throughout; leave pending entries and position management in the replay.
- [x] Add the explicit setting to `[entry1]`, `[entry2]` and `[entry5]` in SPY TOML, and update the README's RID section to cover all five entries, the two reference dates, and the fact that pending orders are not rechecked.
- [x] Run the RID tests, replay tests, `git diff --check`, and the full suite. Compare the full SPY Combined ledger and account history at `24` against the pre-change replay, excluding the newly added settings from the comparison. Report the known SPY defaults assertion separately if it still fails with the current config.

**Verification:** The full SPY Combined scenario matched exactly: 82 closed trades and $133,489.36 realized net P&L. The full suite had 433 passes and the existing SPY defaults assertion failed against the current config; it passed separately with the historical config. All 31 RID tests passed after strengthening the missing-session and pending-fill assertions in review.
