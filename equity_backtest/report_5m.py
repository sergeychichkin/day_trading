"""Write a standalone five-minute replay report."""

import html
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from .performance import entry_breakdown

STATIC = Path(__file__).with_name("static")
CHART_LIBRARY = STATIC / "vendor" / "lightweight-charts.js"
TOKENS = re.compile(r"\{\{(TITLE|HEADING|CSS|PAYLOAD|LIBRARY|SCRIPT|DAILY_CSS|DAILY_MARKUP|DAILY_PAYLOAD|DAILY_SCRIPT)\}\}")


def _validate_windows_output_name(path) -> None:
    name = os.fspath(path)
    remainder = name[2:] if re.match(r"^[A-Za-z]:", name) else name
    if ":" in remainder:
        raise ValueError("The report path cannot use Windows alternate data streams.")
    if os.path.isreserved(name):
        raise ValueError("The report path contains a reserved or invalid Windows name.")


def _script_json(value) -> str:
    return json.dumps(value, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")


def write_report(path: Path, data: dict, *, replace_existing: bool = False) -> None:
    if os.name == "nt":
        _validate_windows_output_name(path)
    entries = sorted({str(number) for case in data["scenarios"] for number in case.get("entry_numbers", [1])})
    if not entries:
        heading = "Five-Minute Backtest"
    elif len(entries) == 1:
        heading = f"Five-Minute Entry {entries[0]} Backtest"
    else:
        names = ", ".join(entries[:-1]) + (", and " if len(entries) > 2 else " and ") + entries[-1]
        heading = f"Five-Minute Entries {names} Backtest"
    if data.get("direction") == "short":
        heading = heading.replace("Five-Minute", "Five-Minute Short", 1)
    scenarios = [
        {**case, "label": "Combined", "entry_breakdown": entry_breakdown(case)}
        if case["id"] == "trailing_stop" else case
        for case in data["scenarios"]
    ]
    values = {
        "TITLE": html.escape(f'{data["ticker"]} {heading}'),
        "HEADING": html.escape(heading),
        "CSS": (STATIC / "report-5m.css").read_text(encoding="utf-8-sig"),
        "LIBRARY": CHART_LIBRARY.read_text(encoding="utf-8-sig"),
        "SCRIPT": (STATIC / "report-5m.js").read_text(encoding="utf-8-sig"),
        "PAYLOAD": _script_json({**{key: value for key, value in data.items() if key != "daily_chart"},
                                 "scenarios": scenarios}),
        "DAILY_PAYLOAD": _script_json(data.get("daily_chart")),
        "DAILY_MARKUP": (STATIC / "daily-chart.html").read_text(encoding="utf-8").replace("{{PREFIX}}", "daily-"),
        "DAILY_CSS": (STATIC / "daily.css").read_text(encoding="utf-8-sig"),
        "DAILY_SCRIPT": (STATIC / "daily-chart.js").read_text(encoding="utf-8-sig"),
    }
    template = (STATIC / "report-5m.html").read_text(encoding="utf-8-sig")
    report = TOKENS.sub(lambda match: values[match[1]], template)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not replace_existing:
        with path.open("x", encoding="utf-8") as file:
            file.write(report)
        return

    file = NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    temporary = Path(file.name)
    try:
        with file:
            file.write(report)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
