# Daily RID Days in the Executed Trades Log

## Report behavior

- Replace the **Chart** column, including **Show entry** and **Show exit**, with a sortable numeric **Daily RID Days** column in the same position.
- Use the daily candle identified by the trade’s existing daily statistics. This preserves the signal’s daily reference when the entry fills in a later session.
- Clicking a trade row opens its entry. Make its existing **Exit time** a keyboard-accessible link to the exit. Both actions use the active chart timeframe. Preserve the existing fill navigation in the daily chart details and the open-position summary.

## Counting rule

Use the daily viewer’s RID rule. A session extends the active range when its daily close is strictly more than one cent inside both bounds and the range has room before its 25-session limit. Count consecutive qualifying NYSE sessions through the reference candle. The first qualifying close is 1. The candle that starts or resets a range shows 0, including an outside close, an exact buffer-boundary close, a reset at the limit, and the first usable candle after a data gap. As an example, a range that begins on Monday and contains Tuesday’s and Wednesday’s closes shows 0, 1, and 2. A missing or unusable reference candle shows an em dash and sorts after numeric values.

## Approaches

- Use the shared daily enrichment to expose the existing RID age minus one, and join the value into each report row by the existing daily reference date before writing the HTML. This keeps the daily chart and log on the same rule and keeps the report’s daily chart payload lazy. This is the selected approach.
- Calculate the streak again in the browser from the daily cache. This would require decoding daily history when the five-minute view opens and maintaining a second RID calculation.

The change is limited to report data and presentation. Document the count and navigation in the README. Verify an outside close, the one-cent boundary, the 25-session reset, a missing candle, the original daily reference for an overnight fill, numeric sorting, and entry and exit navigation in both timeframes.
