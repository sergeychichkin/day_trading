import hashlib
import json
import os
from dataclasses import replace
from datetime import date, time, timedelta
from pathlib import Path

import pytest

from equity_backtest.history_5m import FiveMinuteStore, sessions
from tests.test_replay_5m import tape

DAILY_ID = {"schema": "yahoo-daily-v1", "ticker": "SPY", "source": "Yahoo Finance"}


@pytest.fixture
def runner():
    from equity_backtest import backtest_5m
    return backtest_5m


def combined_case(data):
    return next(case for case in data["scenarios"] if case["id"] == "trailing_stop")


def entry_activity(data, number):
    case = combined_case(data)
    pending = case["pending_entry"]
    return {
        "events": [event for event in case["events"] if event["entry_number"] == number],
        "trades": [trade for trade in case["trades"] if trade["entry_number"] == number],
        "skips": case["skips_by_entry"].get(str(number), {}),
        "pending_entry": pending if pending and pending["entry_number"] == number else None,
    }


@pytest.fixture
def replay_files(tmp_path):
    store = FiveMinuteStore(tmp_path / "spy.db")
    store.configure(756733, "shares")
    targets = ["2025-11-25", "2025-11-26", "2025-11-28", "2025-12-01"]
    for index, day in enumerate(targets):
        overrides = {4: (103, 105, 101, 104)}
        if index >= 2:
            overrides[0] = (104, 104, 98, 104)
        session, bars = tape(overrides, day=date.fromisoformat(day))
        store.record(session, "complete", bars)
    store.set_target(session.date)
    with store._connection(write=True) as db:
        db.execute("INSERT INTO metadata VALUES ('verified_contiguous_start', ?)", (targets[0],))
    daily = tmp_path / "daily.json"
    daily.write_text(json.dumps({**DAILY_ID, "bars": [{"time": day, "open": 100, "high": 110, "low": 90, "close": 102,
                                           "upper": 101, "lower": 98} for day in targets]}), encoding="utf-8")
    config = tmp_path / "SPY.toml"
    config.write_text(f'ticker = "SPY"\nintraday_cache = "{store.path.name}"\n'
                      f'daily_cache = "{daily.name}"\n[exits]\nnext_session_open = true\n', encoding="utf-8")
    return store, daily, config


@pytest.fixture
def entry5_replay_files(tmp_path):
    store = FiveMinuteStore(tmp_path / "spy.db")
    store.configure(756733, "shares")
    first = date(2025, 11, 21)
    monday = date(2025, 11, 24)
    tuesday = date(2025, 12, 2)
    for session in sessions(first, tuesday):
        _, bars = tape(day=session.date)
        store.record(session, "complete", bars)
    store.set_target(tuesday)
    with store._connection(write=True) as db:
        db.execute("INSERT INTO metadata VALUES ('verified_contiguous_start', ?)", (str(first),))
    daily_bars = []
    for session in sessions(date(2025, 10, 1), tuesday):
        row = {"time": str(session.date), "open": 100, "high": 105, "low": 95, "close": 100,
               "volume": 100, "upper": 101, "lower": 95}
        if session.date in (monday, date(2025, 11, 26)):
            row.update(open=105, high=110, close=104)
        daily_bars.append(row)
    daily = tmp_path / "daily.json"
    daily.write_text(json.dumps({**DAILY_ID, "bars": daily_bars}), encoding="utf-8")
    config = tmp_path / "SPY.toml"
    config.write_text('ticker="SPY"\nintraday_cache="spy.db"\ndaily_cache="daily.json"\n'
                      '[exits]\nsame_day_close=false\ntrailing_stop=true\nexit5=true\n'
                      '[entry5]\nenabled=true\nema_period=2\n', encoding="utf-8")
    return store, daily, config


@pytest.mark.parametrize(("case", "lookback", "expected"), [
    ("bear", 1, 94), ("bear", 2, 90), ("equal", 1, None), ("doji", 1, None),
    ("gap", 1, None), ("short", 1, None),
])
def test_entry5_daily_qualification(runner, case, lookback, expected):
    day = date(2025, 11, 26)
    history = sessions(date(2025, 10, 15), day)
    rows = {str(session.date): {"open": 100, "high": 106, "low": 98, "close": 100} for session in history}
    rows[str(history[-3].date)]["low"] = 90
    rows[str(history[-2].date)]["low"] = 94
    rows[str(day)].update(open=105, close=103, low=97)
    if case == "equal":
        rows[str(day)]["close"] = 100
    elif case == "doji":
        rows[str(day)]["open"] = 103
    elif case == "gap":
        del rows[str(history[-2].date)]
    elif case == "short":
        rows = {str(session.date): rows[str(session.date)] for session in history[-19:]}
    settings = runner.Entry5Settings(enabled=True, ema_period=2, stop_lookback_days=lookback)
    _, _, signals = runner._daily_context(rows, day, (), 0.01, entry5=settings)
    assert (signals[str(day)].stop_low if str(day) in signals else None) == expected


@pytest.mark.parametrize("invalid", ["enabled=1", "ema_period=0", "stop_lookback_days=true",
                                    "stop_lookback_days=0", "entry_atr_buffer=-0.25"])
