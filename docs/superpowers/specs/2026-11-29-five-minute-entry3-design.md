# Five-minute Entry 3 design

Entry 3 tests a breakout after daily volatility falls below its recent average and the daily EMA turns up. It uses the prior session's Daily Upper as the initial protective stop. Today's opening price and opening candle low impose no setup filter.

## Approaches

Use the shared replay engine so Entry 3 orders use the same sizing, fills, expiration, and account occupancy as Entries 1 and 2. A separate engine would make a standalone Entry 3 replay possible but would duplicate order handling and require additional coordination to reproduce competition for cash and positions in Combined.

## Daily qualification

- Use the immediately preceding NYSE session. Compute `100 × daily Wilder ATR(20) ÷ close` and require it to be strictly below its SMA, including that session in the average. The default SMA period is 60 sessions. Missing data, insufficient warmup, and a zero SMA prevent qualification.
- Require the chart EMA color to change from red to green on that same session. Use the chart's close-based EMA calculation and color convention, including retaining the last color on an unchanged EMA. The default period is 20 sessions. Reset indicator state across missing or invalid daily sessions.
- Use the plotted Daily Upper from that session. Validate the level against its own daily open and apply the existing open-price consistency check when the prior intraday open is available. Today's open is irrelevant to this check.

## Order and exits

- At the close of the first eligible regular-session candle with `close < open`, submit a buy stop at the regular-session high through that candle plus `0.25 ×` its five-minute Wilder ATR(20), rounded up to the tick. The ATR multiplier is configurable. The opening candle can qualify. Fix the trigger at submission and allow one attempt per session.
- Round the prior Daily Upper down to the tick. Require a positive stop strictly below the rounded buy trigger and size using Entry 1's risk and cash caps. Use the shared fill model and activate on the next regular-session bar. Expire at 9:35 a.m. ET the next NYSE session, after the 9:30 candle has had a chance to fill.
- The account must be flat with no working order. For simultaneous qualifying setups, try entries in the order 1, 2, 3 and take the first valid submission. Entry 3 can wait for a later eligible bear candle when an earlier entry occupies the account. Apply the existing rules on when the account becomes eligible again.
- Use the initial protective stop and the existing Exit 4 and Exit 5 stop reviews for Entry 3, governed by their existing settings. Apply the Exit 3 holding-day trail only to positions from Entries 1 and 2.

## Configuration, report, and verification

Add an opt-in `[entry3]` section with `enabled`, `ema_period`, `atr_sma_period`, and `entry_atr_buffer`. Show an Entry 3 view with its own starting balance and include it in the Combined replay when enabled. Label its orders and trades with entry number 3 and record the prior daily qualification in the audit. Update the README and report execution rules.

Check strict threshold equality, indicator warmup and missing sessions, a qualifying opening bear even when its low is at or below the prior Daily Upper, tick rounding and invalid stops, next-session fill and expiry, shared-account priority, and Exit 4 and Exit 5 behavior with no Exit 3 raises for an Entry 3 position. Compare existing entry replays with Entry 3 disabled against the baseline.
