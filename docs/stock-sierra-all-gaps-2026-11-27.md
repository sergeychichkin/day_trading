# Sierra recovery for all stock gaps through November 27, 2026

[December 1 targeted TWS follow-up](stock-tws-gap-repair-2026-12-01.md)

The Sierra chart downloads were stopped on November 30 because opening a chart requested full source history. The saved five-minute results and audits remain available.

The stock-run Sierra tick and one-minute source files and extracts were deleted on November 30. The recovery receipts retain the source hashes, and the saved five-minute bars and replay bundles passed their hash checks after cleanup.

The audit keeps verified TWS sessions and checks Sierra against the remaining gaps. A full Sierra session requires complete regular-session minutes and price corroboration. For an incomplete Sierra session, a missing TWS five-minute slot can be recovered when all five Sierra minutes are present and prices agree. A combined session enters replay after the entire regular-session grid verifies. The receipt lists the source of repaired slots. Sierra WAP is an approximation based on its source bars.

508 original TWS gap sessions fall before 2008. Sierra documents U.S. equity minute history starting in 2008. Each symbol has its own actual first return. [Sierra historical data documentation](https://www.sierrachart.com/index.php?page=doc%2FSierraChartHistoricalData.php)

| Stock | TWS gap sessions | Complete sessions recovered | Partial slots saved | Remaining slots | Outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| QCOM | 5 | 4 | 0 | 21 | [2018-09-18 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/QCOM/4f9fa89946ff4b9c-slots/replay/QCOM/config.toml) |
| GOOGL | 1 | 0 | 0 | 1 | Sierra full-history download stopped |
| MSFT | 2 | 0 | 0 | 17 | Sierra full-history download stopped |
| ORCL | 1 | 1 | 0 | 0 | [2007-01-03 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/ORCL/89f66aa14be8d15c-slots/replay/ORCL/config.toml) |
| INTC | 1 | 0 | 0 | 1 | Sierra full-history download stopped |
| CSCO | 2 | 2 | 0 | 0 | [2007-01-03 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/CSCO/eff0ae20b9794b03-slots/replay/CSCO/config.toml) |
| AMZN | 1 | 1 | 0 | 0 | [2007-01-03 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AMZN/7008aa816081275f-slots/replay/AMZN/config.toml) |
| AAPL | 1 | 1 | 0 | 0 | [2007-01-03 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AAPL/bedb9340f863237f-slots/replay/AAPL/config.toml) |
| NVDA | 2 | 0 | 0 | 17 | Sierra full-history download stopped |
| TSLA | 2 | 0 | 0 | 40 | Sierra full-history download stopped |
| META | 2 | 0 | 0 | 40 | Sierra full-history download stopped |
| AVGO | 1,634 | 287 | 83,386 | 21,248 | [2018-04-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AVGO/90e36e12b3ffe541-slots/replay/AVGO/config.toml) |
| AMD | 2,014 | 1,404 | 18,823 | 28,469 | [2014-12-29 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AMD/824c79d51b7974ca-slots/replay/AMD/config.toml) |
| MU | 755 | 308 | 8,345 | 26,377 | [2009-12-08 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/MU/416fa70b32711d90-slots/replay/MU/config.toml) |
| NFLX | 3 | 0 | 0 | 18 | Sierra full-history download stopped |
| JPM | 1 | 0 | 0 | 78 | gaps before 2008 |
| WMT | 2 | 1 | 0 | 78 | [2007-07-03 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/WMT/f6db6a439ba914d3-slots/replay/WMT/config.toml) |
| JNJ | 1 | 0 | 0 | 78 | gaps before 2008 |
| XOM | 2 | 1 | 0 | 78 | [2007-07-03 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/XOM/eda08dcf6f27ded5-slots/replay/XOM/config.toml) |
| PG | 1 | 0 | 0 | 78 | gaps before 2008 |

[Run status](../data/stock_history/stocks_2007_to_2026-11-27_sierra/all-gaps-status.json)
[Sierra download and recovery log](../data/stock_history/stocks_2007_to_2026-11-27/sierra-all-resume.log)
