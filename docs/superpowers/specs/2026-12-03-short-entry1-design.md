# Short-only Entry 1 backtest

Add a short-only Entry 1 replay to compare the mirrored strategy with the existing long strategy. From the repository root, `python -m equity_backtest.backtest_5m AAPL --short` selects `config/short/AAPL.toml`. Generate a missing short ticker TOML by copying `config/short/common.toml` once and pointing to the ticker's existing verified price caches. Short files are standalone and identify their direction. A short invocation with `--config` requires an explicit short TOML. Include `short` in the default report filename and identify the direction in the report and terminal. Existing long commands and ticker settings retain their behavior.

## Short Entry 1

- In the configured window, the first bearish candle to close below Daily Lower starts the setup. Require session VWAP strictly below Lower and then the first bullish candle at or after confirmation, including a confirming bull. If VWAP is at or above Lower at that bull close, the setup ends. Use the same previous-session Daily RID limit and missing-reading rules as long Entry 1.
- Submit a sell stop at the session low through the bull minus the configured five-minute ATR buffer, rounded down to the tick. Use the signal session's Daily Upper as the initial buy-to-cover stop, rounded up. Require a positive trigger and a stop above it. Preserve next-bar activation and 9:35 a.m. ET expiry on the next NYSE session.
- Mirror gap fills, adverse slippage, same-bar ambiguity, and excursion measurements. Size from risk to the protective stop subject to the existing cash-cap setting as a gross exposure cap. A short position earns the difference between sell and cover prices, less modeled costs. Short proceeds do not expand buying power. The simulation does not model borrow availability, borrow fees, short-sale restrictions, or margin calls.

## Mirrored exits

- **Exit 3:** On the same eligible holding days and time as the long rule, wait for a bearish candle whose low is strictly above either valid prior Daily Upper. Propose its high plus half its five-minute ATR, rounded up; apply an eligible improvement on the next regular-session bar.
- **Exit 4:** Three consecutive daily bullish candles trigger the next-open stop review.
- **Exit 5:** A daily EMA20 turn from red to green triggers the next-open stop review.
- Exits 4 and 5 propose the highest high over the configured completed daily lookback plus the configured daily ATR buffer. Round up. The lowest eligible proposal tightens the cover stop; ties retain the long replay's precedence. Stops fill on an upward touch or at an adverse opening gap. The same-day close and next-session-open options also cover the short on their existing schedules.

## Approach

Use the existing command and shared execution and reporting code, with explicit trade direction. An independent short engine would allow shortcuts in the first implementation but would duplicate order timing, rounding, accounting, and reporting. Run the short strategy independently from the long account and allow only Entry 1 in this version. Document the short command, separate settings files, mirrored entry and exits, and modeling assumptions. Verify the mirrored rules with test-owned fixtures, and compare long replay output against a pre-change baseline.
