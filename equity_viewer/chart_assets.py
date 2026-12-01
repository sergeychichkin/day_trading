"""Shared assets for the daily viewer and offline replay report."""

from pathlib import Path


DAILY_STATIC = Path(__file__).with_name("static")


def daily_chart_markup(prefix: str = "", *, show_rid_toggle: bool = True) -> str:
    rid_toggle = (
        '<label class="rid-toggle"><input id="{{PREFIX}}toggle-rid" type="checkbox" checked> RID [LazyBear]</label>'
        if show_rid_toggle else ""
    )
    template = (DAILY_STATIC / "daily-chart.html").read_text(encoding="utf-8")
    return template.replace("{{RID_TOGGLE}}", rid_toggle).replace("{{PREFIX}}", prefix)
