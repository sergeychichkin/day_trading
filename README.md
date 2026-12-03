# Five-minute equity backtester

Run Entries 1–5 against verified local five-minute and daily data for a US-listed stock or ETF. Open the standalone HTML for the chart, Executed Trades Log and order audit. The first trade-log column, **Entry**, shows the entry number.

## Setup on Windows

Use Python 3.13 and run these commands from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

## Run the replay

From the repository root, pass a ticker with published local data. With no
ticker or `--config`, the runner uses [SPY.toml](config/SPY.toml). With no
dates, it replays the full published range. The HTML report works offline;
pass an unused `--output` path to keep a separate report. Omitting `--output`
replaces the default report for the same ticker, dates, and enabled entries.

```powershell
.\.venv\Scripts\python.exe -m equity_backtest.backtest_5m QQQ
.\.venv\Scripts\python.exe -m equity_backtest.backtest_5m QQQ --start 2020-01-01 --end 2020-12-31 --output output/QQQ_5m_2020.html
```

On first use, the runner chooses the published local bundle with the latest
verified end date, then the earliest start date. Equal ranges are resolved
alphabetically by bundle path. The runner prints the selected bundle and,
after verifying the replay, saves its cache paths and settings in `config/<TICKER>.toml`.
Later runs use that file. No data is downloaded.

[common.toml](config/common.toml) is a template copied into each new ticker
file. Changes to the template apply only to future files. Edit a ticker's TOML
directly to change its settings. For example, in `config/QQQ.toml`, set
`max_days_in_rid_range = 4` in the existing `[entry1]` table:

```toml
[entry1]
max_days_in_rid_range = 4
```

The managed replay runs the enabled entries through one shared account. The Executive Performance Summary and terminal output show **Combined** and contributions from the entry numbers that actually filled: closed trades, realized P&L, win rate, and profit factor. The HTML summary also shows costs and ambiguity counts. A filled position still open at cutoff appears with its open-position status and contributes no realized P&L until it closes. Pending unfilled orders do not add entry rows.

The report opens on **Combined**. The **Entry** dropdown lists the same filled entries and filters the trade log, price charts, and order audit. The summary account totals, closed-balance chart, and drawdown chart still show the real Combined account.

In **Combined**, the report counts and displays skip reasons for each entry, including when multiple entries skip in the same session.

Stock reports use local announcement dates from
`data/stock_history/*/earnings/<TICKER>.csv`. The yellow divider marks the
announcement day's daily candle and its first regular-session five-minute
candle. It marks the date, not the release time. The **Earnings** checkbox
controls both charts and is available when at least one date can be plotted.
Dates without a matching candle are omitted from that chart.

```powershell
.\.venv\Scripts\python.exe -m equity_backtest.backtest_5m --config config/SPY.toml --start 2020-01-01 --end 2020-12-31 --output output/SPY_5m_2020.html
```

Use `--config` instead of a positional ticker to choose a specific cache pair
or strategy. For a custom file, put the fields below above the strategy
tables, using your verified contract ID and the paths relative to that file.
`123456` is a placeholder. Copy the tables from `config/common.toml` if you
want the same starting settings. See the
[local input contract](docs/five-minute-inputs.md).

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

Set `enabled = false` under `[entry1]` to disable Entry 1. If omitted, it defaults to `true`.

1. The first bull candle to close above daily Upper in the configured window starts the setup. Wait for session VWAP to be strictly above Upper, then take the first bear candle at or after confirmation. VWAP may confirm on the breakout or bear candle. If VWAP is at or below Upper at that bear close, the setup ends.
2. Place a buy stop at the regular-session high through the bear candle plus the configured ATR(20) buffer, rounded up to the tick. Size the order using the signal session's Daily Lower as the protective stop, rounded down to the tick. A missing or invalid stop prevents submission.
3. The buy stop becomes eligible on the next regular-session bar and expires at 9:35 a.m. New York time the next NYSE session. The next session's 9:30 candle can fill it. The report's cyan buy-stop line ends at the fill candle or expiry. An order still active at the replay cutoff is shown as pending.

Set `entry1_start_time`, `entry1_end_time` and `entry_atr_buffer` under `[entry1]` in the symbol config. The window uses five-minute candle start times in New York and applies to the breakout. TOML accepts `"09:30"` and `09:30:00`.

### Short Entry 1

```powershell
.\.venv\Scripts\python.exe -m equity_backtest.backtest_5m AAPL --short
```

