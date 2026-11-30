import json
from datetime import date

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout, expect

from equity_backtest.history_5m import sessions
from tests.test_equity_viewer_server import running_daily_server, series


def capture_charts(page):
    def hook(route):
        response = route.fetch()
        route.fulfill(response=response, body=response.text() + """
            const originalDailyCharts = window.LightweightCharts;
            window.dailyChartsUnderTest = [];
            window.LightweightCharts = {...originalDailyCharts, createChart(element, options) {
                const chart = originalDailyCharts.createChart(element, options);
                const series = new Set();
                for (const method of ['addCandlestickSeries', 'addHistogramSeries', 'addLineSeries']) {
                    const create = chart[method].bind(chart);
                    chart[method] = (...args) => {
                        const result = create(...args);
                        series.add(result);
                        return result;
                    };
                }
                const remove = chart.removeSeries.bind(chart);
                chart.removeSeries = item => { series.delete(item); remove(item); };
                dailyChartsUnderTest.push({chart, series});
                return chart;
            }};
        """)
    page.route("**/static/vendor/lightweight-charts.js", hook)


def test_daily_chart_widget_fits_both_panes_and_keeps_indicator_legend(page, tmp_path):
    snapshot = series()
    path = tmp_path / "aapl.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    capture_charts(page)
    dates = [bar["time"] for bar in snapshot["bars"]]
    with running_daily_server(cache=path, ticker="AAPL", atr_sma_period=2) as url:
        page.goto(url)
        expect(page.get_by_role("heading", name="AAPL")).to_be_visible()
        page.evaluate("([from, to, focus]) => dailyViewerChart.showRange(from, to, focus)", dates[50:53])
        page.wait_for_function("""([from, to]) => dailyChartsUnderTest.every(({chart}) => {
            const range = chart.timeScale().getVisibleRange();
            return range?.from === from && range?.to === to;
        })""", arg=dates[50:52])
        expect(page.locator("#legend-rid")).to_have_text("102.00 / 98.00")
        expect(page.locator("#pane-atr-sma-ratio")).to_have_text("1.00×")


def test_daily_viewer_legend_and_series(page, tmp_path):
    snapshot = series()
    path = tmp_path / "aapl.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    capture_charts(page)
    with running_daily_server(cache=path, ticker="AAPL") as url:
        page.goto(url)
        assert page.url == f"{url}/daily"
        expect(page.get_by_role("heading", name="AAPL")).to_be_visible()
        expect(page.get_by_text("EMA 50", exact=True)).to_be_visible()
        expect(page.get_by_text("SMA 60", exact=True)).to_be_visible()
        expect(page.get_by_text("Volume", exact=True)).to_have_count(0)
        expect(page.get_by_text("Volume SMA 20", exact=True)).to_have_count(0)
        expect(page.locator("#legend-volume_ratio")).to_have_text("1.00×")
        expect(page.locator("#legend-atr_close_pct")).to_have_text("4.00%")
        expect(page.locator("#legend-body_atr20")).to_have_text("0.50×")
        expect(page.locator("#pane-atr-close")).to_have_text("4.00%")
        expect(page.locator("#pane-atr-sma")).to_have_text("—")
        expect(page.locator("#pane-atr-sma-ratio")).to_have_text("—")
        plots = page.evaluate("""dailyChartsUnderTest.map(({series}) => [...series].map(s => ({
            type: s.seriesType(), scale: s.options().priceScaleId, sampleLabel: s.priceFormatter().format(4),
            values: s.data().map(point => point.value).filter(value => value != null),
        })))""")
        assert len(plots) == 2
        assert any(plot["type"] == "Histogram" and plot["scale"] == "volume" for plot in plots[0])
        assert any(plot["type"] == "Line" and plot["scale"] == "volume" for plot in plots[0])
        assert sum(1 for plot in plots[1] if plot["type"] == "Line" and plot["values"][-1:] == [4]) == 2
        assert {(plot["scale"], plot["sampleLabel"]) for plot in plots[1]} == {("right", "4.00%")}

        for index, pane in enumerate(("#chart", "#volatility-chart")):
            chosen = snapshot["bars"][-3 + index]["time"]
            chart_node = page.locator(pane)
            chart_node.scroll_into_view_if_needed()
            position, mapped = page.evaluate("""([i, day]) => {
                const scale = dailyChartsUnderTest[i].chart.timeScale();
                const x = scale.timeToCoordinate(day);
                return [x, scale.coordinateToTime(x)];
            }""", [index, chosen])
            assert mapped == chosen
            box = chart_node.bounding_box()
            page.mouse.move(box["x"] + position, box["y"] + 55)
            expect(page.locator("#legend-time")).to_contain_text(f"{int(chosen[-2:])}, 2025")
            expect(page.locator("#pane-atr-close")).to_have_text("4.00%")
            expect(page.locator("#pane-atr-sma")).to_have_text(["—", "4.00%"][index])
            expect(page.locator("#pane-atr-sma-ratio")).to_have_text(["—", "1.00×"][index])


