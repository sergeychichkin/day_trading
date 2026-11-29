"""Archive Yahoo earnings pages and export historical announcement dates."""

import json
from datetime import datetime, timezone
from inspect import signature
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep

from .acquisition_archive import atomic_json


SOURCE = "yahoo_earnings"
PAGE_SIZE = 100
MAX_PAGES = 32
QUALIFIER_COLUMNS = {"event type", "status", "type"}
EXCLUDED_LABELS = {"upcoming", "estimate", "estimated", "projected", "scheduled", "tentative", "expected",
                   "call", "meeting", "conference"}


def check_earnings_support():
    import yfinance as yf

    if "offset" not in signature(yf.Ticker.get_earnings_dates).parameters:
        raise ValueError("Stock earnings require a paginated get_earnings_dates API. Please upgrade yfinance.")


def download_earnings_page(ticker, offset):
    import pandas as pd
    import yfinance as yf

    receipt = {"limit": PAGE_SIZE, "offset": offset, "version": yf.__version__,
               "requested_at": datetime.now(timezone.utc).isoformat()}
    try:
        frame = yf.Ticker(ticker).get_earnings_dates(limit=PAGE_SIZE, offset=offset)
        if frame is None:
            return {**receipt, "status": "no_table"}
        columns = [column for column in frame if str(column).casefold().strip() in QUALIFIER_COLUMNS]
        rows = [{"source_date": index.isoformat() if hasattr(index, "isoformat") else str(index),
                 "qualifiers": [str(row[column]) for column in columns if not pd.isna(row[column])]}
                for index, row in frame.iterrows()]
        return {**receipt, "status": "page" if rows else "empty_page", "rows": rows}
    except Exception as error:
        return {**receipt, "status": "provider_error", "detail": f"{type(error).__name__}: {error}"}


def provider_date(row):
    try:
        # Yahoo's date in its reported timezone, without shifting to UTC.
        return datetime.fromisoformat(row["source_date"]).date()
    except (KeyError, TypeError, ValueError):
        return None


def historical_dates(rows, floor, through):
    days = set()
    for row in rows:
        day = provider_date(row)
        qualifiers = {word for label in row["qualifiers"] for word in label.casefold().split()}
        if day is not None and floor <= day <= through and not qualifiers & EXCLUDED_LABELS:
            days.add(day.isoformat())
    return sorted(days)


def get_page(archive, ticker, offset):
    key = str(offset)
    attempts = archive.responses(ticker, SOURCE, key)
    for delay in (0, 2, 8):
        if attempts and attempts[-1]["status"] != "provider_error":
            break
        if delay:
            sleep(delay)
        response = download_earnings_page(ticker, offset)
        archive.save(ticker, SOURCE, key, response)
        attempts.append(response)
    return attempts[-1]


def archived_page(archive, ticker, offset):
    attempts = archive.responses(ticker, SOURCE, str(offset))
    return attempts[-1] if attempts else {"status": "unattempted"}


def collect_symbol(archive, ticker, floor, through, read_page):
    rows, seen = [], set()
    for index in range(MAX_PAGES):
        offset = index * PAGE_SIZE
        page = read_page(archive, ticker, offset)
        reason = page["status"]
        if reason != "page":
            break
        page_rows = page["rows"]
        page_key = frozenset((row["source_date"], tuple(row["qualifiers"])) for row in page_rows)
        if page_key in seen:
            reason = "repeated_page"
            break
        seen.add(page_key)
        rows.extend(page_rows)
        dated = [day for row in page_rows if (day := provider_date(row)) is not None]
        if dated and dated == sorted(dated, reverse=True) and dated[-1] <= floor:
            reason = "floor_reached"
            break
    else:
        reason = "page_limit"
    dates = historical_dates(rows, floor, through)
    return dates, {"stop_reason": reason, "count": len(dates), "pages_with_rows": len(seen),
                   "first": dates[0] if dates else None, "last": dates[-1] if dates else None}


def earnings_csv(dates):
    return "earnings_date\n" + "".join(day + "\n" for day in dates)


def validate_earnings(archive, tickers, floor, through):
    folder = archive.path.parent / "earnings"
    coverage_file = folder / "coverage.json"
    if not coverage_file.is_file():
        return {}
    coverage = json.loads(coverage_file.read_bytes())
    if coverage.keys() != set(tickers):
        raise ValueError("Earnings coverage does not match the frozen roster.")
    for ticker in tickers:
        dates, expected = collect_symbol(archive, ticker, floor, through, archived_page)
        if (expected["stop_reason"] == "unattempted" or coverage[ticker] != expected
                or (folder / f"{ticker}.csv").read_bytes() != earnings_csv(dates).encode()):
            raise ValueError(f"{ticker} earnings artifacts disagree with the archived earnings pages.")
    return coverage


def collect_earnings(archive, tickers, floor, through):
    folder = archive.path.parent / "earnings"
    folder.mkdir(exist_ok=True)
    coverage = {}
    for ticker in tickers:
        dates, record = collect_symbol(archive, ticker, floor, through, get_page)
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=folder, delete=False) as temporary:
            path = Path(temporary.name)
            try:
                temporary.write(earnings_csv(dates))
                temporary.close()
                path.replace(folder / f"{ticker}.csv")
            finally:
                temporary.close()
                path.unlink(missing_ok=True)
        coverage[ticker] = record
        print(f"Earnings {ticker}: {record['count']} dates, {record['stop_reason']}", flush=True)
    atomic_json(folder / "coverage.json", coverage)
