"""Prepare local chart annotations and daily data for the replay report."""

import csv
from datetime import date, timedelta
from math import isfinite
from pathlib import Path

from pandas import Timestamp

from .history_5m import sessions
from .indicators import enrich

_CALENDAR_FIRST = Timestamp.min.date() + timedelta(days=1)
_CALENDAR_LAST = Timestamp.max.date() - timedelta(days=1)
PRICE_FIELDS = ("open", "high", "low", "close", "volume")
INDICATOR_FIELDS = ("volume_sma_20", "ema_20", "upper", "lower")


def _date_or_none(value):
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.isoformat() == value and _CALENDAR_FIRST <= day <= _CALENDAR_LAST else None


def stock_earnings_dates(intraday_cache: Path, ticker: str) -> list[str]:
    root = next((parent for parent in intraday_cache.parents if parent.name == "stock_history"), None)
    if root is None:
        return []
    dates = set()
    for path in root.glob(f"*/earnings/{ticker}.csv"):
        try:
            with path.open(encoding="utf-8-sig", newline="") as file:
                rows = csv.reader(file)
                if next(rows, None) != ["earnings_date"]:
                    continue
                valid = {row[0] for row in rows if len(row) == 1 and _date_or_none(row[0]) is not None}
        except (OSError, UnicodeError, csv.Error):
            continue
        dates.update(valid)
    return sorted(dates)


def _finite(value) -> bool:
    return type(value) in (int, float) and isfinite(value)


def _chart_bar(row):
    opening, high, low, close, volume = (row.get(key) for key in PRICE_FIELDS)
    try:
        valid = all(_finite(value) for value in (opening, high, low, close, volume))
    except OverflowError:
        return None
    if not valid or not 0 < low <= min(opening, close) <= max(opening, close) <= high or volume < 0:
        return None
    bar = {key: row[key] for key in ("time", *PRICE_FIELDS)}
    for key in INDICATOR_FIELDS:
        if key in row:
            value = row[key]
            try:
                bar[key] = value if _finite(value) else None
            except OverflowError:
                bar[key] = None
    if "ema_direction" in row:
        direction = row["ema_direction"]
        bar["ema_direction"] = direction if direction in ("up", "down", "neutral") else None
    return bar


def daily_report_snapshot(rows, cutoff, start: date, end: date, *, ema_period: int, atr_sma_period: int) -> dict:
    dated = {day: row for stamp, row in rows.items() if (day := _date_or_none(stamp)) is not None}
    first_row = min(dated, default=start)
    last_row = max(dated, default=None)
    declared = _date_or_none(cutoff)
    through = declared if declared is not None and (last_row is None or declared >= last_row) else last_row
    first = min(first_row, start - timedelta(days=45))
    context_end = end + timedelta(days=90)
    try:
        calendar = sessions(first, max(through or end, context_end))
    except (ValueError, OverflowError):
        through = last_row
        calendar = sessions(first, max(through or end, context_end))
    dates = [session.date.isoformat() for session in calendar]
    bars = []
    missing = []
    for session in calendar:
        day = session.date
        if through is None or not first_row <= day <= through:
            continue
        row = dated.get(day)
        bar = _chart_bar(row) if row is not None else None
        if bar is None:
            missing.append(day.isoformat())
        else:
            bars.append(bar)
    snapshot = {"bars": bars, "missing_sessions": missing, "through": through.isoformat() if through else None,
                "session_dates": dates, "settings": {"ema_period": ema_period, "atr_sma_period": atr_sma_period}}
    enriched = enrich(snapshot, ema_period=ema_period, atr_sma_period=atr_sma_period)
    for bar in enriched["bars"]:
        for key, value in bar.items():
            if isinstance(value, float) and not isfinite(value):
                bar[key] = None
    return enriched
