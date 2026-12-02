"""Attribute realized results to the entries that filled in a shared replay."""

import math


def closed_trade_stats(trades: list[dict]) -> dict:
    gains = math.fsum(trade["pnl"] for trade in trades if trade["pnl"] > 0)
    losses = math.fsum(-trade["pnl"] for trade in trades if trade["pnl"] < 0)
    return {
        "trades": len(trades),
        "net_pnl": math.fsum(trade["pnl"] for trade in trades),
        "win_rate": 100 * sum(trade["pnl"] > 0 for trade in trades) / len(trades) if trades else None,
        "profit_factor": gains / losses if losses else ("infinite" if gains else None),
        "ambiguous": sum(trade["ambiguous"] for trade in trades),
        **{key: sum(trade[key] for trade in trades) for key in ("commission", "slippage", "gap_slippage")},
    }


def entry_breakdown(case: dict) -> list[dict]:
    by_entry: dict[int, list[dict]] = {}
    for trade in case["trades"]:
        by_entry.setdefault(trade.get("entry_number", 1), []).append(trade)
    position = case.get("open_position")
    open_entry = position.get("entry_number", 1) if position is not None else None
    if open_entry is not None:
        by_entry.setdefault(open_entry, [])
    return [
        {"entry_number": number, **closed_trade_stats(trades), "open_position": number == open_entry}
        for number, trades in sorted(by_entry.items())
    ]
