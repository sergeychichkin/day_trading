# Stock history coverage through November 27, 2026

Yahoo returned daily bars for every eligible trading session and 1,550 earnings dates across the 20 stocks. The interim TWS audit verified all 228 sessions per stock from January 2 through November 27, 2026, with zero missing five-minute slots. TWS is still collecting earlier years. [Interim five-minute audit](../data/stock_history/stocks_2007_to_2026-11-27/progress-2026/symbols.csv)

## Yahoo Finance coverage

| Stock | Daily first bar | Daily last bar | Daily bars | Earnings first date | Earnings last date | Dates | Paging outcome |
| --- | --- | --- | ---: | --- | --- | ---: | --- |
| QCOM | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-24 | 2026-11-04 | 80 | floor_reached |
| GOOGL | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-31 | 2026-10-28 | 80 | floor_reached |
| MSFT | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-25 | 2026-10-28 | 80 | floor_reached |
| ORCL | 2007-01-03 | 2026-11-27 | 5,008 | 2007-03-20 | 2026-09-10 | 79 | floor_reached |
| INTC | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-16 | 2026-10-29 | 80 | floor_reached |
| CSCO | 2007-01-03 | 2026-11-27 | 5,008 | 2007-02-06 | 2026-11-12 | 80 | floor_reached |
| AMZN | 2007-01-03 | 2026-11-27 | 5,008 | 2007-02-01 | 2026-10-29 | 80 | floor_reached |
| AAPL | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-17 | 2026-11-02 | 80 | floor_reached |
| NVDA | 2007-01-03 | 2026-11-27 | 5,008 | 2007-02-13 | 2026-11-17 | 80 | floor_reached |
| TSLA | 2010-06-29 | 2026-11-27 | 4,130 | 2010-11-09 | 2026-10-21 | 65 | no_table |
| META | 2012-05-18 | 2026-11-27 | 3,653 | 2012-07-26 | 2026-10-21 | 58 | no_table |
| AVGO | 2009-08-06 | 2026-11-27 | 4,355 | 2009-12-03 | 2026-09-02 | 69 | no_table |
| AMD | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-23 | 2026-11-03 | 80 | floor_reached |
| MU | 2007-01-03 | 2026-11-27 | 5,008 | 2007-04-04 | 2026-09-30 | 79 | floor_reached |
| NFLX | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-24 | 2026-10-20 | 80 | floor_reached |
| JPM | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-17 | 2026-10-13 | 80 | floor_reached |
| WMT | 2007-01-03 | 2026-11-27 | 5,008 | 2007-02-20 | 2026-11-19 | 80 | floor_reached |
| JNJ | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-23 | 2026-10-13 | 80 | floor_reached |
| XOM | 2007-01-03 | 2026-11-27 | 5,008 | 2007-02-01 | 2026-10-30 | 80 | floor_reached |
| PG | 2007-01-03 | 2026-11-27 | 5,008 | 2007-01-30 | 2026-10-22 | 80 | floor_reached |

Yahoo earnings coverage can omit real events. Tesla reported its second-quarter results on August 4, 2010, before the first TSLA earnings date returned by Yahoo for this run. The CSV contains Yahoo-listed dates. [Tesla announcement](https://ir.tesla.com/press-release/tesla-motors-reports-second-quarter-results)

## Evidence

- [Yahoo earnings paging receipts](../data/stock_history/stocks_2007_to_2026-11-27/earnings/coverage.json)
- [TWS collection log](../data/stock_history/stocks_2007_to_2026-11-27/download-retry.log)
- [Sierra fallback status](stock-sierra-recovery-2026-11-27.md)