def test_daily_viewer_rid_segments_and_toggle(page, tmp_path):
    snapshot = series()
    bars = snapshot["bars"]
    for bar in bars[2:6]:
        bar.update(open=103, high=106, low=101, close=105)
    path = tmp_path / "aapl.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    capture_charts(page)
    with running_daily_server(cache=path, ticker="AAPL") as url:
        page.goto(url)
        toggle = page.get_by_role("checkbox", name="RID [LazyBear]")
        expect(toggle).to_be_checked()
        expect(page.locator("#legend-rid")).to_have_text("102.00 / 98.00")
        rid_series = "[...dailyChartsUnderTest[0].series].filter(s => s.options().color === '#90a4ae')"
        plotted = page.evaluate(f"{rid_series}.map(s => s.data().map(p => [p.time, p.value]))")
        assert plotted == [
            [[bar["time"], value] for bar in segment]
            for segment, value in ((bars[2:6], 106), (bars[6:], 102), (bars[2:6], 101), (bars[6:], 98))
        ]
        page.locator("#month").fill(bars[3]["time"][:7])
        page.wait_for_function("day => dailyChartsUnderTest[0].chart.timeScale().getVisibleRange()?.from === day",
                               arg=bars[0]["time"])
        chart = page.locator("#chart")
        chart.scroll_into_view_if_needed()
        x, mapped_day = page.evaluate("""day => {
            const scale = dailyChartsUnderTest[0].chart.timeScale();
            const x = scale.timeToCoordinate(day);
            return [x, scale.coordinateToTime(x)];
        }""", bars[3]["time"])
        assert mapped_day == bars[3]["time"]
        box = chart.bounding_box()
        page.mouse.move(box["x"] + x, box["y"] + 55)
        expect(page.locator("#legend-rid")).to_have_text("106.00 / 101.00")
        toggle.uncheck()
        expect(page.locator("#rid-reading")).to_be_hidden()
        assert page.evaluate(f"{rid_series}.every(s => !s.options().visible)")
        toggle.check()
        expect(page.locator("#rid-reading")).to_be_visible()
        assert page.evaluate(f"{rid_series}.every(s => s.options().visible)")


@pytest.mark.parametrize(("flat", "expected"), [(False, "1.11×"), (True, "—")])
def test_volatility_pane_shows_atr_relative_to_configured_sma(page, tmp_path, flat, expected):
    snapshot = series(flat=flat)
    if not flat:
        opening_bar = next(bar for bar in snapshot["bars"] if bar["time"].startswith("2025-11"))
        opening_bar["high"] = 122  # ATR/Close is 5%; its two-session SMA is 4.5%.
    path = tmp_path / "aapl.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    with running_daily_server(cache=path, ticker="AAPL", atr_sma_period=2) as url:
        page.goto(f"{url}/daily")
        expect(page.locator("#pane-atr-sma-ratio")).to_have_text(expected)


def test_two_panes_track_range_and_singleton(page, tmp_path):
    snapshot = series()
    first_november = next(bar["time"] for bar in snapshot["bars"] if bar["time"].startswith("2025-11"))
    singleton = "2025-12-01"
    gap = sessions(date.fromisoformat(snapshot["through"]), date.fromisoformat(singleton))[1:-1]
    snapshot.update(through=singleton, missing_sessions=[str(session.date) for session in gap])
    snapshot["bars"].append({**snapshot["bars"][-1], "time": singleton, "volume_sma_20": None})
    path = tmp_path / "aapl.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    capture_charts(page)
    with running_daily_server(cache=path, ticker="AAPL", ema_period=12, atr_sma_period=8) as url:
        page.goto(f"{url}/daily")
        expect(page.get_by_text("EMA 12", exact=True)).to_be_visible()
        expect(page.get_by_text("SMA 8", exact=True)).to_be_visible()
        expect(page.locator("#legend-atr_close_pct")).to_have_text("—")
        expect(page.locator("#pane-atr-close")).to_have_text("—")
        expect(page.locator("#pane-atr-sma")).to_have_text("—")
        expect(page.locator("#coverage")).to_contain_text("2025-12: 1 / 1 sessions")
        matches = """day => dailyChartsUnderTest.every(({chart}) => {
            const range = chart.timeScale().getVisibleRange();
            return range?.from === day && range?.to === day;
        })"""
        page.wait_for_function(matches, arg=singleton)
        page.get_by_role("button", name="Show adjacent sessions").click()
        page.wait_for_function("""() => dailyChartsUnderTest.every(({chart}) =>
            chart.timeScale().getVisibleRange()?.from < '2025-12-01')""")
        page.get_by_role("button", name="Show only selected session").click()
        page.wait_for_function(matches, arg=singleton)
        page.locator("#month").fill("2025-11")
        page.wait_for_function("""day => dailyChartsUnderTest.every(({chart}) =>
            chart.timeScale().getVisibleRange()?.from === day)""", arg=first_november)
        expect(page.locator("#pane-atr-sma")).to_have_text("4.00%")
        for index in (0, 1):
            page.evaluate("i => dailyChartsUnderTest[i].chart.timeScale().setVisibleLogicalRange({from: 30+i, to: 49+i})",
                          index)
            page.wait_for_function("""i => dailyChartsUnderTest.every(({chart}) => {
                const range = chart.timeScale().getVisibleLogicalRange();
                return Math.abs(range?.from - (30+i)) < 0.01 && Math.abs(range?.to - (49+i)) < 0.01;
            })""", arg=index)


