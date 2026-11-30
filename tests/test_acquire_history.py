from datetime import date, datetime, timezone

from equity_backtest.history_5m import FiveMinuteBar, expected_times, sessions


def test_stock_preset_and_legacy_etf_resume(tmp_path, monkeypatch):
    from argparse import Namespace
    from equity_backtest import acquire_history as m
    from equity_backtest.acquisition_archive import atomic_json

    monkeypatch.setattr(m, 'PROTECTED', ())
    options = dict(port=7497, volume_unit='shares', through=date(2025, 11, 28))
    stock = m.run_arguments(Namespace(preset='stocks', resume=False, **options), tmp_path)
    assert stock['tickers'] == 'QCOM GOOGL MSFT ORCL INTC CSCO AMZN AAPL NVDA TSLA META AVGO AMD MU NFLX JPM WMT JNJ XOM PG'.split()
    assert stock['inception']['TSLA']['date'] == '2010-06-29'
    assert stock['through'] == '2025-11-28'
    assert m.run_arguments(Namespace(preset='stocks', resume=True, **options), tmp_path) == stock
    legacy = {**stock, 'tickers': list(m.TICKERS), 'inception': {}}
    legacy.pop('preset')
    atomic_json(tmp_path / 'run.json', legacy)
    assert m.run_arguments(Namespace(preset='etfs', resume=True, **options), tmp_path) == legacy


def test_stock_resume_rejects_scope_changes(tmp_path, monkeypatch):
    from argparse import Namespace
    import pytest
    from equity_backtest import acquire_history as m
    from equity_backtest.acquisition_archive import atomic_json

    monkeypatch.chdir(tmp_path)
    options = dict(preset='stocks', port=7497, volume_unit='shares', through=date(2025, 11, 28))
    stock = m.run_arguments(Namespace(resume=False, **options), tmp_path)
    for change in ({'port': 7496}, {'volume_unit': 'lots'}, {'through': date(2025, 11, 26)}):
        with pytest.raises(ValueError, match='frozen run'):
            m.run_arguments(Namespace(resume=True, **(options | change)), tmp_path)
    stock['tickers'][1] = 'GOOG'
    atomic_json(tmp_path / 'run.json', stock)
    with pytest.raises(ValueError, match='frozen run'):
        m.run_arguments(Namespace(resume=True, **options), tmp_path)
    with pytest.raises(SystemExit) as error:
        m.main(['--preset', 'stocks', '--run-dir', 'data/etf_history/wrong', '--volume-unit', 'shares'])
    assert error.value.code == 2


def test_stock_audit_waits_for_earnings_outcomes(tmp_path):
    from equity_backtest.acquire_history import publication_ready
    from equity_backtest.acquisition_archive import Archive

    archive = Archive(tmp_path)
    (tmp_path / "intraday-complete.json").touch()
    (tmp_path / "daily").mkdir()
    (tmp_path / "daily/GOOGL.json").touch()
    archive.save("GOOGL", "yahoo", "daily", {"status": "complete"})
    stock = {"preset": "stocks", "tickers": ["GOOGL"]}
    assert not publication_ready(archive, tmp_path, stock, {})
    (tmp_path / "earnings").mkdir()
    (tmp_path / "earnings/GOOGL.csv").touch()
    assert publication_ready(archive, tmp_path, stock, {"GOOGL": {"stop_reason": "no_table"}})
    assert publication_ready(archive, tmp_path, {"tickers": []}, {})


def test_sealed_stock_audit_checks_replay_hashes(tmp_path, monkeypatch):
    from equity_backtest import acquire_history as m
    from equity_backtest.acquisition_archive import atomic_json, sha256_file

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "data/stock_history/run"
    bundle = root / "replay/GOOGL"
    bundle.mkdir(parents=True)
    opts = ["--preset", "stocks", "--run-dir", str(root), "--volume-unit", "shares", "--stage", "audit",
            "--through", "2025-11-28"]
    config = bundle / "config.toml"
    config.write_text("original", encoding="utf-8")
    from argparse import Namespace
    m.run_arguments(Namespace(preset="stocks", resume=False, port=7497, volume_unit="shares",
                              through=date(2025, 11, 28)), root)
    atomic_json(root / "manifest.json", {"hashes": {}, "symbols": [
        {"summary": {"ticker": "GOOGL"}, "publication": {"hashes": {"config.toml": sha256_file(config)}}}]})
    assert m.main([*opts, "--resume"]) == 0
    config.write_text("edited", encoding="utf-8")
    assert m.main([*opts, "--resume"]) == 1


