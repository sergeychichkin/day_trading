# Entry 3 Initial Stop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans for native execution on the current branch, or superpowers:subagent-driven-development if selected. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Set the Entry 3 initial stop and size from the lower of the order session’s Daily Lower and the preceding session’s Daily Upper.

**Architecture:** Select the level once in `replay_day`, which already receives both inputs. Reuse the shared order preparation and carry the resulting stop and shares in the existing pending order. Use the submitted event detail for the source shown in the report audit.

**Tech Stack:** Python, TOML, pytest and the offline JavaScript report.

**Spec:** [Entry 3 initial stop design](../specs/2026-11-29-five-minute-entry3-initial-stop-design.md)

## Global Constraints

- Work on `main`. Preserve the local SPY config, existing report files, and the previous README edit about enabling Entry 3.
- Require both validated daily levels. Select the raw minimum at submission, round down to the tick, and require a positive stop strictly below the buy trigger.
- Calculate shares with the shared sizing logic. Carry the stop and shares across sessions. Retain 9:35 a.m. ET next-session expiry and enabled Exits 4 and 5.

## Review Focus

- A different Daily Lower on the fill day cannot change the order’s stop or size.
- A missing Daily Lower consumes the attempt even when the prior Upper is valid.
- The runner’s opening-price consistency check can withhold today’s Lower even when the daily row contains a numeric value.
- Levels can round to the same tick. Choose the raw minimum first and identify an exact raw tie in the audit.
- Entry 3 can still submit when today’s Daily Upper is unavailable and its Daily Lower is valid.

### Task 1: Replay, audit, and documentation

**Files:** `equity_backtest/replay_5m.py`, `equity_backtest/static/report-5m.js`, `README.md`, `tests/test_replay_5m.py`, `tests/test_backtest_5m.py`, and `tests/browser/test_report_5m.py`.

**Interfaces:** `replay_day` keeps its existing `session_lower` and `entry3_prior` arguments. `_prepare_entry` gains an optional keyword-only `stop_source: str | None = None`. The existing `OrderEvent.detail` field reports the source on a submitted Entry 3 order.

- [x] Extend the `entry3_day` test fixture with a default `lower=101`, preserving its existing prior Upper of `100.009`. Update the invalid-stop test so both candidate levels equal its trigger. Add `test_entry3_selects_and_sizes_from_lower_stop_level`, using trigger `104.50` and `(Daily Lower, prior Daily Upper, rounded stop)` cases `(99.009, 100.009, 99.00)`, `(101, 100.009, 100.00)`, `(100.009, 100.009, 100.00)`, and `(100.009, 100.008, 100.00)`. Assert the share count equals `_size` for the selected stop and that the submission identifies the raw minimum or both levels on a tie.
- [x] Add `test_entry3_missing_daily_lower_consumes_attempt` with two bearish candles and `lower=None`. Assert one Entry 3 rejection, `daily_lower_unavailable`, and zero submissions. Extend `test_entry3_overnight_lifecycle` with `lower=99.009` at submission and `lower=102` on the fill day. Assert the order uses `99.00` and the position keeps both the original stop and share count.
- [x] Give the runner and browser test fixtures a valid Monday Lower and omit Monday’s Upper. In `test_entry3_prior_at_publication_boundary`, keep the standalone trade’s `101.00` prior-Upper stop and add a separate case with a valid numeric Monday Lower but an opening-price mismatch. Assert that the mismatch leads to `daily_lower_unavailable`. In `test_entry3_report_selects_standalone_and_combined`, use a Monday Lower of `100.00`, assert that it sets the initial stop, and verify that both the execution text and the submitted audit row name the applicable levels.
- [x] Run `.venv/Scripts/python -m pytest tests/test_replay_5m.py tests/test_backtest_5m.py tests/browser/test_report_5m.py -k entry3 -q`. Confirm the new expectations fail against the prior-Upper-only rule.
- [x] Select the lower raw level in the Entry 3 branch of `replay_day` and pass the level and source to `_prepare_entry`. Use `Daily Lower`, `Previous session Daily Upper`, or `Daily Lower and previous session Daily Upper (equal)` for the audit source. Pass a missing `session_lower` through the shared missing-Lower rejection path. Preserve legacy event text for Entries 1 and 2. Reuse the existing tick flooring, comparison to trigger, and sizing.
- [x] Update the report execution text and README. Explain that the rule uses the order session’s Daily Lower, the preceding session’s Daily Upper, and the selected stop through any overnight fill. Explain the missing-Lower rejection and retain the existing audited daily level checks.
- [x] Run `.venv/Scripts/python -m pytest -q`. Recheck March 13, 2009 with `run` through that date, expecting the same `76.12` buy trigger and `74.14` initial stop in Entry 3 and Combined. Check `git diff --check` and commit only the changes for this revision.

## Verification

- All 337 tests passed after adding the review regression cases for an invalid prior Upper in direct replay.
- The March 13, 2009 SPY entry submitted at 76.12, filled at 76.13, and used the 74.14 prior-Upper stop in Entry 3 and Combined.
- Across the existing full SPY report range, both standalone Entry 1 and Entry 2 results and the data fingerprints matched the previous report. The May 30, 2008 Entry 3 order used the new Daily Lower stop of 139.52, compared with 139.92 in the prior report.
