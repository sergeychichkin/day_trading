# Ticker-only five-minute backtests

From the repository root, `python -m equity_backtest.backtest_5m QQQ` runs the existing local replay. The user supplies only the ticker. The existing `--config` workflow, default SPY run, and `--start`, `--end`, and `--output` options still work.

Move the current SPY strategy, account, and chart settings into `config/common.toml` without changing their values. `config/SPY.toml` and newly generated ticker files reference that common file using `extends = "common.toml"` and contain the ticker and cache identity. A ticker can override individual settings in a table. Existing standalone TOMLs continue to load as before. A shared reference keeps settings consistent across tickers; copying the strategy into every generated TOML would lock in each ticker's original settings and require maintaining multiple copies.

On first use, discover the ticker's published local ETF and stock replay bundles. Select the latest verified end date, then the earliest verified start date, with an alphabetical path tiebreaker. Print the selected bundle and save its cache paths and contract ID in `config/<TICKER>.toml` after the replay validates the inputs. Reuse an existing ticker TOML without overwriting it or silently switching its cache. If no compatible publication exists, explain what was searched. Never download data or change a cache.

Document the ticker-only command, shared settings and overrides, data selection, and the existing explicit config workflow.
