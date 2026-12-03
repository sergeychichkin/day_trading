# Short Entry 2 RID Breakdown Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an independently configurable daily RID breakdown setup to the shared short replay.

**Architecture:** Build signals from completed daily candles using the report's existing RID count and the replay's EMA and Wilder ATR implementations. Submit short Entry 2 after the intraday replay via the existing pending-order, sizing, and cover-stop engine.

**Tech Stack:** Python, TOML, Decimal/Fraction arithmetic, pytest, offline JavaScript, Playwright.

**Spec:** [Short Entry 2: Daily RID breakdown](../specs/2026-12-03-short-entry2-rid-breakdown-design.md)

## Global Constraints

- `enabled = false` by default. Long Entry 2 and short runs that don't enable Entry 2 keep their existing results.
- At most one working order or position in the shared managed short account. Legacy close/open comparisons still use only Entry 1.
- Use completed daily candles and verified five-minute fills. No new market-data sources or changes to the test user's TOMLs during automated tests.

## Review Focus

- Read the prior session's RID band before the breakdown resets it. Include the anchor and all range highs, including wicks above the band.
- A gap in daily history resets qualification; a breakdown on an EMA equality, band equality, or wrong RID age does not qualify.
- Thanksgiving, weekends, early closes, and replay cutoff do not shorten or extend the order's configured lifetime.
- A live Entry 1 order or position prevents Entry 2 submission; a live Entry 2 order cannot be replaced by Entry 1 or a later daily signal.
- Short Entry 2 never uses the long Entry 2 high-volume report labels or settings. Pending, open and closed results are distinguished.

### Task 1: Parse settings and identify the daily breakdown

**Files:** `equity_backtest/backtest_5m.py`, `equity_backtest/replay_5m.py`, `tests/test_backtest_5m.py`, `config/short/*.toml`.

**Interfaces:** Define `ShortEntry2Settings` with `enabled=False`, `fast_ema_period=20`, `slow_ema_period=50`, `rid_days=5`, `entry_atr_buffer=0.25`, `stop_atr_buffer=0.25`, and `valid_sessions=3`. Store it as `BacktestSettings.short_entry2`. TOML uses `[entry2]` for both directions; choose the parser using the declared direction. `_short_entry2_signals(snapshot: dict, end: date, settings: ShortEntry2Settings) -> dict[str, ShortEntry2Signal]` returns signals keyed by daily close date. A `ShortEntry2Signal` carries `low`, `highest_high`, `atr`, the matched `rid_days`, `rid_lower`, and both EMA values for the audit.

- [ ] Capture the full current SPY long and AAPL short Entry 1 scenarios, coverage, benchmark and fingerprints for the final regression comparison.
- [ ] Add `test_short_entry2_config` using a temporary TOML. Assert the seven defaults above, preserve long Entry 2 parsing, and reject non-boolean enabled, invalid EMA lengths or order, negative/nonfinite buffers, RID counts outside `0–24`, and nonpositive validity. Adjust the short Entry 1 CLI rejection test to use Entry 3 now that Entry 2 is supported. Run the tests red.
- [ ] Add `test_short_entry2_daily_signal_uses_completed_rid` with seeded ATR and EMA history, an anchor (`rid_days=0`), five extending closes, a higher wick inside the range, and a bearish close below the prior band. Assert exactly the breakdown date and the true highest high. Vary the breakout close to equality, make the candle bullish, vary the prior reading, remove a prior session, and check EMA equality/unready and inclusion of the breakdown close. Run the test red.
- [ ] Parse short Entry 2 settings and add an explicit disabled `[entry2]` section to `config/short/common.toml` and existing short ticker TOMLs lacking the table. Implement the daily signal scan from `daily_report_snapshot` candles and session dates. Reuse the existing EMA/ATR calculations, reset on missing sessions, use the existing previous candle RID fields, and compute the highest high over `rid_days + 1` prior candles and the breakdown candle.
- [ ] Run the short parsing and daily-signal tests and confirm all pass.

### Task 2: Submit, fill and manage the short order

