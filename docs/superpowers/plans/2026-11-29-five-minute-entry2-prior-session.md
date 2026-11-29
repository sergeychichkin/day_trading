# Five-minute Entry 2 Prior-Session Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Qualify Entry 2 from the previous regular session and place the buy stop after today's opening-low check and first eligible bear.

**Architecture:** Reduce each completed session to the validated Daily Upper and first qualifying bull timestamp. Carry that result into the next replay day and reuse the existing shared order, position, and exit logic. Report the opening-candle confirmation and the prior candle it depends on.

**Tech Stack:** Python 3.13, TOML, pytest, Playwright, and the standalone HTML report.

**Spec:** [Five-minute Entry 2 prior-session setup](../specs/2026-11-29-five-minute-entry2-prior-session-design.md)

## Global Constraints

- Work on the current branch and preserve the existing working-tree changes. Use verified local bars and the existing daily snapshot and NYSE calendar.
- Use the inclusive configurable 10:30 a.m.–2:30 p.m. ET candle-start window for the immediately preceding session. Require Volume Ratio strictly above 5.0, a final regular five-minute close strictly above its plotted Daily Upper, and today's opening-candle low strictly above that same Upper.
- Use today's first eligible bear and allow one Entry 2 submission attempt. Entry 1 wins a same-candle tie. Use next-bar activation, expiry before the next session's 9:35 a.m. ET candle, shared sizing, and Exits 3–5.
- Keep the Entry 1, Entry 2, and Combined views. Set the working SPY Entry 2 buffer to 0.25. Carry the existing selectors and volume legend into the regenerated report.

## Review Focus

- An early close shortens the prior signal window and supplies its actual final regular close. Weekends and holidays still use the immediately preceding NYSE session.
- A verified prior session retained before publication can qualify at 10:30 using SMA warmup from one additional verified session. A missing immediately preceding session prevents a setup even if an older session qualified.
- An occupied opening candle establishes the opening-low result. A later eligible bear may trigger only if that opening candle passed.
- A losing tie with Entry 1 leaves the Entry 2 attempt available after the account becomes free. An actual rejected Entry 2 submission consumes the attempt.
- A prior Upper immediately below a tick must round down correctly. The audit must identify the previous qualifying candle even if the resulting buy stop fills another session later.

---

## Task 1 — Qualify and replay the prior-session setup

**Files:** `equity_backtest/replay_5m.py`, `equity_backtest/backtest_5m.py`, `tests/test_replay_5m.py`, `tests/test_backtest_5m.py`.

**Interfaces:** Add immutable `Entry2Prior(upper: float, bull_time: int)` and `qualify_entry2_prior(bars: Sequence[FiveMinuteBar], volume_averages: Sequence[Decimal | float | None], upper: float | None, settings: Entry2Settings) -> Entry2Prior | None` in `replay_5m.py`. Replace `replay_day`'s Entry 2 keywords for today's SMA and previous high with `entry2_prior: Entry2Prior | None = None`. Add optional `prior_signal_time` and `prior_upper` to the Entry 2 confirmation event for the report. Omit absent fields from serialized events.

