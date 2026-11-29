import json
from datetime import date, datetime, timezone
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import pandas as pd
import pytest


NOW = datetime(2025, 11, 28, 19, tzinfo=timezone.utc)
US_METADATA = {"exchangeTimezoneName": "America/New_York", "exchangeName": "NMS", "instrumentType": "EQUITY"}


def provider(days, metadata=US_METADATA):
    def download(ticker, start, through):
        assert start == date(2000, 1, 1)
        assert through == date(2025, 11, 28)
        return pd.DataFrame(
            {"Open": 98, "High": 102, "Low": 98, "Close": 100, "Volume": 100},
            index=pd.to_datetime(days),
        ), metadata
    return download


@pytest.mark.parametrize(("ticker", "exchange", "kind"), [("AAPL", "NMS", "EQUITY"), ("SPY", "PCX", "ETF")])
def test_refresh_stock_and_etf(tmp_path, ticker, exchange, kind):
    from equity_viewer.daily import cache_path, refresh

    path = tmp_path / "daily.json"

    def download(symbol, start, through):
        assert symbol == ticker
        return provider(["2025-11-24", "2025-11-26"], dict(US_METADATA, exchangeName=exchange, instrumentType=kind))(
            symbol, start, through)

    snapshot = refresh(path, NOW, ticker=ticker.lower(), download=download)
    assert snapshot["ticker"] == ticker and snapshot["schema"] == "yahoo-daily-v1"
    assert snapshot["missing_sessions"] == ["2025-11-25", "2025-11-28"]
    assert snapshot["through"] == "2025-11-28"
    assert json.loads(path.read_bytes()) == snapshot
    assert cache_path("BRK-B") == Path("data/brk-b_daily.json")


@pytest.mark.parametrize("metadata", [
    dict(US_METADATA, exchangeName="LSE", exchangeTimezoneName="Europe/London"),
    dict(US_METADATA, instrumentType="INDEX"),
])
def test_reject_non_us_or_non_equity(tmp_path, metadata):
    from equity_viewer.daily import refresh

    path = tmp_path / "daily.json"
    with pytest.raises(ValueError, match="U.S."):
        refresh(path, NOW, ticker="AAPL", download=provider(["2025-11-26"], metadata))
    assert not path.exists()


def test_refresh_preserves_different_ticker_or_omitted_day(tmp_path):
    from equity_viewer.daily import refresh

    path = tmp_path / "daily.json"
    full = provider(["2025-11-25", "2025-11-26", "2025-11-28"])
    refresh(path, NOW, ticker="AAPL", download=full)
    installed = path.read_bytes()
    with pytest.raises(ValueError, match="ticker"):
        refresh(path, NOW, ticker="IWM", download=full)
    with pytest.raises(ValueError, match="omits"):
        refresh(path, NOW, ticker="AAPL", download=provider(["2025-11-26", "2025-11-28"]))
    with pytest.raises(ValueError, match="no .*bars"):
        refresh(path, NOW, ticker="AAPL", download=provider([]))

    earlier = datetime(2025, 11, 27, 19, tzinfo=timezone.utc)

    def stale(ticker, start, through):
        assert through == date(2025, 11, 26)
        return provider(["2025-11-25", "2025-11-26"])(ticker, start, date(2025, 11, 28))

    with pytest.raises(ValueError, match="older"):
        refresh(path, earlier, ticker="AAPL", download=stale)
    assert path.read_bytes() == installed


def test_load_snapshot_identity(tmp_path):
    from equity_viewer.daily import load_snapshot, normalize_ticker

    path = tmp_path / "daily.json"
    payload = {"bars": [], "missing_sessions": [], "through": "2025-11-28"}
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert load_snapshot(path, "SPY") == payload
    with pytest.raises(ValueError, match="ticker"):
        load_snapshot(path, "AAPL")
    payload.update(ticker="AAPL", source="Yahoo Finance", schema="yahoo-daily-v1")
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert load_snapshot(path, "aapl") == payload
    with pytest.raises(ValueError, match="ticker"):
        load_snapshot(path, "SPY")
    for invalid in ("VOD.L", "../SPY", "^GSPC"):
        with pytest.raises(ValueError, match="ticker"):
            normalize_ticker(invalid)


def test_yahoo_adapter_accepts_lazy_history_metadata(tmp_path, monkeypatch):
    import yfinance
    from yfinance.scrapers import history

    from equity_viewer.daily import refresh

    def unexpected_request():
        pytest.fail("The daily adapter must not load lazy intraday metadata.")

    lazy_type = getattr(history, "HistoryMetadata", None)
    metadata = (lazy_type(SimpleNamespace(_history_metadata=US_METADATA,
                                         _load_history_metadata_trading_periods=unexpected_request))
                if lazy_type else MappingProxyType(US_METADATA))

    def ticker(symbol):
        assert symbol == "AAPL"

        def daily_history(**options):
            assert options["interval"] == "1d" and options["end"] == "2025-11-29"
            assert not options["auto_adjust"] and not options["prepost"]
            return provider(["2025-11-26"])("AAPL", date(2000, 1, 1), date(2025, 11, 28))[0]

        return SimpleNamespace(history=daily_history, history_metadata=metadata)

    monkeypatch.setattr(yfinance, "Ticker", ticker)
    path = tmp_path / "aapl.json"
    assert refresh(path, NOW, ticker="AAPL")["ticker"] == "AAPL"
    assert path.exists()


def test_legacy_spy_downloader_preserves_generic_cache(tmp_path):
    from equity_viewer.daily import refresh
    from qqq_viewer.spy_daily import refresh as refresh_spy

    path = tmp_path / "shared.json"
    source = provider(["2025-11-26"])
    refresh(path, NOW, ticker="AAPL", download=source)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="ticker"):
        refresh_spy(path, NOW, download=lambda ticker, **_: source(ticker, date(2000, 1, 1), date(2025, 11, 28))[0])
    assert path.read_bytes() == original