**Files:** `equity_backtest/replay_5m.py`, `equity_backtest/backtest_5m.py`, `tests/test_replay_5m.py`, `tests/test_backtest_5m.py`.

**Interfaces:** `prepare_short_entry2(signal: ShortEntry2Signal, session: Session, activation_time: int, expiry_time: int, settings: ShortEntry2Settings, equity: float | Decimal, account: AccountSettings) -> tuple[PendingEntry | None, list[OrderEvent], str | None]` builds the existing `PendingEntry` with `direction="short"` and `entry_number=2`. Record the actual daily signal close, eligible open, expiry close, and signal indicator values. Include the short settings in the short report payload under `settings.short_entry2`.

- [ ] Add `test_prepare_short_entry2_rounds_prices_and_sizes`. With breakdown low `98.01`, range high `108.01`, ATR `2.02`, both buffers `0.25`, and $100,000 at 1% risk, assert sell trigger `97.50`, cover stop `108.52`, and `90` shares. Test separate buffers and rejection of a nonpositive trigger. Run red.
- [ ] Add `test_short_entry2_order_counts_nyse_sessions` with a Wednesday before Thanksgiving signal. Assert activation Friday at the regular open, expiry Tuesday at its regular close, no signal-bar fill, and a last-bar fill or expiry with Entry 2 attribution. Cover a pending order at replay cutoff, custom validity, another qualified signal during a working order, Entry 1 order/position blocking submission, and Entry 2 fills suppressing competing Entry 1 signals while occupied. Run red.
- [ ] Implement the daily sell-stop builder with exact tick rounding and shared `_size`. Add short Entry 2 to the managed entries only when enabled, leaving legacy cases on Entry 1. After intraday replay, submit when flat and no order remains; size from realized equity at close. Compute expiry from NYSE sessions beyond the signal window if necessary; do not replay additional entry bars past the cutoff.
- [ ] Feed Entry 2 fills through the existing short stop engine. Assert mirrored Exit 3 can tighten an Entry 2 position and an opening Exit 4 or 5 stop can cover it. Keep the breakdown based on actual fills and use the completed breakdown candle as the trade's daily reference. Run `python -m pytest tests/test_backtest_5m.py tests/test_replay_5m.py -q`.

### Task 3: Show the daily setup in the offline report

**Files:** `equity_backtest/static/report-5m.js`, `tests/browser/test_report_5m.py`, `README.md`.

**Interfaces:** Short reports use `settings.short_entry2` and identify short Entry 2 as a daily-close setup. Its selected signal points at the last regular five-minute candle. Keep the existing sell-stop and buy-to-cover markers and entry filters.

- [ ] Add `test_short_entry2_report_shows_daily_order_and_fills` with a daily signal, pending cutoff and eventual fill. Assert the EMA/RID settings and next-open/expiry audit, the last-candle signal marker, the sell-stop and cover markers, no long high-volume description, and Entry 2 present in the selector only after a fill. Run red.
- [ ] Render the short Entry 2 execution text and daily-close chart alignment using the existing daily-signal and order overlays. Update the README with the standalone short TOML example, count convention, strict comparisons, both buffers, order lifetime, and shared exits.
- [ ] Run `python -m pytest -q`, `node --check equity_backtest/static/report-5m.js`, and `git diff --check`. Verify the saved long and short Entry 1 baselines and smoke-run an actual stock with Entry 2 enabled in a temporary short TOML. Preserve the user's active settings and existing reports.

## Implementation verification

- The final suite passed **480 tests**, including exact tick rounding, Thanksgiving and extended expiry windows, working-order priority, all three stop sources, and the offline report.
- SPY long and AAPL Short Entry 1 matched the saved replay baselines exactly. With Short Entry 2 enabled only in a temporary TOML, AAPL submitted one Short Entry 2 order and recorded no Short Entry 2 fills.
- Review fixes preserve legacy disabled `[entry2]` tables in short TOMLs and expose structured EMA, RID, range, and daily ATR values in the order audit.
