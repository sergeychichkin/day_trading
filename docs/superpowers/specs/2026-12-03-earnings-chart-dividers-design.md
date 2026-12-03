# Earnings dividers on stock report charts

Use the archived earnings announcement dates to make earnings days easy to spot in stock backtest reports. Draw a translucent yellow divider behind the matching date on the daily chart and at the first regular-session candle of that same date on the five-minute chart. The divider marks the date; its position on the five-minute chart does not represent an announcement time. If the date has no candle, omit the divider from that chart rather than moving it to another date.

Embed the dates from the local stock earnings CSV in the HTML report so the charts work offline. A single **Earnings** toggle, on by default, controls both charts. Show it only when the report has earnings dates that can be plotted. Document the source, date placement, toggle, and what happens when data is unavailable.

**Approach:** Use the existing date-only CSV and the existing chart library. This matches the chosen announcement-date rule and the reference report's yellow styling without inferring release times or shifting the marker to a market-reaction date. The dividers are chart annotations and do not affect trades or orders.
