# Targeted TWS five-minute gap repair

This pass made 144 native five-minute trade requests for gaps in the 20-stock run. It added **0 bars to the standard replay**. **76,639 five-minute slots** remain missing or unusable across the requested history. The common uninterrupted replay range is **2018-09-18 through 2026-11-27**.

The GOOGL pilot targeted the missing September 28, 2009 opening bar. The regular-hours reply contained Friday bars, and the opening bar was absent from the alternate request. The control returned later Monday bars.

Alternate routes supplied **345 candidate bars** at exact missing timestamps. The audit counts each stock and timestamp once. Volume comparability requires two overlapping positive-volume controls and a median candidate-to-baseline volume ratio between 80% and 120%. The candidate file contains the overlapping-bar statistics and source request identifiers. Missing controls leave volume comparability undetermined.

The comparable-time checks with at least two controls showed median volume ratios of 4.8% to 36.4%, including 32.6% for QCOM on September 17, 2018. Direct NYSE replies supplied all 78 bars on July 2, 2007 for each of PG, WMT, and XOM. Those sessions had no overlapping baseline bars. The direct-venue rows are saved separately because the strategy uses volume and VWAP.

The audit also records direct-venue checks of the same securities. AMD and MU moved from NYSE to Nasdaq. The historical venue checks used those listings. AVGO’s active TWS contract reports February 2, 2016 as its earliest available timestamp. [AMD listing transfer](https://ir.amd.com/contacts-faq/faq) · [MU listing transfer](https://www.sec.gov/Archives/edgar/data/723125/000072312509000140/form8kmarketchange.htm)

Small gaps were requested by session with a regular-hours and an all-hours variant as needed. Only exact regular-session gap timestamps could qualify. Larger gaps in AMD, AVGO and MU were checked with historical availability requests and representative sessions across the affected years. The SMART samples returned none of the requested gap bars, so the pass stopped without month-sized downloads. An empty sample describes that request and does not prove that every date in its year is unavailable.

| Stock | TWS replies | Bars recovered | Sessions completed | Alternate venue candidates | Missing slots | Replay start |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| QCOM | 4 | 0 | 0 | 21 | 21 | 2018-09-18 |
| GOOGL | 7 | 0 | 0 | 1 | 1 | 2009-09-29 |
| MSFT | 6 | 0 | 0 | 17 | 17 | 2017-01-06 |
| ORCL | 0 | 0 | 0 | 0 | 0 | 2007-01-03 |
| INTC | 3 | 0 | 0 | 1 | 1 | 2009-09-29 |
| CSCO | 0 | 0 | 0 | 0 | 0 | 2007-01-03 |
| AMZN | 0 | 0 | 0 | 0 | 0 | 2007-01-03 |
| AAPL | 0 | 0 | 0 | 0 | 0 | 2007-01-03 |
| NVDA | 6 | 0 | 0 | 17 | 17 | 2017-01-06 |
| TSLA | 6 | 0 | 0 | 17 | 40 | 2017-01-06 |
| META | 6 | 0 | 0 | 16 | 40 | 2017-01-06 |
| AVGO | 32 | 0 | 0 | 0 | 21,248 | 2018-04-06 |
| AMD | 35 | 0 | 0 | 3 | 28,469 | 2014-12-29 |
| MU | 15 | 0 | 0 | 1 | 26,377 | 2009-12-08 |
| NFLX | 9 | 0 | 0 | 17 | 18 | 2017-01-06 |
| JPM | 3 | 0 | 0 | 0 | 78 | 2007-02-09 |
| WMT | 3 | 0 | 0 | 78 | 78 | 2007-07-03 |
| JNJ | 3 | 0 | 0 | 0 | 78 | 2007-02-09 |
| XOM | 3 | 0 | 0 | 78 | 78 | 2007-07-03 |
| PG | 3 | 0 | 0 | 78 | 78 | 2007-07-03 |

## Sierra follow-up for QCOM

Sierra Chart was running, with no DTC historical port listening. Sierra documents that its DTC server rejects Nasdaq historical requests and can trigger a remote download when the underlying intraday file is absent. The QCOM source file is absent after the higher-resolution cleanup. The bounded request was therefore blocked before any download. [Sierra DTC restrictions](https://www.sierrachart.com/index.php?page=doc/DTCServer.php#Restrictions)

The earlier Sierra audit already reached September 17, 2018 and recorded 78 five-minute bars. Close prices matched at the median and aggregate volume on the 57 overlapping bars was 100.3% of TWS. The audit rejected the session after detecting a timestamp reversal across a five-minute boundary. The rejected rows were excluded from the saved replay. [QCOM recovery receipt](../data/stock_history/stocks_2007_to_2026-11-27_sierra/QCOM/4f9fa89946ff4b9c-slots/manifest.json)

### One-minute Sierra pilot

The chart download with one-minute storage recovered all **21 missing five-minute bars** for QCOM on September 17, 2018. The pilot stopped once the local file covered the target session. Sierra had written 1.30 MB, and that temporary source was removed after verification.

Each recovered bar had all five constituent minutes. The two five-minute buckets affected by the late-session timestamp reversal were outside the morning gap and were excluded from the overlap check. The 55 remaining overlapping bars had zero median close-price difference and 100.38% of TWS volume in aggregate. The 57 existing TWS bars for the repaired day were preserved. The repaired bars use a volume-weighted estimate based on one-minute high, low, and close prices.

QCOM now has verified five-minute coverage from **January 3, 2007 through November 27, 2026**. The shared 20-stock window starts **April 6, 2018**, limited by AVGO. Across the roster, **76,618 slots** remain missing or unusable. [Updated QCOM replay](../data/stock_history/stocks_2007_to_2026-11-27_qcom_sierra_1m/replay/QCOM/config.toml) · [Repair receipt](../data/stock_history/stocks_2007_to_2026-11-27_qcom_sierra_1m/manifest.json)

[Request outcomes and recovery audit](../data/stock_history/stocks_2007_to_2026-11-27_targeted_tws/audit.json)
[Alternate venue five-minute bars and overlap checks](../data/stock_history/stocks_2007_to_2026-11-27_targeted_tws/alternate_venue_5m.json)
[Prior Sierra recovery receipts](../data/stock_history/stocks_2007_to_2026-11-27_sierra/all-gaps-status.json)