- [ ] Before editing replay code, capture the existing full-history report's Entry 1 scenario, input fingerprints and coverage from `#report-data`. Record the SHA-256 of the separate Entry 1 HTML file. Preserve the existing combined report until the rebuilt one is ready.
- [ ] Add `test_qualify_entry2_prior_window_and_strict_threshold`. Assert 10:30 and 14:30 qualify, 10:25 and 14:35 cannot, exact ratio 5 fails even for fractional volumes, and missing or zero SMA fails. Add `test_qualify_entry2_prior_requires_final_close_above_valid_upper` with a close equal to Upper, a missing or mismatched Upper, and an early close whose final bar decides eligibility.
- [ ] Add `test_entry2_first_bear_can_be_opening_candle`. With prior Upper 100.009, today's first bear low 100.02, high 105, and ATR 1.01, assert `trigger == 105.26`, `stop == 100.00`, and activation exactly 300 seconds after the opening candle starts. Assert the trade signal uses that opening candle and the confirmation event records the prior bull timestamp and Upper. Parameterize opening low at and below Upper and assert later candles cannot restore the setup.
- [ ] Add `test_entry2_waits_until_account_is_free`, `test_entry1_wins_entry2_tie` and `test_entry2_rejected_submission_consumes_attempt`. Exercise a bearish open under a carried or expiring order, a later eligible bear, an occupied opening that fails the low check, a valid Entry 1 tie, and invalid ATR on the first eligible bear followed by valid ATR on a later bear. Check that audit events stay in timestamp order and that Entry 2 uses the earliest later eligible bear after a valid Entry 1 order resolves.
- [ ] Add `test_runner_entry2_prior_at_publication_boundary`. Use the Friday after Thanksgiving as the prior half-day and Monday as the setup day. Qualify a 10:30 Friday bull using Wednesday warmup, require Friday's final bar above Friday Upper, and compare continuous and narrow-run market eligibility. Assert fingerprint coverage for retained inputs and no fallback to Wednesday when Friday is absent.
- [ ] Run `.\.venv\Scripts\python.exe -m pytest tests/test_replay_5m.py tests/test_backtest_5m.py -q`. Confirm the new tests fail for missing prior-session support.
- [ ] Implement `qualify_entry2_prior` with the existing decimal threshold comparison. In the runner, pass the saved prior qualification into each of today's Entry 2 replays before replacing it with today's completed result. Use `_levels` to validate the corresponding session's plotted Upper and `_verified_bars` for retained data. Seed the previous retained session's volume window from up to 19 bars of the session immediately before it where verified. Use separate warmup state for that scan and tag all additionally used retained bars in coverage without fingerprinting any session twice.
- [ ] Update `replay_day` to resolve today's opening gate from `bars[0]` only after its close, keep eligibility through occupied candles, and attempt on the first eligible bear when Entry 1 does not submit. Reuse the existing sizing, tick-up trigger, strict tick-down rounding for daily levels, and pending-order lifecycle. Record the opening signal at its close, the prior bull and Upper on that event, and an informative reason for skips. Keep chronological event ordering when account state extends beyond the opening candle.
- [ ] Replace tests of superseded Entry 2 behavior while retaining coverage for exact tick rounding, strict volume thresholds, sizing, fill-gap handling, expiry and shared exits. Run the two targeted test files again and verify they pass before committing the replay and runner changes.

## Task 2 — Config, report and documentation

**Files:** `equity_backtest/replay_5m.py`, `equity_backtest/backtest_5m.py`, `equity_backtest/static/report-5m.js`, `config/SPY.toml`, `README.md`, `tests/test_backtest_5m.py`, and `tests/browser/test_report_5m.py`.

**Interfaces:** Consume `prior_signal_time` and `prior_upper` on Entry 2 confirmation events. The surviving settings are `enabled`, `start_time`, `end_time`, `min_volume_ratio`, and `entry_atr_buffer`. Existing TOML can supply the ignored `stop_atr_buffer` key.

- [ ] Extend the config test to assert an old `[entry2].stop_atr_buffer` emits a deprecation warning and the setting is absent from effective parameters. Extend the offline browser fixture with a qualifying previous session and assert the three selection labels, the prior candle timestamp and Upper in the audit, the new execution text, and the numeric Entry column. Verify an overnight-filled Entry 2 trade still displays the opening-candle signal for its submission day.
- [ ] Run `.\.venv\Scripts\python.exe -m pytest tests/test_backtest_5m.py tests/browser/test_report_5m.py -q`. Confirm the new tests expose the old config or report behavior.
- [ ] Remove the unused Entry 2 stop buffer field. Accept and warn on the old TOML key, and remove it from `config/SPY.toml` while setting the Entry 2 buy buffer to 0.25. Update the report text and audit detail and document the new rules, compatibility behavior, and timing in the README. Identify the new design as the current setup when referencing the older spec.
- [ ] Run `.\.venv\Scripts\python.exe -m pytest -q`. Rebuild the full SPY report with `.\.venv\Scripts\python.exe -m equity_backtest.backtest_5m --config config/SPY.toml`. Verify all three views offline, recompute Entry 2's conditions and order prices against the report payload, and compare the Entry 1 scenario with the baseline. Explain any additional input fingerprints from verified retained bars and verify the separate Entry 1 report's hash. Commit only changes in the approved scope.
