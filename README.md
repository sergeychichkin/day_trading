# Five-minute equity backtester

Run Entries 1 and 2 with a shared protective stop against verified local five-minute and daily data for a US-listed stock or ETF. Open the standalone HTML for the chart, Executed Trades Log and order audit. The first trade-log column, **Entry**, shows the entry number.

## Setup on Windows

Use Python 3.13 and run these commands from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

## Run the replay

The included [SPY config](config/SPY.toml) enables Entry 1 and uses the installed SPY caches. To include Entry 2, set `enabled = true` under `[entry2]`. With no dates supplied, the replay uses the full published range. The chart and report work offline. Pass an unused `--output` path to keep a separate report. Omitting `--output` atomically replaces the default `output/<TICKER>_5m_entry1_entry2_<start>_<end>.html` for a combined run or `output/<TICKER>_5m_entry1_<start>_<end>.html` for an Entry 1-only run.

The combined report opens on **Combined**. Use the **Entry** dropdown to switch between **Entry 1**, **Entry 2**, and **Combined**. Each choice starts with its own copy of the configured balance and uses the same managed exits. The combined replay shares one account between the two entries.

In **Combined**, the report counts and displays skip reasons separately for each entry, including when both skip in the same session.

```powershell
.\.venv\Scripts\python.exe -m equity_backtest.backtest_5m --config config/SPY.toml
.\.venv\Scripts\python.exe -m equity_backtest.backtest_5m --config config/SPY.toml --start 2020-01-01 --end 2020-12-31 --output output/SPY_5m_2020.html
```

For another instrument, copy the SPY TOML to a new file next to it. Replace the four fields below with the ticker, its verified contract ID, and its two local cache paths. `123456` is an example placeholder. The CLI checks both input identities and verifies the intraday coverage before using the selected sessions. See the [local input contract](docs/five-minute-inputs.md).

```toml
ticker = "IWM"
contract_id = 123456
intraday_cache = "../data/iwm_5m.sqlite3"
daily_cache = "../data/iwm_daily.json"
```

The former `python -m qqq_viewer.backtest_spy_5m` entry point also invokes the same runner.

A run starts flat with the configured cash at its first signal session.
The earlier history supplies indicator warmup and prior daily levels.
Moving `--start` into an existing trade's dates starts a fresh replay.

### Entry 1

1. The first bull candle to close above daily Upper in the configured window starts the setup. Wait for session VWAP to be strictly above Upper, then take the first bear candle at or after confirmation. VWAP may confirm on the breakout or bear candle. If VWAP is at or below Upper at that bear close, the setup ends.
2. Place a buy stop at the regular-session high through the bear candle plus the configured ATR(20) buffer, rounded up to the tick. Size the order using the signal session's Daily Lower as the protective stop, rounded down to the tick. A missing or invalid stop prevents submission.
3. The buy stop becomes eligible on the next regular-session bar and expires at 9:35 a.m. New York time the next NYSE session. The next session's 9:30 candle can fill it. The report's cyan buy-stop line ends at the fill candle or expiry. An order still active at the replay cutoff is shown as pending.

Set `entry1_start_time`, `entry1_end_time` and `entry_atr_buffer` under `[entry1]` in the symbol config. The window uses five-minute candle start times in New York and applies to the breakout. TOML accepts `"09:30"` and `09:30:00`.

### Entry 2

