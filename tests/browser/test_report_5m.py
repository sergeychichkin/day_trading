import json
from datetime import date, time

import pytest
from playwright.sync_api import expect

from tests.test_backtest_5m import (
    combined_case, entry3_daily_rows, entry4_daily_rows, entry5_replay_files, replay_files, seed_entry2_daily_volume,
    short_entry2_daily_rows,
)


def capture_price(page):
    page.add_init_script("""
        Object.defineProperty(window, 'LightweightCharts', {
            configurable: true,
            set(library) {
                Object.defineProperty(window, 'LightweightCharts', {value: {
                    ...library,
                    createChart(element, options) {
                        const chart = library.createChart(element, options);
                        window.reportCharts ??= {};
                        window.reportCharts[element.id] = chart;
                        const makeHistogram = chart.addHistogramSeries.bind(chart);
                        chart.addHistogramSeries = options => {
                            const series = makeHistogram(options);
                            if (options.priceScaleId === 'earnings') {
                                window.reportEarningsSeries ??= {};
                                window.reportEarningsSeries[element.id] = series;
                            }
                            return series;
                        };
                        if (element.id === 'daily-chart') {
                            window.dailyTradeSeries = new Set();
                            const makeCandles = chart.addCandlestickSeries.bind(chart);
                            chart.addCandlestickSeries = options => window.dailyCandles = makeCandles(options);
                            const add = chart.addLineSeries.bind(chart);
                            const remove = chart.removeSeries.bind(chart);
                            chart.addLineSeries = options => {
                                const series = add(options);
                                window.dailyTradeSeries.add(series);
                                return series;
                            };
                            chart.removeSeries = series => { window.dailyTradeSeries.delete(series); remove(series); };
                        }
                        if (element.id !== 'price') return chart;
                        window.spyPriceChart = chart;
                        window.spyPriceLines = [];
                        window.spyPriceLineOptions = [];
                        window.spyNamedSeries = {};
                        window.spyOrderSeries = new Set();
                        const makeCandle = chart.addCandlestickSeries.bind(chart);
                        const makeLine = chart.addLineSeries.bind(chart);
                        const makeVolume = chart.addHistogramSeries.bind(chart);
                        const remove = chart.removeSeries.bind(chart);
                        chart.removeSeries = series => {
                            window.spyOrderSeries.delete(series);
                            return remove(series);
                        };
                        chart.addCandlestickSeries = opts => {
                            const series = makeCandle(opts);
                            const setData = series.setData.bind(series);
                            series.setData = points => {
                                window.spyCandles = points;
                                return setData(points);
                            };
                            const setMarkers = series.setMarkers.bind(series);
                            series.setMarkers = markers => {
                                window.spyMarkers = markers;
                                return setMarkers(markers);
                            };
                            return series;
                        };
                        chart.addHistogramSeries = opts => {
                            const series = makeVolume(opts);
                            const setData = series.setData.bind(series);
                            series.setData = points => {
                                if (opts.priceScaleId === 'volume') {
                                    window.spyVolume = {points, scale: series.options().priceScaleId};
                                }
                                return setData(points);
                            };
                            return series;
                        };
                        chart.addLineSeries = opts => {
                            const series = makeLine(opts);
                            if (opts.title) window.spyNamedSeries[opts.title] = series;
                            if (opts.title === 'Buy stop') window.spyOrderSeries.add(series);
                            const setData = series.setData.bind(series);
                            series.setData = points => {
                                window.spyPriceLines.push(points);
                                window.spyPriceLineOptions.push(series.options());
                                return setData(points);
                            };
                            return series;
                        };
                        return chart;
                    },
                }});
            },
        });
    """)


