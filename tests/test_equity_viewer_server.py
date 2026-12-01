import json
from contextlib import contextmanager
from datetime import date
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from equity_backtest.history_5m import sessions


def series(count=80, *, missing=(), flat=False):
    days = [str(session.date) for session in sessions(date(2025, 8, 1), date(2026, 6, 1))]
    retained = [day for day in days if day not in missing][:count]
    bars = [
        {"time": day, "open": 100 if flat else 98, "high": 100 if flat else 102,
         "low": 100 if flat else 98, "close": 100, "volume": 0 if flat else 100,
         "volume_sma_20": (0 if flat else 100) if index >= 19 else None}
        for index, day in enumerate(retained)
    ]
    return {"ticker": "AAPL", "schema": "yahoo-daily-v1", "source": "Yahoo Finance",
            "bars": bars, "missing_sessions": list(missing), "through": bars[-1]["time"]}


@contextmanager
def running_daily_server(**kwargs):
    from equity_viewer.server import make_server

    with make_server(0, **kwargs) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def test_indicator_formulas_and_window_boundaries():
    from equity_viewer.indicators import enrich

    snapshot = series()
    snapshot["bars"][50].update(high=104, close=103)
    unchanged = series()
    bars = enrich(unchanged)["bars"]
    assert "atr_close_pct" not in unchanged["bars"][-1]
    assert bars[18]["atr_close_pct"] is None
    assert [bars[19][key] for key in ("volume_ratio", "atr_close_pct", "body_atr20")] == [1, 4, 0.5]
    assert [bar["atr_close_sma"] for bar in bars[77:79]] == [None, 4]
    assert [bar["extra_ema"] for bar in bars[48:50]] == [None, 100]
    assert enrich(snapshot)["bars"][50]["extra_ema"] == pytest.approx(100 + 6 / 51)
    custom = enrich(unchanged, ema_period=3, atr_sma_period=2)["bars"]
    assert [bar["extra_ema"] for bar in custom[1:3]] == [None, 100]
    assert [bar["atr_close_sma"] for bar in custom[19:21]] == [None, 4]


def test_indicators_reset_at_missing_session_not_holiday():
    from equity_viewer.indicators import enrich

    snapshot = series(missing=["2025-09-05"])
    data = {bar["time"]: bar for bar in enrich(snapshot, ema_period=3, atr_sma_period=2)["bars"]}
    assert data["2025-09-02"]["atr_close_pct"] == 4  # Across Labor Day and a new month.
    assert data["2025-09-04"]["atr_close_sma"] == 4
    assert data["2025-09-08"]["atr_close_pct"] is None
    assert data["2025-09-08"]["extra_ema"] is None
    assert data["2025-09-10"]["extra_ema"] == 100


def test_flat_zero_denominators():
    from equity_viewer.indicators import enrich

    bar = enrich(series(flat=True))["bars"][-1]
    assert bar["atr_close_pct"] == bar["atr_close_sma"] == 0
    assert bar["body_atr20"] is None and bar["volume_ratio"] is None


@pytest.mark.parametrize(("close", "expected"), [
    (101.99, (104, 96)), (98.01, (104, 96)),
    (101.9899, (102, 98)), (98.0101, (102, 98)),
    (104, (104, 96)), (96, (104, 96)),
])
def test_rid_strict_cent_boundaries(close, expected):
    from equity_viewer.indicators import enrich

    snapshot = series(count=2)
    snapshot["bars"][1].update(high=104, low=96, close=close)
    last = enrich(snapshot)["bars"][-1]
    assert (last["rid_up"], last["rid_down"]) == expected
    assert last["rid_days"] == (1 if expected == (102, 98) else 0)
    assert "rid_up" not in snapshot["bars"][1]


def test_rid_resets_after_25_sessions_and_after_a_gap():
    from equity_viewer.indicators import enrich

    snapshot = series(count=27)
    snapshot["bars"][25].update(high=104, low=96)
    bars = enrich(snapshot)["bars"]
    assert all((bar["rid_up"], bar["rid_down"]) == (102, 98) for bar in bars[:25])
    assert all((bar["rid_up"], bar["rid_down"]) == (104, 96) for bar in bars[25:])
    assert [bar["rid_days"] for bar in bars] == [*range(25), 0, 1]

    gap_snapshot = series(count=3)
    missing = gap_snapshot["bars"].pop(1)
    gap_snapshot["missing_sessions"] = [missing["time"]]
    gap_snapshot["bars"][-1].update(high=104, low=96)
    last = enrich(gap_snapshot)["bars"][-1]
    assert (last["rid_up"], last["rid_down"]) == (104, 96)
    assert last["rid_days"] == 0


def test_api_serves_custom_settings_read_only(tmp_path):
    from equity_viewer.server import make_server

    with pytest.raises(ValueError, match="positive"):
        make_server(0, ticker="AAPL", ema_period=0)

    path = tmp_path / "daily space.json"
    with running_daily_server(cache=path, ticker="aapl", ema_period=3, atr_sma_period=2) as url:
        endpoint = f"{url}/api/daily"
        with urlopen(endpoint) as response:
            empty = json.load(response)
        assert empty["ticker"] == "AAPL" and empty["bars"] == [] and empty["through"] is None
        assert empty["cache_override"] == str(path)
        assert empty["settings"] == {"ema_period": 3, "atr_sma_period": 2}
        original = json.dumps(series()).encode()
        path.write_bytes(original)
        with urlopen(endpoint) as response:
            assert response.headers["Cache-Control"] == "no-store"
            payload = json.load(response)
        assert payload["bars"][2]["extra_ema"] == 100
        assert payload["bars"][20]["atr_close_sma"] == 4
        assert path.read_bytes() == original
        path.write_text(json.dumps(dict(series(), ticker="SPY")), encoding="utf-8")
        with pytest.raises(HTTPError) as error:
            urlopen(endpoint)
        assert error.value.code == 400
        assert "bars" not in json.load(error.value)
