# Five-minute Entry 2 volume and buy stop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Require both previous-session volume filters and floor the Entry 2 buy stop at the previous session's final regular five-minute close.

**Architecture:** Reuse the runner's existing prior-daily volume statistic and verified five-minute bars in both qualification paths. Carry the verified close in `Entry2Prior` and apply it only to Entry 2 before rounding and sizing. Reflect the behavior in the offline report and README.

**Tech Stack:** Python, pytest, SQLite fixtures, TOML, JavaScript, Playwright.

**Spec:** [Five-minute Entry 2: volume filters and buy-stop floor](../specs/2026-11-29-five-minute-entry2-volume-and-buy-stop-design.md)

## Global Constraints

- Both volume checks are mandatory: prior daily volume / daily SMA(20) strictly greater than `1.0`, and the existing configurable five-minute bull window and volume threshold (defaults `10:30`–`14:30` ET inclusive and strictly above `5.0`).
- Both SMAs include the observation being tested. Reuse the existing daily indicator's calendar and missing-data handling.
- The existing prior-close-above-Upper, opening-low, first eligible bear, protective stop, sizing, priority, activation, expiry and exit rules stay intact.
- Use the existing configurable five-minute ATR(20) buffer with `0.25` in shipped SPY settings; keep SPY Entry 2 disabled.

## Review Focus

- Exact daily ratio of `1.0`, missing daily history, or a zero SMA: no qualification.
- Strong daily volume without a qualifying five-minute bull: no qualification.
- Replay-start and publication boundaries, including a holiday/weekend: identical prior qualification given the same verified inputs.
- A daily snapshot close that differs from the final regular five-minute close: only the latter sets the floor.
- A later higher candle: no retroactive change to the order placed on the bear's close.

---

### Task 1: Enforce both volume checks and the buy-stop floor

**Files:** Modify `equity_backtest/backtest_5m.py`, `equity_backtest/replay_5m.py`, `config/SPY.toml`, `tests/test_backtest_5m.py` and `tests/test_replay_5m.py`.

**Interfaces:** Add `close: float` to `Entry2Prior` after `bull_time`. Extend `qualify_entry2_prior(bars, volume_averages, upper, settings, *, daily_volume_ratio: float | None) -> Entry2Prior | None`. Extend `_prepare_entry` with keyword-only `trigger_floor: float | None = None`.

- [ ] Extend the existing replay qualification tests for a valid five-minute bull with `daily_volume_ratio` of `None`, `0.0`, `1.0` and `1.01`; assert only `1.01` qualifies. Preserve the five-minute exact-threshold and window tests with `daily_volume_ratio=1.01`. Assert a qualified result's `close == bars[-1].close`.
- [ ] Extend the replay order tests to assert that with a bear-close high of `105` and ATR of `1.0`, prior close `104.0` yields `105.25` and prior close `106.001` yields `106.01`. Assert the order event retains its price when a later candle trades higher and that the protective stop still uses the prior Upper.
- [ ] Extend `test_runner_entry2_prior_at_publication_boundary` using 20 valid daily sessions including Friday: use volume `100` for the first 19 days, vary Friday between `100` (reject) and `101` (qualify), and set Monday's volume low so it cannot accidentally satisfy Friday's check. Set Friday's final five-minute high and close to `110` and its daily snapshot close to `104` (with valid OHLC); assert the resulting pending order has `trigger == 110.0`. Keep the existing coverage, mismatched-open and missing verified-bar assertions. Seed other positive Entry 2 fixtures with qualifying daily history instead of weakening their assertions.
- [ ] Run `python -m pytest tests/test_replay_5m.py tests/test_backtest_5m.py -q`; verify the new cases fail before implementation.
- [ ] Update qualification to require the daily ratio and carry `bars[-1].close`. In the runner, look up `daily_stats` by the following regular session's date (the mapping stores *previous* stats under the current date); for retained bars before publication use `calendar[0].date`. Confirm the stats row's date matches the session being evaluated. Skip computing a carried qualification when there is no next replay session. Do not change the shared `_daily_context` return shape.
- [ ] Pass `entry2_prior.close` as `trigger_floor` in the Entry 2 caller only. Apply `max` before tick rounding and position sizing. Preserve ATR-unavailable handling and set `config/SPY.toml`'s `[entry2].entry_atr_buffer` to `0.25` without enabling Entry 2.
- [ ] Rerun the focused pytest command; expect both modules to pass. Commit only the task's files.

### Task 2: Update the user-facing strategy docs and report

**Files:** Modify `README.md`, `equity_backtest/static/report-5m.js` and `tests/browser/test_report_5m.py`.

**Interfaces:** Keep existing report fields and selectors. Render both volume requirements in the Entry 2 execution text, with the buy-stop multiplier from `settings.entry2.entry_atr_buffer`.

- [ ] Add browser assertions that Entry 2 execution text contains `daily volume` and `previous regular session’s close` (use the same apostrophe spelling in the JS and test). Assert Entry 1-only execution text omits both. Seed qualifying daily history in the browser fixture that asserts real Entry 2 trades.
- [ ] Run `python -m pytest tests/browser/test_report_5m.py -q`; verify the new assertions fail before updating report text.
- [ ] Update the report and README to describe both strict thresholds, which sessions/bars feed the averages, the buy-stop floor and the unchanged protective stop. Correct the README description of the shipped SPY config to say Entry 2 is disabled by default and how to enable it.
- [ ] Run `python -m pytest -q`; expect the full suite to pass, including the browser scenarios with the project's Playwright runtime installed. Commit only task-owned files.