1. In the immediately preceding regular NYSE session, require **both** volume checks. Daily volume must be strictly above its 20-session SMA, including that session; a missing or zero SMA cannot qualify. Also require a bullish five-minute candle starting within the configured window (default 10:30 a.m.–2:30 p.m. ET, inclusive) with a Volume Ratio strictly above the configured threshold (default 5). Use verified five-minute bars and the chart's 20-bar volume SMA, including the bull candle. That session's final regular five-minute close must still be strictly above its plotted Daily Upper.
2. Today's first regular five-minute candle must have a low strictly above that same Daily Upper. If it passes, wait for the first eligible bear candle, including the opening candle if it is bearish and the account is free. An opening candle can pass the low check while the account is occupied. After that, wait until a bear candle is eligible to submit. Allow one Entry 2 order attempt per session.
3. At the bear close, set the buy stop to the higher of today's regular-session high through that candle plus the ATR buffer (default 0.25 × the bear candle's five-minute ATR(20)) or the previous session's final regular five-minute close. Round up to the tick. Set the initial stop at the previous session's plotted Daily Upper, rounded down to the tick. The order audit identifies the prior bull candle and Upper.
4. Use Entry 1's position sizing, next-bar activation and 9:35 a.m. ET expiry the next NYSE session. Manage the position with the shared Exits 3–5. Set `enabled`, `start_time`, `end_time`, `min_volume_ratio`, and `entry_atr_buffer` under `[entry2]`. An older config can include `stop_atr_buffer`, which emits a deprecation warning. A config without `[entry2]` uses Entry 1 only, as do the optional same-day-close and next-session-open comparisons.

Both entries require a flat account with no working entry order to submit. The first valid submission gets the order. Entry 1 wins if both qualify on the same bear candle. Entry 2 can still wait for a later eligible bear after an Entry 1 order resolves. The candle that closes a position or rejects a working order is ineligible.

### Shared stop for Exits 3–5

The default replay carries one position and one protective stop. The highest eligible raise takes effect. Ties go to the lowest exit number, and an equal price keeps the active stop's source. **Exit Reason**, after **Net P&L**, gives `Initial SL` or the rule that set the stop at the fill. The report shows any position still open at cutoff.

- **Exit 3.** From the 9:45 a.m. ET candle on holding days 3–9, use the first bull candle whose high is strictly below either of the prior two valid Daily Lowers and whose low minus half its five-minute ATR(20) raises the stop. Apply the raise on the next regular-session bar, with at most one effective Exit 3 raise per session. Set the last eligible holding day with `[exit3].max_holding_days`. A raise must take effect by that day's close. The active stop protects the position after that.
- **Exit 4.** The third consecutive daily bear candle triggers a stop review at the next NYSE open for a carried position.
- **Exit 5.** A daily EMA20 change from green to red triggers the same review at the next NYSE open for a carried position.

Exits 4 and 5 propose the lowest low of the last four completed daily sessions, including the trigger session, minus 0.25 times the trigger session's daily Wilder ATR(20). Set `lookback` and `atr_multiplier` separately under `[exit4]` and `[exit5]`. All stop proposals round down to the tick. Exit 3 uses Daily Lowers from the Yahoo snapshot and checks available daily and five-minute opens within 5%. The audit shows the source, trigger and effective time of each raise.

Use `trailing_stop`, `exit4` and `exit5` under `[exits]` to toggle the three rules independently.

To run the legacy exits, copy the TOML alongside the original and enable
`same_day_close` or `next_session_open` in `[exits]`. For a legacy-only run,
set `trailing_stop`, `exit4` and `exit5` to `false` and choose a distinct
`--output`. Each legacy comparison and the shared-stop scenario compound independently.
If the next verified session is unavailable, the final
signal day is excluded from next-open entries. The report gives the actual
signal range and any exit-only date.

The immediate next NYSE session may be used for an exit even beyond the
published signal range, but only if its cached bars independently pass
verification. It cannot generate entries and is hidden in the same-day view.

The backtest uses whole shares, 1% planned risk and a cash cap by default. It charges modeled IBKR Pro Fixed commissions and configurable adverse slippage. Gap moves and five-minute path ambiguity are modeled separately. The report shows realized P&L, closed-balance return and drawdown, any open position's unrealized P&L, and a price-only buy-and-hold benchmark. Strategy and benchmark returns exclude dividends. The replay uses stored prices and models no corporate-action adjustments to positions or orders.