def test_cutoff_and_exact_roster():
    from equity_backtest.acquire_history import TICKERS, cutoff_at

    assert len(set(TICKERS)) == 23 and "PFF" in TICKERS and "PDD" not in TICKERS
    assert cutoff_at(datetime(2025, 11, 28, 17, tzinfo=timezone.utc)) == date(2025, 11, 26)
    assert cutoff_at(datetime(2025, 11, 29, tzinfo=timezone.utc)) == date(2025, 11, 28)


def test_archive_recovers_saved_response_without_provider_repeat(tmp_path):
    from equity_backtest.acquisition_archive import Archive

    first = Archive(tmp_path)
    first.save("QQQ", "tws", "2025-11", {"status": "empty", "rows": []})
    later = Archive(tmp_path)
    assert later.responses("QQQ", "tws", "2025-11") == [{"status": "empty", "rows": []}]


def test_five_minute_audit_retries_and_records_later_blocks(tmp_path):
    from equity_backtest.history_audit import SessionEvidence, verified_blocks

    window = sessions(date(2025, 11, 26), date(2025, 12, 2))
    evidence = {session.date: SessionEvidence(session) for session in window}
    for session in window:
        bars = [FiveMinuteBar(t, 100, 101, 99, 100, 100, 100) for t in expected_times(session)]
        item = evidence[session.date]
        if session.date == date(2025, 11, 28):
            item.add("timeout", bars, "monthly")
            assert len(bars) == 42 and not item.verified
        else:
            item.add("complete", bars, "monthly")
            assert item.verified
    assert verified_blocks(window, {day for day, item in evidence.items() if item.verified}) == [
        (date(2025, 11, 26), date(2025, 11, 26)), (date(2025, 12, 1), date(2025, 12, 2)),
    ]
    half_day = evidence[date(2025, 11, 28)]
    half_day.add("complete", list(half_day.bars.values()), "daily retry")
    assert half_day.verified
    half_day.add("complete", [FiveMinuteBar(half_day.session.open_utc, 100, 102, 99, 100, 100, 100)], "conflict")
    assert not half_day.verified and half_day.conflicts


def test_daily_rejects_duplicates_and_preserves_missing_dates():
    from equity_backtest.daily_history import daily_snapshot

    dates = [s.date for s in sessions(date(2025, 11, 25), date(2025, 11, 28))]
    raw = {"status": "complete", "csv": "Date,Open,High,Low,Close,Volume,Dividends\n"
           "2025-11-25,100,101,99,100,1000,0.5\n2025-11-26,100,101,99,100,1000,0\n"
           "2025-11-26,100,101,99,100,1000,0\n2025-11-28,100,90,99,100,1000,0\n"}
    snapshot, flags = daily_snapshot("XLK", dates, raw)
    assert snapshot["ticker"] == "XLK" and len(snapshot["bars"]) == 1
    assert snapshot["missing_sessions"] == ["2025-11-26", "2025-11-28"]
    assert [flag[1] for flag in flags] == ["Dividends", "daily_duplicate", "daily_duplicate", "invalid_daily_bar"]


def test_audit_publishes_latest_block_and_enumerates_exact_half_day_hole(tmp_path):
    from contextlib import ExitStack

    from equity_backtest.history_audit import SessionEvidence, audit_symbol, publication_bundle, setup_writers

    window = sessions(date(2025, 11, 26), date(2025, 12, 2))
    evidence = {s.date: SessionEvidence(s) for s in window}
    for session in (window[0], window[2]):
        evidence[session.date].add("complete", [FiveMinuteBar(t, 100, 101, 99, 100, 100, 100)
                                                for t in expected_times(session)], "raw#1")
    evidence[window[1].date].add("empty", [], "day#1")
    daily = {"ticker": "XLK", "schema": "yahoo-daily-v1", "source": "Yahoo Finance",
             "bars": [{"time": str(s.date), "open": 100, "high": 101, "low": 99, "close": 100,
                       "lower": 99, "upper": 101} for s in window]}

    def release(block):
        return publication_bundle(tmp_path, "XLK", {"con_id": 101002}, "shares", block, daily, evidence)

    with ExitStack() as stack:
        summary, receipt = audit_symbol("XLK", window, None, daily, [], "complete", evidence, [],
                                        setup_writers(stack, tmp_path / "audit"), release)
    assert receipt["start"] == receipt["end"] == "2025-12-01"
    assert summary["verified_blocks"] == 2 and summary["tail_sessions"] == 1
    missing = (tmp_path / "audit" / "missing_5m_bars.csv").read_text()
    assert missing.count("XLK,2025-11-28,") == 42
    assert "2025-11-28T14:30:00+00:00,2025-11-28T09:30:00-05:00,empty" in missing