def test_entry5_settings_validation(runner, replay_files, invalid):
    _, _, config = replay_files
    defaults = runner.load_settings(config).entry5
    assert (defaults.enabled, defaults.ema_period, defaults.stop_lookback_days, defaults.entry_atr_buffer) == (
        False, 50, 1, 0.25)
    config.write_text(config.read_text() + f"[entry5]\n{invalid}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"entry5\."):
        runner.load_settings(config)


@pytest.mark.parametrize(("signal_day", "pending_cutoff", "expiry_day"), [
    (date(2025, 11, 24), date(2025, 11, 26), date(2025, 11, 28)),
    (date(2025, 11, 26), date(2025, 12, 1), date(2025, 12, 2)),
])
def test_entry5_order_lifecycle_in_runner(runner, entry5_replay_files, signal_day, pending_cutoff, expiry_day):
    store, _, config = entry5_replay_files
    signal, first, _, expiry = sessions(signal_day, expiry_day)
    settings = replace(runner.load_settings(config), exit5=True)

    def entry5_at(end):
        return entry_activity(runner.run(settings, signal_day, end), 5)

    signal_only = entry5_at(signal_day)
    assert signal_only["pending_entry"]["expiry_time"] == expiry.close_utc
    assert [(event["action"], event["time"]) for event in signal_only["events"]] == [
        ("signal", signal.close_utc), ("submitted", signal.close_utc),
    ]
    pending = entry5_at(pending_cutoff)
    assert pending["pending_entry"]["trigger"] == signal_only["pending_entry"]["trigger"]
    assert [(event["action"], event["time"]) for event in pending["events"]] == [
        ("signal", signal.close_utc), ("submitted", signal.close_utc), ("activated", first.open_utc),
    ]
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET high=120 WHERE time=?", (expiry.open_utc + 1200,))
        db.execute("UPDATE bars SET low=90 WHERE time=?", (expiry.open_utc + 1500,))
    executed = entry5_at(expiry_day)
    trade, = executed["trades"]
    assert (trade["entry_number"], trade["signal_date"], trade["date"], trade["prior_daily"]["date"]) == (
        5, str(signal_day), str(expiry_day), str(signal_day))
    assert [event["action"] for event in executed["events"]] == ["signal", "submitted", "activated", "filled", "closed"]
    assert {event["order_id"] for event in executed["events"] if "order_id" in event} == {signal.close_utc}


@pytest.mark.parametrize("status", ["pending", "open", "closed"])
def test_entry5_combined_respects_flat_account_and_active_orders(runner, entry5_replay_files, status, capsys, tmp_path):
    store, daily, config = entry5_replay_files
    day = date(2025, 11, 24)
    session, = sessions(day, day)
    snapshot = json.loads(daily.read_bytes())
    next(row for row in snapshot["bars"] if row["time"] == str(day)).update(open=101, close=100.5)
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    with store._connection(write=True) as db:
        if status != "pending":
            db.execute("UPDATE bars SET high=110 WHERE time=?", (session.open_utc + 1200,))
        if status == "closed":
            db.execute("UPDATE bars SET open=94,low=90 WHERE time=?", (session.open_utc + 1500,))
    report = runner.run(runner.load_settings(config), day, day)
    combined, = report["scenarios"]
    assert (combined["id"], combined["label"]) == ("trailing_stop", "Combined")
    submissions = [event for event in combined["events"] if event["action"] == "submitted"]
    assert [event["entry_number"] for event in submissions] == ([1, 5] if status == "closed" else [1]), combined["events"]
    if status == "open":
        assert combined["open_position"]["entry_number"] == 1
    elif status == "pending":
        assert combined["pending_entry"]["entry_number"] == 1
    else:
        trade, = combined["trades"]
        order = submissions[-1]
        expected = int(trade["equity_after"] * .01 / (order["trigger"] - order["stop"]))
        assert trade["pnl"] < 0 and order["shares"] == expected
    rows = combined["entry_breakdown"]
    assert [row["entry_number"] for row in rows] == ([] if status == "pending" else [1])
    if status != "pending":
        assert rows[0]["open_position"] is (status == "open")
        assert rows[0]["trades"] == (1 if status == "closed" else 0)
    assert sum(row["net_pnl"] for row in rows) == pytest.approx(combined["stats"]["net_pnl"])

    config.write_text(config.read_text().replace("same_day_close=false", "same_day_close=true"), encoding="utf-8")
    output = tmp_path / "combined.html"
    assert runner.main(["--config", str(config), "--start", str(day), "--end", str(day),
                        "--output", str(output)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(":", 1)[0] for line in lines[:-1]] == (
        ["Combined"] if status == "pending" else ["Combined", "Entry 1"])
    for line in lines[:-1]:
        assert not any(label in line for label in ("commission", "slippage", "adverse gap", "ambiguous"))
    if status == "open":
        assert "open position" in lines[1]
        assert "win rate n/a; profit factor n/a" in lines[1]
    if status == "closed":
        assert f"realized net P&L -${abs(rows[0]['net_pnl']):,.2f}" in lines[1]
        assert "win rate 0.00%; profit factor 0.00" in lines[1]
    assert lines[-1] == str(output)
    embedded = output.read_text(encoding="utf-8").split('<script id="report-data" type="application/json">', 1)[1]
    assert combined_case(json.loads(embedded.split("</script>", 1)[0]))["entry_breakdown"] == rows


def test_combined_entry_contributions_reconcile_and_include_open_fills():
    from equity_backtest.performance import entry_breakdown

    def trade(number, pnl, ambiguous=False):
        return {"entry_number": number, "pnl": pnl, "commission": 1.25,
                "slippage": 0.10, "gap_slippage": 0.25, "ambiguous": ambiguous}

    case = {"trades": [trade(3, 20, True), trade(1, 50), trade(3, -10)],
            "open_position": {"entry_number": 2}, "pending_entry": {"entry_number": 5}}
    one, two, three = entry_breakdown(case)
    assert [row["entry_number"] for row in (one, two, three)] == [1, 2, 3]
    assert sum(row["net_pnl"] for row in (one, two, three)) == 60
    assert (one["trades"], one["win_rate"], one["profit_factor"]) == (1, 100, "infinite")
    assert (two["trades"], two["net_pnl"], two["win_rate"], two["profit_factor"], two["open_position"]) == (
        0, 0, None, None, True)
    assert (three["trades"], three["win_rate"], three["profit_factor"], three["ambiguous"]) == (2, 50, 2, 1)
    assert (three["commission"], three["slippage"], three["gap_slippage"]) == (2.50, 0.20, 0.50)
    assert entry_breakdown({"trades": [], "open_position": None, "pending_entry": {"entry_number": 5}}) == []


def test_entry5_can_submit_again_after_the_original_expires(runner, entry5_replay_files):
    _, daily, config = entry5_replay_files
    start, end = date(2025, 11, 24), date(2025, 11, 28)
    _, _, _, friday = sessions(start, end)
    snapshot = json.loads(daily.read_bytes())
    next(row for row in snapshot["bars"] if row["time"] == str(end)).update(open=105, close=104)
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    case = entry_activity(runner.run(runner.load_settings(config), start, end), 5)
    assert [event["action"] for event in case["events"] if event["time"] == friday.close_utc] == [
        "expired", "signal", "submitted",
    ]
    assert case["pending_entry"]["expiry_time"] > friday.close_utc


def test_entry5_enabled_runs_with_only_legacy_exit_selected(runner, entry5_replay_files):
    _, _, config = entry5_replay_files
    settings = replace(runner.load_settings(config), same_day_close=True, trailing_stop=False, exit5=False)
    day = date(2025, 11, 24)
    cases = {case["id"]: case for case in runner.run(settings, day, day)["scenarios"]}
    assert cases["same_day_close"]["entry_numbers"] == [1]
    assert cases["trailing_stop"]["entry_numbers"] == [1, 5]
    assert cases["trailing_stop"]["pending_entry"]["entry_number"] == 5


def test_report_daily_chart_is_enriched_and_embedded_separately(runner, replay_files, tmp_path):
    from equity_backtest.indicators import enrich
    from equity_backtest.report_5m import write_report
    from tests.test_daily_report_data import series

    _, daily, config = replay_files
    snapshot = series(missing=["2025-09-05"])
    snapshot["ticker"] = "SPY"
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    config.write_text(config.read_text() + "[chart]\ndaily_ema_period=3\ndaily_atr_sma_period=2\n", encoding="utf-8")
    data = runner.run(runner.load_settings(config))
    expected = enrich(snapshot, ema_period=3, atr_sma_period=2)
    chart = data["daily_chart"]
    assert chart["bars"] == expected["bars"]
    assert chart["missing_sessions"] == ["2025-09-05"]
    assert chart["settings"] == {"ema_period": 3, "atr_sma_period": 2}
    output = tmp_path / "offline.html"
    write_report(output, data)
    report = output.read_text(encoding="utf-8")
    daily_json = report.split('<script id="report-daily-data" type="application/json">', 1)[1].split("</script>", 1)[0]
    ordinary = report.split('<script id="report-data" type="application/json">', 1)[1].split("</script>", 1)[0]
    assert json.loads(daily_json) == chart
    assert "daily_chart" not in json.loads(ordinary)


def test_report_daily_chart_tolerates_old_caches_and_missing_ohlcv(runner, replay_files):
    _, daily, config = replay_files
    snapshot = json.loads(daily.read_bytes())
    first, missing, third, last = snapshot["bars"]
    for bar in (first, third, last):
        bar["volume"] = 120
    first["ema_20"] = "unknown"
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    data = runner.run(runner.load_settings(config))
    chart = data["daily_chart"]
    assert [bar["time"] for bar in chart["bars"]] == [first["time"], third["time"], last["time"]]
    assert chart["missing_sessions"] == [missing["time"]]
    assert chart["bars"][0]["ema_20"] is None
    assert chart["through"] == last["time"]
    assert data["fingerprints"]["daily_sha256"] == hashlib.sha256(daily.read_bytes()).hexdigest()
    assert len(data["scenarios"]) == 2
    daily.write_text(json.dumps({**DAILY_ID, "bars": []}), encoding="utf-8")
    assert runner.run(runner.load_settings(config))["daily_chart"]["bars"] == []


def test_report_daily_chart_ignores_unusable_cutoff_and_nonfinite_indicators(runner, replay_files, tmp_path):
    from equity_backtest.report_5m import write_report

    _, daily, config = replay_files
    snapshot = json.loads(daily.read_bytes())
    snapshot["through"] = "9999-12-31"
    snapshot["bars"][0].update(volume=1e12, volume_sma_20=1e-300)
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    payload = runner.run(runner.load_settings(config))
    chart = payload["daily_chart"]
    assert chart["through"] == snapshot["bars"][-1]["time"]
    assert chart["bars"][0]["volume_ratio"] is None
    output = tmp_path / "offline.html"
    write_report(output, payload)
    assert output.is_file()


@pytest.mark.parametrize("setting", ["daily_ema_period=0", "daily_atr_sma_period=true"])
def test_report_daily_chart_rejects_invalid_periods(runner, replay_files, setting):
    _, _, config = replay_files
    config.write_text(config.read_text() + f"[chart]\n{setting}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="positive integer"):
        runner.load_settings(config)


@pytest.mark.parametrize(("ticker", "contract_id"), [("AAPL", 101001), ("IWM", 101002)])
def test_generic_cli_replays_verified_stock_and_etf(replay_files, ticker, contract_id, tmp_path):
    import subprocess
    import sys

    from equity_backtest import backtest_5m as cli

    store, daily, config = replay_files
    with store._connection(write=True) as db:
        db.executemany("INSERT OR REPLACE INTO metadata VALUES (?,?)", (("ticker", ticker), ("contract", str(contract_id))))
    daily.write_text(json.dumps({**json.loads(daily.read_bytes()), "ticker": ticker}), encoding="utf-8")
    config.write_text(config.read_text().replace('ticker = "SPY"', f'ticker = "{ticker}"\ncontract_id = {contract_id}'))
    settings = cli.load_settings(config)
    data = cli.run(settings)
    assert data["ticker"] == ticker and data["scenarios"][0]["trades"]
    assert cli.output_path(None, settings, data["coverage"]).name.startswith(f"{ticker}_5m_entry1_")
    output = tmp_path / f"{ticker}.html"
    command = [sys.executable, "-m", "equity_backtest.backtest_5m", "--config", str(config), "--output", str(output)]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    assert f"<title>{ticker} Five-Minute Entry 1 Backtest</title>" in output.read_text(encoding="utf-8")


@pytest.mark.parametrize(("ticker", "contract_id", "cache_ticker", "cache_contract", "daily_ticker", "volume_unit", "message"), [
    ("IWM", 101002, "IWM", "1", "IWM", "shares", "contract"),
    ("IWM", 101002, None, "101002", "IWM", "shares", "ticker"),
    ("IWM", 101002, "SPY", "101002", "IWM", "shares", "ticker"),
    ("IWM", 101002, "IWM", "101002", "SPY", "shares", "daily snapshot identity"),
    ("IWM", 101002, "IWM", "101002", "IWM", "unknown", "volume unit"),
    ("SPY", 756733, "IWM", "756733", "SPY", "shares", "ticker"),
])
def test_rejects_mismatched_cache_identity(runner, replay_files, ticker, contract_id, cache_ticker,
                                           cache_contract, daily_ticker, volume_unit, message):
    store, daily, config = replay_files
    with store._connection(write=True) as db:
        values = (("ticker", cache_ticker), ("contract", cache_contract), ("volume_unit", volume_unit))
        db.executemany("INSERT OR REPLACE INTO metadata VALUES (?,?)", ((key, val) for key, val in values if val is not None))
    daily.write_text(json.dumps({**json.loads(daily.read_bytes()), "ticker": daily_ticker}), encoding="utf-8")
    config.write_text(config.read_text().replace('ticker = "SPY"', f'ticker = "{ticker}"\ncontract_id = {contract_id}'))
    with pytest.raises(ValueError, match=message):
        runner.run(runner.load_settings(config))


def test_report_uses_local_stock_earnings_dates(runner, replay_files, tmp_path):
    from shutil import copyfile

    store, daily, config = replay_files
    with store._connection(write=True) as db:
        db.executemany("INSERT OR REPLACE INTO metadata VALUES (?,?)", (
            ("ticker", "AAPL"), ("contract", "101001"),
        ))
    daily.write_text(json.dumps({**json.loads(daily.read_bytes()), "ticker": "AAPL"}), encoding="utf-8")
    settings = replace(runner.load_settings(config), ticker="AAPL", contract_id=101001)
    root = tmp_path / "data"
    stock_cache = root / "stock_history/recovery/slots/replay/AAPL/intraday.sqlite3"
    etf_cache = root / "etf_history/acquisition/replay/AAPL/intraday.sqlite3"
    for path in (stock_cache, etf_cache):
        path.parent.mkdir(parents=True)
        copyfile(store.path, path)
    earnings = root / "stock_history/acquisition/earnings/AAPL.csv"
    earnings.parent.mkdir(parents=True)
    earnings.write_text(
        "earnings_date\n2025-11-29\n2025-11-26\n2025-11-26\n2025-11-31\nnot-a-date\n",
        encoding="utf-8",
    )
    stock = replace(settings, intraday_cache=stock_cache)
    assert runner.run(stock)["earnings_dates"] == ["2025-11-26", "2025-11-29"]
    assert runner.run(replace(settings, intraday_cache=etf_cache))["earnings_dates"] == []
    earnings.unlink()
    assert runner.run(stock)["earnings_dates"] == []


def test_load_settings_rejects_extends(runner, replay_files):
    _, _, child = replay_files
    child.with_name("common.toml").write_text("[entry1]\nentry_atr_buffer=0.3\n", encoding="utf-8")
    child.write_text('extends="common.toml"\n' + child.read_text(), encoding="utf-8")
    with pytest.raises(ValueError, match="extends"):
        runner.load_settings(child)


@pytest.fixture
def local_replay_bundle(replay_files, tmp_path):
    import sqlite3
    from contextlib import closing

    store, daily, _ = replay_files

    def publish(name, first="2025-11-25", last="2025-12-01", *, ticker="QQQ", daily_ticker="QQQ",
                family="etf_history"):
        folder = tmp_path / "data" / family / name / "replay" / "QQQ"
        folder.mkdir(parents=True)
        with store._connection() as source, closing(sqlite3.connect(folder / "intraday.sqlite3")) as target:
            source.backup(target)
            with target:
                target.executemany("INSERT OR REPLACE INTO metadata VALUES (?,?)", (
                    ("ticker", ticker), ("contract", "320227571"), ("verified_contiguous_end", last),
                ))
                target.execute("DELETE FROM metadata WHERE key='verified_contiguous_start'")
                if first is not None:
                    target.execute("INSERT INTO metadata VALUES ('verified_contiguous_start', ?)", (first,))
        if daily_ticker is not None:
            (folder / "daily.json").write_text(
                json.dumps({**json.loads(daily.read_bytes()), "ticker": daily_ticker}), encoding="utf-8")
        (folder / "config.toml").write_text(
            'ticker="QQQ"\ncontract_id=320227571\nintraday_cache="intraday.sqlite3"\ndaily_cache="daily.json"\n',
            encoding="utf-8",
        )
        return folder

    return publish


def test_published_bundle_ranking(runner, local_replay_bundle, tmp_path):
    local_replay_bundle("0_earlier_end", first="2025-11-24", last="2025-11-28")
    local_replay_bundle("0_shorter", first="2025-11-26")
    local_replay_bundle("z_equal")
    chosen = local_replay_bundle("a_equal")
    local_replay_bundle("0_missing_daily", daily_ticker=None)
    local_replay_bundle("0_wrong_intraday", ticker="SPY")
    local_replay_bundle("0_wrong_daily", daily_ticker="SPY")
    local_replay_bundle("0_unpublished", first=None)
    assert runner._published_bundle("QQQ", tmp_path / "data") == (
        320227571, chosen / "intraday.sqlite3", chosen / "daily.json",
    )


@pytest.mark.parametrize("problem", ["incomplete", "malformed"])
def test_published_bundle_skips_invalid_higher_ranked_history(runner, local_replay_bundle, tmp_path, problem):
    import sqlite3
    from contextlib import closing

    valid = local_replay_bundle("valid", last="2025-11-28")
    invalid = local_replay_bundle(problem)
    with closing(sqlite3.connect(invalid / "intraday.sqlite3")) as db, db:
        if problem == "incomplete":
            db.execute("DELETE FROM bars WHERE date = '2025-12-01'")
        else:
            db.execute("UPDATE metadata SET value=? WHERE key='verified_contiguous_start'", (b"2025-11-25",))
    assert runner._published_bundle("QQQ", tmp_path / "data")[1] == valid / "intraday.sqlite3"


def test_ticker_run_generates_and_reuses_config(runner, local_replay_bundle, tmp_path, monkeypatch, capsys):
    selected = local_replay_bundle("stock_bundle", last="2025-11-28", family="stock_history")
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "config" / "QQQ.toml"
    config.parent.mkdir()
    template = config.with_name("common.toml")
    template.write_text("[entry1]\nentry_atr_buffer=0.3\nmax_days_in_rid_range=2\n", encoding="utf-8")
    assert runner.main(["qqq", "--output", "initial.html"]) == 0
    first_run = capsys.readouterr()
    assert str(selected) in first_run.err
    assert (tmp_path / "initial.html").exists()
    settings = runner.load_settings(config)
    assert (settings.ticker, settings.contract_id, settings.entry.entry_atr_buffer) == ("QQQ", 320227571, 0.3)
    assert (settings.intraday_cache, settings.daily_cache) == (
        selected / "intraday.sqlite3", selected / "daily.json",
    )
    generated = config.read_text(encoding="utf-8")
    assert "extends" not in generated
    assert "[entry1]\nentry_atr_buffer=0.3\nmax_days_in_rid_range=2" in generated
    edited = generated.replace("entry_atr_buffer=0.3", "entry_atr_buffer=0.45")
    config.write_text(edited, encoding="utf-8")
    template.write_text("[entry1]\nentry_atr_buffer=0.8\nmax_days_in_rid_range=6\n", encoding="utf-8")
    local_replay_bundle("newer")
    assert runner.main(["QQQ", "--output", "another.html"]) == 0
    assert (tmp_path / "another.html").exists()
    template.unlink()
    assert runner.main(["QQQ", "--output", "without-template.html"]) == 0
    assert (tmp_path / "without-template.html").exists()
    assert config.read_text(encoding="utf-8") == edited
    settings = runner.load_settings(config)
    assert settings.intraday_cache == selected / "intraday.sqlite3"
    assert (settings.entry.entry_atr_buffer, settings.entry.max_days_in_rid_range) == (0.45, 2)


def test_short_cli_has_independent_settings_and_paths(runner, replay_files, tmp_path, monkeypatch, capsys):
    _, _, source = replay_files
    config = tmp_path / "config"
    short_dir = config / "short"
    short_dir.mkdir(parents=True)
    long_path = config / "SPY.toml"
    base = source.read_text(encoding="utf-8")
    text = base.replace('"spy.db"', '"../spy.db"').replace('"daily.json"', '"../daily.json"')
    long_path.write_text(text, encoding="utf-8")
    template = short_dir / "common.toml"
    short_path = short_dir / "SPY.toml"
    monkeypatch.chdir(tmp_path)
    assert runner.main(["--short", "--output", "missing.html"]) == 1
    assert "common.toml" in capsys.readouterr().err
    assert not short_path.exists() and not Path("missing.html").exists()
    template.write_text("[entry3]\nenabled=true\n", encoding="utf-8")
    assert runner.main(["SPY", "--short", "--output", "invalid.html"]) == 1
    assert "only Entries 1 and 2" in capsys.readouterr().err
    assert not short_path.exists() and not Path("invalid.html").exists()
    template.write_text("[entry1]\nentry_atr_buffer=0.65\n", encoding="utf-8")
    assert runner.main(["--short", "--config", str(long_path)]) == 1
    assert "direction" in capsys.readouterr().err
    assert runner.main(["--short"]) == 0
    assert "Short" in capsys.readouterr().out
    assert long_path.read_text(encoding="utf-8") == text
    long, short = map(runner.load_settings, (long_path, short_path))
    assert (long.direction, short.direction, short.entry.entry_atr_buffer) == ("long", "short", 0.65)
    assert (short.intraday_cache, short.daily_cache) == (long.intraday_cache, long.daily_cache)
    assert len(list(Path("output").glob("SPY_5m_short_entry1_*.html"))) == 1
    assert runner.main(["--short", "--config", str(short_path), "--output", "explicit.html"]) == 0


def test_ticker_run_does_not_pin_incomplete_history(runner, local_replay_bundle, tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing

    bundle = local_replay_bundle("incomplete")
    with closing(sqlite3.connect(bundle / "intraday.sqlite3")) as db, db:
        db.execute("DELETE FROM bars WHERE date = '2025-12-01'")
    monkeypatch.chdir(tmp_path)
    common = tmp_path / "config" / "common.toml"
    common.parent.mkdir()
    common.write_text("", encoding="utf-8")
    assert runner.main(["QQQ", "--end", "2025-11-26", "--output", "incomplete.html"]) == 1
    assert not common.with_name("QQQ.toml").exists()
    assert not (tmp_path / "incomplete.html").exists()


def test_ticker_config_publication_preserves_existing_file(runner, tmp_path):
    config = tmp_path / "QQQ.toml"
    config.write_text('ticker="QQQ"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="rerun"):
        runner._save_new_ticker_config(config, 'ticker="IWM"\n')
    assert config.read_text(encoding="utf-8") == 'ticker="QQQ"\n'
    assert list(tmp_path.iterdir()) == [config]


@pytest.mark.parametrize(("contents", "message"), [
    (None, "common.toml"),
    ("[entry1", "common.toml"),
    ('ticker="SPY"\n', "common.toml"),
    ('extends="other.toml"\n', "common.toml"),
    ("[entry1]\nmax_days_in_rid_range=-1\n", r"entry1\.max_days_in_rid_range"),
])
def test_new_ticker_rejects_invalid_template(runner, local_replay_bundle, tmp_path, monkeypatch, capsys,
                                             contents, message):
    import re

    local_replay_bundle("verified")
    monkeypatch.chdir(tmp_path)
    common = tmp_path / "config" / "common.toml"
    common.parent.mkdir()
    if contents is not None:
        common.write_text(contents, encoding="utf-8")
    assert runner.main(["QQQ", "--output", "failed.html"]) == 1
    assert re.search(message, capsys.readouterr().err)
    assert not common.with_name("QQQ.toml").exists()
    assert not (tmp_path / "failed.html").exists()


@pytest.mark.parametrize(("arguments", "message"), [
    (["QQQ"], "No compatible published local data for QQQ"),
    (["../QQQ"], "ticker must be"),
    (["QQQ", "--config", "config/SPY.toml"], "cannot be used with --config"),
])
def test_ticker_run_rejects_invalid_requests(runner, tmp_path, monkeypatch, capsys, arguments, message):
    monkeypatch.chdir(tmp_path)
    if "--config" in arguments:
        with pytest.raises(SystemExit) as exc:
            runner.main(arguments)
        assert exc.value.code == 2
    else:
        assert runner.main(arguments) == 1
    assert message in capsys.readouterr().err
    assert not (tmp_path / "config").exists()


def test_config_defaults_and_validation(runner, tmp_path):
    path = tmp_path / "settings.toml"
    base = 'intraday_cache="cache.db"\ndaily_cache="daily.json"\n'
    spy = 'ticker="SPY"\n' + base
    path.write_text(spy, encoding="utf-8")
    cfg = runner.load_settings(path)
    assert (runner.Entry2Settings().enabled, runner.Entry2Settings().entry_atr_buffer) == (False, 0.25)
    assert (cfg.entry.entry1_start_time, cfg.entry.entry1_end_time) == (time(9, 30), time(9, 40))
    assert runner.EntrySettings().entry_atr_buffer == 0.25
    assert cfg.entry.enabled
    assert (cfg.account.starting_balance, cfg.account.risk_pct, cfg.account.cash_cap) == (100000, 1, 1)
    assert cfg.same_day_close and not (cfg.next_session_open or cfg.trailing_stop or cfg.exit4 or cfg.exit5)
    assert (cfg.chart.high_atr_multiplier, cfg.chart.low_atr_multiplier) == (0.25, 0.5)
    assert (cfg.intraday_cache, cfg.daily_cache) == (tmp_path / "cache.db", tmp_path / "daily.json")
    for custom, match in [
        ('[entry1]\nentry1_start_time="09:32"', "five-minute"),
        ('[entry1]\nentry1_end_time="09:25"', "window"),
        ('[entry1]\nenabled=1', r"entry1\.enabled"),
        ('[account]\nstarting_balance=nan', "finite"),
        ('[account]\ncash_cap=2', "cash_cap"),
        ('[exits]\nsame_day_close=false', "exit"),
        ('[chart]\nlow_atr_multiplier=-1', "negative"),
    ]:
        path.write_text(spy + custom, encoding="utf-8")
        with pytest.raises(ValueError, match=match):
            runner.load_settings(path)
    for key in ('', '\ncontract_id=true', '\ncontract_id=0', '\ncontract_id="5"', '\ncontract_id=756733'):
        path.write_text(base + f'ticker="IWM"{key}', encoding="utf-8")
        with pytest.raises(ValueError, match="contract_id"):
            runner.load_settings(path)
    path.write_text(base + 'ticker="BAD/NAME"\ncontract_id=123', encoding="utf-8")
    with pytest.raises(ValueError, match="ticker"):
        runner.load_settings(path)
    path.write_text(base + 'ticker="BRK.B"\ncontract_id=123', encoding="utf-8")
    assert runner.load_settings(path).ticker == "BRK.B"


def test_entry1_can_be_disabled_in_managed_and_legacy_replays(runner, replay_files):
    from equity_backtest.report_5m import write_report

    _, _, config = replay_files
    day = date(2025, 11, 26)
    config.write_text(config.read_text(encoding="utf-8") + "trailing_stop=true\n", encoding="utf-8")
    baseline = runner.run(runner.load_settings(config), day, day)
    assert all(any(event["action"] == "submitted" for event in scenario["events"]) for scenario in baseline["scenarios"])
    config.write_text(config.read_text(encoding="utf-8") + "[entry1]\nenabled=false\n", encoding="utf-8")
    settings = runner.load_settings(config)
    assert settings.managed_entries == []
    data = runner.run(settings, day, day)
    for scenario in data["scenarios"]:
        assert scenario["entry_numbers"] == []
        assert scenario["events"] == scenario["trades"] == []
        assert scenario["pending_entry"] is None and scenario["open_position"] is None
    assert runner.output_path(None, settings, data["coverage"]).name.startswith("SPY_5m_no_entries_")
    output = config.with_suffix(".html")
    write_report(output, data)
    assert "<title>SPY Five-Minute Backtest</title>" in output.read_text(encoding="utf-8")


def test_entry1_switch_leaves_other_entries_enabled(runner, entry5_replay_files):
    _, _, config = entry5_replay_files
    config.write_text(config.read_text(encoding="utf-8") + "[entry1]\nenabled=false\n", encoding="utf-8")
    day = date(2025, 11, 24)
    case = combined_case(runner.run(runner.load_settings(config), day, day))
    assert case["entry_numbers"] == [5]
    assert case["pending_entry"]["entry_number"] == 5


@pytest.mark.parametrize(("table", "enabled", "start"), [
    ("", False, "10:30"),
    ("[entry2]\nenabled=true\n", True, "10:30"),
    ('[entry2]\nenabled=true\nstart_time=11:00:00\nend_time="13:00"\n', True, "11:00"),
])
def test_entry2_config_and_default_output(runner, replay_files, table, enabled, start):
    from dataclasses import replace

    _, _, config = replay_files
    config.write_text(config.read_text() + table, encoding="utf-8")
    settings = runner.load_settings(config)
    assert settings.entry2.enabled is enabled
    assert settings.entry2.start_time.isoformat(timespec="minutes") == start
    assert settings.entry2.min_volume_ratio == 5
    assert settings.entry2.entry_atr_buffer == 0.25
    coverage = {"start": "2025-11-28", "end": "2025-12-01"}
    assert runner.output_path(None, settings, coverage).name.startswith("SPY_5m_entry1_2025")
    combined = runner.output_path(None, replace(settings, trailing_stop=True), coverage).name
    assert combined.startswith("SPY_5m_entry1_entry2_" if enabled else "SPY_5m_entry1_2025")


@pytest.mark.parametrize("value", [
    'start_time="10:31"', 'start_time="15:00"', 'enabled=1', 'min_volume_ratio=-1',
    'min_volume_ratio=inf', 'entry_atr_buffer=true',
])
def test_entry2_rejects_invalid_settings(runner, replay_files, value):
    _, _, config = replay_files
    config.write_text(config.read_text() + f"[entry2]\n{value}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="entry2|Entry window|five-minute New York"):
        runner.load_settings(config)


@pytest.mark.parametrize(("entry3_table", "entry2_enabled", "numbers"), [
    ("", False, [1]), ("[entry3]\nenabled=false\n", True, [1, 2]),
    ("[entry3]\nenabled=true\n", False, [1, 3]), ("[entry3]\nenabled=true\n", True, [1, 2, 3]),
])
def test_entry3_config_and_scenarios(runner, replay_files, entry3_table, entry2_enabled, numbers):
    _, _, config = replay_files
    config.write_text(config.read_text() + f"[entry2]\nenabled={str(entry2_enabled).lower()}\n" + entry3_table,
                      encoding="utf-8")
    settings = replace(runner.load_settings(config), exit4=True, exit5=True)
    assert (settings.entry3.enabled, settings.entry3.ema_period, settings.entry3.atr_sma_period,
            settings.entry3.entry_atr_buffer) == (3 in numbers, 20, 60, 0.25)
    assert settings.entry3.next_day_entry is True
    assert settings.entry3.start_time == time(9, 30)
    result = runner.run(settings)
    assert result["settings"]["entry3"]["start_time"] == "09:30"
    managed = [case for case in result["scenarios"] if case["exit_mode"] == "trailing_stop"]
    assert [case["id"] for case in managed] == ["trailing_stop"]
    assert managed[0]["entry_numbers"] == numbers
    entry_names = "_".join(f"entry{number}" for number in numbers)
    assert runner.output_path(None, settings, result["coverage"]).name.startswith(f"SPY_5m_{entry_names}_2025")


@pytest.mark.parametrize("value", ["enabled=1", "ema_period=0", "ema_period=2.5", "atr_sma_period=-1",
                                   "atr_sma_period=true", "entry_atr_buffer=-0.01", "entry_atr_buffer=inf",
                                   "next_day_entry=1"])
def test_entry3_rejects_invalid_settings(runner, replay_files, value):
    _, _, config = replay_files
    config.write_text(config.read_text() + f"[entry3]\n{value}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="entry3"):
        runner.load_settings(config)


@pytest.mark.parametrize("value", ['"09:25"', '"10:03"', '"10:00:01"', '"10:00-05:00"', '"16:00"'])
def test_entry3_start_time_must_be_a_regular_five_minute_candle_start(runner, replay_files, value):
    _, _, config = replay_files
    config.write_text(config.read_text() + f"[entry3]\nstart_time={value}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="five-minute New York candle times|regular candle starts"):
        runner.load_settings(config)


def entry3_daily_rows(prior):
    history = sessions(prior - timedelta(days=45), prior)[-24:]
    rows = {str(session.date): {"time": str(session.date), "open": 100, "high": 110, "low": 90,
                               "close": 101, "volume": 100, "upper": 101, "lower": 98} for session in history}
    rows[str(history[-2].date)]["close"] = 100
    rows[str(prior)]["close"] = 102
    return rows, history


@pytest.mark.parametrize(("condition", "qualifies"), [
    ("flip", True), ("equality", False), ("already_green", False), ("neutral", False),
    ("flat_red", True), ("gap", False), ("warmup", False), ("zero", False),
])
def test_entry3_daily_qualification(runner, condition, qualifies):
    prior, today = date(2025, 11, 28), date(2025, 12, 1)
    rows, history = entry3_daily_rows(prior)
    before = str(history[-2].date)
    earlier = str(history[-3].date)
    period = 2
    if condition == "equality":
        period = 1
    elif condition in {"already_green", "neutral"}:
        rows[before]["close"] = 102 if condition == "already_green" else 101
        rows[str(prior)]["close"] = 103
    elif condition == "flat_red":
        rows[earlier]["close"] = 99.5  # EMA(2) falls to 100, then stays red at exactly 100.
    elif condition == "gap":
        del rows[earlier]
    elif condition == "warmup":
        period = 20
    elif condition == "zero":
        for row in rows.values():
            row.update(open=100, high=100, low=100, close=100)
    settings = runner.Entry3Settings(enabled=True, ema_period=2, atr_sma_period=period)
    rows[str(today)] = {"open": 90, "high": 200, "low": 50, "close": 70}
    stats, _, _ = runner._daily_context(rows, today, (), 0.01, entry3=settings)
    ratio = stats[str(today)].get("entry3_atr_close_ratio")
    assert (ratio is not None) is qualifies
    if qualifies:
        assert ratio < 1
    rows[str(today)]["close"] = 195
    changed, _, _ = runner._daily_context(rows, today, (), 0.01, entry3=settings)
    assert changed[str(today)] == stats[str(today)]


def entry4_daily_rows(prior):
    rows, history = entry3_daily_rows(prior)
    for session, close in zip(history, [100] * (len(history) - 4) + [104, 103, 102.8, 104], strict=True):
        rows[str(session.date)]["close"] = close
    return rows, history


@pytest.mark.parametrize(("condition", "qualifies"), [
    ("above_before_flip", True), ("equal", False), ("slow_above", False),
    ("already_green", False), ("slow_warmup", False), ("gap", False), ("invalid", False),
])
def test_entry4_daily_qualification(runner, condition, qualifies):
    prior, today = date(2025, 11, 28), date(2025, 12, 1)
    rows, history = entry4_daily_rows(prior)
    slow_period = 3
    if condition == "equal":
        slow_period = 2
    elif condition == "slow_above":
        for session in history[:-4]:
            rows[str(session.date)]["close"] = 105
        rows[str(prior)]["close"] = 103.3
    elif condition == "already_green":
        for session, close in zip(history[-4:], [104, 105, 106, 107], strict=True):
            rows[str(session.date)]["close"] = close
    elif condition == "slow_warmup":
        slow_period = 50
    elif condition == "gap":
        del rows[str(history[-2].date)]
    elif condition == "invalid":
        rows[str(history[-2].date)]["close"] = 0
    rows[str(today)] = {"open": 100, "high": 110, "low": 90, "close": 109}
    entry3 = runner.Entry3Settings(enabled=True, ema_period=4, atr_sma_period=2)
    entry4 = runner.Entry4Settings(enabled=True, fast_ema_period=2, slow_ema_period=slow_period)
    baseline, _, _ = runner._daily_context(rows, today, (), 0.01, entry3=entry3)
    stats, _, _ = runner._daily_context(rows, today, (), 0.01, entry3=entry3, entry4=entry4)
    facts = stats[str(today)]
    assert ("entry4_signal_time" in facts) is qualifies
    if qualifies:
        assert facts["entry4_fast_ema"] == pytest.approx(103.60987654320988)
        assert facts["entry4_slow_ema"] == pytest.approx(103.325)
    assert {key: value for key, value in facts.items() if not key.startswith("entry4_")} == baseline[str(today)]
    rows[str(today)]["close"] = 91
    changed, _, _ = runner._daily_context(rows, today, (), 0.01, entry3=entry3, entry4=entry4)
    assert changed[str(today)] == facts


@pytest.mark.parametrize("period", [1, 3, 20, 50])
def test_exact_daily_ema_matches_fraction_recurrence(runner, period):
    from fractions import Fraction

    ema = runner._ExactDailyEMA(period)
    prices = [Fraction(price) for price in ("10", "9.95", "10.03", "9.96", "9.97", "9.97001", "10.00")] * 12
    for closes in (prices, prices[::-1]):
        ema.reset()
        expected = direction = None
        for index, close in enumerate(closes):
            turned_green = False
            if index + 1 == period:
                expected = sum(closes[:period]) / period
            elif expected is not None:
                updated = expected + (close - expected) * Fraction(2, period + 1)
                turned_green = direction == "down" and updated > expected
                if updated != expected:
                    direction = "up" if updated > expected else "down"
                expected = updated
            assert ema.update(close) is turned_green
            assert ema.value == expected


def test_entry4_treats_equal_emas_with_different_periods_as_equal(runner):
    today = date(2025, 12, 1)
    history = sessions(date(2025, 11, 17), date(2025, 11, 28))[-4:]
    rows = {str(session.date): {"open": 10, "high": 11, "low": 9, "close": close}
            for session, close in zip(history, (9.95, 10.03, 9.96, 10.00), strict=True)}
    settings = runner.Entry4Settings(enabled=True, fast_ema_period=2, slow_ema_period=3)
    stats, _, _ = runner._daily_context(rows, today, (), 0.01, entry4=settings)
    assert "entry4_signal_time" not in stats[str(today)]  # Both EMAs equal 9.99 after the fast EMA turns up.


@pytest.mark.parametrize("bad", ["enabled=0", "fast_ema_period=0", "slow_ema_period=true", "slow_ema_period=1.5",
                                 "next_day_entry=1", "entry_atr_buffer=-0.01", "entry_atr_buffer=inf", 'start_time="14:32"'])
def test_entry4_invalid_settings(runner, replay_files, bad):
    _, _, config = replay_files
    config.write_text(config.read_text() + f"[entry4]\n{bad}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="entry4|five-minute"):
        runner.load_settings(config)


@pytest.mark.parametrize("entry3_enabled", [False, True])
@pytest.mark.parametrize("override_order_settings", [False, True])
def test_entry4_configuration_and_replay(runner, replay_files, entry3_enabled, override_order_settings):
    store, daily, config = replay_files
    friday, monday = sessions(date(2025, 11, 28), date(2025, 12, 1))
    rows, _ = entry4_daily_rows(friday.date)
    rows[str(monday.date)] = {"time": str(monday.date), "open": 104, "high": 110, "low": 90, "close": 102, "lower": 99}
    daily.write_text(json.dumps({**DAILY_ID, "bars": list(rows.values())}), encoding="utf-8")
    original = runner.load_settings(config)
    assert original.entry4 == runner.Entry4Settings()
    overrides = 'start_time="14:35"\nentry_atr_buffer=0\nnext_day_entry=true\n' if override_order_settings else ""
    config.write_text(config.read_text() + f"[entry3]\nenabled={str(entry3_enabled).lower()}\n"
                      'start_time="14:30"\nnext_day_entry=false\n'
                      "[entry4]\nenabled=true\nfast_ema_period=2\nslow_ema_period=3\n" + overrides, encoding="utf-8")
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=103,high=104,close=100 WHERE time=?", (monday.open_utc + 300 * 60,))
        db.execute("UPDATE bars SET open=103,high=104,close=100 WHERE time=?", (monday.open_utc + 300 * 61,))
        db.execute("UPDATE metadata SET value=? WHERE key='verified_contiguous_start'", (str(monday.date),))
    settings = replace(runner.load_settings(config), exit4=True, exit5=True)
    data = runner.run(settings, monday.date, monday.date)
    cases = {case["id"]: case for case in data["scenarios"] if case["exit_mode"] == "trailing_stop"}
    entries = [1] + ([3] if entry3_enabled else []) + [4]
    assert list(cases) == ["trailing_stop"]
    assert cases["trailing_stop"]["entry_numbers"] == entries
    entry4 = entry_activity(data, 4)
    events = entry4["events"]
    assert [event["action"] for event in events[:3]] == ["signal", "submitted", "activated"]
    if override_order_settings:
        assert len(events) == 3
        assert (events[1]["time"], events[1]["trigger"]) == (monday.open_utc + 300 * 62, 110)
        tuesday, = sessions(date(2025, 12, 2), date(2025, 12, 2))
        assert entry4["pending_entry"]["expiry_time"] == tuesday.open_utc + 300
        assert (data["settings"]["entry4"]["start_time"], data["settings"]["entry4"]["entry_atr_buffer"],
                data["settings"]["entry4"]["next_day_entry"]) == ("14:35", 0, True)
    else:
        assert len(events) == 4
        assert events[1]["time"] == monday.open_utc + 300 * 61
        assert events[-1]["action"] == "expired" and events[-1]["time"] == monday.close_utc
    assert events[0]["prior_fast_ema"] > events[0]["prior_slow_ema"]
    retained, = data["coverage"]["retained_inputs"]
    assert "entry4_prior_open_check" in retained["roles"]
    assert data["coverage"]["fingerprinted_bars"] == 42 + 78
    assert runner.output_path(None, settings, data["coverage"]).name.startswith(
        "SPY_5m_" + "_".join(f"entry{number}" for number in entries) + "_",
    )


@pytest.mark.parametrize("entry_number", [3, 4])
def test_entry_rid_limit_uses_completed_signal_candle(runner, replay_files, entry_number):
    store, daily, config = replay_files
    friday, monday = sessions(date(2025, 11, 28), date(2025, 12, 1))
    make_rows = entry3_daily_rows if entry_number == 3 else entry4_daily_rows
    rows, _ = make_rows(friday.date)
    rows[str(monday.date)] = {"time": str(monday.date), "open": 104, "high": 110, "low": 90,
                             "close": 110, "volume": 100, "lower": 100}
    original_config = config.read_text()
    entry_config = ("[entry3]\nenabled=true\nema_period=2\natr_sma_period=2\n" if entry_number == 3
                    else "[entry4]\nenabled=true\nfast_ema_period=2\nslow_ema_period=3\n")
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET close=103 WHERE time=?", (monday.open_utc,))
        db.execute("UPDATE bars SET high=112 WHERE time=?", (monday.open_utc + 1200,))

    def replay(limit=None):
        override = "" if limit is None else f"max_days_in_rid_range={limit}\n"
        config.write_text(original_config + entry_config + override, encoding="utf-8")
        daily.write_text(json.dumps({**DAILY_ID, "bars": list(rows.values())}), encoding="utf-8")
        settings = replace(runner.load_settings(config), exit4=True, exit5=True)
        data = runner.run(settings, monday.date, monday.date)
        scenario = entry_activity(data, entry_number)
        return data, scenario

    baseline, qualified = replay()
    readings = {bar["time"]: bar["rid_days"] for bar in baseline["daily_chart"]["bars"]}
    assert (readings[str(friday.date)], readings[str(monday.date)]) == (23, 0)
    assert [event["action"] for event in qualified["events"]][:2] == ["signal", "submitted"]
    _, blocked = replay(22)
    assert blocked["events"] == []
    assert replay(23)[1]["events"] == qualified["events"]
    assert replay(24)[1]["events"] == qualified["events"]
    del rows[str(friday.date)]["volume"]
    assert replay(0)[1]["events"] == qualified["events"]


@pytest.mark.parametrize("entry", [f"entry{number}" for number in range(1, 6)])
@pytest.mark.parametrize("invalid", ["-1", "1.5", "true", '"1"'])
def test_entry_rid_limit_rejects_invalid_values(runner, replay_files, entry, invalid):
    _, _, config = replay_files
    config.write_text(config.read_text() + f"[{entry}]\nmax_days_in_rid_range={invalid}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=rf"{entry}\.max_days_in_rid_range"):
        runner.load_settings(config)


@pytest.mark.parametrize("index", range(5))
def test_entry_rid_limits_have_independent_defaults(runner, replay_files, index):
    _, _, config = replay_files
    names = ("entry", "entry2", "entry3", "entry4", "entry5")

    def limits():
        settings = runner.load_settings(config)
        return [getattr(settings, name).max_days_in_rid_range for name in names]

    assert limits() == [24] * 5
    config.write_text(config.read_text() + f"[entry{index + 1}]\nmax_days_in_rid_range=0\n", encoding="utf-8")
    expected = [24] * 5
    expected[index] = 0
    assert limits() == expected


@pytest.mark.parametrize("mode", ["managed", "legacy", "entry2"])
def test_intraday_rid_limit_uses_previous_nyse_session(runner, replay_files, mode):
    store, daily, config = replay_files
    wednesday, friday, monday = sessions(date(2025, 11, 26), date(2025, 12, 1))
    if mode == "entry2":
        seed_entry2_daily_volume(daily, friday.date)
        with store._connection(write=True) as db:
            db.execute("UPDATE bars SET high=106,close=104,volume=100 WHERE time=?", (friday.open_utc + 3600,))
            db.execute("UPDATE bars SET high=110,close=110 WHERE time=?", (friday.close_utc - 300,))
            db.execute("UPDATE bars SET open=104,high=105,low=102,close=103 WHERE time=?", (monday.open_utc,))
    snapshot = json.loads(daily.read_bytes())
    for row in snapshot["bars"]:
        if row["time"] >= str(wednesday.date):
            row.setdefault("volume", 100)
        if row["time"] in (str(wednesday.date), str(monday.date)):
            row["close"] = row["high"]
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    original = config.read_text()
    number = 2 if mode == "entry2" else 1

    def replay(limit):
        enabled = "enabled=true\n" if number == 2 else ""
        config.write_text(original + f"[entry{number}]\n{enabled}max_days_in_rid_range={limit}\n", encoding="utf-8")
        settings = replace(runner.load_settings(config), trailing_stop=mode != "legacy")
        data = runner.run(settings, monday.date, monday.date)
        scenario = data["scenarios"][0] if mode == "legacy" else combined_case(data)
        submitted = any(event["action"] == "submitted" and event["entry_number"] == number
                        for event in scenario["events"])
        return data, submitted

    data, submitted = replay(1)
    readings = {bar["time"]: bar["rid_days"] for bar in data["daily_chart"]["bars"]}
    assert (readings[str(friday.date)], readings[str(monday.date)]) == (1, 0)
    assert submitted
    assert not replay(0)[1]
    if number == 1:
        tuesday = next(row for row in snapshot["bars"] if row["time"] == "2025-11-25")
        tuesday["volume"] = 100
        next(row for row in snapshot["bars"] if row["time"] == str(wednesday.date))["close"] = 102
        next(row for row in snapshot["bars"] if row["time"] == str(friday.date)).pop("volume")
        daily.write_text(json.dumps(snapshot), encoding="utf-8")
        data, submitted = replay(0)
        readings = {bar["time"]: bar["rid_days"] for bar in data["daily_chart"]["bars"]}
        assert readings[str(wednesday.date)] == 1 and str(friday.date) not in readings
        assert submitted


def test_entry5_rid_limit_uses_signal_close_and_does_not_recheck_fill(runner, entry5_replay_files):
    store, daily, config = entry5_replay_files
    signal, first_eligible, fill = sessions(date(2025, 11, 24), date(2025, 11, 26))
    snapshot = json.loads(daily.read_bytes())
    next(row for row in snapshot["bars"] if row["time"] == "2025-11-21").update(close=105, high=110)
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET high=120 WHERE time=?", (fill.open_utc + 1200,))
    original = config.read_text()

    def replay(limit):
        config.write_text(original + f"max_days_in_rid_range={limit}\n", encoding="utf-8")
        return runner.run(runner.load_settings(config), signal.date, fill.date)

    data = replay(1)
    readings = {bar["time"]: bar["rid_days"] for bar in data["daily_chart"]["bars"]}
    assert [readings[day] for day in ("2025-11-21", str(signal.date), str(first_eligible.date))] == [0, 1, 2]
    assert [(event["action"], event["time"]) for event in entry_activity(data, 5)["events"]][:4] == [
        ("signal", signal.close_utc), ("submitted", signal.close_utc),
        ("activated", first_eligible.open_utc), ("filled", fill.open_utc + 1200),
    ]
    assert not entry_activity(replay(0), 5)["events"]


def test_entry3_prior_at_publication_boundary(runner, replay_files):
    store, daily, config = replay_files
    friday, monday = sessions(date(2025, 11, 28), date(2025, 12, 1))
    rows, _ = entry3_daily_rows(friday.date)
    today = {"time": str(monday.date), "open": 104, "high": 110, "low": 90, "close": 102, "lower": 101.50}
    rows[str(monday.date)] = today
    for row in rows.values():
        row["volume"] = 100

    def write_daily():
        daily.write_text(json.dumps({**DAILY_ID, "bars": list(rows.values())}), encoding="utf-8")

    write_daily()
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET close=103 WHERE time=?", (monday.open_utc,))
        db.execute("UPDATE bars SET high=112 WHERE time=?", (monday.open_utc + 1200,))
    config.write_text(config.read_text() + "[entry3]\nenabled=true\nema_period=2\natr_sma_period=2\n", encoding="utf-8")
    settings = replace(runner.load_settings(config), exit4=True, exit5=True)

    def entry3_case(data):
        return entry_activity(data, 3)

    complete = runner.run(settings, monday.date, monday.date)
    trade, = entry3_case(complete)["trades"]
    assert (trade["entry_number"], trade["initial_stop"], trade["prior_daily"]["date"]) == (3, 101, str(friday.date))
    readings = {bar["time"]: bar["rid_days"] for bar in complete["daily_chart"]["bars"]}
    assert trade["daily_rid_days"] == readings[str(friday.date)]
    assert trade["entry_trigger"] > rows[str(friday.date)]["high"] == 110
    assert entry3_case(complete)["events"][0]["time"] == monday.open_utc + 300

    today.update(open=112, high=115)
    write_daily()
    mismatch_today = entry3_case(runner.run(settings, monday.date, monday.date))
    assert mismatch_today["skips"] == {"daily_lower_unavailable": 1}
    assert [event["action"] for event in mismatch_today["events"]] == ["signal", "rejected"]
    today.update(open=104, high=110)
    write_daily()

    with store._connection(write=True) as db:
        db.execute("UPDATE metadata SET value=? WHERE key='verified_contiguous_start'", (str(monday.date),))
    boundary = runner.run(settings, monday.date, monday.date)
    assert entry3_case(boundary)["events"][0] == entry3_case(complete)["events"][0]
    assert entry3_case(boundary)["skips"] == {"atr_unavailable": 1}
    retained, = boundary["coverage"]["retained_inputs"]
    assert "entry3_prior_open_check" in retained["roles"]
    assert retained["date"] == str(friday.date)
    assert boundary["coverage"]["fingerprinted_bars"] == 42 + 78
    assert [session["date"] for session in boundary["chart_context"] if session["date"] < str(monday.date)] == [
        "2025-11-26", str(friday.date),
    ]

    rows[str(friday.date)].update(open=95, upper=101)
    write_daily()
    mismatch = runner.run(settings, monday.date, monday.date)
    assert entry3_case(mismatch)["skips"] == {"entry3_prior_unqualified": 1}
    with store._connection(write=True) as db:
        db.execute("DELETE FROM bars WHERE date=?", (str(friday.date),))
    unavailable = runner.run(settings, monday.date, monday.date)
    assert entry3_case(unavailable)["skips"] == {"atr_unavailable": 1}
    assert unavailable["fingerprints"]["intraday_sha256"] != boundary["fingerprints"]["intraday_sha256"]


def seed_entry2_daily_volume(path, prior, volume=101, *, baseline=100):
    snapshot = json.loads(path.read_bytes())
    rows = {row["time"]: row for row in snapshot["bars"]}
    for session in sessions(prior - timedelta(days=40), prior)[-20:]:
        day = str(session.date)
        row = rows.setdefault(day, {"time": day, "open": 100, "high": 110, "low": 90, "close": 102})
        row["volume"] = volume if session.date == prior else baseline
    for day, row in rows.items():
        if day > str(prior):
            row["volume"] = 10
    snapshot["bars"] = sorted(rows.values(), key=lambda row: row["time"])
    path.write_text(json.dumps(snapshot), encoding="utf-8")


def test_runner_entry2_prior_at_publication_boundary(runner, replay_files):
    store, daily, config = replay_files
    wednesday, friday, monday = sessions(date(2025, 11, 26), date(2025, 12, 1))
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET high=106,close=104,volume=100 WHERE time=?", (friday.open_utc + 3600,))
        db.execute("UPDATE bars SET high=110,close=110 WHERE time=?", (friday.close_utc - 300,))
        db.execute("UPDATE bars SET open=104,high=105,low=102,close=103 WHERE time=?", (monday.open_utc,))
    config.write_text(config.read_text() + "[entry2]\nenabled=true\n", encoding="utf-8")
    settings = replace(runner.load_settings(config), trailing_stop=True)

    def entry2_case(data):
        return entry_activity(data, 2)

    seed_entry2_daily_volume(daily, friday.date, 100)
    assert not entry2_case(runner.run(settings, monday.date, monday.date))["events"]
    seed_entry2_daily_volume(daily, friday.date)
    complete = runner.run(settings, monday.date, monday.date)
    with store._connection(write=True) as db:
        db.execute("UPDATE metadata SET value=? WHERE key='verified_contiguous_start'", (str(monday.date),))
    boundary = runner.run(settings, monday.date, monday.date)
    assert entry2_case(complete)["events"][0] == entry2_case(boundary)["events"][0]
    pending = entry2_case(complete)["pending_entry"]
    assert pending["entry_number"] == 2
    assert pending["trigger"] == 110.0
    assert entry2_case(boundary)["skips"]["atr_unavailable"] == 1
    signal = entry2_case(boundary)["events"][0]
    assert (signal["prior_signal_time"], signal["prior_upper"]) == (friday.open_utc + 3600, 101)
    roles = {row["date"]: row["roles"] for row in boundary["coverage"]["retained_inputs"]}
    assert "entry2_prior_volume_seed" in roles[str(wednesday.date)]
    assert "entry2_prior_qualification" in roles[str(friday.date)]
    assert boundary["coverage"]["fingerprinted_bars"] == 78 + 42 + 78

    mismatched = json.loads(daily.read_bytes())
    next(row for row in mismatched["bars"] if row["time"] == str(friday.date))["open"] = 130
    daily.write_text(json.dumps(mismatched), encoding="utf-8")
    assert entry2_case(runner.run(settings, monday.date, monday.date))["pending_entry"] is None
    next(row for row in mismatched["bars"] if row["time"] == str(friday.date))["open"] = 100
    daily.write_text(json.dumps(mismatched), encoding="utf-8")
    with store._connection(write=True) as db:
        db.execute("DELETE FROM bars WHERE date=?", (str(friday.date),))
    case = entry2_case(runner.run(settings, monday.date, monday.date))
    assert case["pending_entry"] is None
    assert case["skips"]["entry2_prior_unqualified"] == 1


@pytest.mark.parametrize(("volume", "qualifies"), [(1000000.02, False), (1000000.0200000001, True)])
def test_runner_entry2_compares_fractional_daily_volume_exactly(runner, replay_files, volume, qualifies):
    store, daily, config = replay_files
    friday, monday = sessions(date(2025, 11, 28), date(2025, 12, 1))
    seed_entry2_daily_volume(daily, friday.date, volume, baseline=1000000.02)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET high=106,close=104,volume=100 WHERE time=?", (friday.open_utc + 3600,))
        db.execute("UPDATE bars SET high=105,close=104 WHERE time=?", (friday.close_utc - 300,))
        db.execute("UPDATE bars SET open=104,high=105,low=102,close=103 WHERE time=?", (monday.open_utc,))
    config.write_text(config.read_text() + "[entry2]\nenabled=true\n", encoding="utf-8")
    settings = replace(runner.load_settings(config), trailing_stop=True)
    case = entry_activity(runner.run(settings, monday.date, monday.date), 2)
    assert (case["pending_entry"] is not None) == qualifies


def test_entry2_legacy_stop_buffer_warns_and_is_ignored(runner, replay_files):
    _, _, config = replay_files
    config.write_text(config.read_text() + "[entry2]\nenabled=true\nstop_atr_buffer=0.4\n", encoding="utf-8")
    with pytest.warns(UserWarning, match="entry2.stop_atr_buffer is ignored"):
        settings = runner.load_settings(config)
    assert "stop_atr_buffer" not in runner._wire(settings)["entry2"]


def test_runner_entry2_excludes_fractional_volume_at_exact_threshold(runner, replay_files):
    store, daily, config = replay_files
    friday, monday = sessions(date(2025, 11, 28), date(2025, 12, 1))
    seed_entry2_daily_volume(daily, friday.date)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET volume=1 WHERE date=?", (str(friday.date),))
        db.execute("UPDATE bars SET volume=64.32 WHERE time=?", (friday.open_utc + 19 * 300,))
        db.execute("UPDATE bars SET open=100,high=103,close=102,volume=27.44 WHERE time=?",
                   (friday.open_utc + 20 * 300,))
        db.execute("UPDATE bars SET high=105,close=104 WHERE time=?", (friday.close_utc - 300,))
        db.execute("UPDATE bars SET open=104,high=105,low=102,close=103 WHERE time=?", (monday.open_utc,))
    config.write_text(config.read_text() + "[entry2]\nenabled=true\n", encoding="utf-8")
    settings = replace(runner.load_settings(config), trailing_stop=True)
    payload = runner.run(settings, friday.date, monday.date)
    case = entry_activity(payload, 2)
    assert not case["events"]
    assert payload["months"]["2025-11"][0]["bars"][20]["volume_sma_20"] == 5.488


def test_legacy_order_lifetime_loads_with_notice(runner, replay_files):
    _, _, config = replay_files
    with config.open("a", encoding="utf-8") as stream:
        stream.write("[entry1]\nentry_order_valid_minutes=120\n")
    with pytest.warns(UserWarning, match="09:35 ET next session"):
        runner.load_settings(config)


@pytest.mark.parametrize("outcome", ["filled", "expired", "rejected"])
def test_runner_tracks_overnight_order_across_month_and_cutoff(runner, replay_files, outcome):
    store, daily, config = replay_files
    snapshot = json.loads(daily.read_bytes())
    for row in snapshot["bars"]:
        row["volume"] = 100
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    friday, monday = map(date.fromisoformat, ("2025-11-28", "2025-12-01"))
    friday_session, monday_session = sessions(friday, monday)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=102,high=104,close=103 WHERE time=?", (friday_session.open_utc + 1200,))
        opening, high = {"filled": (105, 106), "expired": (104, 104), "rejected": (800, 801)}[outcome]
        db.execute("UPDATE bars SET open=?,high=?,close=? WHERE time=?", (opening, high, opening, monday_session.open_utc))
        db.execute("UPDATE bars SET high=107 WHERE time=?", (monday_session.open_utc + 300,))
    cfg = runner.load_settings(config)
    short = runner.run(cfg, friday, friday)["scenarios"][0]
    assert short["pending_entry"]["expiry_time"] == monday_session.open_utc + 300
    assert short["pending_entry"]["mark_time"] == friday_session.close_utc - 300
    assert not any(event["action"] in {"filled", "expired"} for event in short["events"])
    report = runner.run(cfg, friday, monday)
    full = report["scenarios"]
    for case in full:
        submitted = next(event for event in case["events"] if event["action"] == "submitted")
        order_events = [event for event in case["events"] if event.get("order_id") == submitted["order_id"]]
        terminal = order_events[-1]
        assert terminal["action"] == outcome
        assert terminal["trigger"] == submitted["trigger"]
        assert terminal["time"] == monday_session.open_utc + (300 if outcome == "expired" else 0)
    if outcome == "filled":
        assert full[0]["trades"][0]["date"] == str(monday)
        assert full[0]["trades"][0]["holding_days"] == 1
        assert full[0]["trades"][0]["initial_stop"] == 98
        trade = full[0]["trades"][0]
        readings = {bar["time"]: bar["rid_days"] for bar in report["daily_chart"]["bars"]}
        reference = trade["prior_daily"]["date"]
        assert reference == "2025-11-26"
        assert trade["daily_rid_days"] == readings[reference] == 1
        assert readings[trade["date"]] == 3
        next(row for row in snapshot["bars"] if row["time"] == reference).pop("volume")
        daily.write_text(json.dumps(snapshot), encoding="utf-8")
        without_reference = runner.run(cfg, friday, monday)["scenarios"][0]["trades"][0]
        assert without_reference["daily_rid_days"] is None


def test_overlap_keeps_atr_and_ignores_current_daily_high_low_close(runner, replay_files):
    store, daily, config = replay_files
    cfg = runner.load_settings(config)
    november26, november28 = date(2025, 11, 26), date(2025, 11, 28)
    one = runner.run(cfg, november26, november28)
    two = runner.run(cfg, november28, november28)
    first, = two["scenarios"][0]["trades"]
    overlapping = [trade for trade in one["scenarios"][0]["trades"] if trade["date"] == "2025-11-28"][0]
    assert first["entry_trigger"] == overlapping["entry_trigger"]
    assert first["initial_stop"] == overlapping["initial_stop"]
    assert set(one["months"]) == {"2025-11", "2025-12"}  # December contains only a permitted exit tail.
    assert all(trade["date"] >= "2025-11-26" for trade in one["scenarios"][0]["trades"])
    payload = json.loads(daily.read_bytes())
    row = payload["bars"][2]
    row.update(high=500, low=1, close=400)
    daily.write_text(json.dumps(payload), encoding="utf-8")
    assert runner.run(cfg, november28, november28)["scenarios"][0]["trades"] == [first]
    row.update(open=90)
    daily.write_text(json.dumps(payload), encoding="utf-8")
    mismatch = runner.run(cfg, november28, november28)["scenarios"][0]
    assert mismatch["trades"] == [] and mismatch["skips"]["opening_price_mismatch"] == 1
    row.update(open=100, upper=None)
    daily.write_text(json.dumps(payload), encoding="utf-8")
    missing = runner.run(cfg, november28, november28)["scenarios"][0]
    assert missing["trades"] == [] and missing["skips"]["daily_upper_unavailable"] == 1
    with pytest.raises(ValueError, match="published"):
        runner.run(cfg, date(2025, 11, 24), november28)


def test_runner_uses_plotted_daily_lower_or_skips(runner, replay_files):
    _, daily, config = replay_files
    day = date(2025, 11, 28)
    settings = runner.load_settings(config)
    payload = json.loads(daily.read_bytes())
    row = next(row for row in payload["bars"] if row["time"] == day.isoformat())
    row["lower"] = 98.009
    daily.write_text(json.dumps(payload), encoding="utf-8")
    data = runner.run(settings, day, day)
    assert data["months"]["2025-11"][0]["lower"] == 98.009
    assert all(case["trades"][0]["initial_stop"] == 98.0 for case in data["scenarios"])

    for lower in (None, 101):
        row["lower"] = lower
        daily.write_text(json.dumps(payload), encoding="utf-8")
        data = runner.run(settings, day, day)
        assert all(not case["trades"] and case["skips"]["daily_lower_unavailable"] == 1
                   for case in data["scenarios"])


def test_legacy_stop_atr_buffer_warns_and_is_ignored(runner, replay_files):
    _, _, config = replay_files
    with config.open("a", encoding="utf-8") as stream:
        stream.write("[entry1]\nstop_atr_buffer = 0.25\n")
    with pytest.warns(UserWarning, match="stop_atr_buffer.*ignored"):
        settings = runner.load_settings(config)
    assert not hasattr(settings.entry, "stop_atr_buffer")


def test_trade_daily_stats_use_previous_nyse_session_and_reset_at_gaps(runner, replay_files):
    _, daily, config = replay_files
    friday = date(2025, 11, 28)
    history = runner.sessions(friday - timedelta(days=42), friday - timedelta(days=1))[-24:]
    rows = [dict(time=session.date.isoformat(), open=100, high=110, low=90, close=102, volume=100,
                 ema_direction="down", upper=101, lower=98) for session in history]
    rows[-1].update(volume=200)
    rows.append(dict(rows[-1], time=friday.isoformat(), close=109, ema_direction="up", volume=99999))

    def previous_stats():
        daily.write_text(json.dumps({**DAILY_ID, "bars": rows}), encoding="utf-8")
        data = runner.run(runner.load_settings(config), friday, friday)
        return data["scenarios"][0]["trades"][0]["prior_daily"]

    rows[-7]["ema_direction"] = "up"
    assert previous_stats() == {"date": "2025-11-26", "ema20_streak": -5,
                                "volume_sma20_ratio": pytest.approx(200 / 105),
                                "body_atr20_ratio": 0.1, "atr20_close_pct": pytest.approx(100 * 20 / 102)}
    rows[-2]["ema_direction"] = "up"
    assert previous_stats()["ema20_streak"] == 1
    del rows[-2]
    assert previous_stats() is None


@pytest.mark.parametrize("kind", [
    "existing", "config alias", "input", "extension", "file ancestor",
    pytest.param("reserved", marks=pytest.mark.skipif(os.name != "nt", reason="Windows path rules")),
    pytest.param("wildcard", marks=pytest.mark.skipif(os.name != "nt", reason="Windows path rules")),
])
def test_cli_rejects_invalid_output_before_running(runner, replay_files, monkeypatch, capsys, kind):
    store, _, config = replay_files
    output = config.with_name("report.html")
    if kind == "existing":
        output.write_text("keep me", encoding="utf-8")
    elif kind == "config alias":
        os.link(config, output)
    elif kind == "input":
        output = store.path
    elif kind == "extension":
        output = output.with_suffix(".txt")
    elif kind == "file ancestor":
        output = config / "report.html"
    else:
        output = output.with_name("NUL.html" if kind == "reserved" else "bad*.html")
    protected = config if kind == "file ancestor" else output if kind in {"existing", "config alias", "input"} else None
    original = protected.read_bytes() if protected is not None else None
    monkeypatch.setattr(runner, "run", lambda *args: pytest.fail("invalid path reached replay"))
    assert runner.main(["--config", str(config), "--output", str(output)]) == 1
    assert {"existing": "already exists", "config alias": "settings file",
            "input": "input cache", "extension": ".html file", "file ancestor": "not a directory",
            "reserved": "reserved or invalid Windows name", "wildcard": "reserved or invalid Windows name",
            }[kind] in capsys.readouterr().err
    if protected is not None:
        assert protected.read_bytes() == original


def test_cli_default_output_and_toml_times(runner, replay_files, monkeypatch, capsys):
    _, _, config = replay_files
    monkeypatch.chdir(config.parent)
    with config.open("a", encoding="utf-8") as stream:
        stream.write('[entry1]\nentry1_start_time="09:35"\nentry1_end_time="09:45"\n'
                     '[chart]\nhigh_atr_multiplier=0.75\n')
    args = ["--config", str(config), "--start", "2025-11-28", "--end", "2025-11-28"]
    for flag in ("--entry1-start-time", "--entry1-end-time"):
        with pytest.raises(SystemExit) as failure:
            runner.main([*args, flag, "09:40"])
        assert failure.value.code == 2
    output = Path("output/SPY_5m_entry1_2025-11-28_2025-11-28.html")
    output.parent.mkdir()
    output.write_text("previous report", encoding="utf-8")
    assert runner.main(args) == 0
    payload = json.loads(output.read_text(encoding="utf-8")
                         .split('id="report-data" type="application/json">', 1)[1].split("</script>", 1)[0])
    entry = payload["settings"]["entry"]
    assert (entry["entry1_start_time"], entry["entry1_end_time"]) == ("09:35", "09:45")
    assert payload["settings"]["chart"]["high_atr_multiplier"] == 0.75
    assert "1 trades" in capsys.readouterr().out


def test_default_output_preserves_existing_report_if_replacement_fails(
    runner, replay_files, monkeypatch, capsys,
):
    _, _, config = replay_files
    monkeypatch.chdir(config.parent)
    output = Path("output/SPY_5m_entry1_2025-11-28_2025-11-28.html")
    output.parent.mkdir()
    output.write_text("previous report", encoding="utf-8")

    def fail_replace(source, target):
        assert target == output.resolve()
        assert source.parent == target.parent
        raise PermissionError("replacement unavailable")

    monkeypatch.setattr(Path, "replace", fail_replace)
    assert runner.main(["--config", str(config), "--start", "2025-11-28", "--end", "2025-11-28"]) == 1
    assert "replacement unavailable" in capsys.readouterr().err
    assert output.read_text(encoding="utf-8") == "previous report"
    assert list(output.parent.iterdir()) == [output]


@pytest.mark.parametrize("value", ["09:30:00", "09:32:00", "09:30:01"])
def test_native_toml_time_uses_same_grid_validation(runner, replay_files, value):
    _, _, config = replay_files
    with config.open("a", encoding="utf-8") as stream:
        stream.write(f"[entry1]\nentry1_start_time={value}\n")
    if value == "09:30:00":
        assert runner.load_settings(config).entry.entry1_start_time == time(9, 30)
    else:
        with pytest.raises(ValueError, match="without seconds or a time-zone offset"):
            runner.load_settings(config)


def test_reversed_publication_is_reported_as_invalid(runner, replay_files):
    store, _, config = replay_files
    with store._connection(write=True) as db:
        db.execute("UPDATE metadata SET value='2025-12-02' WHERE key='verified_contiguous_start'")
    with pytest.raises(ValueError, match="Invalid published five-minute coverage bounds"):
        runner.run(runner.load_settings(config))


def test_missing_unpublished_tail_is_not_reported_as_damage(runner, replay_files):
    _, _, config = replay_files
    end = date(2025, 12, 1)
    data = runner.run(runner.load_settings(config), end, end)
    assert data["coverage"]["next_open_tail_unavailable"] == "No verified session in cache after 2025-12-01."


def test_partial_unpublished_tail_is_reported_as_damage(runner, replay_files):
    store, _, config = replay_files
    with store._connection(write=True) as db:
        db.execute("UPDATE metadata SET value='2025-11-28' WHERE key='target'")
        db.execute("DELETE FROM bars WHERE date='2025-12-01'")
    friday = date(2025, 11, 28)
    data = runner.run(runner.load_settings(config), friday, friday)
    assert "Incomplete" in data["coverage"]["next_open_tail_unavailable"]


def test_empty_next_session_lookup_preserves_same_day_run(runner, replay_files, monkeypatch):
    _, _, config = replay_files
    real_sessions = runner.sessions
    end = date(2025, 12, 1)
    monkeypatch.setattr(runner, "sessions", lambda first, last: [] if first > end else real_sessions(first, last))
    data = runner.run(runner.load_settings(config), end, end)
    assert data["scenarios"][0]["stats"]["trades"] == 1
    assert data["coverage"]["next_open_tail_unavailable"] == "No next NYSE session found in the exchange calendar lookup."


@pytest.mark.parametrize(("pnls", "expected"), [
    ([30, -10, 0, -5], 2.0), ([30, 0], "infinite"), ([-10, 0], 0.0), ([0], None), ([], None),
])
def test_profit_factor_uses_realized_net_trade_pnl(runner, pnls, expected):
    case = {"equity": [], "trades": [
        dict(pnl=pnl, ambiguous=False, commission=1, slippage=0.5, gap_slippage=0) for pnl in pnls
    ]}
    assert runner._stats(case, 100)["profit_factor"] == expected


def test_exit_modes_compound_independently_and_use_only_verified_next_open(runner, replay_files):
    store, daily, config = replay_files
    settings = runner.load_settings(config)
    result = runner.run(settings, date(2025, 11, 26), date(2025, 11, 28))
    same, overnight = result["scenarios"]
    assert (same["id"], overnight["id"]) == ("same_day_close", "next_session_open")
    assert same["equity"][0]["value"] == overnight["equity"][0]["value"] == 100000
    assert [t["exit_date"] for t in overnight["trades"]] == ["2025-11-28", "2025-12-01"]
    assert [t["date"] for t in overnight["trades"]] == ["2025-11-26", "2025-11-28"]
    assert same["trades"][0]["shares"] == overnight["trades"][0]["shares"]
    assert same["trades"][1]["shares"] != overnight["trades"][1]["shares"]
    assert result["months"]["2025-12"][0]["exit_only"]
    assert result["fingerprints"]["daily_sha256"] == hashlib.sha256(daily.read_bytes()).hexdigest()
    assert len(result["fingerprints"]["intraday_sha256"]) == 64
    boundary = runner.run(settings, date(2025, 12, 1), date(2025, 12, 1))["scenarios"][1]
    assert boundary["trades"] == [] and boundary["skips"]["next_open_unavailable"] == 1
    inputs = (settings.intraday_cache, settings.daily_cache)
    alias = daily.with_name("alias.html")
    os.link(daily, alias)
    for bad in (*inputs, Path(str(inputs[0]) + "-wal"), alias):
        with pytest.raises(ValueError, match="input"):
            runner.output_path(bad, settings, result["coverage"])
    assert runner.output_path(None, settings, result["coverage"]).name == "SPY_5m_entry1_2025-11-26_2025-11-28.html"
    with pytest.raises(ValueError, match="contract_id"):
        runner.run(replace(settings, ticker="QQQ"))


def shared_stop_daily_rows():
    days = sessions(date(2025, 10, 1), date(2025, 12, 3))
    rows = {str(day.date): {"time": str(day.date), "open": 104, "high": 105, "low": 102,
                           "close": 104.5, "ema_direction": "up", "lower": 98, "upper": 104.1}
            for day in days}
    for day in ("2025-11-25", "2025-11-26", "2025-11-28", "2025-12-01"):
        rows[day]["close"] = 103
    rows["2025-11-28"].update(low=101, ema_direction="down")
    rows["2025-12-01"].update(ema_direction="down")
    return rows


def test_daily_stop_candidates_use_completed_trigger_day_and_do_not_repeat(runner, replay_files):
    _, _, config = replay_files
    daily = shared_stop_daily_rows()
    end = date(2025, 12, 3)
    cfg = runner.load_settings(config)
    rules = ((4, runner.DailyStopSettings()), (5, runner.DailyStopSettings(2, 0)))
    _, opening, _ = runner._daily_context(daily, end, rules, cfg.account.tick_size)
    assert opening["2025-11-28"] == opening["2025-12-02"] == ()
    fourth, fifth = opening["2025-12-01"]
    friday = sessions(date(2025, 11, 28), date(2025, 11, 28))[0]
    assert fourth.source == 4 and fourth.trigger_time == friday.close_utc
    assert fourth.price == 100.23
    assert fifth.source == 5 and fifth.price == 101
    extreme = ((4, runner.DailyStopSettings(4, 1e308)),)
    assert runner._daily_context(daily, end, extreme, 0.01)[1]["2025-12-01"] == ()
    daily["2025-12-01"].update(high=900, low=1)
    assert runner._daily_context(daily, end, rules, 0.01)[1]["2025-12-01"] == (fourth, fifth)
    for direction in ("neutral", None):
        daily["2025-11-26"]["ema_direction"] = direction
        assert runner._daily_context(daily, end, rules, 0.01)[1]["2025-12-01"] == (fourth,)
    del daily["2025-11-26"]
    assert runner._daily_context(daily, end, rules, 0.01)[1]["2025-12-01"] == ()


def test_short_runner_mirrors_daily_exit_proposals(runner):
    daily = shared_stop_daily_rows()
    for row in daily.values():
        row["open"], row["close"], row["high"], row["low"] = (
            208 - row["open"], 208 - row["close"], 208 - row["low"], 208 - row["high"],
        )
        row["ema_direction"] = {"up": "down", "down": "up"}[row["ema_direction"]]
    end = date(2025, 12, 3)
    rules = ((4, runner.DailyStopSettings()), (5, runner.DailyStopSettings(2, 0)))
    _, opening, _ = runner._daily_context(daily, end, rules, 0.01, direction="short")
    friday, = sessions(date(2025, 11, 28), date(2025, 11, 28))
    fourth, fifth = opening["2025-12-01"]
    assert (fourth.source, fourth.price, fourth.trigger_time) == (4, 107.77, friday.close_utc)
    assert (fifth.source, fifth.price, fifth.trigger_time) == (5, 107, friday.close_utc)
    assert opening["2025-11-28"] == opening["2025-12-02"] == ()
    only_exit5 = runner._daily_context(daily, end, rules[1:], 0.01, direction="short")[1]
    assert only_exit5["2025-12-01"] == (fifth,)
    extreme = ((4, runner.DailyStopSettings(4, 1e308)),)
    daily["2025-11-28"]["high"] = 1000
    assert runner._daily_context(daily, end, extreme, 0.01, direction="short")[1]["2025-12-01"] == ()
    del daily["2025-11-26"]
    assert runner._daily_context(daily, end, rules, 0.01, direction="short")[1]["2025-12-01"] == ()


def test_short_open_position_mark_has_directional_pnl(runner):
    from decimal import Decimal
    from equity_backtest.replay_5m import OpenPosition

    session, = sessions(date(2025, 11, 26), date(2025, 11, 26))
    opened = session.open_utc
    position = OpenPosition(opened, opened, opened, 100, 105, 200, Decimal(100), 100, 105,
                            Decimal(100), Decimal(100), direction="short")
    assert runner._position_mark(position, session, 98)["unrealized_pnl"] == 399
    assert runner._position_mark(position, session, 103)["unrealized_pnl"] == -601


def test_short_entry2_config(runner, replay_files):
    _, _, path = replay_files
    legacy = path.read_text(encoding="utf-8")
    path.write_text('direction="short"\n' + legacy, encoding="utf-8")
    entry = runner.load_settings(path).short_entry2
    assert (entry.enabled, entry.fast_ema_period, entry.slow_ema_period, entry.rid_days,
            entry.entry_atr_buffer, entry.stop_atr_buffer, entry.valid_sessions) == (False, 20, 50, 5, .25, .25, 3)
    for setting in ("enabled=1", "fast_ema_period=0", "slow_ema_period=20", "rid_days=25", "rid_days=true",
                    "entry_atr_buffer=-1", "stop_atr_buffer=inf", "valid_sessions=0"):
        path.write_text('direction="short"\n' + legacy + "[entry2]\n" + setting, encoding="utf-8")
        with pytest.raises(ValueError, match="entry2"):
            runner.load_settings(path)
    path.write_text('direction="short"\n' + legacy +
                    "[entry2]\nenabled=false\nstart_time='11:00'\nmin_volume_ratio=7\n", encoding="utf-8")
    assert not runner.load_settings(path).short_entry2.enabled
    path.write_text(legacy + "[entry2]\nenabled=true\nmin_volume_ratio=7\n", encoding="utf-8")
    entry = runner.load_settings(path).entry2
    assert entry.enabled and entry.min_volume_ratio == 7


def short_entry2_daily_rows():
    end = date(2025, 11, 26)
    days = [str(session.date) for session in sessions(date(2025, 8, 1), end)]
    rows = {}
    for index, day in enumerate(days[:-7]):
        close = 120 + (len(days) - index) * .3
        rows[day] = {"time": day, "open": close, "high": close + 1, "low": close - 1,
                     "close": close, "volume": 100}
    for day in days[-7:-1]:
        rows[day] = {"time": day, "open": 105, "high": 110, "low": 100, "close": 105, "volume": 100}
    rows[days[-3]]["high"] = 114
    rows[days[-1]] = {"time": days[-1], "open": 105, "high": 109, "low": 98, "close": 99, "volume": 100}
    return rows


def test_short_entry2_daily_signal_uses_completed_rid(runner):
    from equity_backtest.report_data import daily_report_snapshot

    end = date(2025, 11, 26)
    settings = runner.ShortEntry2Settings(enabled=True)

    def signals(rows, setup=settings):
        snapshot = daily_report_snapshot(rows, None, end, end, ema_period=50, atr_sma_period=60)
        return runner._short_entry2_signals(snapshot, end, setup)

    rows = short_entry2_daily_rows()
    signal, = signals(rows).values()
    assert list(signals(rows)) == [str(end)]
    assert (signal.low, signal.highest_high, signal.rid_lower, signal.rid_days) == (98, 114, 100, 5)
    assert signal.fast_ema < signal.slow_ema
    changed = {**rows, str(end): {**rows[str(end)], "close": 98}}
    assert signals(changed)[str(end)].fast_ema == pytest.approx(signal.fast_ema - 2 / 21)
    assert signals(changed)[str(end)].slow_ema == pytest.approx(signal.slow_ema - 2 / 51)
    rows_with_higher_anchor = {**rows, "2025-11-18": {**rows["2025-11-18"], "high": 115}}
    longer = signals(rows_with_higher_anchor, replace(settings, rid_days=4))[str(end)]
    assert (longer.rid_days, longer.highest_high) == (5, 115)
    assert not signals(rows, replace(settings, rid_days=6))
    assert not signals(rows, replace(settings, slow_ema_period=100))
    assert not signals(rows, replace(settings, slow_ema_period=20))
    for changes in ({"close": 100}, {"open": 98.5}):
        assert not signals({**rows, str(end): {**rows[str(end)], **changes}})
    del rows["2025-11-25"]
    assert not signals(rows)


def test_short_entry2_order_counts_nyse_sessions(runner, replay_files):
    store, daily, config = replay_files
    signal, friday, monday, tuesday = sessions(date(2025, 11, 26), date(2025, 12, 2))
    with store._connection(write=True) as db:
        db.execute("DELETE FROM metadata WHERE key='verified_contiguous_start'")
    store.record(tuesday, "complete", tape(day=tuesday.date)[1])
    store.set_target(tuesday.date)
    with store._connection(write=True) as db:
        db.execute("INSERT INTO metadata VALUES ('verified_contiguous_start', '2025-11-25')")
    rows = short_entry2_daily_rows()
    rows[str(signal.date)].update(upper=110, lower=103)
    daily.write_text(json.dumps({**DAILY_ID, "bars": list(rows.values())}), encoding="utf-8")
    config.write_text('direction="short"\n' + config.read_text(encoding="utf-8") +
                      "trailing_stop=true\n[entry1]\nenabled=false\n[entry2]\nenabled=true\n", encoding="utf-8")
    settings = runner.load_settings(config)

    def short_case(end, setup=settings):
        return combined_case(runner.run(setup, signal.date, end))

    cutoff = short_case(signal.date)
    assert cutoff["entry_numbers"] == [2]
    assert cutoff["entry_breakdown"] == []
    assert cutoff["pending_entry"]["expiry_time"] == tuesday.close_utc
    submitted = cutoff["events"][-1]
    assert (submitted["activation_time"], submitted["expiry_time"], submitted["time"]) == (
        friday.open_utc, tuesday.close_utc, signal.close_utc,
    )
    audit = cutoff["events"][0]["short_entry2_signal"]
    assert (audit["low"], audit["highest_high"], audit["rid_lower"], audit["rid_days"]) == (98, 114, 100, 5)
    assert audit["atr"] > 0 and audit["fast_ema"] < audit["slow_ema"]
    assert [event["action"] for event in short_case(monday.date)["events"]] == ["signal", "submitted", "activated"]
    short_lifetime = replace(settings, short_entry2=replace(settings.short_entry2, valid_sessions=1))
    assert short_case(signal.date, short_lifetime)["pending_entry"]["expiry_time"] == friday.close_utc
    longer_lifetime = replace(settings, short_entry2=replace(settings.short_entry2, valid_sessions=4))
    wednesday, = sessions(date(2025, 12, 3), date(2025, 12, 3))
    assert short_case(signal.date, longer_lifetime)["pending_entry"]["expiry_time"] == wednesday.close_utc
    expired = short_case(tuesday.date)
    assert expired["pending_entry"] is None
    assert (expired["events"][-1]["action"], expired["events"][-1]["time"]) == ("expired", tuesday.close_utc)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET high=120,low=80 WHERE time=?", (tuesday.close_utc - 300,))
    filled = short_case(tuesday.date)
    trade, = filled["trades"]
    assert (trade["entry_number"], trade["entry_time"], trade["prior_daily"]["date"]) == (
        2, tuesday.close_utc - 300, str(signal.date),
    )
    assert filled["entry_breakdown"][0]["entry_number"] == 2


@pytest.mark.parametrize("entry1_fills", [False, True])
def test_short_entry2_waits_for_flat_account(runner, replay_files, entry1_fills):
    store, daily, config = replay_files
    day = date(2025, 11, 26)
    session, = sessions(day, day)
    rows = short_entry2_daily_rows()
    rows[str(day)].update(upper=110, lower=99)
    daily.write_text(json.dumps({**DAILY_ID, "bars": list(rows.values())}), encoding="utf-8")
    config.write_text('direction="short"\n' + config.read_text(encoding="utf-8") +
                      "trailing_stop=true\n[entry2]\nenabled=true\n", encoding="utf-8")
    with store._connection(write=True) as db:
        db.executemany("UPDATE bars SET open=?,high=?,low=?,close=?,wap=? WHERE time=?", [
            (100, 101, 97.9, 98, 98.5, session.open_utc),
            (98, 100, 97.9, 99.5, 98.8, session.open_utc + 300),
        ])
        if entry1_fills:
            db.execute("UPDATE bars SET low=90 WHERE time=?", (session.open_utc + 600,))
    settings = runner.load_settings(config)
    case = combined_case(runner.run(settings, day, day))
    assert case["entry_numbers"] == [1, 2]
    held = case["open_position"] if entry1_fills else case["pending_entry"]
    assert held["entry_number"] == 1
    assert not [event for event in case["events"] if event["entry_number"] == 2]
    flat = replace(settings, entry=replace(settings.entry, enabled=False))
    assert combined_case(runner.run(flat, day, day))["pending_entry"]["entry_number"] == 2


def test_short_entry2_working_order_survives_later_daily_breakdown(runner, replay_files):
    store, daily, config = replay_files
    signal, friday = sessions(date(2025, 11, 26), date(2025, 11, 28))
    rows = short_entry2_daily_rows()
    rows["2025-11-25"].update(open=114, close=114, high=116)
    rows[str(friday.date)] = {"time": str(friday.date), "open": 99, "high": 105, "low": 94,
                             "close": 95, "volume": 100, "upper": 108, "lower": 98}
    daily.write_text(json.dumps({**DAILY_ID, "bars": list(rows.values())}), encoding="utf-8")
    config.write_text('direction="short"\n' + config.read_text(encoding="utf-8") +
                      "trailing_stop=true\n[entry2]\nenabled=true\nrid_days=0\n",
                      encoding="utf-8")
    with store._connection(write=True) as db:
        db.executemany("UPDATE bars SET open=?,high=?,low=?,close=?,wap=? WHERE time=?", [
            (99, 100, 97.8, 97.9, 97.85, friday.open_utc),
            (97.9, 99.5, 97.8, 98.5, 98, friday.open_utc + 300),
        ])
    settings = runner.load_settings(config)
    data = runner.run(settings, signal.date, friday.date)
    signals = runner._short_entry2_signals(data["daily_chart"], friday.date, settings.short_entry2)
    assert set(signals) >= {str(signal.date), str(friday.date)}
    case = combined_case(data)
    assert [(event["action"], event["date"]) for event in case["events"]] == [
        ("signal", str(signal.date)), ("submitted", str(signal.date)), ("activated", str(friday.date)),
    ]
    assert case["pending_entry"]["trigger"] == case["events"][1]["trigger"]
    without_entry2 = replace(settings, short_entry2=replace(settings.short_entry2, enabled=False))
    assert combined_case(runner.run(without_entry2, signal.date, friday.date))["pending_entry"]["entry_number"] == 1
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET low=80 WHERE time=?", (friday.open_utc,))
    short_position = combined_case(runner.run(settings, signal.date, friday.date))
    assert short_position["open_position"]["entry_number"] == 2
    assert not [event for event in short_position["events"] if event["entry_number"] == 1]


def test_short_rid_filter_uses_previous_session(runner, replay_files):
    store, daily, config = replay_files
    day = date(2025, 11, 26)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=200-open, high=200-low, low=200-high, close=200-close, wap=200-wap")
    snapshot = json.loads(daily.read_bytes())
    snapshot["bars"].insert(0, {**snapshot["bars"][0], "time": "2025-11-24"})
    for row in snapshot["bars"]:
        row.update(high=200-row["low"], low=200-row["high"], close=200-row["close"],
                   upper=200-row["lower"], lower=200-row["upper"], volume=100)
    snapshot["bars"][2]["close"] = 90  # Reset on the replay date, after the prior day extended the range.
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    path = config.read_text(encoding="utf-8")
    config.write_text('direction="short"\n' + path + "trailing_stop=true\n", encoding="utf-8")
    settings = runner.load_settings(config)
    data = runner.run(replace(settings, entry=replace(settings.entry, max_days_in_rid_range=1)), day, day)
    readings = {bar["time"]: bar["rid_days"] for bar in data["daily_chart"]["bars"]}
    assert (readings["2025-11-25"], readings[str(day)]) == (1, 0)
    assert any(event["action"] == "submitted" for event in combined_case(data)["events"])
    blocked = runner.run(replace(settings, entry=replace(settings.entry, max_days_in_rid_range=0)), day, day)
    assert not combined_case(blocked)["events"]
    del snapshot["bars"][2]["upper"]
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    assert combined_case(runner.run(settings, day, day))["skips"] == {"daily_upper_unavailable": 1}
    snapshot["bars"][2]["open"] = 110
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    assert combined_case(runner.run(settings, day, day))["skips"] == {"opening_price_mismatch": 1}


@pytest.mark.parametrize("enabled_exit", ["trailing_stop", "exit4", "exit5"])
def test_managed_scenario_defaults_and_daily_enable_switches(runner, replay_files, enabled_exit):
    _, _, config = replay_files
    inputs, _, _ = config.read_text(encoding="utf-8").partition("[exits]")
    config.write_text(inputs + f"[exits]\nsame_day_close=false\n{enabled_exit}=true\n", encoding="utf-8")
    settings = runner.load_settings(config)
    assert [name for name in ("trailing_stop", "exit4", "exit5") if getattr(settings, name)] == [enabled_exit]
    assert (settings.exit3_max_holding_days, settings.exit4_settings, settings.exit5_settings) == (
        9, runner.DailyStopSettings(4, 0.25), runner.DailyStopSettings(4, 0.25),
    )
    assert [case["id"] for case in runner.run(settings)["scenarios"]] == ["trailing_stop"]


def test_runner_applies_daily_raise_only_to_carried_position(runner, replay_files):
    store, daily, config = replay_files
    rows = shared_stop_daily_rows()
    daily.write_text(json.dumps({**DAILY_ID, "bars": list(rows.values())}), encoding="utf-8")
    wednesday, friday, monday = map(date.fromisoformat, ("2025-11-26", "2025-11-28", "2025-12-01"))
    following = sessions(monday, monday)[0]
    with store._connection(write=True) as db:
        for session in sessions(wednesday, friday):
            for index, values in enumerate(((104, 104, 99, 104, 104), (104, 104, 103, 104, 104),
                                             (104, 105, 104, 104.8, 105), (104.8, 105, 104.1, 104.5, 104.5),
                                             (105, 107, 104, 106, 105.5))):
                db.execute("UPDATE bars SET open=?,high=?,low=?,close=?,wap=? WHERE time=?",
                           (*values, session.open_utc + 300 * index))
        db.execute("UPDATE bars SET open=99,low=98 WHERE time=?", (following.open_utc,))
    cfg = replace(runner.load_settings(config), same_day_close=False, next_session_open=False, exit4=True, exit5=True)
    case, = runner.run(cfg, wednesday, monday)["scenarios"]
    trade, = case["trades"]
    assert trade["exit_time"] == following.open_utc and trade["stop_source"] == 4 and trade["holding_days"] == 3
    assert trade["stop_adjustments"][0]["candle_time"] < trade["exit_time"]

    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=104,high=105,close=105,wap=104.5 "
                   "WHERE time=(SELECT MIN(time)+1200 FROM bars WHERE date=?)", (str(friday),))
        db.execute("UPDATE bars SET open=105,high=106,low=102,close=105 WHERE time=?", (following.open_utc,))
    case, = runner.run(cfg, friday, monday)["scenarios"]
    position = case["open_position"]
    assert position["entry_date"] == str(monday) and position["active_stop"] == position["initial_stop"] == 98
    assert position["stop_adjustments"] == []


def test_exit3_resolves_exact_prior_sessions_and_warmup_volume(runner, replay_files):
    store, daily, config = replay_files
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=94, low=93 WHERE date='2025-11-25' "
                   "AND time=(SELECT MIN(time) FROM bars WHERE date='2025-11-25')")
        db.execute("UPDATE bars SET volume=40 WHERE date IN ('2025-11-25', '2025-11-26')")
    payload = json.loads(daily.read_bytes())
    payload["bars"].insert(0, {"time": "2025-11-24", "open": 100, "lower": 99})
    payload["bars"] = [row for row in payload["bars"] if row["time"] != "2025-11-26"]
    daily.write_text(json.dumps(payload), encoding="utf-8")
    settings = replace(runner.load_settings(config), trailing_stop=True, next_session_open=False)
    full = runner.run(settings)
    day25, day26, friday = full["months"]["2025-11"]
    monday, = full["months"]["2025-12"]
    assert day25["prior_lowers"][0] == {
        "date": "2025-11-24", "lower": 99, "status": "daily_only_before_intraday_coverage",
    }
    assert day26["prior_lowers"][0]["status"] == "opening_price_mismatch"
    assert friday["prior_lowers"] == [
        {"date": "2025-11-26", "lower": None, "status": "daily_lower_unavailable"},
        {"date": "2025-11-25", "lower": None, "status": "opening_price_mismatch"},
    ]
    assert [row["date"] for row in monday["prior_lowers"]] == ["2025-11-28", "2025-11-26"]
    subset = runner.run(settings, date(2025, 11, 28))
    assert subset["months"]["2025-11"] == [friday]
    assert subset["months"]["2025-12"] == [monday]
    assert friday["bars"][0]["volume_sma_20"] == (19 * 40 + 10) / 20


def test_exit3_entry_lower_prevents_first_following_raise_and_ignores_legacy_tail(runner, replay_files):
    store, daily, config = replay_files
    wednesday = date(2025, 11, 26)
    friday = date(2025, 11, 28)
    session, _ = tape(day=friday)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET low=99 WHERE time=?", (session.open_utc,))
        db.execute("UPDATE bars SET open=101.1,high=102,low=101,close=101.2 WHERE time>=? AND time<?",
                   (session.open_utc + 1500, session.close_utc))
    payload = json.loads(daily.read_bytes())
    payload["bars"][2].update(open=101, lower=100.9)
    daily.write_text(json.dumps(payload), encoding="utf-8")
    settings = replace(runner.load_settings(config), trailing_stop=True, same_day_close=False)
    entry_case = runner.run(settings, wednesday, wednesday)["scenarios"][1]
    entry_position = entry_case["open_position"]
    assert entry_position["stop_adjustments"] == []
    assert entry_position["pending_stop"] is None
    assert entry_position["active_stop"] == entry_position["initial_stop"]
    result = runner.run(settings, wednesday, friday)
    legacy, trailing = result["scenarios"]
    assert result["coverage"]["next_open_tail"] == "2025-12-01"
    coverage = result["coverage"]
    assert coverage["exit_only_bars"] == 78
    assert coverage["fingerprinted_bars"] == coverage["warmup_bars"] + coverage["signal_bars"] + 78
    assert legacy["trades"][-1]["exit_date"] == "2025-12-01"
    assert trailing["trades"] == [] and trailing["stats"]["net_pnl"] == 0
    position = trailing["open_position"]
    assert position["active_stop"] == position["initial_stop"] == 98
    assert position["pending_stop"] is None
    assert position["stop_adjustments"] == []
    assert position["mark_time"] == session.close_utc
    assert position["unrealized_pnl"] == pytest.approx(
        (101.2 - position["entry_price"]) * position["shares"] - max(1, position["shares"] * 0.005),
    )
    monday = date(2025, 12, 1)
    monday_session, monday_bars = tape({
        3: (100, 100.8, 99.8, 100.7), 4: (97, 105, 96, 104),
        5: (101, 105, 99, 104), 6: (107, 108, 99, 106), 7: (109, 110, 94, 106),
    }, day=monday)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET low=99 WHERE time=?", (monday_session.open_utc,))
        db.execute("UPDATE bars SET open=100,high=100.8,low=99.8,close=100.7 WHERE time=?",
                   (monday_session.close_utc - 300,))
    cutoff = runner.run(settings, wednesday, monday)["scenarios"][1]["open_position"]
    assert cutoff["active_stop"] == 98 < cutoff["pending_stop"]
    assert cutoff["stop_adjustments"] == []

    with store._connection(write=True) as db:
        db.executemany("UPDATE bars SET open=?,high=?,low=?,close=? WHERE time=?", [
            (bar.open, bar.high, bar.low, bar.close, bar.time) for bar in monday_bars[3:8]
        ])
    settings = replace(settings, entry=replace(settings.entry, entry1_end_time=time(10, 0)))
    extended_data = runner.run(settings, wednesday, monday)
    extended = extended_data["scenarios"][1]
    first, second = extended["trades"]
    assert first["date"] == wednesday.isoformat() and first["exit_time"] == monday_session.open_utc + 1200
    adjustment, = first["stop_adjustments"]
    assert adjustment["prior_session_count"] == 2 and adjustment["effective_time"] == first["exit_time"]
    assert second["date"] == monday.isoformat() and first["exit_time"] < second["entry_time"]
    assert second["signal_time"] == first["exit_time"] + 300
    assert second["stop_adjustments"] == ()
    assert first["equity_after"] == pytest.approx(100000 + first["pnl"])
    assert second["equity_after"] == pytest.approx(first["equity_after"] + second["pnl"])
    assert extended["stats"]["net_pnl"] == pytest.approx(first["pnl"] + second["pnl"])
    assert extended["open_position"] is None
    assert [point["time"] for point in extended["equity"]] == sorted(
        {point["time"] for point in extended["equity"]}
    )
    restarted = runner.run(settings, monday, monday)
    assert restarted["months"]["2025-12"] == extended_data["months"]["2025-12"]
    restarted_case = restarted["scenarios"][1]
    assert restarted_case["equity"][0] == {"time": monday_session.open_utc, "value": 100000}
    assert [trade["date"] for trade in restarted_case["trades"]] == ["2025-12-01"]


def test_exit3_checks_verified_prior_retained_before_publication(runner, replay_files):
    store, daily, config = replay_files
    prior, bars = tape({0: (94, 101, 93, 100)}, day=date(2025, 11, 24))
    with store._connection(write=True) as db:
        db.execute("DELETE FROM metadata WHERE key='verified_contiguous_start'")
    store.record(prior, "complete", bars)
    with store._connection(write=True) as db:
        db.execute("INSERT INTO metadata VALUES ('verified_contiguous_start', '2025-11-25')")
    payload = json.loads(daily.read_bytes())
    payload["bars"].insert(0, {"time": "2025-11-24", "open": 100, "lower": 99})
    daily.write_text(json.dumps(payload), encoding="utf-8")
    settings = replace(runner.load_settings(config), trailing_stop=True, next_session_open=False)
    data = runner.run(settings)
    first = data["months"]["2025-11"][0]
    assert first["prior_lowers"][0] == {
        "date": "2025-11-24", "lower": None, "status": "opening_price_mismatch",
    }
    assert data["coverage"]["cache_start"] == "2025-11-25"
    assert first["bars"][0]["atr"] is None
    assert data["coverage"]["retained_inputs"] == [{
        "date": "2025-11-24", "bars": 78, "roles": ["prior_open_check", "volume_sma_seed"],
        "volume_seed_bars": 19,
    }]
    assert data["coverage"]["fingerprinted_bars"] == 78 + data["coverage"]["signal_bars"]
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=96 WHERE time=?", (bars[0].time,))
    revised = runner.run(settings)
    assert revised["months"]["2025-11"][0]["prior_lowers"][0]["lower"] == 99
    assert revised["fingerprints"]["intraday_sha256"] != data["fingerprints"]["intraday_sha256"]


@pytest.mark.parametrize(("retained_day", "expected_sma"), [
    (date(2025, 11, 24), 95.5),
    (date(2025, 11, 21), None),
])
def test_report_seeds_volume_from_retained_session_without_daily_lookup(runner, replay_files, retained_day, expected_sma):
    store, _, config = replay_files
    prior, bars = tape(day=retained_day)
    with store._connection(write=True) as db:
        db.execute("DELETE FROM metadata WHERE key='verified_contiguous_start'")
    store.record(prior, "complete", [replace(bar, volume=100) for bar in bars])
    with store._connection(write=True) as db:
        db.execute("INSERT INTO metadata VALUES ('verified_contiguous_start', '2025-11-25')")
    settings = replace(runner.load_settings(config), next_session_open=False)
    for trailing in (False, True):
        data = runner.run(replace(settings, trailing_stop=trailing))
        first = data["months"]["2025-11"][0]["bars"]
        assert first[0]["volume_sma_20"] == expected_sma
        assert first[19]["volume_sma_20"] == 10
        assert first[0]["atr"] is None
        retained = data["coverage"]["retained_inputs"]
        if expected_sma is None:
            assert retained == []
        else:
            assert retained == [{
                "date": retained_day.isoformat(), "bars": 78, "roles": ["volume_sma_seed"], "volume_seed_bars": 19,
            }]


@pytest.mark.parametrize("damage", ["missing", "conflict"])
def test_run_refuses_unverified_warmup_or_signal_input(runner, replay_files, damage):
    store, _, config = replay_files
    with store._connection(write=True) as db:
        if damage == "missing":
            db.execute("DELETE FROM bars WHERE time=(SELECT MIN(time) FROM bars)")
        else:
            db.execute("INSERT INTO conflicts SELECT time,date FROM bars ORDER BY time LIMIT 1")
    with pytest.raises(ValueError, match="Incomplete|Conflicting"):
        runner.run(runner.load_settings(config), date(2025, 11, 28), date(2025, 11, 28))


def test_unverified_optional_tail_does_not_abort_same_day_results(runner, replay_files):
    store, _, config = replay_files
    with store._connection(write=True) as db:
        db.execute("INSERT INTO conflicts SELECT time,date FROM bars WHERE date='2025-12-01' LIMIT 1")
    friday = date(2025, 11, 28)
    result = runner.run(runner.load_settings(config), friday, friday)
    same, overnight = result["scenarios"]
    assert len(same["trades"]) == 1 and overnight["skips"]["next_open_unavailable"] == 1
    assert result["coverage"]["next_open_tail"] is None
    assert "2025-12-01" in result["coverage"]["next_open_tail_unavailable"]


def test_verified_next_open_beyond_published_signal_cutoff_can_close_existing_trade(runner, replay_files):
    store, _, config = replay_files
    with store._connection(write=True) as db:
        db.execute("UPDATE metadata SET value='2025-11-28' WHERE key='target'")
    friday = date(2025, 11, 28)
    result = runner.run(runner.load_settings(config), friday, friday)
    trade, = result["scenarios"][1]["trades"]
    assert (trade["date"], trade["exit_date"]) == ("2025-11-28", "2025-12-01")
    assert result["coverage"]["cache_end"] == "2025-11-28"
    assert result["months"]["2025-12"][0]["exit_only"]


def test_malformed_optional_tail_is_a_verification_failure(runner, replay_files):
    store, _, config = replay_files
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open='broken' WHERE time=(SELECT MIN(time) FROM bars WHERE date='2025-12-01')")
    friday = date(2025, 11, 28)
    result = runner.run(runner.load_settings(config), friday, friday)
    assert result["scenarios"][0]["stats"]["trades"] == 1
    assert result["scenarios"][1]["skips"]["next_open_unavailable"] == 1
    assert "2025-12-01" in result["coverage"]["next_open_tail_unavailable"]


def test_runner_does_not_create_sidecars_beside_closed_wal_input(runner, replay_files):
    store, _, config = replay_files
    sidecars = [Path(str(store.path) + suffix) for suffix in ("-wal", "-shm", "-journal")]
    assert not any(p.exists() for p in sidecars)
    original = store.path.read_bytes()
    runner.run(runner.load_settings(config), date(2025, 11, 28), date(2025, 11, 28))
    assert store.path.read_bytes() == original
    assert not any(p.exists() for p in sidecars)


def test_input_snapshot_includes_committed_uncheckpointed_wal(runner, replay_files):
    store, _, config = replay_files
    friday = date(2025, 11, 28)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET wap=100.25 WHERE time=(SELECT MIN(time) FROM bars WHERE date=?)",
                   (friday.isoformat(),))
        db.commit()
        wal = Path(str(store.path) + "-wal")
        before = wal.read_bytes()
        assert before
        report = runner.run(runner.load_settings(config), friday, friday)
        assert report["months"]["2025-11"][0]["bars"][0]["vwap"] == 100.25
        assert wal.read_bytes() == before


@pytest.mark.parametrize(("starting_cash", "trade_count"), [("105.07", 3), ("105.069999999999999", 2)])
def test_compounded_cash_remains_exact_at_the_next_order_boundary(runner, replay_files, starting_cash, trade_count):
    store, daily, config = replay_files
    payload = json.loads(daily.read_bytes())
    for row in payload["bars"]:
        row.update(open=98, upper=99, lower=97)
    daily.write_text(json.dumps(payload), encoding="utf-8")
    with config.open("a", encoding="utf-8") as stream:
        stream.write(f"[account]\nstarting_balance={starting_cash}\nrisk_pct=100\nslippage_bps=0\n")
    settings = runner.load_settings(config)
    settings = replace(settings, next_session_open=False,
                       entry=replace(settings.entry, entry_atr_buffer=0))
    first, last = date(2025, 11, 26), date(2025, 12, 1)
    with store._connection(write=True) as db:
        for day, close_reference in [(first, 100.02), (date(2025, 11, 28), 99.99), (last, 100.03)]:
            _, bars = tape({0: (98, 99, 97, 98), 1: (98, 99, 97, 98), 2: (98, 100, 98, 99.5),
                            3: (99.5, 100.01, 98, 99), 4: (100.01, 101, 99, 100.5)}, day=day)
            db.executemany("UPDATE bars SET open=?,high=?,low=?,close=? WHERE time=?",
                           [(b.open, b.high, b.low, b.close, b.time) for b in bars[:-1]])
            db.execute("UPDATE bars SET close=? WHERE time=?", (close_reference, bars[-1].time))
    trades = runner.run(settings, first, last)["scenarios"][0]["trades"]
    assert [trade["pnl"] for trade in trades[:2]] == [-2.01, -2.04]
    assert len(trades) == trade_count
    if trade_count == 3:
        assert [trade["equity_after"] for trade in trades] == [103.06, 101.02, 99.02]
        assert trades[-1]["shares"] == 1 and trades[-1]["entry_price"] == 100.02


def test_hard_linked_input_cannot_hide_wal_updates(runner, replay_files):
    store, _, config = replay_files
    alias = store.path.with_name("alias.db")
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET wap=100.25 WHERE time=(SELECT MAX(time) FROM bars)")
        db.commit()
        os.link(store.path, alias)
        with pytest.raises(ValueError, match="hard link"):
            runner.run(replace(runner.load_settings(config), intraday_cache=alias))


@pytest.mark.parametrize(("key", "value"), [("ticker", "QQQ"), ("source", "Other"), ("schema", "unknown")])
def test_daily_snapshot_rejects_wrong_identity(runner, replay_files, key, value):
    _, daily, config = replay_files
    snapshot = json.loads(daily.read_bytes())
    snapshot[key] = value
    daily.write_text(json.dumps(snapshot), encoding="utf-8")
    with pytest.raises(ValueError, match="identity"):
        runner.run(runner.load_settings(config))


def test_unknown_unlabelled_daily_snapshot_is_not_assumed_to_be_spy(runner, replay_files):
    _, daily, config = replay_files
    payload = json.loads(daily.read_bytes())
    daily.write_text(json.dumps({"bars": payload["bars"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="identity"):
        runner.run(runner.load_settings(config))


def test_audited_legacy_snapshot_remains_read_only(runner, replay_files, monkeypatch):
    _, daily, config = replay_files
    payload = json.loads(daily.read_bytes())
    raw = json.dumps({"bars": payload["bars"]}).encode()
    daily.write_bytes(raw)
    monkeypatch.setattr(runner, "LEGACY_SPY_DAILY_SHA256", hashlib.sha256(raw).hexdigest(), raising=False)
    assert runner.run(runner.load_settings(config))["fingerprints"]["daily_sha256"] == hashlib.sha256(raw).hexdigest()
    assert daily.read_bytes() == raw


def test_invalid_published_endpoint_is_not_rounded_to_a_trading_day(runner, replay_files):
    store, _, config = replay_files
    with store._connection(write=True) as db:
        db.execute("UPDATE metadata SET value='2025-11-27' WHERE key='target'")
    with pytest.raises(ValueError, match="published.*NYSE|Published.*NYSE"):
        runner.run(runner.load_settings(config))


@pytest.mark.skipif(os.name != "nt", reason="Alternate data streams are a Windows path feature")
def test_windows_stream_names_cannot_write_to_input(runner, replay_files):
    from equity_backtest.report_5m import write_report

    store, _, config = replay_files
    stream = store.path.with_name(store.path.name + ":report.html")
    settings = runner.load_settings(config)
    with pytest.raises(ValueError, match="alternate data streams"):
        runner.output_path(stream, settings, {})
    with pytest.raises(ValueError, match="alternate data streams"):
        write_report(stream, {})
    assert runner.output_path(store.path.with_name("report.html"), settings, {}).name == "report.html"


def test_bear_close_atr_with_overnight_gap_and_no_future_range(runner, replay_files):
    store, _, config = replay_files
    day = date(2025, 11, 26)
    earlier, warm = tape(day=date(2025, 11, 25))
    session, bars = tape({0: (104, 105, 103, 104), 1: (104, 105, 103, 104),
                          2: (104, 106, 103, 105), 3: (105, 106, 101, 102),
                          4: (106, 108, 101, 107)}, day=day)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET open=100,high=101,low=99,close=100 WHERE date=?", (earlier.date.isoformat(),))
        db.executemany("UPDATE bars SET open=?,high=?,low=?,close=? WHERE time=?",
                       [(b.open, b.high, b.low, b.close, b.time) for b in bars])
    config = runner.load_settings(config)
    def levels():
        scoped = runner.run(config, day, day)["scenarios"][0]
        return next((e["trigger"], e["stop"]) for e in scoped["events"] if e["action"] == "submitted")
    # Prior true ranges 2; then 5 (overnight gap), 2, 3, 5 → ATR 2.32610625.
    assert levels() == (106.59, 98.0)
    with store._connection(write=True) as db:
        db.execute("UPDATE bars SET high=120,low=88 WHERE time=?", (bars[4].time,))
    assert levels() == (106.59, 98.0)
