# Daily report fills and Entry 3/4 RID limit

Show the active scenario’s executed fills on the report’s daily chart so they can be reviewed without selecting trades one at a time. Give Entries 3 and 4 separate `max_days_in_rid_range` settings so their daily signal filters can be tightened independently.

## Daily chart

- Mark every executed entry and exit for the active scenario, including the entry for an open position. Use actual fill sessions and keep multiple fills on the same session. A fill without a daily candle stays accessible from the existing trade navigation.
- Keep the selected fill emphasized. Selecting a trade still shows its stop history and fits its existing review window; all other fills stay on the chart. Refresh markers on scenario changes.

## RID filter

- Read the same `0`–`24` daily RID count shown by the report, on the completed daily candle that triggered Entry 3 or 4. A count greater than the entry’s limit disqualifies the signal before it can submit an order; equality passes. The order and fill dates do not change the reading.
- Each setting defaults to `24`, which lets every available count through. Accept nonnegative integers, including `0`. If a signal candle has no chart RID reading, no count can exceed the limit; preserve its existing eligibility. Entries 1 and 2 and the exit rules are outside the scope of this filter.

## Approaches

- Reuse the report’s scenario trade records and daily chart overlay for markers. Reuse the enriched daily RID readings for the replay filter and trade log. This keeps each fill and count tied to the same data already shown in the report.
- A separate marker layer and a separate replay RID calculation would duplicate overlay behavior and the indicator’s one-cent, gap and reset rules. Use the shared data and overlay instead.

Update the README with daily chart behavior, both TOML settings, and the default, signal-date and equality rules. Verify scenario changes, selected and open trades, same-day fills, and counts below, equal to and above a tightened limit.