Short runs use `config/short/<TICKER>.toml` and write a separate report with
`_short_` in its default filename. The first run copies
[`config/short/common.toml`](config/short/common.toml) into a standalone ticker
file and points it at the existing verified caches. Edit that file to tune the
short strategy. A custom `--config` can select the short strategy by declaring
`direction = "short"`. Short mode supports Entries 1 and 2.

In the configured window, a bearish candle must close below Daily Lower.
Session VWAP must confirm below Lower and still be below it at the first
eligible bullish candle's close. Submit a sell stop at the session low through
that candle minus the five-minute ATR buffer, rounded down to the tick. Use Daily
Upper, rounded up, for the initial buy-to-cover stop. Entry 1's RID check,
next-bar activation and 9:35 a.m. ET next-session expiry still apply.

Enabled exits mirror the long rules. Exit 3 uses the first eligible bear whose
low is above either valid prior Daily Upper and proposes its high plus half
its five-minute ATR for the next bar. Exit 4 reviews the stop after three
consecutive daily bull candles, and Exit 5 after the daily EMA20 turns from red
to green. Both daily rules propose the highest high of their completed
lookback plus the configured daily ATR buffer for the next NYSE open. Cover
stops round up; the lowest eligible proposal tightens the stop. The optional
same-day close and next-session-open exits cover on their usual schedules.

Short P&L is the sale price minus the cover price, times shares, less costs.
The cash cap limits gross exposure, and short proceeds do not expand buying
power. The model does not simulate borrow availability or fees, short-sale
restrictions, or margin calls.

### Short Entry 2: Daily RID breakdown

Enable it in the standalone short ticker TOML:

```toml
[entry2]
enabled = true
fast_ema_period = 20
slow_ema_period = 50
rid_days = 5
entry_atr_buffer = 0.25
stop_atr_buffer = 0.25
valid_sessions = 3
```

- The completed breakdown candle must be bearish and close strictly below the
  previous session's RID lower band. The previous session's **Daily RID Days**
  must be at least `rid_days`; the anchor candle counts as `0`. Fast daily EMA must
  be strictly below slow daily EMA, both including the breakdown close.
- At the close, if the short account is flat and has no working entry order,
  submit a sell stop at the breakdown low minus `entry_atr_buffer × daily
  Wilder ATR(20)`, rounded down. The initial buy-to-cover stop is the highest
  actual high of the RID range (including its anchor) and the breakdown candle
  plus `stop_atr_buffer ×` the same ATR, rounded up.
- Use Short Entry 1's sizing. The sell stop activates at the next NYSE open
  and expires at the close of the last of the next `valid_sessions` trading
  sessions. An early close counts as a full session for expiry. Later setups
  cannot replace a working order.
- The managed short replay uses the enabled mirrored Exits 3–5 for both
  entries. The optional same-day-close and next-session-open comparisons still
  use only Entry 1. The order audit shows the prior RID count and both EMAs;
  once Entry 2 fills, it appears in the report breakdown and Entry selector.

### Entry 2

1. In the immediately preceding regular NYSE session, require **both** volume checks. Daily volume must be strictly above its 20-session SMA, including that session; a missing or zero SMA cannot qualify. Also require a bullish five-minute candle starting within the configured window (default 10:30 a.m.–2:30 p.m. ET, inclusive) with a Volume Ratio strictly above the configured threshold (default 5). Use verified five-minute bars and the chart's 20-bar volume SMA, including the bull candle. That session's final regular five-minute close must still be strictly above its plotted Daily Upper.
2. Today's first regular five-minute candle must have a low strictly above that same Daily Upper. If it passes, wait for the first eligible bear candle, including the opening candle if it is bearish and the account is free. An opening candle can pass the low check while the account is occupied. After that, wait until a bear candle is eligible to submit. Allow one Entry 2 order attempt per session.
3. At the bear close, set the buy stop to the higher of today's regular-session high through that candle plus the ATR buffer (default 0.25 × the bear candle's five-minute ATR(20)) or the previous session's final regular five-minute close. Round up to the tick. Set the initial stop at the previous session's plotted Daily Upper, rounded down to the tick. The order audit identifies the prior bull candle and Upper.
4. Use Entry 1's position sizing, next-bar activation and 9:35 a.m. ET expiry the next NYSE session. Manage the position with the shared Exits 3–5. Set `enabled`, `start_time`, `end_time`, `min_volume_ratio`, and `entry_atr_buffer` under `[entry2]`. An older config can include `stop_atr_buffer`, which emits a deprecation warning.

