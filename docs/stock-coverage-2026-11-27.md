# Stock history coverage through November 27, 2026

See the [combined coverage report](stock-data-coverage-2026-11-30.md) for the latest verified ranges from TWS and Sierra.

The audit covered all 20 stocks. 20 have a published replay range. TWS verified 92,841 sessions and the audit logged 342,529 missing or unusable five-minute slots.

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
- [Source and artifact hashes](../data/stock_history/stocks_2007_to_2026-11-27/manifest.json)
- [All sessions](../data/stock_history/stocks_2007_to_2026-11-27/audit/sessions.csv)
- [Every missing five-minute slot](../data/stock_history/stocks_2007_to_2026-11-27/audit/missing_5m_bars.csv)
- [Anomalies](../data/stock_history/stocks_2007_to_2026-11-27/audit/anomalies.csv)
- [All verified blocks](../data/stock_history/stocks_2007_to_2026-11-27/audit/verified_blocks.csv)
- [Sierra recovery and combined replay ranges](stock-sierra-recovery-2026-11-27.md)

## TWS replay ranges

| Stock | Verified | Eligible | Missing or unusable slots | Verified blocks | Replay range |
| --- | ---: | ---: | ---: | ---: | --- |
| QCOM | 5,003 | 5,008 | 83 | 6 | [2019-09-16 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/QCOM/config.toml) |
| GOOGL | 5,007 | 5,008 | 1 | 2 | [2009-09-29 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/GOOGL/config.toml) |
| MSFT | 5,006 | 5,008 | 17 | 3 | [2017-01-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/MSFT/config.toml) |
| ORCL | 5,007 | 5,008 | 1 | 2 | [2009-09-29 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/ORCL/config.toml) |
| INTC | 5,007 | 5,008 | 1 | 2 | [2009-09-29 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/INTC/config.toml) |
| CSCO | 5,006 | 5,008 | 17 | 3 | [2017-01-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/CSCO/config.toml) |
| AMZN | 5,007 | 5,008 | 1 | 2 | [2009-09-29 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/AMZN/config.toml) |
| AAPL | 5,007 | 5,008 | 1 | 2 | [2009-09-29 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/AAPL/config.toml) |
| NVDA | 5,006 | 5,008 | 17 | 3 | [2017-01-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/NVDA/config.toml) |
| TSLA | 4,128 | 4,130 | 40 | 2 | [2017-01-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/TSLA/config.toml) |
| META | 3,651 | 3,653 | 40 | 2 | [2017-01-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/META/config.toml) |
| AVGO | 2,721 | 4,355 | 126,912 | 2 | [2018-04-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/AVGO/config.toml) |
| AMD | 2,994 | 5,008 | 156,408 | 1 | [2015-01-02 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/AMD/config.toml) |
| MU | 4,253 | 5,008 | 58,540 | 2 | [2017-01-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/MU/config.toml) |
| NFLX | 5,005 | 5,008 | 18 | 4 | [2017-01-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/NFLX/config.toml) |
| JPM | 5,007 | 5,008 | 78 | 2 | [2007-02-09 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/JPM/config.toml) |
| WMT | 5,006 | 5,008 | 99 | 3 | [2009-07-28 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/WMT/config.toml) |
| JNJ | 5,007 | 5,008 | 78 | 2 | [2007-02-09 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/JNJ/config.toml) |
| XOM | 5,006 | 5,008 | 99 | 3 | [2009-07-28 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/XOM/config.toml) |
| PG | 5,007 | 5,008 | 78 | 2 | [2007-07-03 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27/replay/PG/config.toml) |
