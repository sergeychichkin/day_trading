# Sierra fallback for the November 27, 2026 stock run

See the [all-stock Sierra gap audit](stock-sierra-all-gaps-2026-11-27.md) for the wider recovery pass and its current results.

The November 30 TWS probes returned all 78 expected five-minute bars on the previously timed-out AAPL session of April 1, 2010 and CSCO session of April 2, 2013. TWS returned an explicit no-data result for AMD on August 8, 2013. The stock run resumed with one additional attempt per exhausted timeout and kept all earlier responses. [TWS retry log](../data/stock_history/stocks_2007_to_2026-11-27/download-retry.log)

The resumed collector subsequently verified all 252 sessions in AAPL 2010 and all 252 sessions in CSCO 2013. Sierra also has an AVGO intraday request queued for the earlier AVGO gaps.

## Sierra recovery evidence

| Stock | Period checked | TWS gap sessions checked in Sierra | Complete Sierra replacements available |
| --- | --- | ---: | ---: |
| AMD | 2013–2014 | 504 | 400 |

The AMD extract has 210 usable sessions in 2013 and 190 in 2014. The other 104 failed the Sierra minute-completeness or timestamp checks. The fallback requires a complete regular session and corroborating Yahoo prices. It also compares overlapping TWS prices when available. Sierra volume is recorded as delivered, and its five-minute WAP is estimated from volume-weighted typical prices. [AMD source and checks](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AMD/56df26e5dc678ea5/manifest.json)

The original TWS archive remains the source for verified TWS sessions. Sierra replacements are recorded separately so the final merged replay can use them where the audited TWS archive still has a gap.

## Combined replay after the TWS audit

| Stock | Sierra sessions verified | Sierra sessions in published range | Published range |
| --- | ---: | ---: | --- |
| AVGO | 276 | 0 | [2018-04-06 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AVGO/90e36e12b3ffe541/replay/AVGO/config.toml) |
| AMD | 1,404 | 3 | [2014-12-29 to 2026-11-27](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AMD/824c79d51b7974ca/replay/AMD/config.toml) |

TWS timed out for AVGO on January 19, 2012. Sierra returned 78 five-minute aggregates for that date, but some constituent minutes were absent. The date remains unverified. [AVGO source and checks](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AVGO/90e36e12b3ffe541/manifest.json)

## MU fallback

Sierra verified 308 MU sessions in the TWS gaps. This includes the remaining TWS timeout on December 15, 2009. [MU source and checks](../data/stock_history/stocks_2007_to_2026-11-27_sierra/MU/416fa70b32711d90/manifest.json)

The latest uninterrupted MU replay runs from 2009-12-08 through 2026-11-27. [MU config](../data/stock_history/stocks_2007_to_2026-11-27_sierra/MU/416fa70b32711d90/replay/MU/config.toml)
