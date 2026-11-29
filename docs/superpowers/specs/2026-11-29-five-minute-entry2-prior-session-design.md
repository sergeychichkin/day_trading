# Five-minute Entry 2 prior-session setup

The [volume and buy-stop update](2026-11-29-five-minute-entry2-volume-and-buy-stop-design.md) supersedes the volume qualification and buy-stop price below.

## Intent

Replace the current same-session Entry 2 with a setup that carries evidence of a high-volume bull candle and a close above Daily Upper into the next regular trading session. Apply it to the Entry 2 and Combined views using the existing managed-stop replay.

## Approaches

- **Selected.** Use completed prior-session bars to qualify today's setup. The opening candle establishes today's eligibility, and the first bear candle on which the account can submit an order triggers the attempt. If an earlier bear occurs while the account is occupied, keep waiting through the regular session.
- **Alternative.** Treat the first bear of the day as the only opportunity. An open position or overnight order on that candle would cancel the setup even if the account becomes free later. The user approved waiting for the first eligible bear.

## Rules

1. Use the immediately preceding NYSE regular session's verified five-minute bars. In the inclusive configurable **10:30 a.m.–2:30 p.m. ET candle-start window**, require at least one bull candle whose Volume Ratio is strictly above the configurable **5.0** threshold. Use the existing rolling 20-bar volume SMA including that candle and verified warmup when available. Also require that the session's final regular five-minute close is strictly above its validated plotted Daily Upper. A candle with a missing or zero SMA cannot qualify. A missing prior session or unavailable prior Upper prevents the setup.
2. The low of today's first regular five-minute candle must be strictly above that previous session's Daily Upper. Check it only once the candle closes, including if the account is occupied. Use the first eligible bear candle today, including that opening candle when it is bearish and eligible. An eligible candle is evaluated while the replay account is flat with no working order, under the existing occupied-candle rules. A doji does not qualify. There is no separate time window for today's bear.
3. At that bear close, fix the buy stop at today's regular-session high so far, including the bear candle, plus the configurable **0.25 × five-minute ATR(20)** buffer. Round up to the tick. Use the previous session's plotted Daily Upper for the initial stop, rounded down to the tick. Use the existing validation, position sizing and gap handling. Allow one Entry 2 submission attempt per session, including an attempt rejected by price or sizing validation. Entry 1 wins a same-candle tie. If Entry 1 submits, Entry 2 can wait for a later eligible bear after the account becomes free.
4. Use next-regular-bar activation and the existing expiry before the next NYSE session's **9:35 a.m. ET** candle. Manage a fill with the existing shared Exits 3–5.

## Replay, report and configuration

- Derive the prior-session qualification from the verified bars and existing plotted Daily Upper validation, and carry it into today's replay. Include any retained bars used for prior-session qualification or indicator warmup in the input fingerprints and coverage. A continuous replay and a replay starting on the setup day use the same market inputs for qualification when those inputs are available.
- Keep the Entry 2 trade-log signal anchored to today's opening candle, when the opening-low test becomes knowable. Record the prior qualifying bull candle and prior Daily Upper in the order audit so the two dates are visible. Document meaningful skips and keep the Entry 1, Entry 2 and Combined report choices.
- Keep the existing `start_time`, `end_time`, `min_volume_ratio` and `entry_atr_buffer` keys under `[entry2]`. Set the working SPY entry buffer to **0.25**. Remove the obsolete `stop_atr_buffer` from the shipped config and accept it with a deprecation warning in existing configs. Update the README and report execution text.

## Verification

Cover the strict comparisons and window endpoints, missing prior data, the qualifying first candle when bearish, a later eligible bear after an occupied opening, and a same-candle Entry 1 win. Verify the fixed prior-Upper stop, today's high and bear-close ATR, activation, expiry, and all three offline report views. Check Entry 1-only replay results against the baseline.
