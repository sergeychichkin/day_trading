# Five-minute Entry 2: volume filters and buy-stop floor

**Status:** Approved; not implemented.

## Intent and approach

Require confirmation from both daily and five-minute volume in the preceding regular NYSE session, and prevent the Entry 2 buy stop from being placed below that session's close. Keep Entry 1 and the shared exit rules unchanged.

- **Selected:** Add the daily volume check to the existing five-minute volume check. Both must pass.
- **Alternative:** Replace the five-minute check with the daily check. This would allow a high-volume session to qualify without a high-volume bullish five-minute candle.

## Entry 2 rules

1. In the immediately preceding regular NYSE session, require daily volume divided by its 20-session daily volume SMA to be strictly greater than `1.0`. Include that session in the SMA. A missing or zero SMA does not qualify.
2. In that same session, keep the existing bullish five-minute candle check: at least one candle starting in the configured window (default 10:30 a.m.–2:30 p.m. ET, inclusive) must have volume strictly above the configured multiple (default `5.0`) of its 20-bar volume SMA, including that candle. The prior session's final regular five-minute close must still be strictly above its plotted Daily Upper.
3. Keep today's opening-low check and the first eligible bearish five-minute candle as the submission trigger. At that bear close, calculate the buy stop as `max(today's regular-session high through the bear candle + 0.25 × the bear candle's five-minute ATR(20), previous session's final regular five-minute close)`, then round up to the tick. Use the existing `entry_atr_buffer` setting, with `0.25` as the default and as the shipped SPY value. Keep Entry 2 disabled in the shipped SPY config.
4. Keep the initial protective stop at the previous session's Daily Upper. Existing sizing, one-attempt limit, Entry 1 priority on ties, next-bar activation, expiry, and shared exits remain unchanged.

## Documentation and checks

When implementation lands, update the README and report execution text to match. Verify that each volume filter independently blocks an entry, that a daily ratio of exactly `1.0` does not qualify, and that either price can determine the buy stop without using bars after the bear candle. Check that starting the replay on the setup day yields the same qualification as a continuous replay with the same prior data.
