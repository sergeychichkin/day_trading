# Five-minute backtester Entry 2

The [prior-session Entry 2 design](2026-11-29-five-minute-entry2-prior-session-design.md) supersedes the setup and order rules below.

## Scope

Add a high-volume breakout setup to the managed-stop replay. Entry 1 and Entry 2 share one account, one working entry order, and one open position. Both entries use the current position sizing and the shared protective stop managed by Exits 3–5.

## Approaches

- **Selected.** Evaluate both setups while the account is flat and has no working entry order. The first setup that qualifies to submit gets the order. If both qualify on the same bear candle, Entry 1 gets priority. This lets Entry 2 submit while Entry 1 is still waiting for confirmation.
- **Alternative.** Reserve the next order for the first setup whose bull candle qualifies. An Entry 1 setup could then block Entry 2 for the rest of the session while waiting for confirmation.

## Setup and order

1. In the inclusive 10:30 a.m.–2:30 p.m. New York candle-start window, find a completed five-minute bull candle whose Volume Ratio is strictly greater than 5. Use the report's 20-bar volume SMA, including the signal candle and the existing prior-session warmup. Compare the unrounded ratio. A missing or zero SMA cannot qualify a candle.
2. Use the first subsequent bear candle in the same regular session. It can start after the bull window ends. A doji does not qualify. At the bear close, today's regular-session high so far must exceed the immediately preceding regular session's high. Both highs use verified five-minute bars. An equal or lower high, an unavailable prior high, or an unavailable plotted Daily Upper ends Entry 2 for the session and is recorded in the order audit.
3. At the bear close, fix the buy stop at the higher of today's plotted Daily Upper and the regular-session high so far plus 0.25 times the bear candle's five-minute ATR(20), rounded up to the tick. Fix the initial stop at the regular-session low so far minus 0.25 times the same ATR, rounded down to the tick. Include the bear candle in both extremes. Use the existing stop validation, share sizing, buying-power check, fill and slippage rules.
4. The order becomes eligible on the next regular-session bar. It can fill on the next NYSE session's 9:30 a.m. candle and expires before the 9:35 a.m. candle can fill it. Keep the trigger, stop and order size fixed until the order resolves. Apply the same shared-stop behavior as Entry 1 from the actual fill.

## Replay details

- Process existing orders and positions before evaluating completed-candle signals. While an order or position is open, neither entry may start a setup or submit. Discard unfinished setups on submission or at session end. Once the account is free, a later eligible bull candle can start a fresh setup, including later in the same session. Skip the exit candle and the candle that rejects a working order since each began with an occupied account. Expiry before a candle opens leaves that candle eligible. Apply the same occupancy rule to Entry 1-only runs and comparison scenarios.
- Keep Entry 1's existing VWAP, daily-level and setup rules. If an Entry 1 submission fails validation on the same candle that Entry 2 independently qualifies to submit, Entry 2 may submit. If Entry 2 passes its session-high and reference-level checks but cannot submit at the bear close, discard that setup and allow a fresh qualifying bull later in the window. Both entries use the same order and position lifecycle once an order is accepted.
- Keep the optional same-day-close and next-session-open comparisons as Entry 1 comparisons. Entry 2 participates in the managed-stop scenario.

## Configuration, report and docs

- Add an opt-in `[entry2]` section with `enabled`, `start_time`, `end_time`, `min_volume_ratio`, `entry_atr_buffer` and `stop_atr_buffer`. The shipped SPY config enables Entry 2 with the stated defaults. Existing configs without the section continue to run Entry 1 alone.
- In combined reports, show the enabled entries and their effective settings. Carry the entry label through the order audit and any open position or pending order shown at cutoff. Put a sortable **Entry** column first in the Executed Trades Log and show the entry number, `1` or `2`, in each row. Keep chart navigation and the volume-ratio legend. Give combined default output files their own name so they can coexist with Entry 1 reports.
- Update the README with both entry rules, settings, order expiry, shared-account priority, and the combined report command and output naming. Keep the replay offline on the current branch.

## Verification

Cover time-window boundaries, strict threshold comparison, missing and zero SMA, a bear after the bull window, session extremes through the bear close, and next-bar activation. Exercise both priority orders, a tie, occupied-account scenarios, expiry across sessions, and Entry 2 sizing and shared exits. Compare Entry 1-only results with Entry 2 disabled and account for changes from the shared occupancy rule. Check entry labels and settings in the generated offline report.
