# Short Entry 2: Daily RID breakdown

Add a second short setup to the existing short replay. It shares one short account with Entry 1, uses the same position sizing and execution model, and applies the enabled mirrored Exits 3, 4, and 5. Long Entry 2 retains its existing rules.

## Signal and order

- At a completed daily close, require the fast close EMA (default `20`) to be strictly below the slow close EMA (default `50`). Both EMAs include the breakdown candle. Their periods are configurable; a signal requires both to be ready.
- The immediately preceding NYSE session must have a **Daily RID Days** reading at or above the configured minimum (default `5`), using the existing chart convention: the range anchor reads `0`. A bearish daily candle must then close strictly below that prior range's lower band.
- Submit a sell stop at the breakdown candle's low minus the configured entry buffer (default `0.25 ×` the breakdown candle's daily Wilder ATR(20)), rounded down to the tick. The initial buy-to-cover stop is the highest actual high across the prior RID range, including its anchor, and the breakdown candle, plus the independently configurable stop buffer (default `0.25 ×` the same ATR), rounded up.
- Submit only while flat with no working entry order, after processing that day's five-minute replay. The order is eligible from the next regular NYSE open through the third following regular-session close by default. Count trading sessions, including early closes. Fix the trigger, protective stop, and shares at submission. Entry 1 cannot replace a working Entry 2 order.

## Configuration and reporting

Add short-only `[entry2]` settings for `enabled`, both EMA periods, the minimum RID reading, both ATR buffers, and the number of valid sessions. Default `enabled` to `false` so existing short replays are unchanged until the ticker opts in. Short Entry 2 uses the managed replay; legacy close and next-open comparisons continue to use only Entry 1. Document how to enable Entry 2 and show its signal, working sell stop, fills, and exits in the existing short report. The performance breakdown includes it only if it actually fills.

## Approach

Use the existing daily RID series for qualification and the common short order engine for the three-session sell stop and cover exits. An intraday breakout would require defining a separate five-minute RID range and would change what a configurable five-day range means. The daily-close setup uses only completed information and matches the established RID reading.
