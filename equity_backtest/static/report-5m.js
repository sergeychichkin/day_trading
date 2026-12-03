"use strict";

const get = id => document.getElementById(id);
const data = JSON.parse(get("report-data").textContent);
const shortReplay = data.direction === "short";
const entryOrderName = shortReplay ? "Sell stop" : "Buy stop";
const openPositionName = shortReplay ? "Open short position" : "Open position";
const ny = {timeZone: "America/New_York"};
const stamp = new Intl.DateTimeFormat("en-US", {
    ...ny, year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const dayTick = new Intl.DateTimeFormat("en-US", {...ny, month: "short", day: "numeric"});
const clockTick = new Intl.DateTimeFormat("en-US", {...ny, hour: "2-digit", minute: "2-digit", hourCycle: "h23"});
const timestamp = time => stamp.format(time * 1000);
const clockTime = time => clockTick.format(time * 1000);
const sessionDateFormat = new Intl.DateTimeFormat("sv-SE", {...ny, year: "numeric", month: "2-digit", day: "2-digit"});
const sessionDate = time => sessionDateFormat.format(time * 1000);
const usd = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
const px = new Intl.NumberFormat("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 4});
const referencePrice = new Intl.NumberFormat("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 20});
const count = new Intl.NumberFormat("en-US", {maximumFractionDigits: 2});
const price = n => n == null ? "—" : px.format(n);
const money = n => usd.format(n);
const pct = n => n == null ? "—" : `${n.toFixed(2)}%`;
const profitFactor = n => n === "infinite" ? "∞" : n == null ? "—" : n.toFixed(2);
const colors = {up: "#10b981", down: "#ef4444", upper: "#f1c375", lower: "#7eb8f1", vwap: "#c6a1fa", order: "#58dbe5"};
const exitNames = {same_day_close: "Same-day close", next_session_open: "Next-session open"};
const exitMarkers = {protective_stop: "Stop", same_day_close: "Day close", next_session_open: "Next open"};
const stopName = source => source == null ? "Initial SL" : `Exit ${source}`;
const exitName = trade => trade.exit_reason === "protective_stop" ? stopName(trade.stop_source) : exitNames[trade.exit_reason];
const entryNumber = item => item.entry_number ?? 1;
const entryLabel = item => `Entry ${entryNumber(item)}`;
const STEP = 300;

function chart(id, priceChart = false) {
    return LightweightCharts.createChart(get(id), {
        autoSize: true,
        layout: {background: {color: "#101824"}, textColor: "#aebbd0", fontFamily: "Segoe UI, sans-serif"},
        grid: {vertLines: {visible: false}, horzLines: {color: "#202b3d"}},
        rightPriceScale: {borderColor: "#273347"},
        crosshair: {mode: LightweightCharts.CrosshairMode.Normal},
        localization: {timeFormatter: timestamp},
        timeScale: {
            borderColor: "#273347", timeVisible: priceChart, lockVisibleTimeRangeOnResize: true,
            ...(priceChart ? {minBarSpacing: 0.05, tickMarkFormatter: (time, type) =>
                (type < 3 ? dayTick : clockTick).format(time * 1000)} : {}),
        },
    });
}

const equity = chart("equity");
const drawdown = chart("drawdown");
const intraday = chart("price", true);
const quiet = {priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false};
const equityLine = equity.addLineSeries({...quiet, color: "#58daba"});
const benchmark = equity.addLineSeries({...quiet, color: colors.lower});
const drawdownLine = drawdown.addLineSeries({...quiet, color: "#ff8a8a", priceFormat: {
    type: "custom", formatter: pct, minMove: 0.01,
}});
const earningsDates = new Set(data.earnings_dates ?? []);
const earningsToggle = get("show-earnings");
const earningsDividers = earningsDates.size ? addEarningsDividers(intraday) : null;
const earningsSession = session => session.bars.length > 0 && earningsDates.has(session.date);
const candles = intraday.addCandlestickSeries({
    ...quiet, upColor: colors.up, downColor: colors.down, wickUpColor: colors.up, wickDownColor: colors.down,
    borderVisible: false,
});
const volumeScale = {priceScaleId: "volume", priceFormat: {type: "volume"}};
const volume = intraday.addHistogramSeries({...quiet, ...volumeScale});
const volumeAverage = intraday.addLineSeries({...quiet, ...volumeScale, title: "Volume SMA(20)",
    color: "#58daba", lineWidth: 1});
intraday.priceScale("volume").applyOptions({scaleMargins: {top: 0.81, bottom: 0.02}});
const {high_atr_multiplier: highMultiplier, low_atr_multiplier: lowMultiplier} = data.settings.chart;
const atrOverlays = [
    {id: "high-atr", label: "High +", field: "high", direction: 1, multiplier: highMultiplier, color: "#f4ae75"},
    {id: "low-atr", label: "Low −", field: "low", direction: -1, multiplier: lowMultiplier, color: "#85a5f1"},
].map(guide => {
    const checkbox = get(guide.id);
    const input = get(`${guide.id}-multiplier`);
    checkbox.checked = false;
    input.value = guide.multiplier;
    const title = atrLabel(guide);
    checkbox.setAttribute("aria-label", title);
    const series = intraday.addLineSeries({...quiet, title, color: guide.color, visible: false, lineWidth: 1});
    const overlay = {...guide, checkbox, series};
    checkbox.addEventListener("change", () => {
        series.applyOptions({visible: checkbox.checked});
        legend(legendTime);
    });
    input.addEventListener("input", () => {
        if (!input.validity.valid || !Number.isFinite(input.valueAsNumber)) return;
        overlay.multiplier = input.valueAsNumber;
        const title = atrLabel(overlay);
        checkbox.setAttribute("aria-label", title);
        series.applyOptions({title});
        drawATR(overlay);
        legend(legendTime);
    });
    input.addEventListener("blur", () => { input.value = overlay.multiplier; });
    return overlay;
});
const overlays = [];
const scopedBars = new Map();
let legendTime = null;
const starts = new Map();
const tradeMarkers = new Map();
const tradeChartSessions = [...Object.values(data.months).flat(), ...(data.chart_context ?? [])]
    .sort((a, b) => a.date.localeCompare(b.date));
const tradeSessionsBefore = data.trade_chart_sessions_before ?? 2;
const tradeSessionsAfter = data.trade_chart_sessions_after ?? 20;
const combined = data.scenarios.find(item => item.id === "trailing_stop");
const summaryRows = combined ? [
    combined,
    ...combined.entry_breakdown.map(stats => ({id: `entry${stats.entry_number}`, label: entryLabel(stats), stats})),
] : data.scenarios;
let active = summaryRows[0];
let plottedAccount;
let dailyMode = false;
let dailySnapshot;
let dailyChartInitialized = false;
let dailyChart;
let dailyBarDates;
let selectedTrade = null;

get("earnings-control").hidden = !hasPlottableEarnings();
earningsToggle.addEventListener("change", () => {
    earningsDividers?.applyOptions({visible: earningsToggle.checked});
    dailyChart?.setEarningsVisible(earningsToggle.checked);
});

function hasPlottableEarnings() {
    if (!earningsDates.size) return false;
    if (Object.values(data.months).some(sessions => sessions.some(earningsSession))) return true;
    if (readDailySnapshot()?.bars?.some(bar => earningsDates.has(bar.time))) return true;
    if (!(data.chart_context ?? []).some(earningsSession)) return false;
    return data.scenarios.some(scenario => scenario.trades.some(trade =>
        trade.exit_time != null && [trade.date ?? trade.entry_date, trade.exit_date]
            .some(day => tradeWindowForDay(day).window?.some(earningsSession))));
}

intraday.subscribeClick(({hoveredObjectId}) => {
    const marker = tradeMarkers.get(hoveredObjectId);
    if (marker) jumpTrade(marker.trade, marker.exit);
});

function line(points, color, style = LightweightCharts.LineStyle.Solid, showSinglePoint = false, title = "") {
    if (points.length) {
        const series = intraday.addLineSeries({...quiet, title, color, lineStyle: style, lineWidth: 1,
            pointMarkersVisible: showSinglePoint && points.length === 1, pointMarkersRadius: 3});
        series.setData(points);
        overlays.push(series);
    }
}

function horizontal(start, end, value, color, style, showSinglePoint = false) {
    if (value == null) return;
    const points = [];
    for (let time = start; time <= end; time += STEP) points.push({time, value});
    line(points, color, style, showSinglePoint);
}

function legend(time) {
    const item = scopedBars.get(time);
    if (!item) return;
    legendTime = time;
    const {bar, session} = item;
    const volumeRatio = bar.volume_sma_20 > 0 ? `${(bar.volume / bar.volume_sma_20).toFixed(2)}×` : "—";
    const text = [timestamp(time), `O ${price(bar.open)}`, `H ${price(bar.high)}`, `L ${price(bar.low)}`,
        `C ${price(bar.close)}`, `Volume Ratio ${volumeRatio}`, `VWAP ${price(bar.vwap)}`,
        `Upper ${price(session.upper)}`, `Lower ${price(session.lower)}`];
    for (const overlay of atrOverlays) {
        if (!overlay.checkbox.checked) continue;
        const buffer = atrBuffer(bar, overlay);
        const level = buffer == null ? null : bar[overlay.field] + buffer;
        text.push(`${atrLabel(overlay)} (buffer ${price(buffer == null ? null : Math.abs(buffer))}) = ${price(level)}`);
    }
    if (session.levels_status !== "available") text.push(session.levels_status.replaceAll("_", " "));
    if (session.exit_only) text.push("Exit-only session");
    get("chart-legend").textContent = text.join(" · ");
}

intraday.subscribeCrosshairMove(({time}) => {
    if (time != null) legend(time);
});

function addRow(body, values) {
    const row = body.insertRow();
    for (const value of values) row.insertCell().textContent = value;
    return row;
}

function drawEvents(month, lastMonth) {
    const body = get("orders").tBodies[0];
    body.replaceChildren();
    get("event-month").textContent = month === lastMonth ? `Events shown for ${month}`
        : `Events shown for ${month} through ${lastMonth}`;
    const events = active.events.filter(event => starts.has(event.date));
    if (!events.length) {
        addRow(body, ["No order events in this chart window"]).cells[0].colSpan = 7;
    } else {
        for (const event of events) {
            const adjustment = event.adjustment;
            const intradayAdjustment = adjustment && (adjustment.source ?? 3) === 3;
            const trigger = adjustment && scopedBars.get(adjustment.candle_time);
            const hasPriorSignal = event.prior_signal_time != null;
            const dailySignal = entryNumber(event) === 5 || (shortReplay && entryNumber(event) === 2);
            const dailyClose = dailySignal && event.time === starts.get(event.date)?.session.close_utc;
            const chartTime = hasPriorSignal || dailyClose ? event.time - STEP
                : intradayAdjustment && trigger ? adjustment.candle_time : event.time;
            let detail = `${entryLabel(event)} · ${event.detail}`;
            if (event.short_entry2_signal) {
                const {rid_days, rid_lower, fast_ema, slow_ema, low, highest_high, atr} = event.short_entry2_signal;
                const comparison = fast_ema < slow_ema ? " < " : " · ";
                detail += ` ${rid_lower} after ${rid_days} RID days · Fast EMA ${fast_ema}${comparison}Slow EMA ${slow_ema}`
                    + (fast_ema < slow_ema ? "" : " (fast below slow at calculation precision)")
                    + ` · Breakdown low ${low} · Range and breakdown high ${highest_high} · Daily ATR(20) ${atr}`;
            }
            if (event.activation_time != null && event.expiry_time != null) {
                detail += ` · Eligible ${timestamp(event.activation_time)} ET · Expires ${timestamp(event.expiry_time)} ET`;
            }
            if (hasPriorSignal) {
                const priorLabel = entryNumber(event) === 2 ? "Prior high-volume bull" : "Prior daily close";
                detail += ` · ${priorLabel} ${timestamp(event.prior_signal_time)} ET · Prior Daily Upper ${referencePrice.format(event.prior_upper)}`;
                if (event.prior_atr_close_ratio != null) {
                    detail += ` · ATR/Close ÷ SMA ${event.prior_atr_close_ratio.toFixed(2)}×`;
                }
                if (event.prior_fast_ema != null && event.prior_slow_ema != null) {
                    detail += ` · Fast EMA ${referencePrice.format(event.prior_fast_ema)} · Slow EMA ${referencePrice.format(event.prior_slow_ema)}`;
                }
            }
            if (adjustment) {
                const triggerLabel = intradayAdjustment ? "Triggering candle" : "Triggering daily close";
                detail += ` · ${triggerLabel} ${timestamp(adjustment.candle_time)} · Effective ${timestamp(adjustment.effective_time)}`;
                const levelKind = shortReplay ? "upper" : "lower";
                const lookups = trigger?.session[`prior_${levelKind}s`] ?? [];
                 const levels = lookups.slice(0, adjustment.prior_session_count);
                 if (levels.length) {
                     detail += ` · Prior daily ${levelKind}s ` + levels.map(level =>
                         `${level.date} ${level[levelKind] ?? "—"} (${level.status.replaceAll("_", " ")})`).join(" / ");
                }
            }
            const row = addRow(body, [
                timestamp(event.time), event.action, detail, price(event.trigger), price(event.stop), event.shares ?? "—",
            ]);
            row.insertCell().append(button("Show event", () => {
                selectedTrade = null;
                switchTimeframe(false, false);
                jump(intradayAdjustment && trigger ? trigger.session.date : event.date, chartTime,
                    `Order event · ${timestamp(event.time)} · ${detail}`);
            }));
        }
    }
}

function showSession(day, time, range) {
    const item = starts.get(day);
    if (!item) return;
    intraday.timeScale().setVisibleLogicalRange(range ?? {from: item.first, to: item.last});
    const anchor = Math.min(time ?? item.session.open_utc, item.session.close_utc - STEP);
    legend(anchor);
}

function scenarioSessions(month) {
    return (data.months[month] ?? []).filter(session => !session.exit_only || active.id === "next_session_open");
}

function nextMonth(month) {
    const [year, index] = month.split("-").map(Number);
    return index === 12 ? `${year + 1}-01` : `${year}-${String(index + 1).padStart(2, "0")}`;
}

function chartSessions(month) {
    return [...scenarioSessions(month), ...scenarioSessions(nextMonth(month))];
}

function atrLabel({label, multiplier}) {
    return `${label} ${multiplier} ATR`;
}

function atrBuffer(bar, {multiplier, direction}) {
    const buffer = direction * multiplier * bar.atr;
    return bar.atr != null && Number.isFinite(buffer) ? buffer : null;
}

function drawATR(overlay) {
    const points = [];
    for (const {bar} of scopedBars.values()) {
        const buffer = atrBuffer(bar, overlay);
        if (buffer == null) continue;
        const value = bar[overlay.field] + buffer;
        if (Number.isFinite(value)) points.push({time: bar.time, value});
    }
    overlay.series.setData(points);
}

function drawVolumeAndATR(prices) {
    volume.setData(prices.map(bar => ({
        time: bar.time, value: bar.volume,
        color: bar.close >= bar.open ? "#10b98166" : "#ef444466",
    })));
    volumeAverage.setData(prices.filter(bar => bar.volume_sma_20 != null)
        .map(bar => ({time: bar.time, value: bar.volume_sma_20})));
    atrOverlays.forEach(drawATR);
}

function drawStops(trade, sessions, endTime) {
    const adjustments = trade.stop_adjustments;
    let start = trade.entry_time;
    let stop = trade.initial_stop;
    const drawSegment = end => {
        for (const session of sessions) {
            if (trade.exit_reason === "next_session_open" && session.date !== trade.date) continue;
            horizontal(Math.max(start, session.open_utc), Math.min(end, session.close_utc - STEP),
                stop, colors.down, LightweightCharts.LineStyle.Dashed, true);
        }
    };
    for (const adjustment of adjustments) {
        drawSegment(Math.min(endTime, adjustment.effective_time - STEP));
        start = adjustment.effective_time;
        stop = adjustment.new_stop;
    }
    drawSegment(endTime);
}

function drawEntryOrders(sessions, prices) {
    if (!sessions.length) return;
    const orders = new Map();
    for (const event of active.events) {
        if (event.action === "submitted" && event.order_id != null) {
            orders.set(event.order_id, {start: event.time, value: event.trigger});
        } else if (["filled", "expired", "rejected"].includes(event.action) && orders.has(event.order_id)) {
            orders.get(event.order_id).end = event.time;
        }
    }
    const sessionCloses = new Map([...starts.values()].map(item => [item.session.close_utc, item]));
    for (const {start, value, end = active.pending_entry?.mark_time} of orders.values()) {
        if (end == null || end < prices[0].time || start > sessions.at(-1).close_utc) continue;
        const points = prices.filter(bar => bar.time >= start && bar.time <= end)
            .map(bar => ({time: bar.time, value}));
        const closingSession = sessionCloses.get(start);
        if (closingSession) {
            points.unshift({time: start, value});
            closingSession.hasClosingOrder = true;
        }
        const expirySession = sessionCloses.get(end);
        if (expirySession && end > start) {
            points.push({time: end, value});
            expirySession.hasClosingOrder = true;
        }
        line(points, colors.order, LightweightCharts.LineStyle.Solid, true, entryOrderName);
    }
}

function drawMonth(month, focusDay, focusTime, tradeWindow) {
    const sessions = tradeWindow ?? chartSessions(month);
    get("month").value = month;
    get("selected-trade").textContent = "";
    scopedBars.clear();
    legendTime = null;
    starts.clear();
    tradeMarkers.clear();
    candles.setMarkers([]);
    for (const series of overlays.splice(0)) intraday.removeSeries(series);
    const prices = [];
    for (const session of sessions) {
        for (const bar of session.bars) {
            prices.push(bar);
            scopedBars.set(bar.time, {bar, session});
        }
        starts.set(session.date, {session, hasClosingOrder: false});
    }
    candles.setData(prices);
    earningsDividers?.setData(sessions.filter(earningsSession)
        .map(session => ({time: session.bars[0].time, value: 1})));
    drawVolumeAndATR(prices);
    drawEntryOrders(sessions, prices);
    let chartPoints = 0;
    for (const item of starts.values()) {
        item.first = chartPoints;
        chartPoints += item.session.bars.length + Number(item.hasClosingOrder);
        item.last = chartPoints - 1;
    }
    for (const session of sessions) {
        const lastBar = session.close_utc - STEP;
        horizontal(session.open_utc, lastBar, session.upper, colors.upper);
        horizontal(session.open_utc, lastBar, session.lower, colors.lower);
        line(session.bars.filter(bar => bar.vwap != null).map(bar => ({time: bar.time, value: bar.vwap})), colors.vwap);
    }
    const markers = active.events.filter(event => event.action === "signal" && scopedBars.has(event.time - STEP))
        .map(event => ({time: event.time - STEP, position: shortReplay ? "belowBar" : "aboveBar",
            shape: "circle", color: shortReplay ? colors.lower : colors.upper,
            text: entryNumber(event) === 1 ? "Signal" : `${entryLabel(event)} signal`}));
    const position = active.open_position;
    const charts = position ? [...active.trades, {...position, date: position.entry_date}] : active.trades;
    for (const trade of charts) {
        if (scopedBars.has(trade.entry_time)) {
            const id = `entry-${trade.entry_time}`;
            markers.push({id, time: trade.entry_time, position: shortReplay ? "aboveBar" : "belowBar",
                shape: shortReplay ? "arrowDown" : "arrowUp", color: shortReplay ? colors.down : colors.up,
                text: shortReplay ? "Sell short" : "Buy"});
            if (trade.exit_date) tradeMarkers.set(id, {trade, exit: false});
        }
        const end = trade.exit_time ?? trade.mark_time;
        if (sessions.length && trade.entry_time <= sessions.at(-1).close_utc && end >= sessions[0].open_utc) {
            drawStops(trade, sessions, end);
        }
        for (const adjustment of trade.stop_adjustments) {
            const source = adjustment.source ?? 3;
            const time = source === 3 ? adjustment.candle_time : adjustment.effective_time;
            if (scopedBars.has(time)) {
                markers.push({time, position: shortReplay ? "aboveBar" : "belowBar", shape: "circle",
                    color: colors.down, text: `Exit ${source} stop ${price(adjustment.new_stop)}`});
            }
        }
        if (starts.has(trade.exit_date)) {
            const {session} = starts.get(trade.exit_date);
            const id = `exit-${trade.entry_time}`;
            const label = shortReplay ? `Buy to cover · ${exitName(trade)}` : exitMarkers[trade.exit_reason];
            markers.push({id, time: Math.min(trade.exit_time, session.close_utc - STEP),
                position: shortReplay ? "belowBar" : "aboveBar", shape: shortReplay ? "arrowUp" : "arrowDown",
                color: shortReplay ? colors.up : colors.down, text: label + (trade.ambiguous ? " · ambiguous" : "")});
            tradeMarkers.set(id, {trade, exit: true});
        }
    }
    candles.setMarkers(markers.sort((a, b) => a.time - b.time));
    intraday.priceScale("right").applyOptions({autoScale: true});
    if (sessions.length) {
        showSession(focusDay ?? sessions[0].date, focusTime,
            tradeWindow ? {from: 0, to: chartPoints - 1} : undefined);
    }
    drawEvents(tradeWindow ? sessions[0].date.slice(0, 7) : month, sessions.at(-1)?.date.slice(0, 7) ?? month);
}

function jump(day, time, description, tradeWindow, entryDay) {
    if (tradeWindow) {
        const month = get("month");
        const target = day.slice(0, 7);
        const selected = starts.has(day) ? month.value : target;
        const pickerMonth = [...month.options].some(option => option.value === selected)
            ? selected : entryDay.slice(0, 7);
        drawMonth(pickerMonth, day, time, tradeWindow);
    } else if (starts.has(day)) showSession(day, time);
    else drawMonth(day.slice(0, 7), day, time);
    get("selected-trade").textContent = description;
    const chartSection = get("trade-chart");
    chartSection.focus({preventScroll: true});
    chartSection.scrollIntoView({block: "start"});
}

function jumpIntradayTrade(trade, exit) {
    const entryDay = trade.date ?? trade.entry_date;
    if (trade.exit_time == null) {
        jump(entryDay, trade.entry_time, `${shortReplay ? "Open short entry" : "Open entry"} · ${entryLabel(trade)} · ${timestamp(trade.entry_time)}`);
        return;
    }
    const day = exit ? trade.exit_date : entryDay;
    const time = exit ? trade.exit_time : trade.entry_time;
    const {before, after, window} = tradeWindowForDay(day);
    const shortfall = before < tradeSessionsBefore || after < tradeSessionsAfter
        ? ` · Cache coverage: ${before} of ${tradeSessionsBefore} prior, ${after} of ${tradeSessionsAfter} following sessions`
        : "";
    const action = shortReplay ? (exit ? "Buy to cover" : "Sell short") : (exit ? "Exit" : "Entry");
    jump(day, time, `${action}: ${timestamp(time)} · ${exitName(trade)}`
        + ` · ${entryLabel(trade)}` + (trade.ambiguous ? " · Ambiguous path: simulated entry then stop" : "")
        + shortfall, window, entryDay);
}

function tradeWindowForDay(day) {
    const index = tradeChartSessions.findIndex(session => session.date === day);
    const before = Math.min(Math.max(index, 0), tradeSessionsBefore);
    const after = index < 0 ? 0 : Math.min(tradeChartSessions.length - index - 1, tradeSessionsAfter);
    const window = index < 0 ? undefined : tradeChartSessions.slice(index - before, index + after + 1);
    return {before, after, window};
}

function readDailySnapshot() {
    if (dailySnapshot === undefined) dailySnapshot = JSON.parse(get("report-daily-data").textContent);
    return dailySnapshot;
}

function initializeDailyChart() {
    if (dailyChartInitialized) return;
    dailyChartInitialized = true;
    const snapshot = readDailySnapshot();
    const host = get("daily-chart-host");
    if (!snapshot?.bars?.length) {
        const notice = get("daily-availability");
        notice.hidden = false;
        notice.textContent = "No daily candles available in the report's cache.";
        return;
    }
    dailyBarDates = new Set(snapshot.bars.map(bar => bar.time));
    host.append(get("report-daily-widget").content.cloneNode(true));
    host.hidden = false;
    dailyChart = createDailyChart(host, snapshot, earningsDates);
    dailyChart.setEarningsVisible(earningsToggle.checked);
}

function dailyTradeFills(trade, selectedExit = null) {
    const fills = [{date: trade.date ?? trade.entry_date, price: trade.entry_price, side: "entry",
        selected: selectedExit === false, buy: !shortReplay,
        label: (shortReplay ? "Sell short · " : "") + entryLabel(trade)}];
    if (trade.exit_date) {
        fills.push({date: trade.exit_date, price: trade.exit_price, side: "exit",
            selected: selectedExit === true, buy: shortReplay,
            label: (shortReplay ? "Buy to cover · " : "") + (exitName(trade) ?? "Exit")});
    }
    return fills;
}

function dailyStopAdjustments(trade) {
    return (trade.stop_adjustments ?? []).filter(item => item.effective_time <= (trade.exit_time ?? trade.mark_time))
        .sort((a, b) => a.effective_time - b.effective_time);
}

function dailyTradeStops(trade) {
    const first = trade.date ?? trade.entry_date;
    const last = trade.exit_date ?? sessionDate(trade.mark_time);
    const adjustments = dailyStopAdjustments(trade);
    const points = [];
    let stop = trade.initial_stop;
    let next = 0;
    for (const {time} of dailySnapshot.bars) {
        if (time < first) continue;
        if (time > last) break;
        while (next < adjustments.length && sessionDate(adjustments[next].effective_time) <= time) {
            stop = adjustments[next++].new_stop;
        }
        points.push({time, stop});
    }
    return points;
}

function drawDailyOverlay(focusedTrade = null, focusedFills = []) {
    const {trades, open_position: openPosition} = active;
    const positions = openPosition ? [...trades, openPosition] : trades;
    dailyChart.setTradeOverlay({
        fills: positions.flatMap(trade => trade === focusedTrade ? focusedFills : dailyTradeFills(trade)),
        stops: positions.map(trade => ({points: dailyTradeStops(trade), selected: trade === focusedTrade})),
    });
}

function drawDailyTrade(trade, exit) {
    const first = trade.date ?? trade.entry_date;
    const last = trade.exit_date ?? sessionDate(trade.mark_time);
    const focus = exit ? last : first;
    const dates = dailySnapshot?.session_dates ?? [];
    const preceding = dates.filter(day => day < first).slice(-20);
    const following = trade.exit_date ? dates.filter(day => day > last).slice(0, 40) : [];
    const before = preceding.filter(day => dailyBarDates?.has(day)).length;
    const after = following.filter(day => dailyBarDates?.has(day)).length;
    const adjustments = dailyStopAdjustments(trade);
    const fills = dailyTradeFills(trade, exit);
    const missing = dates.filter(day => day >= first && day <= last && !dailyBarDates?.has(day)).length;
    if (dailyChart) {
        drawDailyOverlay(trade, fills);
        dailyChart.showRange(preceding[0] ?? first, following.at(-1) ?? last, focus);
    }
    const details = get("daily-trade-details");
    details.hidden = false;
    details.replaceChildren();
    const summary = document.createElement("p");
    summary.textContent = `${entryLabel(trade)} · Daily coverage: ${before} of 20 prior sessions`
        + (trade.exit_date ? `, ${after} of 40 after exit` : ` · ${openPositionName}`)
        + (missing ? ` · ${missing} missing during the holding period` : "");
    details.append(summary);
    const ledger = document.createElement("ul");
    function addDetail(text) {
        const item = document.createElement("li");
        item.textContent = text;
        ledger.append(item);
    }
    for (const fill of fills) {
        const isExit = fill.side === "exit";
        const time = isExit ? trade.exit_time : trade.entry_time;
        const label = shortReplay ? (isExit ? "Buy to cover" : "Sell short") : (isExit ? "Exit" : "Entry");
        addDetail(`${label}${fill.selected ? " (selected)" : ""} · ${timestamp(time)} ET · ${price(fill.price)}`
            + (dailyBarDates?.has(fill.date) ? "" : " · Daily candle missing"));
        ledger.lastElementChild.append(" ", button(`Show ${fill.side} on 5 min`, () => {
            selectedTrade = {trade, exit: isExit};
            switchTimeframe(false);
        }));
    }
    if (!trade.exit_date) addDetail(`Report mark · ${timestamp(trade.mark_time)} ET · ${price(trade.mark_price)}`);
    addDetail(`${shortReplay ? "Initial buy-to-cover stop" : "Initial protective stop"} · ${price(trade.initial_stop)}`);
    for (const item of adjustments) {
        addDetail(`${stopName(item.source ?? 3)} stop effective · ${timestamp(item.effective_time)} ET · `
            + `${price(item.old_stop)} → ${price(item.new_stop)}`);
    }
    details.append(ledger);
}

function drawDailySelection(focus = dailyChart?.getDate()) {
    if (selectedTrade) {
        drawDailyTrade(selectedTrade.trade, selectedTrade.exit);
        return;
    }
    get("daily-trade-details").hidden = true;
    if (!dailyChart) return;
    focus ??= scopedBars.get(legendTime)?.session.date ?? `${get("month").value}-01`;
    drawDailyOverlay();
    dailyChart.showMonth(focus.slice(0, 7), focus);
}

function switchTimeframe(toDaily, navigate = true) {
    if (dailyMode === toDaily) return;
    dailyMode = toDaily;
    get("intraday-view").hidden = toDaily;
    get("daily-view").hidden = !toDaily;
    get("selected-trade").hidden = toDaily;
    get("show-one-day").setAttribute("aria-pressed", String(toDaily));
    get("show-five-minute").setAttribute("aria-pressed", String(!toDaily));
    if (toDaily) {
        initializeDailyChart();
        drawDailySelection(scopedBars.get(legendTime)?.session.date ?? `${get("month").value}-01`);
    } else if (navigate && selectedTrade) {
        jumpIntradayTrade(selectedTrade.trade, selectedTrade.exit);
    }
}

function jumpTrade(trade, exit) {
    selectedTrade = {trade, exit};
    if (!dailyMode) {
        jumpIntradayTrade(trade, exit);
        return;
    }
    drawDailyTrade(trade, exit);
    get("trade-chart").focus({preventScroll: true});
    get("trade-chart").scrollIntoView({block: "start"});
}

function button(label, click) {
    const node = document.createElement("button");
    node.type = "button";
    node.textContent = label;
    node.addEventListener("click", event => { event.stopPropagation(); click(); });
    return node;
}

const tradeTable = get("trades");
const tradeHeaders = [...tradeTable.tHead.rows[0].cells];
let sortedTradeHeader = null;
let tradeSortDirection = 1;

function tradeSortValue(trade, field) {
    if (field === "exit_reason") return exitName(trade);
    if (field === "entry_number") return entryNumber(trade);
    return trade[field] ?? trade.prior_daily?.[field];
}

function compareTrades(a, b) {
    const field = sortedTradeHeader.dataset.sort;
    const first = tradeSortValue(a, field);
    const second = tradeSortValue(b, field);
    if (first == null) return second == null ? 0 : 1;
    if (second == null) return -1;
    const order = typeof first === "string" ? first.localeCompare(second) : first - second;
    return tradeSortDirection * order;
}

for (const header of tradeHeaders) {
    const control = button("", () => {
        tradeSortDirection = sortedTradeHeader === header ? -tradeSortDirection : 1;
        sortedTradeHeader?.removeAttribute("aria-sort");
        sortedTradeHeader = header;
        header.setAttribute("aria-sort", tradeSortDirection === 1 ? "ascending" : "descending");
        drawTradeLog();
    });
    control.append(...header.childNodes);
    header.append(control);
}

function drawTradeLog() {
    const body = tradeTable.tBodies[0];
    body.replaceChildren();
    if (!active.trades.length) {
        addRow(body, [combined ? "No trades for this entry selection" : "No trades for this exit scenario"])
            .cells[0].colSpan = tradeHeaders.length;
        return;
    }
    const trades = sortedTradeHeader ? [...active.trades].sort(compareTrades) : active.trades;
    for (const trade of trades) {
        const daily = trade.prior_daily ?? {};
        const streak = daily.ema20_streak;
        const signalTime = trade.signal_date && trade.signal_date !== trade.date
            ? timestamp(trade.signal_time) : clockTime(trade.signal_time);
        const row = addRow(body, [entryNumber(trade), trade.date, signalTime, clockTime(trade.entry_time),
            price(trade.entry_price), price(trade.initial_stop), timestamp(trade.exit_time), price(trade.exit_price),
            trade.holding_days ?? "—", trade.mfe_r.toFixed(2), trade.mae_r.toFixed(2), money(trade.pnl),
            exitName(trade),
            streak > 0 ? `+${streak}` : streak ?? "—", daily.volume_sma20_ratio?.toFixed(2) ?? "—",
            daily.body_atr20_ratio?.toFixed(2) ?? "—", pct(daily.atr20_close_pct),
            trade.daily_rid_days ?? "—", money(trade.commission), money(trade.slippage), count.format(trade.shares),
        ]);
        const pnl = row.cells[11];
        if (trade.pnl > 0) pnl.classList.add("positive");
        if (trade.pnl < 0) pnl.classList.add("negative");
        row.tabIndex = 0;
        row.addEventListener("click", () => jumpTrade(trade, false));
        row.addEventListener("keydown", event => {
            if (event.target === row && event.key === "Enter") jumpTrade(trade, false);
        });
        const exitCell = row.cells[6];
        const exitLink = document.createElement("a");
        exitLink.href = "#trade-chart";
        exitLink.textContent = exitCell.textContent;
        exitLink.setAttribute("aria-label", `Show exit at ${exitLink.textContent}`);
        exitLink.addEventListener("click", event => {
            event.preventDefault();
            event.stopPropagation();
            jumpTrade(trade, true);
        });
        exitCell.replaceChildren(exitLink);
    }
}

function drawOpenPosition() {
    const summary = get("open-position");
    const position = active.open_position;
    summary.replaceChildren();
    summary.hidden = !position;
    if (!position) return;
    const mark = `Unrealized P&L ${money(position.unrealized_pnl)} at ${price(position.mark_price)} on ${timestamp(position.mark_time)}`;
    const queuedStop = position.pending_stop == null ? "" : ` · Queued Exit 3 stop ${price(position.pending_stop)}`;
    const details = document.createElement("p");
    details.textContent = `${openPositionName} · ${entryLabel(position)} · ${position.entry_date} ${clockTime(position.entry_time)} · ${count.format(position.shares)} shares`
        + ` at ${price(position.entry_price)} · ${shortReplay ? "Buy-to-cover stop" : "Active stop"} ${price(position.active_stop)} (${stopName(position.active_stop_source)})${queuedStop} · ${mark}`;
    summary.append(details, button("Show open entry", () => jumpTrade(position, false)));
}

function combinedEntryView(number) {
    const matches = item => item != null && entryNumber(item) === number;
    return {
        ...combined,
        entry_numbers: [number],
        trades: combined.trades.filter(matches),
        events: combined.events.filter(matches),
        open_position: matches(combined.open_position) ? combined.open_position : null,
        pending_entry: matches(combined.pending_entry) ? combined.pending_entry : null,
        skips_by_entry: {[number]: combined.skips_by_entry?.[number]
            ?? (combined.entry_numbers.length === 1 ? combined.skips : {})},
    };
}

function drawScenario() {
    const selection = summaryRows.find(item => item.id === get("scenario").value) ?? summaryRows[0];
    active = combined && selection !== combined ? combinedEntryView(selection.stats.entry_number) : selection;
    if (selectedTrade) {
        const old = selectedTrade.trade;
        const replacement = [...active.trades, active.open_position].find(trade => trade
            && entryNumber(trade) === entryNumber(old) && trade.entry_time === old.entry_time
            && (trade.exit_time ?? null) === (old.exit_time ?? null));
        selectedTrade = replacement ? {trade: replacement, exit: selectedTrade.exit} : null;
    }
    const entry1Active = active.entry_numbers?.includes(1) ?? true;
    const entry2Active = active.entry_numbers?.includes(2);
    const entry3Active = active.entry_numbers?.includes(3);
    const entry4Active = active.entry_numbers?.includes(4);
    const entry5Active = active.entry_numbers?.includes(5);
    const emaEntryActive = entry3Active || entry4Active;
    const managed = active.id === "trailing_stop";
    const firstWindow = entry1Active ? ` · Entry 1 ${shortReplay ? "bear" : "bull"} window ${entry.entry1_start_time}–${entry.entry1_end_time} ET` : "";
    const secondWindow = !entry2Active ? "" : shortReplay
        ? ` · Entry 2 at daily close · EMA(${shortEntry2.fast_ema_period}) < EMA(${shortEntry2.slow_ema_period}) · At least ${shortEntry2.rid_days} prior RID days`
        : ` · Entry 2 prior-session bull window ${entry2.start_time}–${entry2.end_time} ET`
            + ` · Five-minute Volume Ratio > ${entry2.min_volume_ratio}× · Daily Volume Ratio > 1×`;
    const entry3Start = entry3?.start_time ?? "09:30";
    const entry4Start = entry4?.start_time ?? entry3Start;
    const entry3Buffer = entry3?.entry_atr_buffer;
    const entry4Buffer = entry4?.entry_atr_buffer ?? entry3Buffer;
    const entry3Parameters = entry3Active ? ` · Entry 3 from ${entry3Start} ET · Daily EMA(${entry3.ema_period}) · ATR/Close ÷ SMA(${entry3.atr_sma_period}) < 1×` : "";
    const entry4Parameters = entry4Active ? ` · Entry 4 from ${entry4Start} ET · Daily EMA(${entry4.fast_ema_period}) > EMA(${entry4.slow_ema_period})` : "";
    const entry5Parameters = entry5Active
        ? ` · Entry 5 at daily close · Daily EMA(${entry5.ema_period}) · ${entry5.entry_atr_buffer}× daily ATR(20)` : "";
    const entry3Execution = entry3Active
        ? `Entry 3 requires the prior daily EMA(${entry3.ema_period}) to turn red to green and daily ATR(20)/Close to be strictly below its SMA(${entry3.atr_sma_period}), including that session. ` : "";
    const entry4Execution = entry4Active
        ? `Entry 4 requires the prior daily fast EMA(${entry4.fast_ema_period}) to turn red to green and finish strictly above the slow EMA(${entry4.slow_ema_period}). ` : "";
    const entry5Execution = entry5Active
        ? `Entry 5 submits after a daily bear closes strictly above its EMA(${entry5.ema_period}). `
            + `The buy stop is the signal day's high plus ${entry5.entry_atr_buffer} × daily Wilder ATR(20), rounded up to the tick. `
            + `The initial stop uses the lowest low of the signal day and the prior ${entry5.stop_lookback_days} `
            + `NYSE ${entry5.stop_lookback_days === 1 ? "session" : "sessions"}, rounded down to the tick. `
            + "The order is eligible at the next NYSE open and expires at the close of the third following NYSE session. "
            + "A new signal does not replace a working order. " : "";
    const distinctEmaOrderSettings = entry3Active && entry4Active && (entry3Start !== entry4Start || entry3Buffer !== entry4Buffer);
    const emaOrderTiming = distinctEmaOrderSettings
        ? `Entry 3 uses the first eligible bear starting at or after ${entry3Start} ET and a ${entry3Buffer} × ATR buffer. `
            + `Entry 4 uses the first eligible bear starting at or after ${entry4Start} ET and a ${entry4Buffer} × ATR buffer. Each can submit once per session. `
        : `The first eligible bearish candle starting at or after ${entry4Active ? entry4Start : entry3Start} ET can submit once. `
            + `The buffer is ${entry4Active ? entry4Buffer : entry3Buffer} × the bear candle's five-minute ATR(20). `;
    const emaOrderExecution = emaEntryActive
        ? emaOrderTiming
            + "The buy stop uses the highest of today's regular-session high through that candle plus the buffer, the prior session's daily high plus the same buffer, and the prior session's Daily Upper. "
            + (distinctEmaOrderSettings ? "Each buffer uses the bear candle's five-minute ATR(20). " : "")
            + "Round the chosen price up to the tick. "
            + "The initial stop uses the lower of the order session's Daily Lower and the prior Daily Upper, rounded down to the tick. "
            + "Both levels must be available. The stop and share count are fixed at submission. "
            + "Enabled Exits 4 and 5 can raise the stop after entry. " : "";
    const tieRule = active.entry_numbers?.length > 1
        ? "If entries qualify on the same bear candle, the first valid submission in entry-number order wins. " : "";
    const entry3SameDay = entry3Active && entry3?.next_day_entry === false;
    const entry4SameDay = entry4Active && (entry4?.next_day_entry ?? entry3?.next_day_entry) === false;
    const sameDayLabel = entry3SameDay && entry4SameDay ? "Entries 3 and 4" : entry4SameDay ? "Entry 4" : "Entry 3";
    const overnight = entry1Active || (entry2Active && !shortReplay) || (entry3Active && !entry3SameDay) || (entry4Active && !entry4SameDay);
    const sameDay = entry3SameDay || entry4SameDay;
    const overnightLabel = shortReplay && entry2Active ? "Entry 1 orders" : entry5Active
        ? "Overnight orders for Entries 1–4" : sameDay ? "Other working orders" : "Orders";
    const expiry = (sameDay ? `${sameDayLabel} orders expire at the regular-session close. ` : "")
        + (overnight ? `${overnightLabel} expire at 09:35 ET the next NYSE session. ` : "");
    const exit3Scope = (emaEntryActive || entry5Active) && exit3Summary && (entry1Active || entry2Active)
        ? ` Exit 3 applies to ${entry1Active && entry2Active ? "Entries 1 and 2" : `Entry ${entry1Active ? 1 : 2}`}.` : "";
    get("parameters").textContent = `${c.start} through ${c.end}` + firstWindow
        + secondWindow + entry3Parameters + entry4Parameters + entry5Parameters
        + ` · ${money(account.starting_balance)} start · ${account.risk_pct}% planned risk`;
    const entry2Execution = !entry2Active ? "" : shortReplay
        ? `Entry 2 requires at least ${shortEntry2.rid_days} prior RID days, fast daily EMA(${shortEntry2.fast_ema_period}) below slow EMA(${shortEntry2.slow_ema_period}), `
            + "and a daily bear closing strictly below the prior RID lower band. "
            + `The sell stop is the breakdown low minus ${shortEntry2.entry_atr_buffer} × daily ATR(20), rounded down. `
            + `The buy-to-cover stop is the highest high of the range and breakdown candle plus ${shortEntry2.stop_atr_buffer} × daily ATR(20), rounded up. `
            + `The order starts at the next NYSE open and lasts ${count.format(shortEntry2.valid_sessions)} `
            + `${shortEntry2.valid_sessions === 1 ? "session" : "sessions"}, expiring at the final regular close. `
        : "Entry 2 requires prior-session daily volume strictly above its 20-session SMA, including that session. "
            + `It also requires a bullish five-minute candle in the prior-session window with volume above ${entry2.min_volume_ratio} × its 20-bar SMA, including that candle. `
            + "The prior session's final regular five-minute close must be above its Daily Upper. "
            + "Today's first five-minute candle must have a low above that Upper. The first eligible bear, including the opening candle, can submit once. "
            + `The buy stop is the higher of today's regular-session high through that bear plus ${entry2.entry_atr_buffer} × its five-minute ATR(20) `
            + "and the previous regular session's close, rounded up to the tick. "
            + "The initial stop uses the previous session's Daily Upper. ";
    get("execution").textContent = (entry1Active ? entry1Execution : "") + entry2Execution
        + entry3Execution + entry4Execution + emaOrderExecution + entry5Execution + tieRule + orderExecution(expiry)
        + (managed ? exit3Scope + (entry1Active || entry2Active ? exit3Summary : "") + dailyExitSummary : "");
    const stats = active.stats;
    get("ending-equity").textContent = money(stats.ending_equity);
    get("net-pnl").textContent = money(stats.net_pnl);
    get("trade-count").textContent = count.format(stats.trades);
    get("max-drawdown").textContent = pct(stats.max_drawdown_pct);
    [...get("scenarios").tBodies[0].rows].forEach((row, i) =>
        row.classList.toggle("active-scenario", summaryRows[i] === selection));
    const accountCase = combined ?? active;
    if (plottedAccount !== accountCase) {
        get("selected-equity").textContent = `${accountCase.label} closed balance`;
        equityLine.setData(accountCase.equity);
        let peak = account.starting_balance;
        drawdownLine.setData(accountCase.equity.map(({time, value}) => {
            peak = Math.max(peak, value);
            return {time, value: 100 * (value / peak - 1)};
        }));
        equity.timeScale().fitContent();
        drawdown.timeScale().fitContent();
        plottedAccount = accountCase;
    }
    const skipGroups = active.skips_by_entry
        ? Object.entries(active.skips_by_entry).map(([number, reasons]) => [`Entry ${number}`, reasons])
        : [[active.label, active.skips]];
    const skips = get("skips");
    skips.replaceChildren();
    for (const [label, reasons] of skipGroups) {
        const counts = Object.entries(reasons).map(([key, value]) => `${key.replaceAll("_", " ")}: ${count.format(value)}`);
        if (!counts.length) continue;
        if (skips.hasChildNodes()) skips.append(document.createElement("br"));
        skips.append(`New-entry skips (${label}) · ${counts.join(" · ")}`);
    }
    drawTradeLog();
    drawOpenPosition();
    const pending = active.pending_entry;
    get("pending-entry").textContent = pending
        ? `Pending ${entryOrderName.toLowerCase()} at cutoff · ${entryLabel(pending)} · ${price(pending.trigger)} · Expires ${timestamp(pending.expiry_time)} ET` : "";
    const picker = get("month");
    const previous = picker.value;
    const months = Object.keys(data.months).filter(month => scenarioSessions(month).length);
    picker.replaceChildren(...months.map(month => new Option(month, month)));
    drawMonth(months.includes(previous) ? previous : data.coverage.end.slice(0, 7));
    if (dailyMode) drawDailySelection();
    else if (selectedTrade) jumpIntradayTrade(selectedTrade.trade, selectedTrade.exit);
}

if (shortReplay) {
    get("summary-heading").textContent += " · Short";
    get("upper-key").textContent = "Daily upper";
    get("lower-key").textContent = "Daily lower · Bear signal";
    get("entry-order-key").textContent = entryOrderName;
    get("protective-stop-key").textContent = "Buy-to-cover stop (dashed line or single-bar dot)";
    get("gap-cost-note").textContent = "Adverse gap vs. trigger/stop measures a short sale below its trigger "
        + "and a buy to cover above its protective stop at an opening print.";
}
if (combined) {
    get("scenario-label").textContent = "Entry";
    get("scenario-heading").textContent = "Entry";
    get("combined-summary-note").hidden = false;
}
for (const item of summaryRows) {
    get("scenario").add(new Option(item.label, item.id));
    const stats = item.stats;
    const label = stats.open_position ? `${item.label} · ${openPositionName}` : item.label;
    addRow(get("scenarios").tBodies[0], [label, count.format(stats.trades), money(stats.net_pnl),
        pct(stats.return_pct), pct(stats.max_drawdown_pct), pct(stats.win_rate), profitFactor(stats.profit_factor), money(stats.commission),
        money(stats.slippage), money(stats.gap_slippage), count.format(stats.ambiguous),
    ]);
}
get("scenario").value = active.id;
get("ticker").textContent = data.ticker;
const {entry, entry2, entry3, entry4, entry5, account, short_entry2: shortEntry2} = data.settings;
const c = data.coverage;
get("coverage").textContent = `${count.format(c.signal_sessions)} signal sessions · ${count.format(c.signal_bars)} signal bars`
    + ` · ${count.format(c.warmup_bars)} ATR warmup bars · Published cache ${c.cache_start} through ${c.cache_end}`
    + ` · ${count.format(c.fingerprinted_bars)} fingerprinted bars`
    + (c.retained_inputs.length ? " · See input coverage for retained sessions" : "")
    + (c.next_open_tail ? ` · ${c.next_open_tail} included only for a next-open exit (${count.format(c.exit_only_bars)} bars)` : "")
    + (c.next_open_tail_unavailable ? ` · Next open unavailable: ${c.next_open_tail_unavailable}` : "");
const exit3LastDay = data.settings.exit3_max_holding_days ?? 9;
let exit3Summary = "";
if (data.settings.trailing_stop) {
    exit3Summary = exit3LastDay < 3 ? " Exit 3 has no eligible holding days with the configured cutoff."
        : ` Exit 3 can ${shortReplay ? "lower" : "raise"} the stop once per NYSE session from the 09:45 ET candle, during holding days 3–${exit3LastDay}.`
            + (shortReplay ? " It takes effect on the next regular bar." : " The raise takes effect on the next regular bar.");
}
const entry1Execution = shortReplay
    ? "After a bear close below daily Lower, VWAP must confirm and still be below Lower at the first eligible bull close. "
        + `The sell stop uses the session low through that candle minus ${entry.entry_atr_buffer} × ATR(20), rounded down to the tick. `
        + "The initial buy-to-cover stop uses the signal session's daily Upper, rounded up to the tick. "
    : "After a bull close above daily Upper, VWAP must confirm and still be above Upper at the first eligible bear close. "
        + `The buy stop uses the session high through that candle plus ${entry.entry_atr_buffer} × ATR(20). `
        + "Initial stop uses the signal session's daily Lower rounded down to the configured tick. ";
const orderExecution = expiry => "Entries require a flat account with no working order. "
    + `The cyan ${shortReplay ? "sell-stop" : "buy-stop"} line runs from submission to fill or expiry. `
    + "Orders activate on the next eligible regular-session bar. " + expiry + "Slippage is at least "
    + `$${data.settings.account_exact?.slippage_floor ?? account.slippage_floor} or ${account.slippage_bps} bp per fill. `
    + "Ambiguous five-minute paths assume entry then stop. "
    + "Gaps, costs and slippage can raise losses above the sizing budget.";
const dailyExitSummary = data.settings.exit4 || data.settings.exit5
    ? ` Enabled daily exit rules use completed daily bars. A ${shortReplay ? "lower" : "higher"} stop can take effect at the next NYSE open.` : "";
get("provenance").textContent = JSON.stringify({settings: data.settings, fingerprints: data.fingerprints, coverage: c}, null, 2);
benchmark.setData(data.benchmark);
get("scenario").addEventListener("change", drawScenario);
get("month").addEventListener("change", () => {
    selectedTrade = null;
    drawMonth(get("month").value);
});
get("show-five-minute").addEventListener("click", () => switchTimeframe(false));
get("show-one-day").addEventListener("click", () => switchTimeframe(true));
drawScenario();