### Entry 3

Set `enabled = true` in the SPY config's `[entry3]` section, or add the section below to another symbol config. Set `exit4 = true` and `exit5 = true` under `[exits]` to enable both daily stop reviews. The SPY config already enables both reviews.

```toml
[entry3]
enabled = true
start_time = "09:30"
ema_period = 20
atr_sma_period = 60
max_days_in_rid_range = 24
entry_atr_buffer = 0.25
next_day_entry = true
```

1. Use the immediately preceding NYSE session. Its daily `100 × Wilder ATR(20) ÷ close` must be strictly below its SMA, which includes that session. The configurable close EMA must turn from red to green on that same session. Red is falling and green is rising. A flat EMA keeps its last color. Missing daily data resets indicator warmup, and the SMA must be positive. Apply the daily RID limit to that same session.
2. Wait for the first eligible regular five-minute candle with `close < open` that starts at or after `start_time` (default `09:30` New York time). Use a five-minute candle start from `09:30` through `15:55`. At the bear's close, calculate the buffer as `entry_atr_buffer ×` its five-minute Wilder ATR(20). Take the highest of today's regular-session high from the open through that bear plus the buffer, the preceding NYSE session's high from the daily cache plus the same buffer, and the preceding session's plotted Daily Upper as-is. Round the chosen price up to the tick and fix it as the buy stop. Allow one attempt per session.
3. Use the lower of the order session's plotted Daily Lower and the preceding session's plotted Daily Upper. Round the selected level down to the tick and require a positive stop strictly below the entry trigger. Both levels must be valid. When verified five-minute opens are available, they must agree with the respective daily opens within 5%. An unavailable order-session Lower rejects the attempt. The audit identifies the qualifying daily close, volatility ratio, prior Daily Upper, and the level that set the stop.
4. Use Entry 1's position sizing with the selected stop. Fix the stop and share count at submission. The order activates on the next eligible regular-session bar. With `next_day_entry = true` (the default), an unfilled order expires at 9:35 a.m. ET the next NYSE session. Set `next_day_entry = false` to expire it at today's regular-session close, including on early-close days. After a fill, the initial stop and enabled Exits 4 and 5 protect the position.

### Entry 4

On the preceding completed NYSE session, require the fast daily close EMA to turn red to green and finish strictly above the slow daily close EMA. The fast EMA can already be above the slow EMA before the color turn. Both averages need valid warmup. This EMA comparison replaces Entry 3's daily ATR/Close test. Entry 4 continues to use five-minute ATR for the order buffer.

```toml
[entry4]
enabled = true
start_time = "14:30"
fast_ema_period = 20
slow_ema_period = 50
max_days_in_rid_range = 24
entry_atr_buffer = 0.25
next_day_entry = false
```

Entry 4 uses the buy stop formula, protective stop, sizing and Exits 4 and 5 described for Entry 3. Set Entry 4’s start time, ATR buffer and order expiry with `start_time`, `entry_atr_buffer` and `next_day_entry` under `[entry4]`. Any omitted order setting uses the corresponding `[entry3]` setting, including when Entry 3 is disabled. When enabled, Entry 4 participates in Combined. The order audit shows both prior daily EMA values.

### Daily RID limit for all entries

Set `max_days_in_rid_range = 24` separately under each of `[entry1]` through
`[entry5]`. Entries 1–4 check **Daily RID Days** from the immediately preceding
completed NYSE session. Entry 5 checks the completed signal-day candle at the
close. The limit applies when qualifying a new setup; pending orders are not
rechecked on their fill day.

The setting accepts nonnegative integers. A reading above the limit blocks
the setup; equality passes, and a missing reading does not block it. The
default of `24` passes every current RID reading (`0`–`24`).

### Entry 5

Enable Entry 5 in the symbol config to include it in Combined.
Entry 5 uses its initial protective stop and the enabled Exits
4 and 5.

```toml
[entry5]
enabled = true
ema_period = 50
entry_atr_buffer = 0.25
stop_lookback_days = 1
```

