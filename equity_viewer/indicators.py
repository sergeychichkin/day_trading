"""Add viewer-only daily indicator values without changing the cache."""

from collections import deque
from decimal import Decimal

from equity_backtest.execution import WilderATR


RID_TOLERANCE = Decimal("0.01")
RID_MAX_SESSIONS = 25


def validate_periods(ema_period: int, atr_sma_period: int) -> None:
    if any(type(period) is not int or period < 1 for period in (ema_period, atr_sma_period)):
        raise ValueError("EMA and ATR SMA periods must be positive integers.")


def enrich(snapshot: dict, *, ema_period: int = 50, atr_sma_period: int = 60) -> dict:
    validate_periods(ema_period, atr_sma_period)
    missing = iter(snapshot["missing_sessions"])
    next_missing = next(missing, None)
    atr, ratios = WilderATR(20), deque()
    ema, seed = None, []
    rid_age = 0
    rid_up = rid_down = inside_upper = inside_lower = None
    bars = []
    for bar in snapshot["bars"]:
        if next_missing is not None and next_missing < bar["time"]:
            while next_missing is not None and next_missing < bar["time"]:
                next_missing = next(missing, None)
            atr = WilderATR(20)
            ratios.clear()
            ema, seed = None, []
            rid_age = 0

        close = bar["close"]
        if 0 < rid_age < RID_MAX_SESSIONS and inside_lower < Decimal(str(close)) < inside_upper:
            rid_age += 1
        else:
            rid_up, rid_down = bar["high"], bar["low"]
            inside_upper = Decimal(str(rid_up)) - RID_TOLERANCE
            inside_lower = Decimal(str(rid_down)) + RID_TOLERANCE
            rid_age = 1
        atr20 = atr.update_prices(bar["high"], bar["low"], close)
        percent = 100 * (atr20 / close) if atr20 is not None else None
        if percent is not None:
            if len(ratios) == atr_sma_period:
                ratios.popleft()
            ratios.append(percent)
        if ema is None:
            seed.append(close)
            if len(seed) == ema_period:
                ema = sum(seed) / ema_period
        else:
            ema += (close - ema) * (2 / (ema_period + 1))
        volume_sma = bar.get("volume_sma_20")
        bars.append({
            **bar,
            "volume_ratio": bar["volume"] / volume_sma if volume_sma and volume_sma > 0 else None,
            "atr_close_pct": percent,
            "body_atr20": abs(close - bar["open"]) / atr20 if atr20 else None,
            "atr_close_sma": sum(ratios) / atr_sma_period if len(ratios) == atr_sma_period else None,
            "extra_ema": ema,
            "rid_up": rid_up,
            "rid_down": rid_down,
            "rid_days": rid_age - 1,
        })
    return {**snapshot, "bars": bars}
