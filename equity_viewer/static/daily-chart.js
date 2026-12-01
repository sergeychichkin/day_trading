"use strict";

function createDailyChart(root, snapshot, {prefix = "", initialMonth = true} = {}) {
    const get = id => root.querySelector(`#${prefix}${id}`);
    const monthPicker = get("month");
    const coverage = get("coverage");
    const empty = get("empty");
    const contextButton = get("session-context");
    const ridToggle = get("toggle-rid");
    const green = "#10b981", red = "#ef4444", blue = "#38bdf8";
    const emaColors = {up: green, down: red, neutral: "#aebbd0"};
    const upperColor = "#f0bf7f", lowerColor = "#c6a1fa";
    const cssColor = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    const dateFormat = new Intl.DateTimeFormat("en-US", {
        timeZone: "UTC", weekday: "short", year: "numeric", month: "short", day: "numeric",
    });
    const priceFormat = new Intl.NumberFormat("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 4});
    const fixedFormat = new Intl.NumberFormat("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
    const ratio = value => `${fixedFormat.format(value)}×`;
    const percent = value => `${fixedFormat.format(value)}%`;
    const volatilityOptions = {
        priceScaleId: "right",
        priceFormat: {type: "custom", minMove: 0.01, formatter: percent},
    };
    const barByDate = new Map();
    const monthRanges = new Map();
    const missingByMonth = new Map();
    const gapStarts = new Set();
    const createdLines = [];
    let ridLines = [];
    const tradeLines = [];
    let tradeOverlay = {fills: [], stops: []};
    let history, plottedBars, through, lastDate;
    let trailingMissing = 0;
    let showingContext = false;
    let syncing = false;

    function dateKey(time) {
        return typeof time === "string" ? time : [
            time.year, String(time.month).padStart(2, "0"), String(time.day).padStart(2, "0"),
        ].join("-");
    }

    let scaleWidth = 92;
    function makeChart(id, bottomMargin, timeVisible) {
        return LightweightCharts.createChart(get(id), {
            autoSize: true,
            layout: {background: {color: "#101824"}, textColor: "#aebbd0", fontFamily: "Segoe UI, sans-serif"},
            grid: {vertLines: {visible: false}, horzLines: {color: "#202b3d"}},
            rightPriceScale: {borderColor: "#273347", minimumWidth: scaleWidth,
                scaleMargins: {top: 0.07, bottom: bottomMargin}},
            crosshair: {mode: LightweightCharts.CrosshairMode.Normal},
            localization: {timeFormatter: time => dateFormat.format(new Date(dateKey(time)))},
            handleScale: {axisPressedMouseMove: {time: true, price: false}},
            timeScale: {borderColor: "#273347", lockVisibleTimeRangeOnResize: true, visible: timeVisible},
        });
    }
    const priceChart = makeChart("chart", 0.27, false);
    const volatilityChart = makeChart("volatility-chart", 0.10, true);
    const charts = [priceChart, volatilityChart];

    let alignmentQueued = false;
    function alignPriceScales() {
        if (alignmentQueued) return;
        alignmentQueued = true;
        requestAnimationFrame(() => {
            alignmentQueued = false;
            const widest = Math.max(...charts.map(chart => chart.priceScale("right").width()));
            if (widest <= scaleWidth) return;
            scaleWidth = widest;
            for (const chart of charts) chart.priceScale("right").applyOptions({minimumWidth: scaleWidth});
        });
    }
    for (const chart of charts) chart.timeScale().subscribeSizeChange(alignPriceScales);
    const quiet = {lastValueVisible: false, priceLineVisible: false};
    const candles = priceChart.addCandlestickSeries({
        ...quiet,
        upColor: green, downColor: red, borderUpColor: green, borderDownColor: red,
        wickUpColor: green, wickDownColor: red,
    });
    const volumeOptions = {priceFormat: {type: "volume"}, priceScaleId: "volume"};
    const lineOptions = {...quiet, lineWidth: 2, crosshairMarkerVisible: false};
    const volume = priceChart.addHistogramSeries({...quiet, ...volumeOptions});
    priceChart.priceScale("volume").applyOptions({scaleMargins: {top: 0.78, bottom: 0.02}});
    // A whitespace-only series gives the lower pane every price timestamp, even before ATR warmup.
    const volatilityDates = volatilityChart.addLineSeries({...lineOptions, ...volatilityOptions});

    const legendFields = {
        open: priceFormat.format, high: priceFormat.format, low: priceFormat.format, close: priceFormat.format,
        ema_20: priceFormat.format, extra_ema: priceFormat.format, upper: priceFormat.format, lower: priceFormat.format,
        volume_ratio: ratio, atr_close_pct: percent, body_atr20: ratio,
    };
    let selectedDate;
    function showLegend(bar) {
        if (bar) selectedDate = bar.time;
        get("legend-time").textContent = bar ? dateFormat.format(new Date(bar.time)) : "—";
        const display = (value, format) => value == null ? "—" : format(value);
        for (const [field, format] of Object.entries(legendFields)) {
            get("legend-" + field).textContent = display(bar?.[field], format);
        }
        get("legend-rid").textContent = bar?.rid_up != null && bar?.rid_down != null
            ? `${fixedFormat.format(bar.rid_up)} / ${fixedFormat.format(bar.rid_down)}` : "—";
        const atrPct = bar?.atr_close_pct;
        const atrSma = bar?.atr_close_sma;
        get("pane-atr-close").textContent = display(atrPct, percent);
        get("pane-atr-sma").textContent = display(atrSma, percent);
        get("pane-atr-sma-ratio").textContent = display(atrPct != null && atrSma > 0 ? atrPct / atrSma : null, ratio);
        get("legend-ema_20").style.color = emaColors[bar?.ema_direction] ?? "";
        get("legend-upper").style.color = upperColor;
        get("legend-lower").style.color = lowerColor;
    }

    for (const [source, peer] of [[priceChart, volatilityChart], [volatilityChart, priceChart]]) {
        source.subscribeCrosshairMove(({time}) => {
            if (time && empty.hidden) showLegend(barByDate.get(dateKey(time)));
        });
        source.timeScale().subscribeVisibleLogicalRangeChange(range => {
            alignPriceScales();
            if (!range || syncing || !empty.hidden) return;
            const other = peer.timeScale();
            const current = other.getVisibleLogicalRange();
            if (current && Math.abs(current.from - range.from) < 0.00001 &&
                    Math.abs(current.to - range.to) < 0.00001) return;
            syncing = true;
            try {
                other.setVisibleLogicalRange(range);
            } finally {
                syncing = false;
            }
        });
    }

    function showEmpty(message) {
        empty.textContent = message;
        empty.hidden = !message;
        get("daily-panes").style.visibility = message ? "hidden" : "";
        if (message) showLegend();
    }

    function showMonth(showContext = false) {
        const month = monthPicker.value;
        const range = monthRanges.get(month);
        const missing = missingByMonth.get(month) || 0;
        const singleton = range && range.first === range.last;
        const hasContext = singleton && history.length > 1;
        showingContext = Boolean(hasContext && showContext);
        contextButton.hidden = !hasContext;
        contextButton.textContent = showingContext ? "Show only selected session" : "Show adjacent sessions";
        coverage.dataset.status = missing || trailingMissing ? "incomplete" : "";
        if (range) {
            showEmpty("");
            syncing = true;
            try {
                for (const chart of charts) chart.priceScale("right").applyOptions({autoScale: true});
                if (singleton && !showingContext) {
                    plotBars([range.openingBar]);
                    for (const chart of charts) chart.timeScale().fitContent();
                } else {
                    plotBars(history);
                    const logicalRange = showingContext ? {
                        from: Math.max(0, range.first - 2),
                        to: Math.min(history.length - 1, range.last + 2),
                    } : {from: range.first, to: range.last};
                    for (const chart of charts) chart.timeScale().setVisibleLogicalRange(logicalRange);
                }
            } finally {
                syncing = false;
            }
            alignPriceScales();
            showLegend(range.openingBar);
        } else {
            showEmpty(month ? "No cached bars for this month." : "Select a month.");
        }
        const count = range ? range.last - range.first + 1 : 0;
        coverage.textContent = [
            month ? `${month}: ${count} / ${count + missing} sessions` : "No month selected",
            missing ? `${missing} missing` : null,
            `Last bar ${lastDate}`,
            `Cache checked through ${through}`,
            trailingMissing ? `${trailingMissing} missing after last bar` : null,
        ].filter(Boolean).join(" · ");
    }

    function plotLine(chart, bars, field, options, {colorFor, startsRun, minPoints = 1, collection = createdLines} = {}) {
        const lines = [];
        let run = [];
        function finishRun() {
            if (run.length >= minPoints) {
                const series = chart.addLineSeries({...lineOptions, ...options});
                series.setData(run);
                collection.push([chart, series]);
                lines.push(series);
            }
            run = [];
        }
        bars.forEach((bar, index) => {
            if (gapStarts.has(bar.time) || (index > 0 && startsRun?.(bars[index - 1], bar))) finishRun();
            if (bar[field] == null) {
                finishRun();
                return;
            }
            const point = {time: bar.time, value: bar[field]};
            const next = bars[index + 1];
            if (colorFor) point.color = colorFor(next?.[field] == null || gapStarts.has(next.time) ? bar : next);
            run.push(point);
        });
        finishRun();
        return lines;
    }

    function plotBars(bars) {
        if (bars === plottedBars) return;
        plottedBars = bars;
        for (const [chart, series] of createdLines) chart.removeSeries(series);
        createdLines.length = 0;
        candles.setData(bars.map(({time, open, high, low, close}) => ({time, open, high, low, close})));
        volume.setData(bars.map(bar => ({
            time: bar.time, value: bar.volume, color: (bar.close >= bar.open ? green : red) + "80",
        })));
        plotLine(priceChart, bars, "volume_sma_20", {...volumeOptions, color: blue});
        plotLine(priceChart, bars, "ema_20", {color: emaColors.neutral}, {colorFor: bar => emaColors[bar.ema_direction]});
        plotLine(priceChart, bars, "extra_ema", {color: cssColor("--extra-ema-color")});
        plotLine(priceChart, bars, "upper", {color: upperColor});
        plotLine(priceChart, bars, "lower", {color: lowerColor});
        const ridSegments = {
            startsRun: (previous, bar) => bar.rid_up !== previous.rid_up || bar.rid_down !== previous.rid_down,
            minPoints: 3,
        };
        ridLines = ["rid_up", "rid_down"].flatMap(field => plotLine(priceChart, bars, field,
            {color: cssColor("--rid-color"), visible: ridToggle.checked}, ridSegments));
        volatilityDates.setData(bars.map(({time}) => ({time})));
        plotLine(volatilityChart, bars, "atr_close_pct", {...volatilityOptions, color: cssColor("--atr-color")});
        plotLine(volatilityChart, bars, "atr_close_sma", {...volatilityOptions, color: cssColor("--atr-sma-color")});
        paintTradeOverlay();
    }

    const {bars, missing_sessions: missing, through: lastChecked, settings} = snapshot;
    get("extra-ema-label").textContent = `EMA ${settings.ema_period}`;
    get("atr-sma-label").textContent = `SMA ${settings.atr_sma_period}`;
    history = bars;
    through = lastChecked;
    lastDate = bars.at(-1).time;
    const reportedGaps = missing.filter(day => day >= bars[0].time);
    trailingMissing = reportedGaps.filter(day => day > lastDate).length;
    let gapIndex = 0;
    bars.forEach((bar, index) => {
        if (reportedGaps[gapIndex] < bar.time) {
            gapStarts.add(bar.time);
            while (reportedGaps[gapIndex] < bar.time) gapIndex++;
        }
        const month = bar.time.slice(0, 7);
        barByDate.set(bar.time, bar);
        const range = monthRanges.get(month);
        if (range) range.last = index;
        else monthRanges.set(month, {first: index, last: index, openingBar: bar});
    });
    for (const day of reportedGaps) {
        const month = day.slice(0, 7);
        missingByMonth.set(month, (missingByMonth.get(month) || 0) + 1);
    }
    monthPicker.value = lastDate.slice(0, 7);
    monthPicker.max = through.slice(0, 7);
    monthPicker.disabled = false;

    function paintTradeOverlay() {
        for (const [chart, line] of tradeLines) chart.removeSeries(line);
        tradeLines.length = 0;
        if (!plottedBars || !tradeOverlay.stops.length && !tradeOverlay.fills.length) {
            candles.setMarkers([]);
            return;
        }
        const stops = new Map(tradeOverlay.stops.map(point => [point.date, point.stop]));
        plotLine(priceChart, plottedBars.map(({time}) => ({time, stop: stops.get(time)})), "stop", {
            color: "#f87171", lineStyle: LightweightCharts.LineStyle.Dashed,
            lineType: LightweightCharts.LineType.WithSteps, pointMarkersVisible: true, pointMarkersRadius: 2,
        }, {collection: tradeLines});
        const plottedDates = new Set(plottedBars.map(bar => bar.time));
        const groups = new Map();
        const fillsByPrice = new Map();
        const fills = tradeOverlay.fills.filter(fill => plottedDates.has(fill.date))
            .sort((a, b) => a.date.localeCompare(b.date));
        for (const fill of fills) {
            const priceKey = `${fill.date}:${fill.price}`;
            if (!fillsByPrice.has(priceKey)) fillsByPrice.set(priceKey, []);
            fillsByPrice.get(priceKey).push(fill);
            const key = `${fill.side}:${fill.selected}`;
            if (!groups.has(key)) groups.set(key, []);
            const batches = groups.get(key);
            // A series can hold only one point per date. Reuse it across sessions.
            let batch = batches.find(points => points.at(-1).date !== fill.date);
            if (!batch) {
                batch = [];
                batches.push(batch);
            }
            batch.push(fill);
        }
        // If price dots overlap, the candles stack a separate arrow for each fill.
        const overlappingFills = [...fillsByPrice.values()].filter(fills => fills.length > 1).flat();
        candles.setMarkers(overlappingFills.map(fill => {
            const entry = fill.side === "entry";
            return {time: fill.date, position: entry ? "belowBar" : "aboveBar",
                shape: entry ? "arrowUp" : "arrowDown", color: entry ? green : red};
        }));
        for (const batches of groups.values()) {
            for (const batch of batches) {
                const {side, selected} = batch[0];
                const color = side === "entry" ? green : red;
                const line = priceChart.addLineSeries({...lineOptions, color, lineVisible: false,
                    pointMarkersVisible: true, pointMarkersRadius: selected ? 6 : 4});
                line.setData(batch.map(fill => ({time: fill.date, value: fill.price})));
                const labels = batch.filter(fill => fill.label).map(fill => ({time: fill.date, position: "aboveBar",
                    shape: "circle", size: 0, color, text: fill.label}));
                if (labels.length) line.setMarkers(labels);
                tradeLines.push([priceChart, line]);
            }
        }
    }

    function showRange(from, to, focusDate) {
        const first = history.findIndex(bar => bar.time >= from);
        const last = history.findLastIndex(bar => bar.time <= to);
        if (first < 0 || last < first) {
            showEmpty("No cached daily bars in this window.");
            contextButton.hidden = true;
            coverage.textContent = "No cached daily bars in this window";
            return false;
        }
        showEmpty("");
        contextButton.hidden = true;
        const focus = barByDate.get(focusDate) ?? history[first];
        monthPicker.value = focus.time.slice(0, 7);
        syncing = true;
        try {
            plotBars(history);
            for (const chart of charts) {
                chart.priceScale("right").applyOptions({autoScale: true});
                chart.timeScale().setVisibleLogicalRange(first === last
                    ? {from: first - 1, to: last + 1} : {from: first, to: last});
            }
        } finally {
            syncing = false;
        }
        alignPriceScales();
        showLegend(focus);
        coverage.textContent = `${history[first].time} to ${history[last].time}`;
        coverage.dataset.status = "";
        return true;
    }

    monthPicker.addEventListener("change", () => showMonth());
    contextButton.addEventListener("click", () => showMonth(!showingContext));
    ridToggle.addEventListener("change", () => {
        get("rid-reading").hidden = !ridToggle.checked;
        for (const line of ridLines) line.applyOptions({visible: ridToggle.checked});
    });
    if (initialMonth) showMonth();
    return {
        showMonth(month, focusDate) {
            monthPicker.value = month;
            showMonth();
            if (focusDate) showLegend(barByDate.get(focusDate) ?? monthRanges.get(month)?.openingBar);
        },
        showRange,
        getDate: () => selectedDate,
        setTradeOverlay(overlay) {
            tradeOverlay = overlay;
            paintTradeOverlay();
        },
    };
}