At the completed NYSE daily close, require a bearish candle (`close < open`)
that closes strictly above its daily close EMA, including the signal candle.
The buy stop is the signal high plus `entry_atr_buffer ×` daily Wilder ATR(20),
rounded up to the tick. The initial stop is the lowest low of the signal day
and the preceding `stop_lookback_days` consecutive trading sessions, rounded
down to the tick. Use `1` for two candles total, or `2` for three. Missing
daily candles reset warmup; the EMA, ATR and stop lookback must all be ready.

Use Entry 1's sizing and gap-fill checks. The trigger, initial stop and share
count are fixed at submission. The order is active from the next regular NYSE
open through the close of the third following trading session, including an
early close. Subsequent qualifying signals do not replace a working order.
If the replay ends before the order resolves, the report shows it as pending.
The order audit shows the planned activation and expiry, and any eventual fill
keeps the signal candle as its daily reference.

All entries require a flat account with no working entry order to submit. When multiple intraday entries qualify on the same bear candle, the first valid submission in entry-number order wins. A waiting intraday entry can use a later eligible bear after an earlier order or position resolves. The five-minute candle that closes a position or rejects a working order is ineligible for intraday entries. Entry 5 checks the account at the daily close after those five-minute bars have been processed. The optional same-day-close and next-session-open comparisons use Entry 1 only.

### Shared stop for Exits 3–5

The default replay carries one position and one protective stop. The highest eligible raise takes effect. Ties go to the lowest exit number, and an equal price keeps the active stop's source. **Exit Reason**, after **Net P&L**, gives `Initial SL` or the rule that set the stop at the fill. The report shows any position still open at cutoff.

- **Exit 3.** Applies to Entries 1 and 2. From the 9:45 a.m. ET candle on holding days 3–9, use the first bull candle whose high is strictly below either of the prior two valid Daily Lowers and whose low minus half its five-minute ATR(20) raises the stop. Apply the raise on the next regular-session bar, with at most one effective Exit 3 raise per session. Set the last eligible holding day with `[exit3].max_holding_days`. A raise must take effect by that day's close. The active stop protects the position after that.
- **Exit 4.** The third consecutive daily bear candle triggers a stop review at the next NYSE open for a carried position.
- **Exit 5.** A daily EMA20 change from green to red triggers the same review at the next NYSE open for a carried position.

Exits 4 and 5 propose the lowest low of the last four completed daily sessions, including the trigger session, minus 0.25 times the trigger session's daily Wilder ATR(20). Set `lookback` and `atr_multiplier` separately under `[exit4]` and `[exit5]`. All stop proposals round down to the tick. Exit 3 uses Daily Lowers from the Yahoo snapshot and checks available daily and five-minute opens within 5%. The audit shows the source, trigger and effective time of each raise.

Use `trailing_stop`, `exit4` and `exit5` under `[exits]` to toggle the three rules independently.

To run the legacy exits, copy the TOML alongside the original and enable
`same_day_close` or `next_session_open` in `[exits]`. For a legacy-only run,
set `trailing_stop`, `exit4`, `exit5` and `[entry5].enabled` to `false`, and
choose a distinct `--output`. The legacy comparisons compound independently.
If a managed replay is enabled, the report and terminal show the Combined
breakdown.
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
Select a trade row to open its entry, or click **Exit time** to open its exit.
In **5 min**, the chart shows two prior and up to 20 following trading sessions
around the fill and reports shorter cache coverage.
**Daily RID Days** is sortable and counts consecutive NYSE closes that extend
the active RID range through the same signal-reference candle as the other daily
columns. A close must be strictly more than one cent inside both bounds. A new
range shows `0`, including resets at the 25-session limit or after a gap. An
unavailable reference candle shows `—`.
Use **1 day** in the trade chart to see the daily price and volatility panes, including
RID and ATR/Close. The RID bands and legend reading are always enabled in the
report. For the active scenario, green **Entry** labels appear below
the daily candles. Red labels above them show the recorded exit reason, such as
**Exit 4** or **Initial SL**. Dots show exact fill prices. Dashed red stop-loss
lines track each trade's protective stop from entry through exit, or through the
report mark for an open position. Fills
without a daily candle remain accessible in **5 min**. A selected trade opens
with its full holding period, 20 trading sessions before entry, and 40 after
exit when available. The selected fill and its stop line are highlighted.
Select **5 min** to return to the selected fill. Both
views work offline in the report. The daily chart
uses `[chart].daily_ema_period` and `[chart].daily_atr_sma_period` with defaults
of 50 and 60, respectively.
Order-event buttons bring the selected session into view. The chart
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
