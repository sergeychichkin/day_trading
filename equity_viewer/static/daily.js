"use strict";

async function loadDailyViewer() {
    const get = id => document.getElementById(id);
    const coverage = get("coverage");
    function showEmpty(message) {
        get("empty").textContent = message;
        get("empty").hidden = false;
        get("daily-panes").style.visibility = "hidden";
    }
    try {
        const response = await fetch("/api/daily");
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "The local daily cache could not be read.");
        const {bars, ticker, cache_override: cacheOverride} = payload;
        get("ticker").textContent = ticker;
        document.title = `${ticker} · Daily`;
        if (!bars.length) {
            const path = cacheOverride === null ? "" : ` --cache "${cacheOverride.replace(/[`"$]/g, "`$&")}"`;
            showEmpty(`No ${ticker} history cached. Run: python -m equity_viewer.daily --ticker ${ticker}${path}`);
            coverage.textContent = "No cached data";
            return;
        }
        window.dailyViewerChart = createDailyChart(document.querySelector("main"), payload);
    } catch (error) {
        coverage.dataset.status = "error";
        coverage.textContent = error.message;
        showEmpty("Daily chart unavailable.");
    }
}

loadDailyViewer();