The month picker loads the selected month and the next calendar month when
the report contains both. Scroll across their boundary in the same chart.
Volume and its 20-bar simple moving average share an overlay scale in the
price pane. A verified session immediately before publication can supply the
19 preceding SMA bars. ATR starts warming up at publication. The report's
input coverage lists any retained sessions hashed for the SMA or prior-open
checks, their bar counts and roles, and the total number of fingerprinted
bars. The High and Low ATR guides start off. Edit each multiplier in the chart
toolbar. The legend shows the buffer amount and guide price for each enabled
overlay at the selected candle. Set the report defaults under `[chart]`.
Trade and order-event buttons bring the selected session into view. The chart
marks protective stops and their adjustments, same-day closes, next opens,
and ambiguous stop bars. MFE and MAE use the simulated entry fill minus the
original stop as 1 R. For partial bars they use only prices the replay can
place within the holding interval.
“Adverse gap vs. trigger/stop” is not total overnight movement: it measures
adverse overshoot at the trigger or stop. All overnight movement is already
reflected in net P&L.

**Profit factor** is total net P&L from winning trades divided by the absolute
net P&L from losing trades, after modeled costs. It is calculated separately
for each exit scenario; `∞` means wins without losses and `—` means no nonzero trades.

## Daily viewer for U.S. stocks and ETFs

Refresh a ticker's daily snapshot from Yahoo Finance, then serve it locally:

```powershell
.\.venv\Scripts\python.exe -m equity_viewer.daily --ticker AAPL
.\.venv\Scripts\python.exe -m equity_viewer.server --ticker AAPL --port 8765
```

Open [the daily viewer](http://127.0.0.1:8765/daily). Replace `AAPL` with an ETF such as `IWM` in both commands, or use Yahoo's spelling for U.S. class shares, such as `BRK-B`. The server shows one ticker at a time and does not need internet access. Both commands default to `data/<ticker>_daily.json` with the ticker in lowercase. For a different path, pass `--cache <path>` to both. Existing compatible Yahoo snapshots can be viewed without a refresh; the previous SPY-only commands and `/spy` route still work.

The downloader fetches regular-session daily OHLCV without dividend adjustment, from January 2000 through the last completed U.S. session. It reports missing sessions from the first available bar onward. Older downloads, downloads that drop installed bars, and caches for a different ticker are rejected. Rerun the downloader and reload the page to refresh the viewer.

The **Month** picker fits both panes to a month. Pan or zoom either pane to move both; hover either pane to update the legend. For a month with just one cached bar, **Show adjacent sessions** restores the surrounding dates.

- The price chart keeps EMA(20), the two prior-10-session daily levels, and the volume and volume SMA(20) plots. It adds a close **EMA(50)**; use `--ema-period` on the server to change it.
- The legend shows **Volume Ratio** (`volume ÷ volume SMA(20)`), **ATR/Close %** (`100 × Wilder ATR(20) ÷ close`), and **Body/ATR20** (`abs(close − open) ÷ ATR(20)`).
- The lower pane plots **ATR/Close %** and its **SMA(60)**. Its legend shows both values for the selected session and their ratio as a multiple (e.g., `1.25×` means 25% above the SMA). To use a 40-session average, start the server with `--atr-sma-period 40`. Both period flags take positive integers and leave the cache untouched.
- Averages include the displayed session. Indicators carry across months and scheduled closures, but restart after a missing scheduled session. The legend shows `—` before warmup or when a ratio's denominator is zero.

## Existing data and acquisition

The QQQ one-minute SQLite history remains at `data/qqq.sqlite3`. Its maintenance command is `python -m qqq_viewer.backfill`. For SPY five-minute history and the existing TWS and Sierra commands, see the [SPY coverage record](docs/spy-5m-coverage.md). For the 23-ETF Yahoo and TWS collection, see the [download and audit workflow](docs/etf-history-acquisition.md).

## Verify

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
# Install Chromium only if the Windows installation has no Microsoft Edge.
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest -q
```

Charts use the locally bundled [TradingView Lightweight Charts](https://www.tradingview.com/lightweight-charts/) 4.1.1.
