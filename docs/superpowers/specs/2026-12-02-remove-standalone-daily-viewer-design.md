# Remove the standalone U.S. equities daily viewer

## Scope

- Retire the standalone `equity_viewer` package, including the `/daily` server and API, browser page, and `python -m equity_viewer.daily --ticker …` Yahoo refresh command.
- Remove the viewer-only tests, README section, and dated design and plan dedicated to that viewer. Update current documentation and links that refer to the removed feature. Keep dated records for the backtester and other retained features.
- Leave cached data, published reports, the legacy SPY viewer in `qqq_viewer`, and separate stock, ETF, SPY and QQQ acquisition workflows in place.

## Preserve the backtester and report

- Move the daily snapshot preparation, indicators and report chart assets into `equity_backtest`. Retain the validation needed to read existing caches and the unit tests for indicators and RID behavior. Remove the standalone server, downloader and viewer-only browser harness.
- Keep replay behavior, settings, input fingerprints and output format intact. The offline report must still open in **5 min** and offer **1 day**, with its synchronized panes, always-visible RID, daily trade markers, numbered exits and protective stop lines. Retain the report browser tests and replace imports of fixtures from removed tests.
- Verify the full retained suite, the legacy SPY viewer and acquisition entry points, and report generation from a built package. Compare replay results and the daily chart payload for the same SPY inputs before and after removal.

## Approaches

- Move report dependencies into `equity_backtest` and delete the standalone package. This gives the retained chart one owner and leaves existing snapshots and reports usable. This is the selected approach.
- Retain `equity_viewer` as a private report dependency and delete only the public commands and pages. That avoids file moves but preserves a separate package for a feature that no longer exists.