def test_report_marks_earnings_announcement_dates_offline(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report

    _, daily, config = replay_files
    snapshot = json.loads(daily.read_bytes())
    for row in snapshot["bars"]:
        row["volume"] = 100
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    data = run(load_settings(config), date(2025, 11, 26), date(2025, 12, 1))
    data["ticker"] = "AAPL"
    data["earnings_dates"] = ["2025-11-25", "2025-11-26", "2025-11-28", "2025-11-29"]
    data["daily_chart"]["bars"] = [
        bar for bar in data["daily_chart"]["bars"] if bar["time"] not in {"2025-11-25", "2025-11-26"}
    ]
    expected_times = [session["bars"][0]["time"] for session in data["months"]["2025-11"]]
    context_time = next(session["bars"][0]["time"] for session in data["chart_context"]
                        if session["date"] == "2025-11-25")
    output = tmp_path / "earnings.html"
    write_report(output, data)

    capture_price(page)
    page.context.set_offline(True)
    page.goto(output.as_uri())
    page.locator("#month").select_option("2025-11")
    toggle = page.get_by_role("checkbox", name="Earnings", exact=True)
    expect(toggle).to_be_checked()
    assert page.evaluate("reportEarningsSeries.price.data().map(point => point.time)") == expected_times
    assert page.evaluate("reportEarningsSeries.price.options().priceScaleId") == "earnings"
    assert page.evaluate("spyVolume.scale") == "volume"
    candles = page.evaluate("spyCandles.map(bar => bar.time)")
    markers = page.evaluate("spyMarkers")

    toggle.uncheck()
    page.get_by_role("button", name="1 day", exact=True).click()
    assert page.evaluate("reportEarningsSeries['daily-chart'].data().map(point => point.time)") == ["2025-11-28"]
    assert page.evaluate("reportEarningsSeries['daily-chart'].options().visible") is False
    toggle.check()
    assert page.evaluate("Object.values(reportEarningsSeries).every(series => series.options().visible)") is True
    toggle.uncheck()
    page.get_by_role("button", name="5 min", exact=True).click()
    assert page.evaluate("spyCandles.map(bar => bar.time)") == candles
    assert page.evaluate("spyMarkers") == markers
    page.locator("#month").select_option("2025-12")
    assert page.evaluate("reportEarningsSeries.price.data()") == []
    page.locator("#month").select_option("2025-11")
    assert page.evaluate("reportEarningsSeries.price.options().visible") is False
    page.locator("#trades tbody tr").first.press("Enter")
    assert page.evaluate("reportEarningsSeries.price.data().map(point => point.time)") == [context_time, *expected_times]
    assert page.evaluate("reportEarningsSeries.price.options().visible") is False

    for case in data["scenarios"]:
        case["trades"] = []
    data["earnings_dates"] = ["2025-11-25", "2025-11-29"]
    write_report(output, data, replace_existing=True)
    page.reload()
    expect(toggle).to_be_hidden()


def test_short_offline_report_labels_sell_and_cover(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report

    _, daily, config = replay_files
    snapshot = json.loads(daily.read_bytes())
    for bar in snapshot["bars"]:
        bar["volume"] = 100
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    day = date(2025, 11, 26)
    data = run(load_settings(config), day, day)
    data["direction"] = "short"
    data["earnings_dates"] = [str(day)]
    data["scenarios"] = [data["scenarios"][0]]
    case = data["scenarios"][0]
    trade, = case["trades"]
    adjustment = {
        "candle_time": trade["entry_time"] + 300, "effective_time": trade["entry_time"] + 600,
        "old_stop": 110, "new_stop": 108, "source": 3, "prior_session_count": 2,
    }
    trade.update(initial_stop=110, stop_adjustments=[adjustment])
    for session in data["months"]["2025-11"]:
        session["prior_uppers"] = [{"date": "2025-11-25", "upper": 108, "status": "verified"}]
    case["events"].insert(-1, {
        "time": adjustment["effective_time"], "date": str(day), "action": "stop_adjusted",
        "detail": "Exit 3 lowered stop from 110 to 108", "adjustment": adjustment,
    })
    output = tmp_path / "short.html"
    write_report(output, data)
    capture_price(page)
    page.context.set_offline(True)
    page.goto(output.as_uri())

    expect(page.locator("h1")).to_contain_text("Short")
    expect(page.locator("#summary-heading")).to_contain_text("Short")
    expect(page.locator("#execution")).to_contain_text("sell stop")
    expect(page.locator("#gap-cost-note")).to_have_text(
        "Adverse gap vs. trigger/stop measures a short sale below its trigger and a buy to cover "
        "above its protective stop at an opening print."
    )
    expect(page.locator("#orders")).to_contain_text("Prior daily uppers 2025-11-25 108 (verified)")
    expect(page.locator("#orders")).to_contain_text("lowered stop")
    expect(page.get_by_role("checkbox", name="Earnings")).to_be_checked()
    assert page.evaluate("'Sell stop' in spyNamedSeries")
    markers = page.evaluate("spyMarkers.map(({text, shape}) => [text, shape])")
    assert ["Sell short", "arrowDown"] in markers
    assert ["Buy to cover · Same-day close", "arrowUp"] in markers

    page.get_by_role("button", name="1 day", exact=True).click()
    page.locator("#trades tbody tr").first.press("Enter")
    expect(page.locator("#daily-trade-details")).to_contain_text("Sell short (selected)")
    assert page.evaluate("dailyCandles.markers().map(marker => marker.text)") == [
        "Sell short · Entry 1", "Buy to cover · Same-day close",
    ]
    page.get_by_role("button", name="Show exit on 5 min").click()
    expect(page.locator("#selected-trade")).to_contain_text("Buy to cover")

    case["trades"] = []
    case["pending_entry"] = {"entry_number": 1, "trigger": 97, "expiry_time": trade["exit_time"],
                             "mark_time": trade["exit_time"]}
    write_report(output, data, replace_existing=True)
    page.reload()
    expect(page.locator("#pending-entry")).to_contain_text("Pending sell stop")
    case["pending_entry"] = None
    case["open_position"] = {**trade, "entry_date": str(day), "exit_time": None, "exit_date": None,
                             "mark_time": trade["exit_time"], "mark_price": 98, "unrealized_pnl": 90,
                             "active_stop": 108}
    write_report(output, data, replace_existing=True)
    page.reload()
    expect(page.locator("#open-position")).to_contain_text("Open short position")
    expect(page.locator("#open-position")).to_contain_text("Buy-to-cover stop")


def test_short_entry2_report_shows_daily_order_and_fills(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.history_5m import sessions
    from equity_backtest.report_5m import write_report

    store, daily, config = replay_files
    signal, friday = sessions(date(2025, 11, 26), date(2025, 11, 28))
    snapshot = json.loads(daily.read_bytes())
    snapshot["bars"] = list(short_entry2_daily_rows().values())
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    config.write_text('direction="short"\n' + config.read_text(encoding="utf-8") +
                      "trailing_stop=true\n[entry1]\nenabled=false\n[entry2]\nenabled=true\n", encoding="utf-8")
    settings = load_settings(config)
    output = tmp_path / "short-entry2-pending.html"
    write_report(output, run(settings, signal.date, signal.date))
    capture_price(page)
    page.context.set_offline(True)
    page.goto(output.as_uri())
    selector = page.get_by_role("combobox", name="Entry", exact=True)
    expect(selector.locator("option")).to_have_text(["Combined"])
    expect(page.locator("#parameters")).to_contain_text("EMA(20) < EMA(50)")
    expect(page.locator("#execution")).to_contain_text("at least 5 prior RID days")
    expect(page.locator("#execution")).not_to_contain_text("high-volume")
    expect(page.locator("#pending-entry")).to_contain_text("Pending sell stop")
    submitted = page.locator("#orders tbody tr").filter(has_text="Daily sell stop and fixed buy-to-cover stop")
    expect(submitted).to_contain_text("Eligible Nov 28, 2025, 09:30 ET")
    expect(submitted).to_contain_text("Expires Dec 2, 2025, 16:00 ET")
    qualification = page.locator("#orders tbody tr").filter(has_text="Daily bear broke below RID")
    expect(qualification).to_contain_text("Breakdown low 98")
    expect(qualification).to_contain_text("Daily ATR(20)")
    expect(qualification).to_contain_text("Range and breakdown high 114")
    assert page.evaluate("spyMarkers.find(marker => marker.text === 'Entry 2 signal').time") == signal.close_utc - 300

    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET high=125,low=80 WHERE time=?", (friday.open_utc,))
    output = tmp_path / "short-entry2-closed.html"
    write_report(output, run(settings, signal.date, friday.date))
    page.goto(output.as_uri())
    expect(selector.locator("option")).to_have_text(["Combined", "Entry 2"])
    selector.select_option("entry2")
    expect(page.locator("#trades tbody tr")).to_have_count(1)
    markers = page.evaluate("spyMarkers.map(marker => marker.text)")
    assert "Sell short" in markers and any(text.startswith("Buy to cover") for text in markers)
    expect(page.locator("#pending-entry")).to_be_empty()


@pytest.mark.parametrize("expires_at_close", [False, True])
def test_report_draws_buy_stop_through_fill_or_expiration(page, replay_files, tmp_path, expires_at_close):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report
    from equity_backtest.history_5m import sessions

    store, _, config = replay_files
    friday, monday = date(2025, 11, 28), date(2025, 12, 1)
    before, after = sessions(friday, monday)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=102,high=104,close=103 WHERE time=?", (before.open_utc + 1200,))
        db.execute("UPDATE bars SET open=105,high=106,close=105 WHERE time=?", (after.open_utc,))
    data = run(load_settings(config), friday, monday)
    filled, unfilled = data["scenarios"]
    submitted = next(event for event in filled["events"] if event["action"] == "submitted")
    unfilled["events"] = [event for event in filled["events"] if event.get("order_id") == submitted["order_id"]
                          or (event["action"] == "signal" and event["date"] == str(friday))]
    expiry = before.close_utc if expires_at_close else after.open_utc + 300
    unfilled["events"][-1] = {**unfilled["events"][-1], "action": "expired", "time": expiry}
    unfilled["trades"] = []
    output = tmp_path / "order-lifetime.html"
    write_report(output, data)
    capture_price(page)
    page.goto(output.as_uri())
    page.locator("#month").select_option("2025-11")

    def order_points():
        return page.evaluate("[...spyOrderSeries].map(series => series.data())")

    points, = [points for points in order_points() if points[0]["time"] == submitted["time"]]
    assert points[0] == {"time": submitted["time"], "value": submitted["trigger"]}
    assert points[-1]["time"] == after.open_utc
    assert {("Signal", before.open_utc + 600), ("Buy", after.open_utc)} <= {
        (marker["text"], marker["time"]) for marker in page.evaluate("spyMarkers")
    }
    expect(page.locator("#trades tbody tr").first.locator("td").nth(2)).to_contain_text("Nov 28, 2025")
    page.locator("#scenario").select_option("next_session_open")
    points, = order_points()
    assert points[-1]["time"] == expiry
    assert all(point["value"] == submitted["trigger"] for point in points)
    assert before.open_utc + 600 in page.evaluate("spyMarkers.filter(m => m.text === 'Signal').map(m => m.time)")


def test_report_shows_pending_order_submitted_on_closing_candle(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report
    from equity_backtest.history_5m import sessions

    store, _, config = replay_files
    friday = date(2025, 11, 28)
    session, = sessions(friday, friday)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET close=open WHERE time=?", (session.open_utc + 900,))
        db.execute("UPDATE bars SET open=102,high=105 WHERE time=?", (session.close_utc - 300,))
    data = run(load_settings(config), friday, friday)
    output = tmp_path / "pending-close.html"
    write_report(output, data)
    capture_price(page)
    page.goto(output.as_uri())
    expect(page.locator("#pending-entry")).to_contain_text("Dec 1, 2025, 09:35")
    assert page.evaluate("[...spyOrderSeries][0].data().map(p => p.time)") == [session.close_utc]
    page.wait_for_function("close => spyPriceChart.timeScale().getVisibleRange()?.to === close", arg=session.close_utc)


def test_report_switches_exit_modes_and_charts_trade_and_tail_exit(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report
    from equity_backtest.history_5m import sessions

    store, _, config = replay_files
    friday = date(2025, 11, 28)
    monday, = sessions(date(2025, 12, 1), date(2025, 12, 1))
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=106,high=106,close=106 WHERE time=?", (monday.open_utc,))
    with config.open("a", encoding="utf-8") as stream:
        stream.write("[account]\nslippage_floor=0.005\n")
    data = run(load_settings(config), friday, friday)
    output = tmp_path / "offline.html"
    write_report(output, data)
    page.context.set_offline(True)
    capture_price(page)
    page.goto(output.as_uri())
    expect(page.locator("#scenarios tbody tr")).to_have_count(2)
    expect(page.locator("#trades tbody tr")).to_have_count(1)
    expect(page.locator("#scenario")).to_have_value("same_day_close")
    expect(page.locator("#month option")).to_have_text(["2025-11"])
    expect(page.locator("#execution")).to_contain_text("$0.005")
    expect(page.locator("#execution")).to_contain_text("Initial stop uses the signal session's daily Lower")
    expect(page.locator("#trades tbody td").nth(5)).to_have_text("98.00")
    expect(page.locator("#trades th").nth(8)).to_have_text("Days")
    expect(page.locator("#trades tbody td").nth(8)).to_have_text("1")
    expect(page.locator("#trades th button").first).to_have_css("cursor", "pointer")
    expect(page.get_by_role("columnheader", name="Bear candle")).to_have_count(0)
    expect(page.locator("#trades .negative")).to_have_css("color", "rgb(255, 138, 138)")
    expect(page.get_by_role("columnheader", name="Profit factor")).to_be_visible()
    for scenario, factor in [("Same-day close", "0.00"), ("Next-session open", "∞")]:
        expect(page.get_by_role("row").filter(has_text=scenario).get_by_role("cell", name=factor, exact=True)).to_be_visible()
    expected_equity = [case["stats"]["ending_equity"] for case in data["scenarios"]]
    assert expected_equity[0] != expected_equity[1]
    expect(page.locator("#ending-equity")).to_have_text(f"${expected_equity[0]:,.2f}")
    page.locator("#scenario").select_option("next_session_open")
    expect(page.locator("#trades tbody td").nth(8)).to_have_text("2")
    expect(page.locator("#ending-equity")).to_have_text(f"${expected_equity[1]:,.2f}")
    expect(page.locator("#trades .positive")).to_have_css("color", "rgb(88, 218, 186)")
    page.locator("#trades tbody tr").press("Enter")
    expect(page.locator("#month")).to_have_value("2025-11")
    expect(page.locator("#trade-chart")).to_be_in_viewport()
    expect(page.locator("#chart-legend")).to_contain_text("Upper 101.00")
    expect(page.locator("#chart-legend")).to_contain_text("Nov 28, 2025")
    expect(page.locator("#chart-legend")).to_contain_text("Volume Ratio 1.00×")
    expect(page.locator("#chart-legend")).not_to_contain_text("Vol 10 shares")
    expect(page.locator("#chart-legend")).not_to_contain_text("Vol SMA(20)")
    assert "Buy" in page.evaluate("spyMarkers.map(marker => marker.text)")
    trigger = data["scenarios"][1]["trades"][0]["initial_stop"]
    assert any(len(points) > 1 and all(point["value"] == trigger for point in points) and options["lineStyle"] == 2
               for points, options in page.evaluate("spyPriceLines.map((p, i) => [p, spyPriceLineOptions[i]])"))
    page.get_by_role("button", name="Show event").first.click()
    expect(page.locator("#selected-trade")).to_contain_text("Order event")
    expect(page.locator("#trade-chart")).to_be_in_viewport()
    page.mouse.move(0, 0)
    page.locator("#trades tbody").get_by_role("link").press("Enter")
    expect(page.locator("#month")).to_have_value("2025-11")
    expect(page.locator("#chart-legend")).to_contain_text("Dec 1, 2025")
    expect(page.locator("#selected-trade")).to_contain_text("0 of 20 following sessions")
    assert "Next open" in page.evaluate("spyMarkers.map(marker => marker.text)")
    page.locator("#scenario").select_option("same_day_close")
    expect(page.locator("#month option")).to_have_text(["2025-11"])
    page.locator("#scenario").select_option("next_session_open")
    page.locator("#trades tbody").get_by_role("link").click()
    expect(page.locator("#month")).to_have_value("2025-11")
    expect(page.locator("#execution")).to_contain_text("Ambiguous")
    expect(page.locator("#trades thead")).to_contain_text("Commission")
    expect(page.locator("#trades thead")).not_to_contain_text("Adverse gap vs. trigger/stop")
    labels = page.evaluate("""() => {
        const format = spyPriceChart.timeScale().options().tickMarkFormatter;
        return [0 + Date.UTC(2025, 0, 6, 14, 30)/1000, Date.UTC(2025, 6, 7, 13, 30)/1000]
            .map(time => format?.(time, 3, "en-US"));
    }""")
    assert all(label and "09:30" in label for label in labels)


def test_trade_log_sorts_numbers_text_dates_and_missing_values(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report

    _, _, config = replay_files
    first, last = "2025-11-26", "2025-11-28"
    data = run(load_settings(config), date.fromisoformat(first), date.fromisoformat(last))
    active = data["scenarios"][0]
    active["entry_numbers"] = [1, 2]
    active["events"][0]["entry_number"] = 2
    active["pending_entry"] = {"entry_number": 2, "trigger": 105, "expiry_time": active["events"][-1]["time"]}
    data["settings"]["entry2"]["enabled"] = True
    trades = active["trades"]
    trades[0].update(entry_number=2, pnl=100, exit_reason="same_day_close", prior_daily=None, holding_days=10)
    trades[1].update(pnl=20, exit_reason="protective_stop", prior_daily={"ema20_streak": -5})
    trades[1].pop("entry_number")
    output = tmp_path / "sortable.html"
    write_report(output, data)
    page.goto(output.as_uri())
    log = page.locator("#trades")
    headings = log.locator("th").all_text_contents()
    assert headings[0] == "Entry"
    assert headings[11:13] == ["Net P&L", "Exit reason"]
    assert headings[-4:] == ["Daily RID Days", "Commission", "Slippage", "Shares"]
    expect(log.locator("th button")).to_have_count(21)
    expect(log.get_by_role("columnheader", name="Daily ATR20 / Close (%)").locator("button br")).to_have_count(1)
    expect(log.locator("tbody td:first-child")).to_have_text(["2", "1"])
    expect(page.locator("#parameters")).to_contain_text("Entry 2")
    expect(page.locator("#pending-entry")).to_contain_text("Entry 2")
    expect(page.get_by_role("row").filter(has_text="Bull closed above the daily upper level").first).to_contain_text("Entry 2")
    sessions = log.locator("tbody td:nth-child(2)")
    expect(sessions).to_have_text([first, last])

    for name, ascending, descending in (
        ("Entry", [last, first], [first, last]),
        ("Net P&L", [last, first], [first, last]),
        ("Days", [last, first], [first, last]),
        ("Exit reason", [last, first], [first, last]),
        ("Daily EMA20 streak", [last, first], [last, first]),
        ("Entry time", [first, last], [last, first]),
    ):
        header = log.get_by_role("columnheader", name=name, exact=True)
        control = header.get_by_role("button")
        control.click()
        expect(header).to_have_attribute("aria-sort", "ascending")
        expect(sessions).to_have_text(ascending)
        control.press("Enter")
        expect(header).to_have_attribute("aria-sort", "descending")
        expect(sessions).to_have_text(descending)
        expect(log.locator("th[aria-sort]")).to_have_count(1)

    log.locator("tbody tr").first.press("Enter")
    expect(page.locator("#selected-trade")).to_contain_text("Nov 28, 2025")
    page.locator("#scenario").select_option("next_session_open")
    expect(page.locator("#parameters")).not_to_contain_text("Entry 2")
    expect(sessions).to_have_text([last, first])


def test_trade_log_sorts_rid_days_with_missing_last(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report

    _, _, config = replay_files
    data = run(load_settings(config))
    case = data["scenarios"][0]
    reference = case["trades"][0]
    case["trades"] = [{**reference, "daily_rid_days": days} for days in (10, None, 0, 2)]
    case["trades"][1].pop("daily_rid_days")
    output = tmp_path / "rid-days.html"
    write_report(output, data)
    page.goto(output.as_uri())
    log = page.locator("#trades")
    rid = log.get_by_role("button", name="Daily RID Days", exact=True)
    values = log.locator("tbody td:nth-child(18)")
    rid.click()
    expect(values).to_have_text(["0", "2", "10", "—"])
    rid.press("Enter")
    expect(values).to_have_text(["10", "2", "0", "—"])
    assert log.get_by_role("button", name="Show entry", exact=True).count() == 0
    assert log.get_by_role("button", name="Show exit", exact=True).count() == 0


@pytest.mark.parametrize("overnight", [False, True])
def test_report_shows_entry2_only_when_it_fills_in_combined(page, replay_files, tmp_path, overnight):
    from dataclasses import replace

    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.history_5m import sessions
    from equity_backtest.report_5m import write_report

    store, daily, config = replay_files
    wednesday, friday, monday = sessions(date(2025, 11, 26), date(2025, 12, 1))
    seed_entry2_daily_volume(daily, wednesday.date)
    snapshot = json.loads(daily.read_bytes())
    next(bar for bar in snapshot["bars"] if bar["time"] == str(wednesday.date))["upper"] = 101.00999
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET high=106,close=104,volume=100 WHERE time=?", (wednesday.open_utc + 3600,))
        db.execute("UPDATE bars SET high=105,close=104 WHERE time=?", (wednesday.close_utc - 300,))
        db.execute("UPDATE bars SET open=102,high=104,low=102,close=102,wap=103 WHERE date=?",
                   (str(friday.date),))
        db.execute("UPDATE bars SET close=103 WHERE time=?", (friday.open_utc,))
        bear = friday.close_utc - 300 if overnight else friday.open_utc + 300
        db.execute("UPDATE bars SET open=104,high=105,close=103 WHERE time=?", (bear,))
        if overnight:
            db.execute("UPDATE bars SET open=107,high=110,low=106,close=107,wap=107 WHERE time=?", (monday.open_utc,))
        else:
            db.execute("UPDATE bars SET high=110 WHERE time=?", (friday.open_utc + 600,))
        stop_bar = monday.open_utc + 300 if overnight else monday.open_utc
        db.execute("UPDATE bars SET open=95,low=94 WHERE time=?", (stop_bar,))
    config.write_text(config.read_text() + "[entry2]\nenabled=true\n", encoding="utf-8")
    settings = replace(load_settings(config), trailing_stop=True)
    data = run(settings, friday.date, monday.date)
    combined = combined_case(data)
    assert [trade["entry_number"] for trade in combined["trades"]] == [1]
    output = tmp_path / "entry-selector.html"
    write_report(output, data)
    page.context.set_offline(True)
    page.goto(output.as_uri())
    picker = page.get_by_role("combobox", name="Entry", exact=True)
    expect(picker.locator("option")).to_have_text(["Combined", "Entry 1"])
    expect(picker.locator("option:checked")).to_have_text("Combined")
    execution = page.locator("#execution")
    picker.select_option(label="Entry 1")
    expect(page.locator("#trades tbody td:first-child")).to_have_text("1")
    expect(page.locator("#ending-equity")).to_have_text(f"${combined['stats']['ending_equity']:,.2f}")
    expect(page.locator("#selected-equity")).to_contain_text("Combined")
    expect(execution).not_to_contain_text("daily volume")
    expect(execution).not_to_contain_text("previous regular session's close")

    settings = replace(settings, entry=replace(settings.entry,
                                              entry1_start_time=time(15, 55), entry1_end_time=time(15, 55)))
    data = run(settings, friday.date, monday.date)
    assert [trade["entry_number"] for trade in combined_case(data)["trades"]] == [2]
    output = tmp_path / "entry2-filled.html"
    write_report(output, data)
    page.goto(output.as_uri())
    expect(picker.locator("option")).to_have_text(["Combined", "Entry 2"])
    picker.select_option(label="Entry 2")
    expect(page.locator("#parameters")).not_to_contain_text("Entry 1 bull window")
    expect(execution).to_contain_text("first eligible bear")
    expect(execution).to_contain_text("daily volume")
    expect(execution).to_contain_text("previous regular session's close")
    page.locator("#month").select_option("2025-11")
    audit = page.locator("#orders tbody tr").filter(has_text="Prior high-volume bull")
    expect(audit).to_contain_text("Nov 26, 2025, 10:30")
    expect(audit).to_contain_text("Prior Daily Upper 101.00999")
    expect(page.locator("#trades tbody td").nth(5)).to_have_text("101.00")
    signal = "Nov 28, 2025, 09:30" if overnight else "09:30"
    expect(page.locator("#trades tbody td").nth(2)).to_have_text(signal)
    page.locator("#trades tbody tr").click()
    expect(page.locator("#selected-trade")).to_contain_text("Entry 2")


@pytest.mark.parametrize("entry2_enabled", [False, True])
@pytest.mark.parametrize("next_day_entry", [False, True])
def test_entry3_report_filters_combined(page, replay_files, tmp_path, entry2_enabled, next_day_entry):
    from dataclasses import replace

    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.history_5m import sessions
    from equity_backtest.report_5m import write_report

    store, daily, config = replay_files
    friday, monday = sessions(date(2025, 11, 28), date(2025, 12, 1))
    rows, _ = entry3_daily_rows(friday.date)
    rows[str(friday.date)]["upper"] = 111.001
    rows[str(monday.date)] = {"time": str(monday.date), "open": 104, "high": 110, "low": 90, "close": 102, "lower": 100}
    snapshot = json.loads(daily.read_bytes())
    daily.write_text(json.dumps({**snapshot, "bars": list(rows.values())}), encoding="utf-8")
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET close=103 WHERE time=?", (monday.open_utc,))
        db.execute("UPDATE bars SET high=112 WHERE time=?", (monday.open_utc + 1200,))
    config.write_text(config.read_text() + f"[entry2]\nenabled={str(entry2_enabled).lower()}\n"
                      '[entry3]\nenabled=true\nstart_time="09:35"\nema_period=2\natr_sma_period=2\n'
                      f"next_day_entry={str(next_day_entry).lower()}\n", encoding="utf-8")
    data = run(replace(load_settings(config), exit4=True, exit5=True, trailing_stop=True), monday.date, monday.date)
    entry3 = combined_case(data)
    assert [(trade["entry_number"], trade["entry_trigger"], trade["initial_stop"]) for trade in entry3["trades"]] == [
        (3, 111.01, 100),
    ]
    output = tmp_path / "entry3.html"
    write_report(output, data)
    page.context.set_offline(True)
    page.goto(output.as_uri())
    names = ["Combined", "Entry 3"]
    picker = page.get_by_role("combobox", name="Entry", exact=True)
    expect(picker.locator("option")).to_have_text(names)
    expect(picker.locator("option:checked")).to_have_text("Combined")
    expect(page.locator("h1")).to_contain_text("1, 2, and 3" if entry2_enabled else "1 and 3")
    expect(page.locator("#execution")).to_contain_text("Exit 3 applies to")
    picker.select_option(label="Entry 3")
    expect(page.locator("#trades tbody td:first-child")).to_have_text("3")
    expect(page.locator("#ending-equity")).to_have_text(f"${entry3['stats']['ending_equity']:,.2f}")
    expect(page.locator("#execution")).to_contain_text("Exits 4 and 5")
    expect(page.locator("#execution")).to_contain_text("bearish candle starting at or after 09:35 ET")
    expect(page.locator("#execution")).to_contain_text(
        "expire at 09:35 ET the next NYSE session" if next_day_entry else "expire at the regular-session close")
    expect(page.locator("#execution")).to_contain_text("the prior session's daily high plus the same buffer, and the prior session's Daily Upper")
    expect(page.locator("#execution")).to_contain_text("lower of the order session's Daily Lower and the prior Daily Upper")
    expect(page.locator("#execution")).not_to_contain_text("Exit 3")
    expect(page.locator("#execution")).not_to_contain_text("opening candle must have a low")
    audit = page.locator("#orders tbody tr").filter(has_text="Prior daily close")
    expect(audit).to_contain_text("ATR/Close ÷ SMA 0.99×")
    expect(audit).to_contain_text("Prior Daily Upper 111.001")
    submitted = page.locator("#orders tbody tr").filter(has_text="initial stop from Daily Lower")
    expect(submitted).to_have_count(1)


@pytest.mark.parametrize("entry3_enabled", [False, True])
def test_entry4_report_filters_combined(page, replay_files, tmp_path, entry3_enabled):
    from dataclasses import replace

    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.history_5m import sessions
    from equity_backtest.report_5m import write_report

    store, daily, config = replay_files
    friday, monday = sessions(date(2025, 11, 28), date(2025, 12, 1))
    rows, _ = entry4_daily_rows(friday.date)
    rows[str(monday.date)] = {"time": str(monday.date), "open": 104, "high": 110, "low": 90, "close": 102, "lower": 100}
    for row in rows.values():
        row["volume"] = 100
    snapshot = json.loads(daily.read_bytes())
    daily.write_text(json.dumps({**snapshot, "bars": list(rows.values())}), encoding="utf-8")
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET close=103 WHERE time=?", (monday.open_utc,))
        db.execute("UPDATE bars SET high=112 WHERE time=?", (monday.open_utc + 1200,))
    overrides = 'start_time="09:35"\nentry_atr_buffer=0.75\nnext_day_entry=true\n' if entry3_enabled else ""
    config.write_text(config.read_text() + f"[entry3]\nenabled={str(entry3_enabled).lower()}\nnext_day_entry=false\n"
                      "[entry4]\nenabled=true\nfast_ema_period=2\nslow_ema_period=3\n" + overrides, encoding="utf-8")
    data = run(replace(load_settings(config), exit4=True, exit5=True, trailing_stop=True), monday.date, monday.date)
    entry4 = combined_case(data)
    assert [trade["entry_number"] for trade in entry4["trades"]] == [4]
    assert entry4["trades"][0]["prior_daily"]["date"] == str(friday.date)
    readings = {bar["time"]: bar["rid_days"] for bar in data["daily_chart"]["bars"]}
    assert entry4["trades"][0]["daily_rid_days"] == readings[str(friday.date)]
    output = tmp_path / "entry4.html"
    write_report(output, data)
    page.context.set_offline(True)
    page.goto(output.as_uri())
    names = ["Combined", "Entry 4"]
    picker = page.get_by_role("combobox", name="Entry", exact=True)
    expect(picker.locator("option")).to_have_text(names)
    expect(picker.locator("option:checked")).to_have_text("Combined")
    expect(page.locator("#execution")).to_contain_text("Exit 3 applies to Entry 1")
    if entry3_enabled:
        expect(page.locator("#execution")).to_contain_text("Entry 3 orders expire at the regular-session close")
        expect(page.locator("#execution")).to_contain_text("Entry 4 uses the first eligible bear starting at or after 09:35 ET")
    picker.select_option(label="Entry 4")
    expect(page.locator("#trades tbody td:first-child")).to_have_text("4")
    expect(page.locator("#trades tbody td:nth-child(18)")).to_have_text(str(readings[str(friday.date)]))
    expect(page.locator("#ending-equity")).to_have_text(f"${entry4['stats']['ending_equity']:,.2f}")
    rules = page.locator("#execution")
    expect(rules).to_contain_text("fast EMA(2) to turn red to green")
    expect(rules).to_contain_text("strictly above the slow EMA(3)")
    if entry3_enabled:
        expect(rules).to_contain_text("starting at or after 09:35 ET")
        expect(rules).to_contain_text("0.75 ×")
        expect(rules).to_contain_text("Orders expire at 09:35 ET the next NYSE session")
    else:
        expect(rules).to_contain_text("starting at or after 09:30 ET")
        expect(rules).to_contain_text("Entry 4 orders expire at the regular-session close")
    expect(rules).to_contain_text("Exits 4 and 5")
    expect(rules).not_to_contain_text("Exit 3")
    expect(rules).not_to_contain_text("ATR(20)/Close")
    audit = page.locator("#orders tbody tr").filter(has_text="Prior daily close")
    expect(audit).to_contain_text("Fast EMA 103.609")
    expect(audit).to_contain_text("Slow EMA 103.325")
    expect(audit).to_contain_text("Prior Daily Upper 101")


def test_trade_chart_shows_full_cached_window_outside_replay(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report
    from equity_backtest.history_5m import sessions
    from tests.test_replay_5m import tape

    store, _, config = replay_files
    friday = date(2025, 11, 28)
    following = sessions(date(2025, 12, 1), date(2026, 1, 31))[:21]
    with store._connection(write=True) as db:
        db.execute("DELETE FROM metadata WHERE key='verified_contiguous_start'")
    for session in following[1:]:
        _, bars = tape(day=session.date)
        store.record(session, "complete", bars)
    store.set_target(following[-1].date)
    with store._connection(write=True) as db:
        db.execute("INSERT INTO metadata VALUES ('verified_contiguous_start', '2025-11-25')")
    data = run(load_settings(config), friday, friday)
    trade = data["scenarios"][1]["trades"][0]
    trade["prior_daily"].update(ema20_streak=1, volume_sma20_ratio=1.25,
                                body_atr20_ratio=0.5, atr20_close_pct=1.75)
    output = tmp_path / "trade-window.html"
    write_report(output, data)
    capture_price(page)
    page.goto(output.as_uri())
    page.locator("#scenario").select_option("next_session_open")
    assert page.locator("#trades tbody td").all_text_contents()[13:17] == ["+1", "1.25", "0.50", "1.75%"]
    two_before_entry, two_before_exit, _ = sessions(date(2025, 11, 25), friday)
    row = page.locator("#trades tbody tr")
    for control, left, right in [(row, two_before_entry, following[-2]),
                                 (row.get_by_role("link"), two_before_exit, following[-1])]:
        control.press("Enter")
        page.wait_for_function("""([from, to]) => {
            const range = spyPriceChart.timeScale().getVisibleRange();
            return range?.from === from && range?.to === to;
        }""", arg=[left.open_utc, right.close_utc - 300])
        expect(page.locator("#selected-trade")).not_to_contain_text("Cache coverage")

    data["chart_context"] = [session for session in data["chart_context"] if session["date"] != "2025-11-25"]
    write_report(output, data, replace_existing=True)
    page.reload()
    page.locator("#scenario").select_option("next_session_open")
    page.locator("#trades tbody tr").press("Enter")
    expect(page.locator("#selected-trade")).to_contain_text("1 of 2 prior, 20 of 20 following sessions")


@pytest.mark.parametrize("short_cache", [False, True])
def test_report_daily_long_trade_window_and_return_to_exact_fill(page, replay_files, tmp_path, short_cache):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.history_5m import sessions
    from equity_backtest.report_5m import write_report
    from equity_backtest.report_data import daily_report_snapshot
    from tests.test_daily_report_data import series

    _, _, config = replay_files
    data = run(load_settings(config), date(2025, 11, 26), date(2025, 12, 1))
    scenario = data["scenarios"][0]
    trade = scenario["trades"][0]
    entry, = sessions(date(2025, 9, 12), date(2025, 9, 12))
    exit_day = date.fromisoformat(trade["exit_date"])
    exit_session, = sessions(exit_day, exit_day)
    raise_day, = sessions(date(2025, 10, 8), date(2025, 10, 8))
    trade.update(date=str(entry.date), entry_time=entry.open_utc + 600, holding_days=50, stop_adjustments=[
        {"source": 3, "effective_time": raise_day.open_utc + 300, "old_stop": 98, "new_stop": 99},
        {"source": 4, "effective_time": raise_day.open_utc + 600, "old_stop": 99, "new_stop": 100},
    ])
    trade["entry_number"] = 4 if short_cache else 1
    scenario["trades"] = [trade]
    alternate = data["scenarios"][1]
    alternate["trades"] = [{**trade, "exit_time": trade["exit_time"] + 300}]
    raw = series(count=160)
    if short_cache:
        raw["bars"] = [bar for bar in raw["bars"] if bar["time"] != str(exit_day) and bar["time"] <= "2025-12-09"]
        raw["through"] = raw["bars"][-1]["time"]
    data["daily_chart"] = daily_report_snapshot({bar["time"]: bar for bar in raw["bars"]}, raw["through"],
                                               entry.date, exit_day, ema_period=35, atr_sma_period=20)
    expected_before = [day for day in data["daily_chart"]["session_dates"] if day < trade["date"]][-20:]
    expected_after = [day for day in data["daily_chart"]["session_dates"] if day > str(exit_day)][:40]
    last = raw["through"] if short_cache else expected_after[-1]
    output = tmp_path / "daily-trade.html"
    write_report(output, data)
    capture_price(page)
    page.add_init_script("""window.dailyDecodes = 0;
        const parseReportJson = JSON.parse;
        JSON.parse = (value, ...args) => {
            if (typeof value === 'string' && value.includes('"session_dates"')) window.dailyDecodes++;
            return parseReportJson(value, ...args);
        };""")
    page.context.set_offline(True)
    page.goto(output.as_uri())
    assert page.evaluate("dailyDecodes === 0 && !reportCharts['daily-chart']")
    trade_row = page.locator("#trades tbody tr")
    trade_row.get_by_role("link").press("Enter")
    page.get_by_role("button", name="1 day", exact=True).click()
    page.wait_for_function("""([from, to]) => ['daily-chart', 'daily-volatility-chart'].every(id => {
        const range = reportCharts[id]?.timeScale().getVisibleRange();
        return range?.from === from && range?.to === to;
    })""", arg=[expected_before[0], last])
    assert page.evaluate("dailyDecodes") == 1
    daily_details = page.locator("#daily-trade-details")
    expect(daily_details).to_contain_text("16:00")
    expect(daily_details).to_contain_text("09:35")
    expect(daily_details).to_contain_text("09:40")
    expect(daily_details).to_contain_text("40 of 40 after" if not short_cache else "missing")
    expect(daily_details).to_contain_text("Exit (selected)")
    expected_labels = [[trade["date"], f"Entry {trade['entry_number']}", "belowBar"]]
    if not short_cache:
        expected_labels.append([str(exit_day), "Same-day close", "aboveBar"])
    assert page.evaluate("dailyCandles.markers().map(({time, text, position}) => [time, text, position])") == expected_labels
    if short_cache:
        expect(daily_details.locator("li").filter(has_text="Exit (selected)")).to_contain_text("Daily candle missing")
    else:
        assert [{"time": str(exit_day), "value": trade["exit_price"]}] in page.evaluate(
            "[...dailyTradeSeries].map(series => series.data())"
        )
    assert page.evaluate("""day => [...dailyTradeSeries].filter(s => s.options().color === '#f87171')
        .flatMap(s => s.data()).filter(p => p.time === day).map(p => p.value)""", str(raise_day.date)) == [100]
    expect(page.locator("#daily-toggle-rid")).to_have_count(0)
    expect(page.locator("#daily-rid-reading")).to_be_visible()
    assert page.evaluate("""() => {
        const color = getComputedStyle(document.documentElement).getPropertyValue("--rid-color").trim();
        const bands = [...dailyTradeSeries].filter(series => series.options().color === color);
        return bands.length >= 2 && bands.every(series => series.options().visible);
    }""")
    page.evaluate("""([from, to]) => reportCharts['daily-volatility-chart'].timeScale()
        .setVisibleRange({from, to})""", [expected_before[-5], str(raise_day.date)])
    page.wait_for_function("""([from, to]) => {
        const range = reportCharts['daily-chart'].timeScale().getVisibleRange();
        return range?.from === from && range?.to === to;
    }""", arg=[expected_before[-5], str(raise_day.date)])
    page.get_by_role("button", name="5 min", exact=True).click()
    expect(page.locator("#selected-trade")).to_contain_text("16:00")
    assert page.evaluate("legendTime") == exit_session.close_utc - 300
    page.get_by_role("button", name="1 day", exact=True).click()
    assert page.evaluate("dailyDecodes") == 1
    trade_row.locator("td").first.click()
    expect(daily_details).to_contain_text("Entry (selected)")
    trade_row.get_by_role("link").press("Enter")
    expect(daily_details).to_contain_text("Exit (selected)")
    page.locator("#scenario").select_option(alternate["id"])
    expect(daily_details).to_be_hidden()
    assert page.evaluate("dailyCandles.markers().map(({time, text, position}) => [time, text, position])") == expected_labels


def test_entry5_report_shows_daily_order_rule_and_chart(page, entry5_replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.history_5m import sessions
    from equity_backtest.report_5m import write_report

    store, _, config = entry5_replay_files
    start, end = date(2025, 11, 24), date(2025, 11, 28)
    signal, _, _, expiry = sessions(start, end)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET high=120 WHERE time=?", (expiry.open_utc + 1200,))
        db.execute("UPDATE bars SET low=90 WHERE time=?", (expiry.open_utc + 1500,))
    output = tmp_path / "entry5.html"
    write_report(output, run(load_settings(config), start, end))
    capture_price(page)
    page.context.set_offline(True)
    page.goto(output.as_uri())
    picker = page.get_by_role("combobox", name="Entry", exact=True)
    expect(picker.locator("option")).to_have_text(["Combined", "Entry 5"])
    picker.select_option(label="Entry 5")
    execution = page.locator("#execution")
    expect(execution).to_contain_text("daily Wilder ATR(20)")
    expect(execution).to_contain_text("third following NYSE session")
    expect(execution).not_to_contain_text("Exit 3")
    expect(execution).not_to_contain_text("09:35")
    order = page.locator("#orders tbody tr").filter(has_text="Daily buy stop")
    expect(order).to_contain_text("Nov 25, 2025, 09:30")
    expect(order).to_contain_text("Nov 28, 2025, 13:00")
    order.get_by_role("button", name="Show event").click()
    assert page.evaluate("legendTime") == signal.close_utc - 300
    page.get_by_role("button", name="1 day", exact=True).click()
    assert page.evaluate("dailyCandles.markers().map(marker => [marker.time, marker.text])") == [
        ["2025-11-28", "Entry 5"], ["2025-11-28", "Initial SL"],
    ]
    assert page.evaluate("""() => [...dailyTradeSeries].some(series =>
        series.options().color === '#f87171' && series.data().some(point => point.time === '2025-11-28'))""")


def test_report_daily_shows_all_active_scenario_fills(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.history_5m import sessions
    from equity_backtest.report_5m import write_report

    _, daily, config = replay_files
    snapshot = json.loads(daily.read_bytes())
    for bar in snapshot["bars"][1:]:
        bar["volume"] = 100
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    payload = run(load_settings(config))
    scenario, alternate = payload["scenarios"]
    template = scenario["trades"][0]
    tuesday, wednesday, friday, monday = sessions(date(2025, 11, 25), date(2025, 12, 1))

    def closed(session, entry_price, exit_price):
        return {**template, "date": str(session.date), "exit_date": str(session.date),
                "entry_time": session.open_utc + 600, "exit_time": session.open_utc + 900,
                "entry_price": entry_price, "exit_price": exit_price, "initial_stop": entry_price - 5}

    scenario["trades"] = [closed(tuesday, 103, 99), closed(wednesday, 104, 104), closed(friday, 105, 97)]
    scenario["trades"][1].update(exit_reason="protective_stop", stop_source=4)
    scenario["trades"][2].update(exit_reason="protective_stop", stop_source=None)
    scenario["open_position"] = {
        "entry_date": str(friday.date), "entry_time": friday.open_utc + 1200, "entry_price": 106,
        "initial_stop": 96, "active_stop": 96, "mark_time": monday.close_utc, "mark_price": 105,
        "shares": 10, "unrealized_pnl": -10, "stop_adjustments": [],
    }
    alternate["trades"] = [closed(wednesday, 107, 96)]
    alternate["trades"][0]["entry_time"] += 300
    output = tmp_path / "daily-scenario-fills.html"
    write_report(output, payload)
    capture_price(page)
    page.context.set_offline(True)
    page.goto(output.as_uri())
    page.locator("#month").select_option("2025-11")
    page.get_by_role("button", name="1 day", exact=True).click()

    def fills():
        return sorted(page.evaluate("""() => [...dailyTradeSeries]
            .filter(series => series.options().lineVisible === false && series.options().pointMarkersVisible)
            .flatMap(series => series.data().map(point => [point.time, point.value, series.options().pointMarkersRadius]))"""))

    expected = [["2025-11-26", 104, 4], ["2025-11-26", 104, 4], ["2025-11-28", 97, 4],
                ["2025-11-28", 105, 4], ["2025-11-28", 106, 4]]
    details = page.locator("#daily-trade-details")
    expect(details).to_be_hidden()
    assert fills() == expected
    def labels():
        return page.evaluate("dailyCandles.markers().map(({time, position, shape, text}) => [time, position, shape, text])")

    wednesday_labels = [
        ["2025-11-26", "belowBar", "arrowUp", "Entry 1"],
        ["2025-11-26", "aboveBar", "arrowDown", "Exit 4"],
    ]
    all_labels = [
        *wednesday_labels, ["2025-11-28", "belowBar", "arrowUp", "Entry 1"],
        ["2025-11-28", "aboveBar", "arrowDown", "Initial SL"],
        ["2025-11-28", "belowBar", "arrowUp", "Entry 1"],
    ]
    def stop_lines():
        return sorted(page.evaluate("""() => [...dailyTradeSeries]
            .filter(series => series.options().color === '#f87171')
            .map(series => series.data().map(({time, value}) => [time, value]))"""))

    expected_stops = [[["2025-11-26", 99]], [["2025-11-28", 96], ["2025-12-01", 96]], [["2025-11-28", 100]]]
    assert stop_lines() == expected_stops
    assert labels() == all_labels
    page.locator("#trades tbody tr").filter(has_text="104.00").locator("td").first.click()
    expect(details).to_contain_text("Entry (selected)")
    expect(details).to_contain_text("Initial protective stop")
    expected[1][-1] = 6
    assert fills() == expected
    assert labels() == all_labels
    assert stop_lines() == expected_stops
    page.locator("#scenario").select_option(alternate["id"])
    expect(details).to_be_hidden()
    assert fills() == [["2025-11-26", 96, 4], ["2025-11-26", 107, 4]]
    assert labels() == [
        wednesday_labels[0], ["2025-11-26", "aboveBar", "arrowDown", "Same-day close"],
    ]
    assert stop_lines() == [[["2025-11-26", 102]]]


def test_report_handles_no_trades(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report

    _, daily, config = replay_files
    payload = json.loads(daily.read_bytes())
    for row in payload["bars"]:
        row["upper"] = 120
    daily.write_text(json.dumps(payload), encoding="utf-8")
    day = date(2025, 11, 28)
    output = tmp_path / "no-trades.html"
    write_report(output, run(load_settings(config), day, day))
    page.goto(output.as_uri())
    expect(page.locator("#trades")).to_contain_text("No trades for this exit scenario")
    expect(page.locator("#trades tbody td")).to_have_attribute("colspan", "21")
    expect(page.locator("#ending-equity")).to_have_text("$100,000.00")
    expect(page.locator("#scenarios tbody tr").first.get_by_role("cell", name="—", exact=True)).to_have_count(2)
    page.get_by_role("button", name="1 day", exact=True).click()
    expect(page.locator("#daily-availability")).to_contain_text("No daily candles available")
    expect(page.locator("#daily-trade-details")).to_be_hidden()


def test_stop_and_ambiguity_have_distinct_chart_markers(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report
    from equity_backtest.history_5m import sessions

    store, _, config = replay_files
    day = date(2025, 11, 28)
    session, = sessions(day, day)
    timestamp = session.close_utc - 300
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=100,high=101,low=99,close=100 WHERE time BETWEEN ? AND ?",
                   (session.open_utc + 900, timestamp - 600))
        db.execute("UPDATE bars SET open=101.5,high=102,low=100,close=101 WHERE time=?", (timestamp - 300,))
        db.execute("UPDATE bars SET open=101,high=105,low=96,close=104 WHERE time=?", (timestamp,))
    output = tmp_path / "ambiguous.html"
    data = run(load_settings(config), day, day)
    write_report(output, data)
    capture_price(page)
    page.goto(output.as_uri())
    expect(page.locator("#trade-count")).to_have_text("1")
    markers = page.evaluate("spyMarkers")
    assert {m["text"] for m in markers if m["time"] == timestamp} == {"Buy", "Stop · ambiguous"}
    stop = data["scenarios"][0]["trades"][0]["initial_stop"]
    assert any(points == [{"time": timestamp, "value": stop}] and options.get("pointMarkersVisible")
               for points, options in page.evaluate("spyPriceLines.map((p, i) => [p, spyPriceLineOptions[i]])"))


def test_report_two_months_and_independent_overlays(page, replay_files, tmp_path):
    from dataclasses import replace

    from equity_backtest.backtest_5m import ChartSettings, load_settings, run
    from equity_backtest.report_5m import write_report

    store, _, config = replay_files
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET volume=40 WHERE date='2025-12-01'")
    settings = replace(load_settings(config), chart=ChartSettings(0.75, 1.25))
    payload = run(settings)
    november = payload["months"]["2025-11"]
    december = payload["months"]["2025-12"]
    output = tmp_path / "overlays.html"
    write_report(output, payload)
    capture_price(page)
    page.goto(output.as_uri())
    picker = page.locator("#month")
    picker.select_option("2025-11")
    assert page.evaluate("spyCandles[0].time") == november[0]["open_utc"]
    assert page.evaluate("spyCandles.at(-1).time") == december[-1]["close_utc"] - 300
    high = page.get_by_role("checkbox", name="High + 0.75 ATR", exact=True)
    low = page.get_by_role("checkbox", name="Low − 1.25 ATR", exact=True)
    expect(high).not_to_be_checked()
    expect(low).not_to_be_checked()
    titles = ["High + 0.75 ATR", "Low − 1.25 ATR"]
    visibility = "titles => titles.map(title => spyNamedSeries[title].options().visible)"
    assert page.evaluate(visibility, titles) == [False, False]
    assert page.evaluate("spyVolume.points.length") == page.evaluate("spyCandles.length")
    assert page.evaluate("""() => spyPriceLineOptions.some(o => o.priceScaleId === spyVolume.scale
        && o.title === 'Volume SMA(20)')""")
    assert page.evaluate("""time => spyPriceLines[spyPriceLineOptions.findLastIndex(
        o => o.title === 'Volume SMA(20)')].find(point => point.time === time).value""",
                         december[0]["open_utc"]) == 11.5
    high.check()
    expect(low).not_to_be_checked()
    assert page.evaluate(visibility, titles) == [True, False]
    active_bar = november[0]["bars"][19]
    assert page.evaluate("""() => spyPriceLines[spyPriceLineOptions.findLastIndex(
        o => o.title === 'High + 0.75 ATR')][0]""") == {
        "time": active_bar["time"], "value": active_bar["high"] + 0.75 * active_bar["atr"],
    }
    low.check()
    high.uncheck()
    expect(low).to_be_checked()
    assert page.evaluate(visibility, titles) == [False, True]
    assert page.evaluate("""() => spyPriceLines[spyPriceLineOptions.findLastIndex(
        o => o.title === 'Low − 1.25 ATR')][0].value""") == active_bar["low"] - 1.25 * active_bar["atr"]
    boundary = page.evaluate("time => spyCandles.findIndex(bar => bar.time === time)", december[0]["open_utc"])
    chart = page.locator("#price")
    chart.scroll_into_view_if_needed()
    page.evaluate("index => spyPriceChart.timeScale().setVisibleLogicalRange({from: index - 60, to: index - 1})",
                  boundary)
    page.wait_for_function("index => spyPriceChart.timeScale().getVisibleLogicalRange().to < index", arg=boundary)
    box = chart.bounding_box()
    x, y = box["x"], box["y"] + box["height"] / 3
    page.mouse.move(x + 0.75 * box["width"], y)
    page.mouse.down()
    page.mouse.move(x + 0.25 * box["width"], y, steps=10)
    page.mouse.up()
    page.wait_for_function("index => spyPriceChart.timeScale().getVisibleLogicalRange().to > index", arg=boundary)
    expect(picker).to_have_value("2025-11")
    page.mouse.move(0, 0)
    picker.select_option("2025-12")
    assert page.evaluate("spyCandles[0].time") == december[0]["open_utc"]
    expect(page.locator("#chart-legend")).to_contain_text("Volume Ratio 3.48×")
    assert page.evaluate("""() => spyPriceLines[spyPriceLineOptions.findLastIndex(
        o => o.title === 'Volume SMA(20)')][0].value""") == december[0]["bars"][0]["volume_sma_20"]

    high_input = page.get_by_role("spinbutton", name="High ATR multiplier")
    low_input = page.get_by_role("spinbutton", name="Low ATR multiplier")
    expect(high_input).to_have_value("0.75")
    expect(low_input).to_have_value("1.25")
    high_input.fill("0.625")
    low_input.fill("0")
    expect(page.locator("#high-atr")).not_to_be_checked()
    legend = page.locator("#chart-legend")
    expect(legend).not_to_contain_text("High +")
    expect(legend).to_contain_text("Low − 0 ATR (buffer 0.00)")
    page.locator("#high-atr").check()
    expect(legend).to_contain_text("High + 0.625 ATR (buffer")
    bar = december[0]["bars"][0]
    assert page.evaluate("titles => titles.map(title => spyNamedSeries[title].data()[0].value)", titles) == [
        bar["high"] + 0.625 * bar["atr"], bar["low"],
    ]
    high_input.fill("-2")
    high_input.press("Tab")
    expect(high_input).to_have_value("0.625")
    page.locator("#low-atr").uncheck()
    expect(legend).not_to_contain_text("Low −")
    page.locator("#scenario").select_option("next_session_open")
    expect(high_input).to_have_value("0.625")
    expect(page.locator("#high-atr")).to_be_checked()


def test_report_uses_next_calendar_month_across_new_year(page, replay_files, tmp_path):
    from copy import deepcopy
    from datetime import datetime

    from equity_backtest.backtest_5m import load_settings, run
    from qqq_viewer.sessions import NEW_YORK
    from equity_backtest.report_5m import write_report

    _, _, config = replay_files
    payload = run(load_settings(config))
    december, = payload["months"]["2025-12"]
    for month in (1, 3):
        day = datetime(2026, month, 2, 9, 30, tzinfo=NEW_YORK)
        session = deepcopy(december)
        offset = int(day.timestamp()) - december["open_utc"]
        session.update(date=day.date().isoformat(), open_utc=december["open_utc"] + offset,
                       close_utc=december["close_utc"] + offset)
        for bar in session["bars"]:
            bar["time"] += offset
        payload["months"][session["date"][:7]] = [session]
    output = tmp_path / "new-year.html"
    write_report(output, payload)
    capture_price(page)
    page.goto(output.as_uri())
    january, = payload["months"]["2026-01"]
    assert page.evaluate("spyCandles[0].time") == december["open_utc"]
    assert page.evaluate("spyCandles.at(-1).time") == january["close_utc"] - 300
    page.locator("#month").select_option("2026-01")
    assert page.evaluate("spyCandles[0].time") == january["open_utc"]
    assert page.evaluate("spyCandles.at(-1).time") == january["close_utc"] - 300


def test_report_exit3_stop_lines_log_and_open_position(page, replay_files, tmp_path):
    from dataclasses import replace
    from datetime import time

    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report
    from equity_backtest.history_5m import sessions

    store, daily, config = replay_files
    friday, monday = sessions(date(2025, 11, 28), date(2025, 12, 1))
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET low=99 WHERE time=?", (friday.open_utc,))
        db.execute("UPDATE bars SET low=99 WHERE time=?", (monday.open_utc,))
        db.executemany("UPDATE bars SET open=?,high=?,low=?,close=? WHERE time=?", [
            (99.9, 100.8, 99.8, 100.6, monday.open_utc + 900),
            (97, 105, 96, 104, monday.open_utc + 1200),
            (101, 105, 99, 104, monday.open_utc + 1500),
            (107, 108, 100, 106, monday.open_utc + 1800),
            (109, 110, 100, 107, monday.open_utc + 2100),
        ])
    daily_data = json.loads(daily.read_bytes())
    for bar in daily_data["bars"]:
        bar["volume"] = 100
    daily_data["bars"][2].update(open=101, lower=100.9)
    daily.write_text(json.dumps(daily_data), encoding="utf-8")
    settings = replace(load_settings(config), trailing_stop=True, same_day_close=False, next_session_open=False)
    settings = replace(settings, entry=replace(settings.entry, entry1_end_time=time(10, 0)))
    payload = run(settings, date(2025, 11, 26), monday.date)
    scenario, = payload["scenarios"]
    trade, = scenario["trades"]
    assert scenario["open_position"]["signal_time"] == monday.open_utc + 1500
    output = tmp_path / "exit3.html"
    write_report(output, payload)
    capture_price(page)
    page.goto(output.as_uri())
    page.locator("#month").select_option("2025-11")
    headings = page.locator("#trades th").all_text_contents()
    assert {"MFE (R)", "MAE (R)"}.issubset(headings)
    assert not {"Trigger", "Adverse gap vs. trigger/stop", "Ambiguous"}.intersection(headings)
    cells = page.locator("#trades tbody td").all_text_contents()
    assert cells[:2] == ["1", "2025-11-26"]
    assert cells[2:4] == ["09:40", "09:50"]
    assert "Dec 1, 2025" in cells[6]
    assert cells[8:11] == ["3", f"{trade['mfe_r']:.2f}", f"{trade['mae_r']:.2f}"]
    assert cells[12] == "Exit 3"
    expect(page.locator("#event-month")).to_contain_text("2025-11 through 2025-12")
    row = page.locator("#orders tbody tr").filter(has_text="Exit 3 raised stop")
    expect(row).to_have_count(1)
    expect(row).to_contain_text("Triggering candle Dec 1, 2025, 09:45")
    expect(row).to_contain_text("Effective Dec 1, 2025, 09:50")
    expect(row).to_contain_text("2025-11-28 100.9 (verified) / 2025-11-26 98 (verified)")
    expect(row).not_to_contain_text("2025-11-25")
    row.get_by_role("button", name="Show event").press("Enter")
    expect(page.locator("#chart-legend")).to_contain_text("Dec 1, 2025, 09:45")
    page.locator("#trades tbody").get_by_role("link").click()
    expect(page.locator("#month")).to_have_value("2025-11")
    points = [{"time": trade["exit_time"], "value": trade["stop_adjustments"][-1]["new_stop"]}]
    assert points in page.evaluate("spyPriceLines")
    expect(page.locator("#open-position")).to_contain_text("Unrealized P&L")
    expect(page.locator("#open-position")).to_contain_text(scenario["open_position"]["entry_date"])
    expect(page.locator("#summary")).to_contain_text("Ending closed balance")
    expect(page.locator("#summary")).to_contain_text("Realized net P&L")
    expect(page.locator("#summary")).to_contain_text("Max closed-balance drawdown")
    expect(page.locator("#provenance")).to_contain_text('"fingerprinted_bars"')
    page.get_by_role("button", name="1 day", exact=True).click()
    page.locator("#open-position").get_by_role("button").click()
    details = page.locator("#daily-trade-details")
    expect(details).to_contain_text("Open position")
    expect(details).to_contain_text("Report mark")
    expect(details).not_to_contain_text("after exit")
    page.wait_for_function("""day => reportCharts['daily-chart'].timeScale().getVisibleRange()?.to === day""",
                           arg=str(monday.date))


def test_report_without_daily_payload_keeps_intraday_navigation(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.history_5m import sessions
    from equity_backtest.report_5m import write_report

    _, _, config = replay_files
    payload = run(load_settings(config), date(2025, 11, 26), date(2025, 12, 1))
    del payload["daily_chart"]
    output = tmp_path / "without-daily.html"
    write_report(output, payload)
    page.goto(output.as_uri())
    trade = payload["scenarios"][0]["trades"][0]
    exit_date = date.fromisoformat(trade["exit_date"])
    exit_session, = sessions(exit_date, exit_date)
    expected_fill = min(trade["exit_time"], exit_session.close_utc - 300)
    page.locator("#trades tbody").get_by_role("link").first.click()
    page.get_by_role("button", name="1 day", exact=True).click()
    expect(page.locator("#daily-availability")).to_contain_text("No daily candles available")
    details = page.locator("#daily-trade-details")
    expect(details).to_contain_text("Exit (selected)")
    page.mouse.move(0, 0)
    details.get_by_role("button", name="Show exit on 5 min").press("Enter")
    expect(page.locator("#selected-trade")).to_contain_text("Exit:")
    assert page.evaluate("legendTime") == expected_fill


def test_report_sorts_stop_sources_and_marks_daily_raise_at_effective_open(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report

    _, _, config = replay_files
    payload = run(load_settings(config))
    payload["settings"].update(trailing_stop=True, exit3_max_holding_days=2)
    case = payload["scenarios"][0]
    case["id"] = "trailing_stop"
    friday, monday = payload["months"]["2025-11"][-1], payload["months"]["2025-12"][0]
    adjustment = {"candle_time": friday["close_utc"], "effective_time": monday["open_utc"],
                  "old_stop": 98, "new_stop": 100.23, "prior_session_count": 0, "source": 4}
    trade = case["trades"][1]
    case["trades"] = [{**trade, "exit_reason": "protective_stop", "stop_source": source,
                       "exit_time": monday["open_utc"], "exit_date": monday["date"],
                       "stop_adjustments": [adjustment] if source == 4 else []}
                      for source in (5, 3, None, 4)]
    case["events"].append({"time": monday["open_utc"], "date": monday["date"], "action": "stop_adjusted",
                           "detail": "Exit 4 raised stop from 98 to 100.23", "adjustment": adjustment,
                           "trigger": None, "stop": 100.23, "shares": 100})
    output = tmp_path / "shared-stop-reasons.html"
    write_report(output, payload)
    capture_price(page)
    page.goto(output.as_uri())
    expect(page.locator("#execution")).to_contain_text("Exit 3 has no eligible holding days")
    page.locator("#month").select_option("2025-11")
    log = page.locator("#trades")
    reasons = log.locator("tbody td:nth-child(13)")
    expect(reasons).to_have_text(["Exit 5", "Exit 3", "Initial SL", "Exit 4"])
    log.get_by_role("button", name="Exit reason").press("Enter")
    expect(reasons).to_have_text(["Exit 3", "Exit 4", "Exit 5", "Initial SL"])
    row = page.locator("#orders tbody tr").filter(has_text="Exit 4 raised stop")
    expect(row).to_have_count(1)
    expect(row).to_contain_text("Triggering daily close Nov 28, 2025, 13:00")
    expect(row).to_contain_text("Effective Dec 1, 2025, 09:30")
    assert [(marker["time"], marker["text"]) for marker in page.evaluate("spyMarkers")
            if marker["text"].startswith("Exit 4 stop")] == [(monday["open_utc"], "Exit 4 stop 100.23")]


def test_report_labels_skips_as_new_entry_outcomes(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report

    _, _, config = replay_files
    payload = run(load_settings(config))
    payload["scenarios"][0]["skips"]["no_signal"] = 1
    output = tmp_path / "entry-skips.html"
    write_report(output, payload)
    page.goto(output.as_uri())
    expect(page.locator("#skips")).to_contain_text("New-entry skips")


def test_combined_report_filters_actual_fills_without_changing_the_account(page, replay_files, tmp_path):
    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report

    _, daily, config = replay_files
    snapshot = json.loads(daily.read_bytes())
    for bar in snapshot["bars"]:
        bar["volume"] = 100
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    data = run(load_settings(config), date(2025, 11, 26), date(2025, 11, 28))
    source = data["scenarios"][0]
    first, second = source["trades"]
    second["entry_number"] = 2
    source.update(id="trailing_stop", label="Combined", exit_mode="trailing_stop", entry_numbers=[1, 2, 3, 4],
                  open_position={"entry_number": 3, "entry_date": second["date"],
                                 "entry_time": second["exit_time"] - 300, "entry_price": 111,
                                 "initial_stop": 97, "active_stop": 97, "shares": 10,
                                 "mark_time": second["exit_time"], "mark_price": 112,
                                 "unrealized_pnl": 9, "stop_adjustments": []})
    source["events"].append({"entry_number": 4, "action": "signal", "time": first["signal_time"],
                             "date": first["date"], "detail": "Suppressed entry"})
    source["events"].append({"entry_number": 2, "action": "filled", "time": second["entry_time"],
                             "date": second["date"], "detail": "Actual Entry 2 fill"})
    output = tmp_path / "actual-combined-trades.html"
    write_report(output, data)
    capture_price(page)
    page.context.set_offline(True)
    page.goto(output.as_uri())

    picker = page.get_by_role("combobox", name="Entry", exact=True)
    expect(picker.locator("option")).to_have_text(["Combined", "Entry 1", "Entry 2", "Entry 3"])
    expect(picker.locator("option:checked")).to_have_text("Combined")
    rows = page.locator("#scenarios tbody tr")
    expect(rows.nth(2).locator("td").nth(2)).to_have_text(f"-${abs(second['pnl']):,.2f}")
    expect(rows.nth(2).locator("td").nth(3)).to_have_text("—")
    expect(rows.nth(2).locator("td").nth(4)).to_have_text("—")
    open_row = rows.nth(3)
    expect(open_row.locator("td").first).to_contain_text("Open position")
    expect(open_row.locator("td").nth(1)).to_have_text("0")
    expect(open_row.locator("td").nth(2)).to_have_text("$0.00")
    account = page.locator("#summary").inner_text()
    account_series = page.evaluate("[equityLine.data(), drawdownLine.data()]")

    page.get_by_role("button", name="1 day", exact=True).click()
    page.locator("#trades tbody tr").first.locator("td").first.click()
    expect(page.locator("#daily-trade-details")).to_contain_text("Entry 1")
    picker.select_option(label="Entry 2")
    expect(page.locator("#daily-trade-details")).to_be_hidden()
    expect(page.locator("#trades tbody td:first-child")).to_have_text("2")
    expect(page.locator("#open-position")).to_be_hidden()
    expect(page.locator("#orders")).to_contain_text("Actual Entry 2 fill")
    expect(page.locator("#orders")).not_to_contain_text("Suppressed entry")
    assert page.evaluate("dailyCandles.markers().map(marker => marker.text)") == ["Entry 2", "Same-day close"]
    assert page.evaluate("""() => [...dailyTradeSeries].filter(series => series.options().color === '#f87171')
        .flatMap(series => series.data()).map(point => point.time)""") == [second["date"]]
    expect(page.locator("#selected-equity")).to_have_text("Combined closed balance")
    assert page.locator("#summary").inner_text() == account
    assert page.evaluate("[equityLine.data(), drawdownLine.data()]") == account_series

    picker.select_option(label="Entry 3")
    expect(page.locator("#open-position")).to_contain_text("Entry 3")
    expect(page.locator("#trades")).to_contain_text("No trades for this entry selection")
    assert page.evaluate("dailyCandles.markers().map(marker => marker.text)") == ["Entry 3"]

    source["open_position"] = None
    source["pending_entry"] = {"entry_number": 2, "trigger": 110, "expiry_time": second["exit_time"] + 86400,
                               "mark_time": second["exit_time"]}
    output = tmp_path / "combined-pending.html"
    write_report(output, data)
    page.goto(output.as_uri())
    pending = page.locator("#pending-entry")
    expect(pending).to_contain_text("Entry 2")
    picker.select_option(label="Entry 1")
    expect(pending).to_be_empty()
    expect(page.locator("#orders")).not_to_contain_text("Actual Entry 2 fill")
    picker.select_option(label="Entry 2")
    expect(pending).to_contain_text("Entry 2")
    expect(page.locator("#orders")).to_contain_text("Actual Entry 2 fill")
    picker.select_option(label="Combined")
    expect(pending).to_contain_text("Entry 2")
    expect(page.locator("#orders")).to_contain_text("Suppressed entry")
    assert page.evaluate("[...new Set([...tradeMarkers.values()].map(marker => entryNumber(marker.trade)))]") == [1, 2]


def test_combined_report_shows_both_skips_from_one_session(page, replay_files, tmp_path):
    from dataclasses import replace

    from equity_backtest.backtest_5m import load_settings, run
    from equity_backtest.report_5m import write_report

    _, daily, config = replay_files
    day = date(2025, 11, 28)
    snapshot = json.loads(daily.read_bytes())
    next(bar for bar in snapshot["bars"] if bar["time"] == str(day)).pop("upper")
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    config.write_text(config.read_text() + "[entry2]\nenabled=true\n", encoding="utf-8")
    payload = run(replace(load_settings(config), trailing_stop=True), day, day)
    combined = next(case for case in payload["scenarios"] if case["id"] == "trailing_stop")
    assert combined["skips_by_entry"] == {
        "1": {"daily_upper_unavailable": 1},
        "2": {"entry2_prior_unqualified": 1},
    }
    output = tmp_path / "combined-skips.html"
    write_report(output, payload)
    page.context.set_offline(True)
    page.goto(output.as_uri())
    expect(page.get_by_role("combobox", name="Entry", exact=True).locator("option")).to_have_text(["Combined"])
    skips = page.locator("#skips")
    expect(skips).to_contain_text("New-entry skips (Entry 1) · daily upper unavailable: 1")
    expect(skips).to_contain_text("New-entry skips (Entry 2) · entry2 prior unqualified: 1")
    expect(skips.locator("br")).to_have_count(1)
