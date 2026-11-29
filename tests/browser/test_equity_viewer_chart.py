import json
from datetime import date

from playwright.sync_api import expect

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
