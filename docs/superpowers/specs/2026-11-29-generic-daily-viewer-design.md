# Generic U.S. equity daily viewer

**Status:** Draft for approval; not implemented.

## Intent and scope

Use the local daily chart with any Yahoo-supported U.S.-listed stock or ETF, with a configurable longer EMA and a separate daily volatility pane. Use `equity_viewer` for new commands and user-facing instructions. Keep the five-minute backtester, its strategy, and the published `yahoo-daily-v1` snapshot format unchanged.

## Approaches

- **Selected:** One ticker per server process, chosen at startup. The downloader and server infer the same per-ticker cache path, and the server does not need a network connection.
- **Alternative:** Choose the ticker in a browser dropdown. That makes switching faster but needs cache discovery, a selection API and additional UI state. It is out of scope.
- Keep the shared Lightweight Charts bundle. Build the lower pane with a second chart, synchronized with the price chart, instead of upgrading the library used by the backtester.

## Commands and data

```powershell
.\.venv\Scripts\python.exe -m equity_viewer.daily --ticker AAPL
.\.venv\Scripts\python.exe -m equity_viewer.server --ticker AAPL --port 8765
```

- Require `--ticker` for the new public commands. Normalize to uppercase and use Yahoo's U.S. ticker spelling for class shares, such as `BRK-B`. Default to `data/<lowercase-ticker>_daily.json`; accept `--cache` on either command. Expose the selected chart at `/daily`, with `/` redirecting there. Bind only to localhost.
- Refresh completed regular-session daily OHLCV from Yahoo Finance, using the existing unadjusted-for-dividends basis and U.S. regular-session calendar. Reject unsupported security types or foreign listings on refresh rather than applying a U.S. calendar to them. Do not count sessions before the first available bar as missing; continue reporting gaps after that bar, including a missing tail. Preserve the existing checks against replacing a snapshot with older or incomplete history, and reject overwrites or reads when the snapshot identifies a different ticker. Accept the existing untagged SPY legacy snapshot only in SPY mode.
- Keep the documented legacy SPY commands and existing SPY routes compatible for callers that still use them. Do not use the legacy package name for the new CLI, page headings, or user-facing help. Leave unrelated legacy data maintenance commands alone.
- Accept compatible local snapshots created by the existing acquisition workflow. Compute added indicators when serving the snapshot so old compatible caches work and changes to chart settings never rewrite a data file. An absent cache shows the selected ticker and a matching refresh command.

## Chart

```
Ticker · Daily     [Month]
Date | O H L C | EMA 20 | EMA 50 | Upper 10 Lower 10 | Volume Ratio | ATR/Close % | Body/ATR20
Price pane: candles, both EMAs, daily levels, existing volume histogram and volume SMA
Volatility pane: ATR/Close % and SMA(60) on a separate percent scale
Coverage and missing sessions
```

- Replace only the raw Volume and Volume SMA 20 **legend** entries with **Volume Ratio**: daily volume divided by its 20-session SMA, including the displayed day. Keep both volume plots.
- Use daily Wilder ATR(20), seeded with the first 20 true ranges. **ATR/Close %** is `100 × ATR(20) / close`; **Body/ATR20** is `abs(close − open) / ATR(20)`. Both appear in the crosshair legend. Plot ATR/Close % and its simple average in the lower pane. Default to 60 ATR/Close % values, including the displayed day; configure with `--atr-sma-period`.
- Overlay a close EMA seeded by the first full SMA window, default 50 sessions; configure with `--ema-period`. Keep EMA(20) and its existing slope colors. Label the added EMA and the volatility average with their effective periods. Reject nonpositive periods.
- Show a dash in the legend for missing values and zero denominators. Do not plot unavailable values. Compute over history before slicing it by month. Reset warmup after a missing scheduled session, not after weekends, holidays or a month change.
- Both panes share the visible dates during month selection, pan and zoom. Hovering either pane updates the same date and values in the top legend. Preserve the single-session month and **Show adjacent sessions** behavior in both panes.

## Documentation and verification

Document both new commands, cache selection, compatibility, formulas, defaults, flags and warmup in the README and local viewer docs. Test a non-SPY stock and ETF with fixture data, default and custom periods, mismatched cache identity, missing sessions versus scheduled closures, formula and warmup boundaries, and two-pane browser behavior including a single-session month. Verify the existing five-minute backtester suite and legacy SPY paths still pass. No live download should be required to run tests.