def test_empty_viewer_names_selected_ticker_and_cache(page, tmp_path):
    path = tmp_path / "another cache.json"
    with running_daily_server(cache=path, ticker="AAPL") as url:
        page.goto(f"{url}/daily")
        expect(page.locator("#month")).to_be_disabled()
        expect(page.locator("#empty")).to_contain_text("equity_viewer.daily --ticker AAPL")
        expect(page.locator("#empty")).to_contain_text(f'--cache "{path}"')


def test_ema_period_one_keeps_line_break_at_missing_session(page, tmp_path):
    path = tmp_path / "aapl.json"
    path.write_text(json.dumps(series(count=36, missing=["2025-09-05"])), encoding="utf-8")
    capture_charts(page)
    with running_daily_server(cache=path, ticker="AAPL", ema_period=1) as url:
        page.goto(f"{url}/daily")
        expect(page.get_by_text("EMA 1", exact=True)).to_be_visible()
        segments = page.evaluate("""[...dailyChartsUnderTest[0].series]
            .filter(s => s.seriesType() === "Line" && s.options().color === "#facc5e")
            .map(s => s.data().map(point => point.time))""")
        assert len(segments) == 2
        assert ["2025-08-29", "2025-09-02"] == [day for day in segments[0] if day in ("2025-08-29", "2025-09-02")]
        assert segments[0][-1] == "2025-09-04" and segments[1][0] == "2025-09-08"


def test_acquisition_cache_coverage_ignores_prelisting_dates(page, tmp_path):
    snapshot = series(count=10)
    snapshot["missing_sessions"] = [bar["time"] for bar in snapshot["bars"][:2]]
    snapshot["bars"] = snapshot["bars"][2:]
    path = tmp_path / "aapl.json"
    original = json.dumps(snapshot)
    path.write_text(original, encoding="utf-8")
    with running_daily_server(cache=path, ticker="AAPL") as url:
        page.goto(f"{url}/daily")
        expect(page.locator("#coverage")).to_contain_text("2025-08: 8 / 8 sessions")
        assert path.read_text(encoding="utf-8") == original


def test_daily_panes_align_dates_with_wide_price_labels(page, tmp_path):
    snapshot = series()
    for bar in snapshot["bars"]:
        for field in ("open", "high", "low", "close"):
            bar[field] *= 100_000_000
    path = tmp_path / "aapl.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    capture_charts(page)
    with running_daily_server(cache=path, ticker="AAPL") as url:
        page.goto(f"{url}/daily")
        expect(page.get_by_role("heading", name="AAPL")).to_be_visible()
        day = snapshot["bars"][-2]["time"]
        try:
            page.wait_for_function("""day => {
                const [price, atr] = dailyChartsUnderTest.map(({chart}) => chart);
                const x = chart => chart.timeScale().timeToCoordinate(day);
                return x(price) > 0 && x(atr) > 0 && Math.abs(x(price) - x(atr)) < 1
                    && price.priceScale('right').width() === atr.priceScale('right').width();
            }""", arg=day, timeout=3000)
        except PlaywrightTimeout:
            pytest_state = page.evaluate("""day => dailyChartsUnderTest.map(({chart}) => ({
                x: chart.timeScale().timeToCoordinate(day), range: chart.timeScale().getVisibleLogicalRange(),
                width: chart.timeScale().width(), axis: chart.priceScale('right').width(),
                minimum: chart.priceScale('right').options().minimumWidth,
            }))""", day)
            raise AssertionError(f"Unaligned chart state: {pytest_state}") from None
