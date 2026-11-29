"""Refresh a local daily snapshot for a U.S.-listed stock or ETF."""

import argparse
import json
import math
import re
import sys
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from pathlib import Path

from qqq_viewer.sessions import NEW_YORK
from qqq_viewer.spy_daily import DAILY_IDENTITY, START, _completed_dates, _normalize, _publish, _snapshot


US_EXCHANGES = frozenset({"ASE", "BATS", "BTS", "IEX", "NCM", "NGM", "NMS", "NYQ", "PCX"})
US_TIMEZONES = frozenset({"America/New_York", "US/Eastern"})
PRICE_FIELDS = ("open", "high", "low", "close", "volume")
INDICATOR_FIELDS = ("volume_sma_20", "ema_20", "upper", "lower")


def normalize_ticker(value: str) -> str:
    ticker = value.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*", ticker):
        raise ValueError("Use a U.S. Yahoo ticker such as AAPL, SPY, or BRK-B.")
    return ticker


def cache_path(ticker: str) -> Path:
    return Path("data") / f"{normalize_ticker(ticker).lower()}_daily.json"


def _validate_identity(snapshot: dict, ticker: str) -> None:
    expected = {**DAILY_IDENTITY, "ticker": ticker}
    if ticker == "SPY" and not expected.keys() & snapshot.keys():
        return  # The original SPY viewer also wrote untagged snapshots.
    if any(snapshot.get(key) != value for key, value in expected.items()):
        raise ValueError(f"Daily cache identity does not match Yahoo ticker {ticker}.")


def _session_day(value) -> str:
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected an ISO session date.")
    return value


def _finite(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def load_snapshot(path: Path, ticker: str) -> dict:
    ticker = normalize_ticker(ticker)
    try:
        snapshot = json.loads(path.read_bytes())
    except (ValueError, UnicodeError) as exc:
        raise ValueError(f"Malformed daily snapshot for {ticker}.") from exc
    if not isinstance(snapshot, dict):
        raise ValueError(f"Malformed daily snapshot for {ticker}.")
    _validate_identity(snapshot, ticker)
    try:
        through = _session_day(snapshot["through"])
        bars, missing = snapshot["bars"], snapshot["missing_sessions"]
        if not isinstance(bars, list) or not isinstance(missing, list):
            raise ValueError("Expected lists of bars and missing dates.")
        days = []
        for bar in bars:
            days.append(_session_day(bar["time"]))
            opening, high, low, close, volume = (bar[key] for key in PRICE_FIELDS)
            if (not all(_finite(value) for value in (opening, high, low, close, volume))
                    or not 0 < low <= min(opening, close) <= max(opening, close) <= high or volume < 0):
                raise ValueError("Invalid OHLCV.")
            if any(bar.get(key) is not None and not _finite(bar[key]) for key in INDICATOR_FIELDS):
                raise ValueError("Invalid stored indicator.")
        missing_days = [_session_day(day) for day in missing]
        if (days != sorted(set(days)) or missing_days != sorted(set(missing_days))
                or set(days) & set(missing_days) or any(day > through for day in days + missing_days)):
            raise ValueError("Dates are out of order, duplicated, or after the cache cutoff.")
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"Malformed daily snapshot for {ticker}.") from exc
    return snapshot


def _download(ticker: str, start: date, through: date):
    from yfinance import Ticker

    instrument = Ticker(ticker)
    frame = instrument.history(start=start.isoformat(), end=(through + timedelta(days=1)).isoformat(),
                               interval="1d", auto_adjust=False, actions=False, prepost=False)
    return frame, instrument.history_metadata


def refresh(path: Path, now: datetime, *, ticker: str, download: Callable | None = None) -> dict:
    ticker = normalize_ticker(ticker)
    dates = _completed_dates(now)
    if not dates:
        raise ValueError("No completed U.S. sessions in the requested range.")
    frame, metadata = (download or _download)(ticker, START, dates[-1])
    if (not isinstance(metadata, Mapping) or metadata.get("exchangeTimezoneName") not in US_TIMEZONES
            or metadata.get("exchangeName") not in US_EXCHANGES
            or metadata.get("instrumentType") not in ("EQUITY", "ETF")
            or metadata.get("symbol", ticker) != ticker):
        raise ValueError(f"{ticker} is not a supported U.S.-listed stock or ETF.")
    rows = _normalize(frame, set(dates), ticker)
    first = min(rows)
    snapshot = _snapshot([day for day in dates if day >= first], rows, ticker)
    _publish(path, snapshot, validate_identity=lambda previous: _validate_identity(previous, ticker))
    return snapshot


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m equity_viewer.daily", description=__doc__)
    parser.add_argument("--ticker", required=True, help="U.S. Yahoo symbol, for example AAPL, SPY, or BRK-B")
    parser.add_argument("--cache", type=Path, help="snapshot path (default: data/<ticker>_daily.json)")
    args = parser.parse_args()
    try:
        ticker = normalize_ticker(args.ticker)
        path = args.cache or cache_path(ticker)
        snapshot = refresh(path, datetime.now(NEW_YORK), ticker=ticker)
    except (OSError, ValueError) as exc:
        print(f"Refresh failed: {exc}", file=sys.stderr)
        return 1
    bars, missing = snapshot["bars"], snapshot["missing_sessions"]
    print(f"{ticker}: {len(bars):,} completed daily bars, {bars[0]['time']} through {bars[-1]['time']}.")
    print(f"U.S. calendar through {snapshot['through']}: {len(missing):,} missing sessions.")
    if missing:
        print("Missing: " + ", ".join(missing))
    print(f"Cache: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
