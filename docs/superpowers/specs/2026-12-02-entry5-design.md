# Entry 5: Daily bear candle above the EMA

## Signal and order

- Use a completed NYSE daily candle whose close is strictly below its open and strictly above its close EMA. The EMA includes the signal candle; its default period is `50`.
- After processing the signal session’s five-minute bars, submit only if the account is flat and has no working entry order. Use the signal day’s high plus `0.25 ×` daily Wilder ATR(20) and round the buy stop up to the tick. Use the same daily ATR calculation as Exits 4 and 5.
- Set the initial stop to the lowest low of the signal candle and the preceding `stop_lookback_days` consecutive NYSE sessions, rounded down to the tick. The default `1` includes two candles total; `2` includes three. Require valid OHLC, EMA and ATR warmup, and the full stop lookback. Use Entry 1's position sizing and gap-fill checks. Fix the trigger, stop and share count at submission.
- Activate the order at the next NYSE regular-session open. Use five-minute bars to determine fills. If unfilled, expire at the close of the third following NYSE session, including an early close. Weekends and holidays do not count. If the replay ends first, show the still-working order without simulating fills after cutoff.
- Keep the original working order unchanged when another signal qualifies, and preserve the replay’s one-order, one-position rule in Combined. After expiry or a completed trade, a qualifying close can start a new order if the account is flat and has no working order. Once filled, use the initial protective stop and enabled Exits 4 and 5. Exit 3 does not apply to Entry 5.

## Configuration and report

Expose `[entry5]` in `config/SPY.toml` and the README with `enabled = false`, `ema_period = 50`, `entry_atr_buffer = 0.25`, and `stop_lookback_days = 1`. When enabled, Entry 5 gets its own scenario and participates in Combined. The report’s order audit identifies the daily signal, trigger, stop, activation and expiry; the charts use the existing fill and stop overlays. Use the signal candle as the trade’s daily reference even when it fills later.

## Approaches

- Extend the replay’s existing pending-entry lifecycle to carry an order across sessions. Submit at the completed daily signal and reuse the current five-minute fill model, account sizing and order audit. Keeping the original order preserves the intended three-session window. This is the selected approach.
- Replacing a working order on each new qualifying close would use fresher levels but changes the trigger, risk and expiry before the original order has had its full window. A daily-only fill simulation would be simpler but would lose the existing five-minute execution and exit behavior.

Update the README and verify strict EMA and bear checks, missing history, both lookbacks, the three-session window across a holiday or early close, unchanged working orders, day-three fills and expiry, Combined order priority, and Exit 3 exclusion.
