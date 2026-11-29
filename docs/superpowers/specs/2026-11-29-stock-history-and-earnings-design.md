# Stock history and earnings dates

Extend the existing collector to prepare price history for the five-minute backtester and save Yahoo Finance earnings announcement dates. The stock run covers QCOM, GOOGL, MSFT, ORCL, INTC, CSCO, AMZN, AAPL, NVDA, TSLA, META, AVGO, AMD, MU, NFLX, JPM, WMT, JNJ, XOM and PG. The price-history floor is January 1, 2007, with a later start for documented newer listings. Freeze the latest completed regular session when the stock run starts.

## Approach

The selected approach adds a stock preset and an earnings stage to the existing collector. One run manifest covers both providers and all three datasets. Individual stages can resume independently. A separate earnings downloader would provide a second entry point but would need its own scope and coverage reconciliation. Keep the existing ETF preset and resume behavior available and store the stock run in a new directory.

## What the collector saves

- **Yahoo daily.** Preserve OHLCV, adjusted close and corporate actions using the existing Yahoo adapter, and build the replay snapshot from the daily rows. Use the requested class A security for GOOGL. Record documented listing boundaries and provider or contract discontinuities when they affect the audit.
- **Yahoo earnings.** Page through `yfinance` earnings dates while Yahoo returns older rows, stopping at the requested floor or a recorded provider boundary. Save unique historical announcement dates as `YYYY-MM-DD` in a single-column CSV per ticker. Exclude dates beyond the frozen cutoff and rows identified by the provider as upcoming or estimates. Record page outcomes, earliest and latest dates, counts, and limitations such as empty, failed or repeated pages. Yahoo coverage may start later than the price history. Preserve the provider date evidence so the output can be reproduced.
- **TWS five-minute.** Reuse native regular-session `TRADES` history, exact qualified USD contracts, paced requests, retries and response archiving. Keep the five-minute bar and session gap ledgers, publish the latest verified replay range per eligible symbol, and list every earlier verified block. The later Sierra repair can use the exact gap timestamps and session dispositions.

## Verification and scope

Before the full run, check a bounded Yahoo earnings sample and TWS sample. Verify the stock roster and listing boundaries, the historical date filtering and pagination, and the preserved ETF resume path. Reconcile coverage for each data source after collection and check every published replay bundle. Update the download documentation and write a dated stock coverage report. This run stops at collection, audit and replay input publication. Sierra gap repair and backtester earnings rules are separate work.
