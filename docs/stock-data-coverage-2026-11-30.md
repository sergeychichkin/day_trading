# Coverage report for the 20-stock history run

Verified as of **14:37 Moscow time on November 30, 2026**. The data cutoff is **November 27, 2026**. All 20 stocks have an uninterrupted five-minute replay through the cutoff. The common backtest window across the full roster starts on **September 16, 2019**, which is QCOM’s current replay start.

## Coverage by source

| Source | Result |
| --- | --- |
| Yahoo daily | All eligible trading sessions are present for all 20 stocks. TSLA, META and AVGO start at their later listings. |
| Yahoo earnings | 1,550 historical announcement dates. Yahoo omitted Tesla’s August 4, 2010 release. [Tesla announcement](https://ir.tesla.com/press-release/tesla-motors-reports-second-quarter-results) |
| TWS five-minute | All 390 stock-year windows were processed. TWS verified 92,841 of 97,274 eligible sessions. The audit recorded 342,529 missing or unusable slots. |
| Sierra recovery | Five stocks checked. Sierra recovered 2,002 complete sessions and 110,554 usable five-minute slots on dates that still lack full-session coverage. |
| Best combined coverage | 94,843 eligible sessions verified. 76,725 five-minute slots remain missing or unusable across the full requested history. |

## Latest uninterrupted replay by stock

Each range ends on November 27, 2026. Missing-slot counts cover the full requested history, including dates before the replay start.

| Stock | Yahoo daily start | Earnings dates | TWS-only start | Best verified start | Missing slots | Sierra status |
| --- | --- | ---: | --- | --- | ---: | --- |
| QCOM | 2007-01-03 | 80 | 2019-09-16 | 2019-09-16 | 83 | Pending |
| GOOGL | 2007-01-03 | 80 | 2009-09-29 | 2009-09-29 | 1 | Pending |
| MSFT | 2007-01-03 | 80 | 2017-01-06 | 2017-01-06 | 17 | Pending |
| ORCL | 2007-01-03 | 79 | 2009-09-29 | 2009-09-29 | 1 | Pending |
| INTC | 2007-01-03 | 80 | 2009-09-29 | 2009-09-29 | 1 | Pending |
| CSCO | 2007-01-03 | 80 | 2017-01-06 | [2007-01-03](../data/stock_history/stocks_2007_to_2026-11-27_sierra/CSCO/eff0ae20b9794b03-slots/replay/CSCO/config.toml) | 0 | Checked |
| AMZN | 2007-01-03 | 80 | 2009-09-29 | 2009-09-29 | 1 | Pending |
| AAPL | 2007-01-03 | 80 | 2009-09-29 | 2009-09-29 | 1 | Pending |
| NVDA | 2007-01-03 | 80 | 2017-01-06 | 2017-01-06 | 17 | Pending |
| TSLA | 2010-06-29 | 65 | 2017-01-06 | 2017-01-06 | 40 | Pending |
| META | 2012-05-18 | 58 | 2017-01-06 | 2017-01-06 | 40 | Pending |
| AVGO | 2009-08-06 | 69 | 2018-04-06 | [2018-04-06](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AVGO/90e36e12b3ffe541-slots/replay/AVGO/config.toml) | 21,248 | Checked |
| AMD | 2007-01-03 | 80 | 2015-01-02 | [2014-12-29](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AMD/824c79d51b7974ca-slots/replay/AMD/config.toml) | 28,469 | Checked |
| MU | 2007-01-03 | 79 | 2017-01-06 | [2009-12-08](../data/stock_history/stocks_2007_to_2026-11-27_sierra/MU/416fa70b32711d90-slots/replay/MU/config.toml) | 26,377 | Checked |
| NFLX | 2007-01-03 | 80 | 2017-01-06 | 2017-01-06 | 18 | Pending |
| JPM | 2007-01-03 | 80 | 2007-02-09 | 2007-02-09 | 78 | Gap in 2007 |
| WMT | 2007-01-03 | 80 | 2009-07-28 | 2009-07-28 | 99 | Pending |
| JNJ | 2007-01-03 | 80 | 2007-02-09 | 2007-02-09 | 78 | Gap in 2007 |
| XOM | 2007-01-03 | 80 | 2009-07-28 | [2007-07-03](../data/stock_history/stocks_2007_to_2026-11-27_sierra/XOM/eda08dcf6f27ded5-slots/replay/XOM/config.toml) | 78 | Checked |
| PG | 2007-01-03 | 80 | 2007-07-03 | 2007-07-03 | 78 | Gap in 2007 |

## Remaining gaps and verification

- **508 original gap sessions fall in 2007**, outside Sierra’s documented U.S. equity intraday history. Sierra’s actual first date also varies by symbol. [Sierra historical data](https://www.sierrachart.com/index.php?page=doc%2FSierraChartHistoricalData.php)
- **AMD, AVGO and MU account for 76,094 of the 76,725 remaining slots.** Sierra supplied 75 of 78 required slots for AVGO on January 19, 2012. That session remains incomplete.
- A Sierra slot requires coverage in all five constituent minutes and corroborating prices. A session enters replay after its full regular-session grid verifies. Sierra WAP is estimated from source records, and Sierra volume can differ from TWS volume.
- The Sierra monitor resumed after its earlier wait ended while the download queue was still active. The 12 pending symbols use their published TWS ranges in this report.

## Audit files

- [Original Yahoo and TWS coverage and replay configs](stock-coverage-2026-11-27.md)
- [Original TWS missing-slot ledger](../data/stock_history/stocks_2007_to_2026-11-27/audit/missing_5m_bars.csv) · [All original verified blocks](../data/stock_history/stocks_2007_to_2026-11-27/audit/verified_blocks.csv)
- [Live Sierra coverage and recovered replay configs](stock-sierra-all-gaps-2026-11-27.md) · [Sierra recovery log](../data/stock_history/stocks_2007_to_2026-11-27/sierra-all-resume.log)
