"""Serve one cached U.S. stock or ETF as a local daily chart."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from equity_backtest.report_5m import CHART_LIBRARY
from qqq_viewer.server import STATIC as LEGACY_STATIC

from .chart_assets import DAILY_STATIC as STATIC, daily_chart_markup
from .daily import cache_path, load_snapshot, normalize_ticker
from .indicators import enrich, validate_periods


ASSETS = {
    "/static/daily.js": (STATIC / "daily.js", "application/javascript; charset=utf-8"),
    "/static/daily-chart.js": (STATIC / "daily-chart.js", "application/javascript; charset=utf-8"),
    "/static/daily.css": (STATIC / "daily.css", "text/css; charset=utf-8"),
    "/static/style.css": (LEGACY_STATIC / "style.css", "text/css; charset=utf-8"),
    "/static/vendor/lightweight-charts.js": (CHART_LIBRARY, "application/javascript"),
}


def make_server(port: int, *, ticker: str, cache: Path | None = None,
                ema_period: int = 50, atr_sma_period: int = 60) -> ThreadingHTTPServer:
    ticker = normalize_ticker(ticker)
    validate_periods(ema_period, atr_sma_period)
    path_to_cache = (cache or cache_path(ticker)).resolve()
    view_info = {
        "ticker": ticker,
        "settings": {"ema_period": ema_period, "atr_sma_period": atr_sma_period},
        "cache_override": str(cache) if cache is not None else None,
    }

    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def json(self, status, value):
            self.respond(status, "application/json; charset=utf-8",
                         json.dumps(value, separators=(",", ":"), allow_nan=False).encode())

        def do_GET(self):
            try:
                path = urlsplit(self.path).path
                if path == "/":
                    self.send_response(302)
                    self.send_header("Location", "/daily")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                elif path == "/daily":
                    page = (STATIC / "daily.html").read_text(encoding="utf-8")
                    self.respond(200, "text/html; charset=utf-8",
                                 page.replace("{{DAILY_CHART}}", daily_chart_markup()).encode("utf-8"))
                elif path == "/api/daily":
                    try:
                        snapshot = load_snapshot(path_to_cache, ticker)
                    except FileNotFoundError:
                        snapshot = {"bars": [], "missing_sessions": [], "through": None}
                    else:
                        snapshot = enrich(snapshot, ema_period=ema_period, atr_sma_period=atr_sma_period)
                    self.json(200, {**snapshot, **view_info})
                elif path in ASSETS:
                    asset, content_type = ASSETS[path]
                    self.respond(200, content_type, asset.read_bytes())
                else:
                    self.json(404, {"error": "Page not found."})
            except ValueError as exc:
                self.json(400, {"error": str(exc)})
            except OSError as exc:
                self.log_error("%s", exc)
                self.json(503, {"error": "The local viewer could not read its cache or chart assets."})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m equity_viewer.server", description=__doc__)
    parser.add_argument("--ticker", required=True, help="U.S. Yahoo symbol, for example AAPL, SPY, or BRK-B")
    parser.add_argument("--cache", type=Path, help="snapshot path (default: data/<ticker>_daily.json)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--ema-period", type=int, default=50, help="additional close EMA period (default: 50)")
    parser.add_argument("--atr-sma-period", type=int, default=60, help="ATR/Close %% SMA period (default: 60)")
    args = parser.parse_args()
    try:
        ticker = normalize_ticker(args.ticker)
        server = make_server(args.port, ticker=ticker, cache=args.cache, ema_period=args.ema_period,
                             atr_sma_period=args.atr_sma_period)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    with server:
        print(f"{ticker} daily viewer at http://127.0.0.1:{server.server_port}/daily", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
