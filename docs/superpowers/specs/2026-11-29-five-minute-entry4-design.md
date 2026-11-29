# Five-minute Entry 4 design

Entry 4 tests whether replacing Entry 3’s daily volatility filter with a fast-versus-slow EMA condition changes the results under the same order and exit rules.

## Approach

Use separate daily qualification for Entries 3 and 4 and share their order preparation and position management. A dedicated Entry 4 order path would duplicate the time window, stop selection, position sizing, fills and expiry. The standalone replays can compare the two filters directly with the same starting balance and execution settings.

## Daily qualification

- Use the immediately preceding completed NYSE session for both checks. The configurable fast EMA must turn red to green, and its value must be strictly above the configurable slow EMA on that session. The fast EMA may have been above the slow EMA before the color turn. The defaults are 20 and 50 daily sessions, respectively.
- Use the same close-based EMA calculation and color convention as Entry 3. A flat EMA retains its last color. Missing or invalid daily sessions reset the indicators. Both averages must be available, and equality fails the fast-versus-slow comparison.
- Keep the same prior daily high and validated Daily Upper inputs as Entry 3. Entry 4’s daily qualification uses the EMA checks. The existing five-minute ATR(20) still calculates the order buffer.

## Order and exits

- Share Entry 3’s configured `start_time`, `entry_atr_buffer`, and `next_day_entry` for the symbol, even if Entry 3 is disabled. Use the first eligible bearish five-minute candle and allow one attempt per session. The opening candle can qualify at a 9:30 a.m. ET start.
- At submission, set the buy stop to the highest of the order session’s regular-session high through that bear plus the buffer, the prior session’s high plus the same buffer, and the unbuffered prior Daily Upper. Round up to the tick. The initial protective stop is the lower of the order session’s Daily Lower and the prior Daily Upper, rounded down to the tick. Use the same level validation, stop validity check and sizing as Entry 3.
- Fix the order price, stop and share count at submission. Activate on the next eligible regular bar. Expire unfilled orders at 9:35 a.m. ET the next NYSE session when `next_day_entry` is true, or at the order session’s regular close when false. Manage filled positions with the initial stop and enabled Exits 4 and 5 using the existing exit rules.
- In Combined, share the account and use the first valid submission in entry-number order. When both entries qualify on the same bear, Entry 3 can submit first. Entry 4 can wait for a later eligible bear after the account frees up.

## Configuration, report and verification

Add a visible opt-in `[entry4]` section to the SPY config with `enabled = false`, `fast_ema_period = 20`, and `slow_ema_period = 50`. Document the shared execution settings in the README. When enabled, add an Entry 4 report view and include it in Combined. Show the qualifying daily session, both EMA values and the prior Daily Upper in the order audit. Use a separate Entry 4 indicator from Entry 3 when their configured periods differ.

Verify strict inequality, EMA warmup and reset, a qualifying flip while the fast EMA was already above the slow EMA, both expiry modes, shared pricing and protective stops, and same-candle account priority. Confirm that Entry 4 works when Entry 3 is disabled, that Entry 4 positions bypass Exit 3, and that the existing replays match their baseline when Entry 4 is disabled.
