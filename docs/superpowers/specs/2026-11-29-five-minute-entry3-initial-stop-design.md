# Entry 3 initial stop design

The five-minute replay will set Entry 3’s initial protective stop to the lower of the plotted Daily Lower for the order session and the plotted Daily Upper for the immediately preceding NYSE session.

## Approaches

Use both validated levels from the existing replay. Skip the order if either level is unavailable. This makes every submitted order use the minimum of two known levels. Falling back to the prior Upper would preserve some orders through daily data gaps, at the cost of sizing them without knowing whether the Daily Lower would have set a lower stop.

## Order behavior

- At the qualifying bear candle’s close, select the lower raw level and round it down to the configured tick. Require a positive rounded stop strictly below the buy trigger.
- Reuse the existing Daily Lower and Daily Upper validation. A missing or invalid order-session Daily Lower consumes the one attempt and appears in the order audit as a rejection. A missing or invalid prior Daily Upper continues to prevent qualification.
- Use the selected stop to calculate the order’s share count with the existing risk and cash caps. Carry the fixed stop and share count into any next-session fill. The order retains its existing next-bar activation and 9:35 a.m. ET expiry.
- Manage filled Entry 3 trades with the initial stop and enabled Exits 4 and 5. The Entry 3 signal rules and shared-account priority continue to apply.

## Documentation and verification

Update the README and report execution text. The order audit should identify which daily level supplied the initial stop. Verify orders where each level is lower, equal levels, missing or invalid Daily Lower, tick rounding and sizing, and an overnight fill that retains the order-session stop. Recheck March 13, 2009 against the SPY cache. The prior Upper of approximately $74.1452 is below the order-session Lower of approximately $74.7403, so the rule gives a $74.14 stop.
