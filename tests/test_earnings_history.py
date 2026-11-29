import json
from datetime import date

from equity_backtest.acquisition_archive import Archive


FLOOR = date(2007, 1, 1)
THROUGH = date(2026, 11, 27)


def page(*rows):
    return {"status": "page", "rows": [{"source_date": d, "qualifiers": list(q)} for d, *q in rows]}


def test_historical_dates_filter_and_deduplicate():
    from equity_backtest.earnings_history import historical_dates

    response = page(("2010-06-03T23:00:00-04:00",), ("2010-06-03",), ("2012-01-06", "Estimate"),
                    ("2026-11-28",), ("2006-09-01",), ("2009-03-17", "Earnings"), ("broken",),
                    ("2014-01-02", "Earnings Call"), ("2014-01-03", "Meeting"))
    assert historical_dates(response["rows"], FLOOR, THROUGH) == ["2009-03-17", "2010-06-03"]


def test_pages_resume_and_stop_on_repeat(tmp_path, monkeypatch):
    from equity_backtest import earnings_history as m

    archive = Archive(tmp_path)
    first = page(("2015-03-02",), ("2025-10-28",))
    archive.save("GOOGL", m.SOURCE, "0", first)
    calls = []

    def fetch(ticker, offset):
        calls.append((ticker, offset))
        return first

    monkeypatch.setattr(m, "download_earnings_page", fetch)
    m.collect_earnings(archive, ["GOOGL"], FLOOR, THROUGH)
    m.collect_earnings(archive, ["GOOGL"], FLOOR, THROUGH)
    assert calls == [("GOOGL", 100)]
    assert (tmp_path / "earnings/GOOGL.csv").read_text().splitlines() == ["earnings_date", "2015-03-02", "2025-10-28"]
    record = json.loads((tmp_path / "earnings/coverage.json").read_bytes())["GOOGL"]
    assert record["stop_reason"] == "repeated_page" and record["count"] == 2


def test_missing_or_failed_yahoo_page_records_partial_coverage(tmp_path, monkeypatch):
    from equity_backtest import earnings_history as m

    archive = Archive(tmp_path)
    for ticker in ("TSLA", "GOOGL"):
        archive.save(ticker, m.SOURCE, "0", page(("2010-11-09",)))
    monkeypatch.setattr(m, "sleep", lambda _: None)
    monkeypatch.setattr(m, "download_earnings_page", lambda ticker, _: {"status":
                        "no_table" if ticker == "TSLA" else "provider_error"})
    m.collect_earnings(archive, ["TSLA", "GOOGL"], FLOOR, THROUGH)
    records = json.loads((tmp_path / "earnings/coverage.json").read_bytes())
    assert records["TSLA"]["stop_reason"] == "no_table"
    assert records["GOOGL"]["stop_reason"] == "provider_error"
    assert all(record["count"] == 1 and record["first"] == "2010-11-09" for record in records.values())
    assert len(archive.responses("GOOGL", m.SOURCE, "100")) == 3


def test_exhausted_provider_error_can_recover_on_explicit_resume(tmp_path, monkeypatch):
    from equity_backtest import earnings_history as m

    archive = Archive(tmp_path)
    for _ in range(3):
        archive.save("GOOGL", m.SOURCE, "0", {"status": "provider_error"})
    monkeypatch.setattr(m, "download_earnings_page", lambda ticker, offset: page(("2006-10-01",), ("2026-10-25",)))
    m.collect_earnings(archive, ["GOOGL"], FLOOR, THROUGH)
    assert len(archive.responses("GOOGL", m.SOURCE, "0")) == 4
    assert (tmp_path / "earnings/GOOGL.csv").read_text().splitlines() == ["earnings_date", "2026-10-25"]


def test_stock_earnings_csv_is_reconciled_against_archived_pages(tmp_path):
    import pytest
    from equity_backtest import earnings_history as m

    archive = Archive(tmp_path)
    archive.save("GOOGL", m.SOURCE, "0", page(("2026-10-25",), ("2006-10-01",)))
    m.collect_earnings(archive, ["GOOGL"], FLOOR, THROUGH)
    assert m.validate_earnings(archive, ["GOOGL"], FLOOR, THROUGH)["GOOGL"]["count"] == 1
    (tmp_path / "earnings/GOOGL.csv").write_text("earnings_date\n")
    with pytest.raises(ValueError, match="archived earnings pages"):
        m.validate_earnings(archive, ["GOOGL"], FLOOR, THROUGH)


def test_earnings_requires_pagination_capable_yfinance(monkeypatch):
    import pytest
    import yfinance as yf
    from equity_backtest.earnings_history import check_earnings_support

    monkeypatch.setattr(yf.Ticker, "get_earnings_dates", lambda self, limit=12: None)
    with pytest.raises(ValueError, match="upgrade yfinance"):
        check_earnings_support()