def test_completed_window_omission_is_not_an_empty_response(tmp_path):
    from contextlib import ExitStack

    from equity_backtest.history_audit import SessionEvidence, audit_symbol, setup_writers

    window = sessions(date(2025, 11, 28), date(2025, 11, 28))
    day = window[0].date
    evidence = {day: SessionEvidence(window[0])}
    evidence[day].add("complete", [], "month#1")
    with ExitStack() as stack:
        summary, _ = audit_symbol("XLK", window, None, {"bars": []}, [], "empty", evidence, [],
                                  setup_writers(stack, tmp_path), None)
    assert summary["session_statuses"] == {"omitted_or_invalid": 1}


def test_truncated_completed_retry_has_a_second_attempt_and_resumes(tmp_path):
    from equity_backtest.acquire_history import pull
    from equity_backtest.acquisition_archive import Archive

    session, = sessions(date(2025, 11, 28), date(2025, 11, 28))
    rows = [[timestamp, str(timestamp), "100", "101", "99", "100", "100", "100"]
            for timestamp in expected_times(session)]

    class Transport:
        attempts = 0

        def wait(self, seconds):
            assert seconds == 3

        def fetch(self, identity, window, duration):
            assert identity["ticker"] == "QQQ" and window == [session] and duration == "1 D"
            self.attempts += 1
            return {"start": str(session.date), "end": str(session.date), "status": "complete",
                    "rows": rows[:-1] if self.attempts == 1 else rows}

    client = Transport()
    key = str(session.date)
    for _ in range(2):
        response = pull(Archive(tmp_path), client, {"ticker": "QQQ"}, [session], "1 D", key)
        assert [len(record["rows"]) for record in response] == [41, 42]
    assert client.attempts == 2


def test_exhausted_tws_timeouts_get_one_more_attempt_per_explicit_resume(tmp_path):
    from equity_backtest.acquire_history import pull
    from equity_backtest.acquisition_archive import Archive

    archive = Archive(tmp_path)
    key = "2025-11-28"
    identity = {"ticker": "QQQ"}
    window = sessions(date.fromisoformat(key), date.fromisoformat(key))
    timeout = {"status": "timeout", "rows": []}
    for _ in range(2):
        archive.save("QQQ", "tws", key, timeout)

    class Transport:
        def fetch(self, *args):
            return timeout

    client = Transport()
    assert len(pull(archive, client, identity, window, "1 D", key)) == 2
    retried = set()
    for _ in range(2):
        assert len(pull(archive, client, identity, window, "1 D", key, retry_timeouts=retried)) == 3
    assert len(pull(archive, client, identity, window, "1 D", key, retry_timeouts=set())) == 4


def test_offline_audit_accepts_only_the_reviewed_spy_daily_change(tmp_path, monkeypatch):
    import json

    import pytest

    from equity_backtest import acquire_history
    from equity_backtest.acquisition_archive import Archive

    spy = acquire_history.SPY_DAILY
    initial = {spy: "initial", "qqq": "retained"}
    observed = {spy: "reviewed", "qqq": "retained"}
    run = {"protected": initial, "tickers": []}
    (tmp_path / "run.json").write_text(json.dumps(run), encoding="utf-8")
    monkeypatch.setattr(acquire_history, "protected_hashes", lambda: dict(observed))
    archive = Archive(tmp_path)

    with pytest.raises(ValueError, match="changed since run creation"):
        acquire_history.audit(archive, tmp_path, [], run, {}, True)
    acquire_history.audit(archive, tmp_path, [], run, {}, True, "reviewed")
    receipt = json.loads((tmp_path / "manifest.json").read_bytes())
    assert receipt["run"]["protected"] == initial
    assert receipt["protected_at_audit_start"] == receipt["protected_at_audit_end"] == observed

    observed["qqq"] = "changed"
    with pytest.raises(ValueError, match="changed since run creation"):
        acquire_history.audit(archive, tmp_path, [], run, {}, True, "reviewed")
