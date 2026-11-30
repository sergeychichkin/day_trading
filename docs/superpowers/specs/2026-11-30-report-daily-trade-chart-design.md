# Daily trade chart in the five-minute report

## Purpose

Give the five-minute backtest report a daily view for examining trades that run for weeks or months. The view shows the complete holding period, the larger price and volatility trends, the protective stop history, and what followed the exit. It displays existing simulation decisions so the user can investigate possible exit changes.

## Approach

Embed daily chart data in the existing standalone HTML and share the daily viewer’s indicator and chart code. The report already reads the ticker’s Yahoo daily cache, and the viewer and report use the same bundled chart library. A separately implemented daily chart would also work offline but would duplicate indicator rendering and pane synchronization. A link to the local viewer would require a running server and would need a way to send it the selected report trade and stop history.

## Interaction

The chart toolbar gains a **5 min | 1 day** switch. The report opens in **5 min**. The daily panes initialize on the first switch to **1 day**. The selected entry scenario, trade, and fill remain selected when switching. Without a selected trade, **1 day** opens around the current chart date, using the viewer’s month navigation. The daily chart can pan or zoom across the available cache.

When reviewing a closed trade, the daily viewport includes the fill sessions, the entire holding period, and the following context:

```text
20 trading sessions before → entry → full holding period → exit → 40 trading sessions after
```

Count context in scheduled NYSE sessions, excluding the entry session from the 20 and the exit session from the 40. Show the available portion and a coverage notice when either edge runs out of data or the requested window contains missing daily bars. For an open trade, carry the window through its report mark and label the position as open. The post-exit window applies to closed trades.

Clicking a trade row or its **Show entry** or **Show exit** control in **1 day** selects the trade and fits the full daily trade window. The selected fill is emphasized. Switching back to **5 min** follows the report’s existing navigation to that fill and displays its exact execution time. A session-close fill points to the last five-minute candle, with the actual close time in the details. When a scenario changes, keep the selection only if the entry number and entry and exit timestamps match, including the absence of an exit for an open position. The chart uses the newly selected scenario’s record.

## Daily panes and trade overlay

- The upper pane uses the viewer’s daily candles, slope-colored EMA(20), additional close EMA, plotted Daily Upper and Lower, RID bands and toggle, volume, volume SMA, and price and indicator hover readings.
- The lower pane uses the viewer’s daily Wilder ATR(20) as a percentage of close and its SMA. It shows both values and their ratio in the legend. Pan, zoom, and hover synchronization follow the viewer’s behavior.
- Match the viewer defaults for the additional EMA and the ATR/Close SMA. Optional positive integer `[chart].daily_ema_period` and `[chart].daily_atr_sma_period` settings let a report match a viewer launched with custom periods. They apply to chart display.
- On a selected trade, mark the actual entry and exit sessions and prices and draw the simulated protective stop over the holding period. The stop starts at the original stop. A raise appears on its recorded effective session. For sessions with several actions, show the final stop effective that day and include the actual fills and stop changes with their New York timestamps in the trade details. Use the recorded stop on the exit session, including a gap fill at a different price. Separate displayed prices can differ between a daily candle and a five-minute execution.
- For a missing fill or stop-change session, keep the dated execution detail and make the five-minute fill link available. Break plotted lines at missing daily candles and resume with the last stop effective on the next available date. Daily indicators reset at gaps. Marker and stop placement use actual NYSE session dates, including around holidays and daylight-saving changes.

## Data and scope

- Use the same ticker’s daily cache already identified and fingerprinted by the replay. Derive the chart dataset from the same parsed cache content. Prepare indicators from available history before trimming or fitting a view so long warmups and ranges agree with the daily viewer.
- Embed the available daily cache history so the user can pan beyond the selected trade and see the full requested context. Daily bars can extend beyond the replay cutoffs for chart inspection. Keep daily data separate in the HTML so it can be decoded when **1 day** is first opened. Preserve the existing five-minute results, order audit, input fingerprints, and standalone report behavior when the daily view is closed. No browser network request or running server is required to open a newly generated report.
- Keep the report usable if the daily cache lacks chart-ready rows or metadata. Use the existing replay validation for replay inputs. For the chart, require the viewer’s valid OHLCV fields on an NYSE session. Treat scheduled sessions with absent or unusable OHLCV as missing and reset indicators at those gaps. Leave invalid or unavailable stored EMA(20), volume SMA, Daily Upper and Daily Lower values blank on otherwise usable candles. Compute the derived indicators through the same enrichment as the viewer. Use a valid cache cutoff when available, and derive coverage from dated observations and scheduled NYSE sessions for older caches without that metadata. Display a coverage notice when the daily view cannot be drawn. Build the shared chart component so the viewer and report can supply their own data and navigation.
- The report continues to simulate exits with the current strategy. The daily chart is for review of those exits. Existing generated HTML files can be recreated with the updated report generator.

## Verification

- Compare the viewer and report’s daily series and legends using the same fixture, cache gaps and indicator periods. Exercise the RID toggle and synchronized panes after switching both ways.
- Check a trade lasting longer than a month, including the full holding span and exact 20/40 trading-session boundaries. Verify a missing daily observation and a cache ending before the requested 40 sessions, plus same-session and open-position examples.
- Verify fill and stop-adjustment markers against the event ledger, including two actions on one session. Switch from the daily view to the exact intraday fill and verify selected trade and scenario preservation.
- Confirm that the generated report works offline, that five-minute outputs match the baseline, and that initial chart load does not initialize the daily panes. Measure report size and load time on the full SPY cache.
