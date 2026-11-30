# Sierra fallback for the November 27, 2026 stock run

The November 30 TWS probes returned all 78 expected five-minute bars on the previously timed-out AAPL session of April 1, 2010 and CSCO session of April 2, 2013. TWS returned an explicit no-data result for AMD on August 8, 2013. The stock run resumed with one additional attempt per exhausted timeout and kept all earlier responses. [TWS retry log](../data/stock_history/stocks_2007_to_2026-11-27/download-retry.log)

The resumed collector subsequently verified all 252 sessions in AAPL 2010 and all 252 sessions in CSCO 2013. Sierra also has an AVGO intraday request queued for the earlier AVGO gaps.

## Sierra recovery evidence

| Stock | Period checked | TWS gap sessions checked in Sierra | Complete Sierra replacements available |
| --- | --- | ---: | ---: |
| AMD | 2013–2014 | 504 | 400 |

The AMD extract has 210 usable sessions in 2013 and 190 in 2014. The other 104 failed the Sierra minute-completeness or timestamp checks. The fallback requires a complete regular session and corroborating Yahoo prices. It also compares overlapping TWS prices when available. Sierra volume is recorded as delivered, and its five-minute WAP is estimated from volume-weighted typical prices. [AMD source and checks](../data/stock_history/stocks_2007_to_2026-11-27_sierra/AMD/56df26e5dc678ea5/manifest.json)

The original TWS archive remains the source for verified TWS sessions. Sierra replacements are recorded separately so the final merged replay can use them where the audited TWS archive still has a gap.
