"""Replay five-minute entries against verified local US equity history."""

import argparse
import hashlib
import json
import math
import os
import re
import sqlite3
import struct
import sys
import tomllib
import warnings
from collections import Counter, deque
from dataclasses import asdict, dataclass, fields, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from tempfile import NamedTemporaryFile

from .execution import WilderATR, commission
from .indicators import RID_MAX_SESSIONS
from .market_time import NEW_YORK
from .performance import closed_trade_stats, entry_breakdown
from .replay_5m import (
    AccountSettings, Direction, Entry2Settings, Entry3Prior, Entry3Settings, Entry4Prior, Entry4Settings,
    Entry5Settings, Entry5Signal, EntrySettings, ShortEntry2Settings, ShortEntry2Signal, StopCandidate, prepare_entry5,
    prepare_short_entry2, qualify_entry2_prior, replay_day, session_vwap_totals,
)
from .report_5m import _validate_windows_output_name
from .report_data import daily_report_snapshot, stock_earnings_dates
from .snapshot import SQLITE_SIDECARS, read_snapshot
from .history_5m import BAR_FIELDS, STEP, FiveMinuteBar, expected_times, normalize_bar, publication, sessions
SPY_CONTRACT = 756733
TICKER = re.compile(r"[A-Z0-9]+(?:[.-][A-Z0-9]+)*")
INPUT_KEYS = {"ticker", "contract_id", "intraday_cache", "daily_cache"}
SETTINGS_TABLES = {"entry1", "entry2", "entry3", "entry4", "entry5", "account", "exits",
                   "exit3", "exit4", "exit5", "chart"}
BAR_FINGERPRINT = struct.Struct("!q6d?")
LEGACY_SPY_DAILY_SHA256 = "b955d740c3111250be921f84ecbffd72c37fe2fda8c8c255496a9a27918e9577"
LEGACY_EXIT_LABELS = {"same_day_close": "Same-day close", "next_session_open": "Next-session open"}
TRADE_CHART_SESSIONS_BEFORE = 2
TRADE_CHART_SESSIONS_AFTER = 20


@dataclass(frozen=True)
class ChartSettings:
    high_atr_multiplier: float = 0.25
    low_atr_multiplier: float = 0.5
    daily_ema_period: int = 50
    daily_atr_sma_period: int = 60


@dataclass(frozen=True)
class DailyStopSettings:
    lookback: int = 4
    atr_multiplier: float = 0.25


@dataclass(frozen=True)
class BacktestSettings:
    ticker: str
    intraday_cache: Path
    daily_cache: Path
    entry: EntrySettings
    account: AccountSettings
    same_day_close: bool
    next_session_open: bool
    trailing_stop: bool = False
    chart: ChartSettings = ChartSettings()
    exit4: bool = False
    exit5: bool = False
    exit3_max_holding_days: int = 9
    exit4_settings: DailyStopSettings = DailyStopSettings()
    exit5_settings: DailyStopSettings = DailyStopSettings()
    contract_id: int | None = None
    entry2: Entry2Settings = Entry2Settings()
    entry3: Entry3Settings = Entry3Settings()
    entry4: Entry4Settings = Entry4Settings()
    entry5: Entry5Settings = Entry5Settings()
    direction: Direction = "long"
    short_entry2: ShortEntry2Settings = ShortEntry2Settings()

    @property
    def managed_entry2(self) -> bool:
        return self.entry2.enabled and (self.trailing_stop or self.exit4 or self.exit5)

    @property
    def managed_entry3(self) -> bool:
        return self.entry3.enabled and (self.trailing_stop or self.exit4 or self.exit5)

    @property
    def managed_entry4(self) -> bool:
        return self.entry4.enabled and (self.trailing_stop or self.exit4 or self.exit5)

    @property
    def managed_entries(self) -> list[int]:
        entry2_enabled = self.short_entry2.enabled if self.direction == "short" else self.managed_entry2
        enabled = ((1, self.entry.enabled), (2, entry2_enabled), (3, self.managed_entry3),
                   (4, self.managed_entry4), (5, self.entry5.enabled))
        return [number for number, active in enabled if active]


def _table(config, name, allowed):
    section = config.get(name, {})
    if not isinstance(section, dict) or set(section) - set(allowed):
        raise ValueError(f"Unexpected settings in [{name}].")
    return section.copy()


def _numeric(value, key):
    if type(value) not in (int, float, Decimal):
        raise ValueError(f"{key} must be a finite number.")
    try:
        number = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"{key} must be a finite number.") from exc
    if not math.isfinite(number):
        raise ValueError(f"{key} must be a finite number.")
    return number


def _parse_entry_times(values, keys):
    for key in keys:
        if key in values and not isinstance(values[key], time):
            try:
                values[key] = time.fromisoformat(values[key])
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{key} must be a five-minute New York candle time.") from exc


def _validate_entry_window(start, end):
    if any(t.tzinfo is not None or t.second or t.microsecond or t.minute % 5 for t in (start, end)):
        raise ValueError("Use five-minute New York candle times without seconds or a time-zone offset.")
    if not time(9, 30) <= start <= end <= time(15, 55):
        raise ValueError("Entry window must be ordered and inside the 09:30–15:55 regular candle starts.")


def _settings_entry(values):
    _parse_entry_times(values, ("entry1_start_time", "entry1_end_time"))
    _validate_rid_limit(values, "entry1")
    if "entry_atr_buffer" in values:
        values["entry_atr_buffer"] = _numeric(values["entry_atr_buffer"], "entry_atr_buffer")
        if values["entry_atr_buffer"] < 0:
            raise ValueError("entry_atr_buffer cannot be negative.")
    entry = EntrySettings(**values)
    if type(entry.enabled) is not bool:
        raise ValueError("entry1.enabled must be a boolean.")
    _validate_entry_window(entry.entry1_start_time, entry.entry1_end_time)
    return entry


def _settings_entry2(data):
    values = _table(data, "entry2", [field.name for field in fields(Entry2Settings)] + ["stop_atr_buffer"])
    _validate_rid_limit(values, "entry2")
    if "stop_atr_buffer" in values:
        del values["stop_atr_buffer"]
        warnings.warn("entry2.stop_atr_buffer is ignored. Entry 2 uses the previous session's Daily Upper.",
                      UserWarning, stacklevel=3)
    _parse_entry_times(values, ("start_time", "end_time"))
    for key in ("min_volume_ratio", "entry_atr_buffer"):
        if key in values:
            values[key] = _numeric(values[key], f"entry2.{key}")
            if values[key] < 0:
                raise ValueError(f"entry2.{key} cannot be negative.")
    entry = Entry2Settings(**values)
    if type(entry.enabled) is not bool:
        raise ValueError("entry2.enabled must be a boolean.")
    _validate_entry_window(entry.start_time, entry.end_time)
    return entry


def _days(value, key):
    if type(value) is not int or value < 1:
        raise ValueError(f"{key} must be a positive integer.")
    return value


def _validate_rid_limit(values: dict, name: str) -> None:
    if "max_days_in_rid_range" in values:
        limit = values["max_days_in_rid_range"]
        if type(limit) is not int or limit < 0:
            raise ValueError(f"{name}.max_days_in_rid_range must be a nonnegative integer.")


def _parse_ema_entry_order_settings(values, name):
    _parse_entry_times(values, ("start_time",))
    _validate_rid_limit(values, name)
    for key in ("enabled", "next_day_entry"):
        if key in values and type(values[key]) is not bool:
            raise ValueError(f"{name}.{key} must be a boolean.")
    if "entry_atr_buffer" in values:
        buffer = _numeric(values["entry_atr_buffer"], f"{name}.entry_atr_buffer")
        if buffer < 0:
            raise ValueError(f"{name}.entry_atr_buffer cannot be negative.")
        values["entry_atr_buffer"] = buffer
    if "start_time" in values:
        _validate_entry_window(values["start_time"], time(15, 55))


def _settings_entry3(data):
    values = _table(data, "entry3", [field.name for field in fields(Entry3Settings)])
    _parse_ema_entry_order_settings(values, "entry3")
    for key in ("ema_period", "atr_sma_period"):
        if key in values:
            values[key] = _days(values[key], f"entry3.{key}")
    return Entry3Settings(**values)


def _settings_entry4(data):
    values = _table(data, "entry4", [field.name for field in fields(Entry4Settings)])
    _parse_ema_entry_order_settings(values, "entry4")
    for key in ("fast_ema_period", "slow_ema_period"):
        if key in values:
            values[key] = _days(values[key], f"entry4.{key}")
    return Entry4Settings(**values)


def _settings_entry5(data):
    values = _table(data, "entry5", [field.name for field in fields(Entry5Settings)])
    _parse_ema_entry_order_settings(values, "entry5")
    for key in ("ema_period", "stop_lookback_days"):
        if key in values:
            values[key] = _days(values[key], f"entry5.{key}")
    return Entry5Settings(**values)


def _daily_stop_settings(data, name):
    values = _table(data, name, ["lookback", "atr_multiplier"])
    lookback = _days(values.get("lookback", 4), f"{name}.lookback")
    multiplier = _numeric(values.get("atr_multiplier", 0.25), f"{name}.atr_multiplier")
    if multiplier < 0:
        raise ValueError(f"{name}.atr_multiplier cannot be negative.")
    return DailyStopSettings(lookback, multiplier)


def _ticker(value):
    if not isinstance(value, str) or not TICKER.fullmatch(value):
        raise ValueError("ticker must be an uppercase symbol with optional internal dots or hyphens.")
    return value


def _contract_id(ticker, value):
    if ticker == "SPY" and value is None:
        return SPY_CONTRACT
    if type(value) is not int or value < 1:
        raise ValueError(f"Set a positive integer contract_id for {ticker}.")
    if (ticker == "SPY") != (value == SPY_CONTRACT):
        raise ValueError(f"contract_id {value} does not match the configured ticker {ticker}.")
    return value


def load_settings(path: Path) -> BacktestSettings:
    with path.open("rb") as file:
        data = tomllib.load(file, parse_float=Decimal)
    return _parse_settings(data, path)


def _cache_paths(data: dict, path: Path) -> tuple[Path, Path]:
    inputs = []
    for key in ("intraday_cache", "daily_cache"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"Set {key} to an input path.")
        inputs.append((path.parent / data[key]).resolve())
    return inputs[0], inputs[1]


def _settings_short_entry2(data: dict) -> ShortEntry2Settings:
    short_keys = {field.name for field in fields(ShortEntry2Settings)}
    old_only = {field.name for field in fields(Entry2Settings)} - short_keys
    section = data.get("entry2", {})
    if isinstance(section, dict) and old_only & section.keys():
        if _settings_entry2(data).enabled:
            raise ValueError("entry2: Short Entry 2 requires the daily RID and EMA settings, not long Entry 2 settings.")
        return ShortEntry2Settings()  # Earlier short configs could contain a disabled long Entry 2 table.
    values = _table(data, "entry2", short_keys)
    for key in ("fast_ema_period", "slow_ema_period", "valid_sessions"):
        if key in values:
            values[key] = _days(values[key], f"entry2.{key}")
    for key in ("entry_atr_buffer", "stop_atr_buffer"):
        if key in values:
            values[key] = _numeric(values[key], f"entry2.{key}")
            if values[key] < 0:
                raise ValueError(f"entry2.{key} must be nonnegative.")
    entry = ShortEntry2Settings(**values)
    if type(entry.enabled) is not bool:
        raise ValueError("entry2.enabled must be a boolean.")
    if type(entry.rid_days) is not int or not 0 <= entry.rid_days < RID_MAX_SESSIONS:
        raise ValueError(f"entry2.rid_days must be an integer from 0 to {RID_MAX_SESSIONS - 1}.")
    if entry.fast_ema_period >= entry.slow_ema_period:
        raise ValueError("entry2.fast_ema_period must be less than entry2.slow_ema_period.")
    return entry


def _parse_settings(data: dict, path: Path) -> BacktestSettings:
    if "extends" in data:
        raise ValueError(f"{path}: extends is no longer supported; put the settings directly in this TOML.")
    if set(data) - INPUT_KEYS - SETTINGS_TABLES - {"direction"}:
        raise ValueError("Five-minute settings contain an unknown top-level key.")
    direction = data.get("direction", "long")
    ticker = _ticker(data.get("ticker"))
    contract_id = _contract_id(ticker, data.get("contract_id"))
    inputs = _cache_paths(data, path)
    values = _table(data, "entry1", [field.name for field in fields(EntrySettings)]
                    + ["stop_atr_buffer", "entry_order_valid_minutes"])
    if "stop_atr_buffer" in values:
        del values["stop_atr_buffer"]
        stop_level = "Upper" if direction == "short" else "Lower"
        warnings.warn(f"entry1.stop_atr_buffer is ignored. Entry 1 uses the session's daily {stop_level}.",
                      UserWarning, stacklevel=2)
    if "entry_order_valid_minutes" in values:
        del values["entry_order_valid_minutes"]
        warnings.warn("entry1.entry_order_valid_minutes is ignored. Entry 1 expires at 09:35 ET next session.",
                      UserWarning, stacklevel=2)
    entry = _settings_entry(values)
    account_values = _table(data, "account", [f.name for f in fields(AccountSettings)])
    for key, value in account_values.items():
        finite = _numeric(value, key)
        account_values[key] = finite if key == "tick_size" else Decimal(str(value))
    account = AccountSettings(**account_values)
    if float(account.starting_balance) <= 0 or account.tick_size <= 0 or not 0 < account.risk_pct <= 100:
        raise ValueError("starting_balance, tick_size, and risk_pct must be positive; risk_pct cannot exceed 100.")
    if not 0 < account.cash_cap <= 1:
        raise ValueError("cash_cap must be greater than zero and at most 1.")
    if not 0 <= account.slippage_bps < 10_000 or account.slippage_floor < 0:
        raise ValueError("Slippage must be nonnegative and slippage_bps below 10,000.")
    chart = _table(data, "chart", [field.name for field in fields(ChartSettings)])
    for key, value in chart.items():
        if key in ("daily_ema_period", "daily_atr_sma_period"):
            chart[key] = _days(value, f"chart.{key}")
            continue
        chart[key] = _numeric(value, key)
        if chart[key] < 0:
            raise ValueError(f"{key} cannot be negative.")
    exits = dict(same_day_close=True, next_session_open=False, trailing_stop=False, exit4=False, exit5=False)
    exits.update(_table(data, "exits", exits))
    if any(type(value) is not bool for value in exits.values()) or not any(exits.values()):
        raise ValueError("Enable at least one exit with boolean settings.")
    exit3 = _table(data, "exit3", ["max_holding_days"])
    settings = BacktestSettings(
        ticker, *inputs, entry, account, chart=ChartSettings(**chart), contract_id=contract_id,
        entry2=Entry2Settings() if direction == "short" else _settings_entry2(data),
        short_entry2=_settings_short_entry2(data) if direction == "short" else ShortEntry2Settings(),
        entry3=_settings_entry3(data), entry4=_settings_entry4(data),
        entry5=_settings_entry5(data), direction=direction,
        exit3_max_holding_days=_days(exit3.get("max_holding_days", 9), "exit3.max_holding_days"),
        exit4_settings=_daily_stop_settings(data, "exit4"),
        exit5_settings=_daily_stop_settings(data, "exit5"), **exits,
    )
    _validate_direction(settings)
    return settings


def _validate_direction(settings: BacktestSettings) -> None:
    if settings.direction not in ("long", "short"):
        raise ValueError('direction must be "long" or "short".')
    if settings.direction == "short" and any(
        entry.enabled for entry in (settings.entry2, settings.entry3, settings.entry4, settings.entry5)
    ):
        raise ValueError("Short replay supports only Entries 1 and 2; disable Entries 3–5 in the short settings.")
    if settings.direction == "short" and settings.short_entry2.enabled and not (
        settings.trailing_stop or settings.exit4 or settings.exit5
    ):
        raise ValueError("Short entry2 requires at least one managed exit (Exit 3, 4, or 5).")


def _positive(value):
    try:
        number = _numeric(value, "price")
    except ValueError:
        return None
    return number if number > 0 else None


def _daily_snapshot(path, ticker):
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    snapshot = json.loads(raw)
    rows = snapshot.get("bars") if isinstance(snapshot, dict) else None
    if not isinstance(rows, list):
        raise ValueError(f"{ticker} daily snapshot has no bars list.")
    identity = {"schema": "yahoo-daily-v1", "ticker": ticker, "source": "Yahoo Finance"}
    known_legacy = ticker == "SPY" and not identity.keys() & snapshot.keys() and digest == LEGACY_SPY_DAILY_SHA256
    if not known_legacy and any(snapshot.get(key) != value for key, value in identity.items()):
        raise ValueError(f"Invalid Yahoo Finance daily snapshot identity for {ticker}.")
    daily = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(day := row.get("time"), str):
            raise ValueError(f"{ticker} daily snapshot has an invalid date row.")
        if day in daily:
            raise ValueError(f"Duplicate {ticker} daily snapshot date: {day}.")
        daily[day] = row
    return daily, digest, snapshot.get("through")


class _DailyEMA:
    def __init__(self, period):
        self.period = period
        self.alpha = 2 / (period + 1)
        self.reset()

    def reset(self):
        self.seed = []
        self.value = self.direction = None

    def update(self, close):
        if self.value is None:
            self.seed.append(close)
            if len(self.seed) == self.period:
                self.value = sum(self.seed) / self.period
            return False
        updated = self.value + (close - self.value) * self.alpha
        turned_green = self.direction == "down" and updated > self.value
        if updated > self.value:
            self.direction = "up"
        elif updated < self.value:
            self.direction = "down"
        self.value = updated
        return turned_green


class _ExactDailyEMA:
    """Keep an exact EMA and reduce its fraction only when the value is read."""

    def __init__(self, period: int):
        self.period = period
        self.reset()

    def reset(self):
        self.count = 0
        self.numerator = 0
        self.price_scale = self.weight = 1
        self.direction = None

    @property
    def value(self) -> Fraction | None:
        if self.count < self.period:
            return None
        return Fraction(self.numerator, self.price_scale * self.weight)

    def update(self, close: Fraction) -> bool:
        scale = math.lcm(self.price_scale, close.denominator)
        if scale != self.price_scale:
            self.numerator *= scale // self.price_scale
            self.price_scale = scale
        close_units = close.numerator * (scale // close.denominator)
        if self.count < self.period:
            self.numerator += close_units
            self.count += 1
            if self.count == self.period:
                self.weight = self.period
            return False

        difference = close_units * self.weight - self.numerator
        if not difference:
            return False  # A flat EMA keeps its color.
        turned_green = self.direction == "down" and difference > 0
        self.direction = "up" if difference > 0 else "down"
        # EMA += (close - EMA) * 2 / (period + 1), with a shared integer price scale.
        factor = self.period + 1
        self.numerator = self.numerator * factor + 2 * difference
        self.weight *= factor
        return turned_green


def _short_entry2_signals(snapshot: dict, end: date, settings: ShortEntry2Settings) -> dict[str, ShortEntry2Signal]:
    bars = {row["time"]: row for row in snapshot["bars"]}
    end_date = end.isoformat()
    fast = _ExactDailyEMA(settings.fast_ema_period)
    slow = _ExactDailyEMA(settings.slow_ema_period)
    atr = WilderATR(20)
    history = deque(maxlen=RID_MAX_SESSIONS)
    signals = {}
    for day in snapshot["session_dates"]:
        if day > end_date:
            break
        bar = bars.get(day)
        if bar is None:
            fast.reset()
            slow.reset()
            atr = WilderATR(20)
            history.clear()
            continue
        close = Fraction(str(bar["close"]))
        fast.update(close)
        slow.update(close)
        atr_value = atr.update_prices(bar["high"], bar["low"], bar["close"])
        prior_rid_days = history[-1]["rid_days"] if history else -1
        range_length = prior_rid_days + 1
        if prior_rid_days >= settings.rid_days and len(history) >= range_length:
            prior_lower = history[-1]["rid_down"]
            if bar["close"] < min(bar["open"], prior_lower) and atr_value is not None and math.isfinite(atr_value):
                fast_ema, slow_ema = fast.value, slow.value
                if fast_ema is not None and slow_ema is not None and fast_ema < slow_ema:
                    range_bars = list(history)[-range_length:]
                    highest = max(bar["high"], max(prior["high"] for prior in range_bars))
                    signals[day] = ShortEntry2Signal(
                        bar["low"], highest, atr_value, prior_rid_days, prior_lower, float(fast_ema), float(slow_ema),
                    )
        history.append(bar)
    return signals


def _daily_context(daily, end, rules, tick_size, *, entry3: Entry3Settings | None = None,
                   entry4: Entry4Settings | None = None, entry5: Entry5Settings | None = None,
                   direction: Direction = "long"):
    if not daily:
        return {}, {}, {}
    calendar = sessions(date.fromisoformat(min(daily)), end)
    stats = {}
    opening_stops = {}
    entry5_signals = {}
    atr = WilderATR(20)
    volumes = deque(maxlen=20)
    entry3 = entry3 if entry3 and entry3.enabled else None
    entry4 = entry4 if entry4 and entry4.enabled else None
    entry5 = entry5 if entry5 and entry5.enabled else None
    atr_percentages = deque(maxlen=min(entry3.atr_sma_period, len(calendar)) if entry3 else 0)
    ema3 = _DailyEMA(entry3.ema_period) if entry3 else None
    entry4_emas = {}
    if entry4:
        # Distinct periods can converge to exactly the same value despite rounding differently as floats.
        entry4_emas = {period: _ExactDailyEMA(period)
                       for period in (entry4.fast_ema_period, entry4.slow_ema_period)}
    short = direction == "short"
    side = -1 if short else 1
    streak = 0
    candle_streak = 0
    ema5 = _ExactDailyEMA(entry5.ema_period) if entry5 else None
    entry5_lookback = entry5.stop_lookback_days + 1 if entry5 else 0
    stop_lookback = max((rule.lookback for _, rule in rules), default=0)
    stop_levels = deque(maxlen=min(len(calendar), max(entry5_lookback, stop_lookback)))
    tick = Fraction(str(tick_size))
    previous = None
    proposals = ()
    for session in calendar:
        day = session.date.isoformat()
        stats[day] = previous
        opening_stops[day] = proposals
        proposals = ()
        row = daily.get(day, {})
        opening, high, low, close = (_positive(row.get(field)) for field in ("open", "high", "low", "close"))
        if None in (opening, high, low, close) or not low <= min(opening, close) <= max(opening, close) <= high:
            atr = WilderATR(20)
            volumes.clear()
            atr_percentages.clear()
            if ema3:
                ema3.reset()
            if ema5:
                ema5.reset()
            for ema in entry4_emas.values():
                ema.reset()
            streak = 0
            candle_streak = 0
            stop_levels.clear()
            previous = None
            continue

        ema_direction = row.get("ema_direction")
        ema_flip = ema_direction == ("up" if short else "down") and side * streak > 0
        if ema_direction == "up":
            streak = max(streak, 0) + 1
        elif ema_direction == "down":
            streak = min(streak, 0) - 1
        else:
            streak = 0

        raw_volume = row.get("volume")
        try:
            _numeric(raw_volume, "daily volume")
        except ValueError:
            raw_volume = None
        if raw_volume is None or raw_volume < 0:
            volumes.clear()
            volume_ratio = None
        else:
            # Keep the ratio exact for Entry 2's strict comparison against 1.
            volume = Fraction(str(raw_volume))
            volumes.append(volume)
            total = sum(volumes) if len(volumes) == 20 else 0
            volume_ratio = volume * 20 / total if total else None
        atr_value = atr.update_prices(high, low, close)
        atr_close_pct = 100 * (atr_value / close) if atr_value is not None else None
        candle_streak = candle_streak + 1 if side * (close - opening) < 0 else 0
        stop_levels.append(-high if short else low)
        if ema5:
            exact_close = Fraction(str(row["close"]))
            ema5.update(exact_close)
            if close < opening and atr_value is not None and len(stop_levels) >= entry5_lookback:
                ema = ema5.value
                if ema is not None and exact_close > ema:
                    entry5_signals[day] = Entry5Signal(high, atr_value, min(list(stop_levels)[-entry5_lookback:]))
        if atr_value is not None and (candle_streak == 3 or ema_flip):
            triggered = {4: candle_streak == 3, 5: ema_flip}
            candidates = []
            for source, rule in rules:
                if triggered[source] and len(stop_levels) >= rule.lookback:
                    extreme = Fraction(str(min(list(stop_levels)[-rule.lookback:])))
                    buffer = Fraction(str(atr_value)) * Fraction(str(rule.atr_multiplier))
                    stop = side * ((extreme - buffer) // tick) * tick
                    if 0 < stop <= sys.float_info.max:
                        candidates.append(StopCandidate(source, session.close_utc, float(stop)))
            proposals = tuple(candidates)
        previous = {
            "date": day,
            "ema20_streak": streak if ema_direction in ("up", "down", "neutral") else None,
            "volume_sma20_ratio": volume_ratio,
            "body_atr20_ratio": abs(close - opening) / atr_value if atr_value else None,
            "atr20_close_pct": atr_close_pct,
        }
        ema3_upturn = ema3.update(close) if ema3 else False
        if entry3 and atr_close_pct is not None:
            percent = Fraction(str(atr_close_pct))
            atr_percentages.append(percent)
            if ema3_upturn and len(atr_percentages) == entry3.atr_sma_period:
                total = sum(atr_percentages)
                scaled = percent * entry3.atr_sma_period
                if scaled < total:
                    previous["entry3_atr_close_ratio"] = float(scaled / total)
                    previous["entry3_signal_time"] = session.close_utc
        if entry4:
            exact_close = Fraction(str(close))
            upturns = {period for period, ema in entry4_emas.items() if ema.update(exact_close)}
            if entry4.fast_ema_period in upturns:
                fast = entry4_emas[entry4.fast_ema_period].value
                slow = entry4_emas[entry4.slow_ema_period].value
                if slow is not None and fast > slow:
                    previous.update(entry4_signal_time=session.close_utc,
                                    entry4_fast_ema=float(fast), entry4_slow_ema=float(slow))
    return stats, opening_stops, entry5_signals


def _opening_matches(daily_open, opening):
    return abs(Decimal(str(opening)) - Decimal(str(daily_open))) <= Decimal(str(daily_open)) * Decimal("0.05")


def _lower_level(row, daily_open):
    lower = _positive(row.get("lower"))
    return lower if lower is not None and 0.5 <= lower / daily_open <= 1 else None


def _levels(row, opening):
    if row is None:
        return None, None, "daily_upper_unavailable"
    daily_open = _positive(row.get("open"))
    if daily_open is None:
        return None, None, "daily_open_unavailable"
    if not _opening_matches(daily_open, opening):
        return None, None, "opening_price_mismatch"
    upper, lower = _positive(row.get("upper")), _lower_level(row, daily_open)
    if upper is None or not 1 <= upper / daily_open <= 2:
        return None, lower, "daily_upper_unavailable"
    return upper, lower, "available" if lower is not None else "daily_lower_unavailable"


def _prior_level(day, row, opening, kind):
    daily_open = _positive(row.get("open"))
    upper, lower, _ = _levels(row, daily_open)
    price = upper if kind == "upper" else lower
    if price is None:
        return {"date": day, kind: None, "status": f"daily_{kind}_unavailable"}
    if opening is None:
        status = "daily_only_before_intraday_coverage"
    elif _opening_matches(daily_open, opening):
        status = "verified"
    else:
        price, status = None, "opening_price_mismatch"
    return {"date": day, kind: price, "status": status}


def _verified_bars(db, session, ticker):
    day = session.date.isoformat()
    expected = list(expected_times(session))
    rows = db.execute(f"SELECT {BAR_FIELDS} FROM bars WHERE date=? ORDER BY time", (day,)).fetchall()
    if [row[0] for row in rows] != expected:
        raise ValueError(f"Incomplete {ticker} five-minute grid on {day}.")
    if db.execute("SELECT 1 FROM conflicts WHERE date=? LIMIT 1", (day,)).fetchone():
        raise ValueError(f"Conflicting {ticker} five-minute bars on {day}.")
    if not db.execute("SELECT 1 FROM sessions WHERE date=? AND verified=1 AND completed=1", (day,)).fetchone() or not db.execute(
        "SELECT 1 FROM attempts WHERE date=? AND status='complete' AND accepted=? LIMIT 1", (day, len(expected)),
    ).fetchone():
        raise ValueError(f"Unverified {ticker} session on {day}.")
    bars = [FiveMinuteBar(*row) for row in rows]
    try:
        usable = all(normalize_bar(bar) == bar and (bar.volume == 0 or bar.wap is not None) for bar in bars)
        usable = usable and any(bar.volume > 0 for bar in bars)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"Malformed {ticker} five-minute bar on {day}.") from exc
    if not usable:
        raise ValueError(f"Invalid {ticker} bar or VWAP input on {day}.")
    return bars


def _fingerprint_bars(digest, bars):
    for bar in bars:
        digest.update(BAR_FINGERPRINT.pack(bar.time, bar.open, bar.high, bar.low, bar.close, bar.volume,
                                           bar.wap if bar.wap is not None else 0, bar.wap is not None))


def _point(points, timestamp, balance):
    record = {"time": timestamp, "value": float(balance)}
    if points and points[-1]["time"] == timestamp:
        points[-1] = record
    else:
        points.append(record)


def _stats(case, starting):
    values = [point["value"] for point in case["equity"]]
    ending = values[-1] if values else starting
    peak, drawdown = starting, 0.0
    for value in values:
        peak = max(peak, value)
        drawdown = max(drawdown, 100 * (peak - value) / peak)
    return {
        **closed_trade_stats(case["trades"]), "ending_equity": ending, "net_pnl": ending - starting,
        "return_pct": 100 * (ending / starting - 1), "max_drawdown_pct": drawdown,
    }


def _chart_bars(bars, atrs, volume_averages):
    return [{**asdict(bar), "vwap": float(weighted / volume) if volume else None,
             "atr": atr, "volume_sma_20": float(average) if average is not None else None}
            for bar, (weighted, volume), atr, average in zip(bars, session_vwap_totals(bars), atrs,
                                                           volume_averages, strict=True)]


def _volume_averages(bars, volumes: deque[Decimal]) -> list[Decimal | None]:
    # Keep the SMA in decimal for Entry 2's strict threshold comparison.
    averages = []
    for bar in bars:
        volumes.append(Decimal(str(bar.volume)))
        averages.append(sum(volumes) / 20 if len(volumes) == 20 else None)
    return averages


def _chart_session(session, daily, bars, atrs, volume_averages, *, exit_only=False):
    day = session.date.isoformat()
    upper, lower, level_status = _levels(daily.get(day), bars[0].open)
    return {
        "date": day, "open_utc": session.open_utc, "close_utc": session.close_utc,
        "upper": upper, "lower": lower, "levels_status": level_status,
        "bars": _chart_bars(bars, atrs, volume_averages), "exit_only": exit_only,
    }


def _wire(settings):
    data = asdict(settings)
    if settings.direction == "long":
        data.pop("direction")
        data.pop("short_entry2")
    exact = {}
    for key, value in data["account"].items():
        if isinstance(value, Decimal):
            data["account"][key] = float(value)
            if Decimal(str(data["account"][key])) != value:
                exact[key] = str(value)
    if exact:
        data["account_exact"] = exact
    for key in ("intraday_cache", "daily_cache"):
        data[key] = str(data[key])
    for key in ("entry1_start_time", "entry1_end_time"):
        data["entry"][key] = data["entry"][key].isoformat(timespec="minutes")
    for key in ("start_time", "end_time"):
        data["entry2"][key] = data["entry2"][key].isoformat(timespec="minutes")
    data["entry3"]["start_time"] = data["entry3"]["start_time"].isoformat(timespec="minutes")
    entry4_order = settings.entry4.order_rules(settings.entry3)
    data["entry4"].update(start_time=entry4_order.start_time.isoformat(timespec="minutes"),
                          entry_atr_buffer=entry4_order.entry_atr_buffer, next_day_entry=entry4_order.next_day_entry)
    data["entry"]["expiry_next_session_et"] = "09:35"
    return data


def _ny_date(timestamp):
    return datetime.fromtimestamp(timestamp, NEW_YORK).date().isoformat()


def _position_mark(position, session, close):
    entry_fee = Decimal(str(commission(position.shares, position.entry_price)))
    side = -1 if position.direction == "short" else 1
    pnl = side * (Decimal(str(close)) - position.entry_price) * position.shares - entry_fee
    return {
        "entry_time": position.entry_time, "entry_date": _ny_date(position.entry_time),
        "entry_number": position.entry_number,
        "signal_time": position.signal_time, "bear_time": position.bear_time,
        "entry_price": float(position.entry_price), "initial_stop": position.initial_stop,
        "active_stop": position.active_stop, "active_stop_source": position.active_stop_source,
        "pending_stop": position.pending_stop.price if position.pending_stop is not None else None,
        "shares": position.shares, "stop_adjustments": [asdict(item) for item in position.stop_adjustments],
        "mark_price": close, "mark_time": session.close_utc, "unrealized_pnl": float(pnl),
    }


def _published_inputs(db: sqlite3.Connection, ticker: str, contract_id: int) -> tuple[date, date, str]:
    metadata = dict(db.execute("SELECT key,value FROM metadata"))
    if metadata.get("contract") != str(contract_id):
        raise ValueError(f"The {ticker} intraday cache does not identify contract {contract_id}.")
    cache_ticker = metadata.get("ticker", "SPY" if ticker == "SPY" else None)
    if cache_ticker != ticker:
        raise ValueError(f"The intraday cache ticker {cache_ticker!r} does not match {ticker}.")
    volume_unit = metadata.get("volume_unit")
    if volume_unit not in {"shares", "lots"}:
        raise ValueError(f"The {ticker} intraday cache must specify a volume unit of shares or lots.")
    bounds = publication(db)
    if bounds is None:
        raise ValueError(f"No published uninterrupted {ticker} range to backtest.")
    return date.fromisoformat(bounds[0]), date.fromisoformat(bounds[1]), volume_unit


def run(settings: BacktestSettings, start: date | None = None, end: date | None = None) -> dict:
    _validate_direction(settings)
    short = settings.direction == "short"
    prior_kind = "upper" if short else "lower"
    ticker = _ticker(settings.ticker)
    contract_id = _contract_id(ticker, settings.contract_id)
    daily, daily_digest, daily_cutoff = _daily_snapshot(settings.daily_cache, ticker)
    labels = {key: label for key, label in LEGACY_EXIT_LABELS.items() if getattr(settings, key)}
    daily_rules = tuple((source, rule) for source, enabled, rule in (
        (4, settings.exit4, settings.exit4_settings), (5, settings.exit5, settings.exit5_settings),
    ) if enabled)
    if settings.trailing_stop or daily_rules or settings.entry5.enabled:
        labels["trailing_stop"] = "Combined"
    if not labels:
        raise ValueError("Enable at least one exit.")
    managed_entries = settings.managed_entries
    legacy_entries = [1] if settings.entry.enabled else []
    runs = [(mode, label, mode, managed_entries if mode == "trailing_stop" else legacy_entries)
            for mode, label in labels.items()]
    entry4_order = settings.entry4.order_rules(settings.entry3)
    ema_entries = [number for number in managed_entries if number in (3, 4)]
    cases = [{"id": case_id, "label": label, "exit_mode": mode, "entry_numbers": entries,
              "trades": [], "events": [], "equity": [], "skips": Counter(),
              **({"skips_by_entry": {str(number): Counter() for number in entries}} if len(entries) > 1 else {}),
              "open_position": None, "pending_entry": None}
             for case_id, label, mode, entries in runs]
    case_ids = [case["id"] for case in cases]
    pending_entries = dict.fromkeys(case_ids)
    blocked_through = dict.fromkeys(case_ids)
    positions = dict.fromkeys(case_ids)
    starting_cash = Decimal(str(settings.account.starting_balance))
    initial = float(starting_cash)
    balances = dict.fromkeys(case_ids, starting_cash)
    months, benchmark = {}, []
    chart_context = []
    digest = hashlib.sha256()
    atr = WilderATR(20)
    volumes = deque(maxlen=20)
    prior_levels = deque(maxlen=2)
    previous_entry2 = None
    prior_intraday_open = None
    retained_inputs = []
    benchmark_open = None
    warmup_bars = signal_bars = 0
    tail = None
    tail_bars = None
    tail_error = None
    with read_snapshot(settings.intraday_cache) as db:
        first, last, volume_unit = _published_inputs(db, ticker, contract_id)
        start, end = start or first, end or last
        if not first <= start <= end <= last:
            raise ValueError(f"Select a replay range within published {ticker} coverage {first} through {last}.")
        calendar = sessions(first, last)
        if not calendar or calendar[0].date != first or calendar[-1].date != last:
            raise ValueError(f"Published {ticker} endpoints must both be NYSE trading sessions.")
        signal_days = [session for session in calendar if start <= session.date <= end]
        if not signal_days:
            raise ValueError("No NYSE signal sessions in the selected date range.")
        days = [session for session in calendar if session.date <= signal_days[-1].date]
        signal_end = signal_days[-1].date
        entry5_calendar = (calendar + sessions(last + timedelta(days=1), last + timedelta(days=14))
                           if settings.entry5.enabled else [])
        daily_stats, opening_stops, entry5_signals = _daily_context(
            daily, signal_end, daily_rules, settings.account.tick_size,
            entry3=settings.entry3 if settings.managed_entry3 else None,
            entry4=settings.entry4 if settings.managed_entry4 else None,
            entry5=settings.entry5, direction=settings.direction,
        )

        def entry2_qualification(day, following, bars, averages):
            stats = daily_stats.get(following.date.isoformat())
            ratio = stats["volume_sma20_ratio"] if stats and stats["date"] == day else None
            upper, _, _ = _levels(daily.get(day), bars[0].open)
            return qualify_entry2_prior(bars, averages, upper, settings.entry2, daily_volume_ratio=ratio)

        candidate = None
        before_cache = sessions(first - timedelta(days=14), first - timedelta(days=1))[-2:]
        before_replay = before_cache + [session for session in days if session.date < start]
        chart_prior_dates = {session.date for session in before_replay[-TRADE_CHART_SESSIONS_BEFORE:]}
        retained = {}
        for session in before_cache:
            day = session.date.isoformat()
            row = daily.get(day, {})
            level = _prior_level(day, row, None, prior_kind)
            check_open = settings.trailing_stop and level[prior_kind] is not None
            seed_volume = session == before_cache[-1]
            chart_prior = session.date in chart_prior_dates
            if check_open or seed_volume or settings.managed_entry2 or chart_prior:
                try:
                    prior_bars = _verified_bars(db, session, ticker)
                except ValueError:
                    if chart_prior:
                        chart_context.clear()  # Keep chart context contiguous through the replay start.
                else:
                    roles = []
                    seed_count = 0
                    if check_open:
                        level = _prior_level(day, row, prior_bars[0].open, prior_kind)
                        roles.append("prior_open_check")
                    seed = prior_bars[-(volumes.maxlen - 1):] if seed_volume else []
                    if seed:
                        volumes.extend(Decimal(str(bar.volume)) for bar in seed)
                        roles.append("volume_sma_seed")
                        seed_count = len(seed)
                    if seed_volume and ema_entries:
                        prior_intraday_open = prior_bars[0].open
                        stats = daily_stats.get(str(first)) or {}
                        roles.extend(f"entry{number}_prior_open_check" for number in ema_entries
                                     if f"entry{number}_signal_time" in stats)
                    if seed_volume and settings.managed_entry2:
                        prior_warmup = deque(maxlen=20)
                        earlier = next(iter(retained.values()), None)
                        if earlier is not None:
                            warmup_bars_for_prior = earlier["bars"][-19:]
                            prior_warmup.extend(Decimal(str(bar.volume)) for bar in warmup_bars_for_prior)
                            earlier["roles"].append("entry2_prior_volume_seed")
                            earlier["volume_seed_bars"] = len(warmup_bars_for_prior)
                        prior_averages = _volume_averages(prior_bars, prior_warmup)
                        previous_entry2 = entry2_qualification(day, calendar[0], prior_bars, prior_averages)
                        roles.append("entry2_prior_qualification")
                    elif chart_prior:
                        prior_averages = _volume_averages(prior_bars, deque(maxlen=20))
                    if chart_prior:
                        chart_context.append(_chart_session(session, daily, prior_bars, [None] * len(prior_bars), prior_averages))
                    retained[day] = {"bars": prior_bars, "roles": roles, "volume_seed_bars": seed_count}
            if settings.trailing_stop:
                prior_levels.appendleft(level)
        for day, item in retained.items():
            if item["roles"]:
                _fingerprint_bars(digest, item["bars"])
                retained_inputs.append({"date": day, "bars": len(item["bars"]), "roles": item["roles"],
                                        "volume_seed_bars": item["volume_seed_bars"]})
        candidate = next(iter(sessions(signal_end + timedelta(days=1), signal_end + timedelta(days=14))), None)
        if settings.next_session_open:
            if candidate is None:
                tail_error = "No next NYSE session found in the exchange calendar lookup."
            else:
                try:
                    tail_bars = _verified_bars(db, candidate, ticker)
                except ValueError as exc:
                    day = candidate.date.isoformat()
                    if candidate.date > last and not any(
                        db.execute(f"SELECT 1 FROM {table} WHERE date=? LIMIT 1", (day,)).fetchone()
                        for table in ("bars", "sessions", "attempts", "conflicts")
                    ):
                        tail_error = f"No verified session in cache after {signal_end}."
                    else:
                        tail_error = str(exc)
                else:
                    tail = candidate
                    days.append(tail)
        daily_chart = daily_report_snapshot(daily, daily_cutoff, signal_days[0].date, days[-1].date,
                                            ema_period=settings.chart.daily_ema_period,
                                            atr_sma_period=settings.chart.daily_atr_sma_period)
        short_entry2 = settings.short_entry2
        short_entry2_signals = {}
        if short and short_entry2.enabled:
            first_signal_day = signal_days[0].date.isoformat()
            short_entry2_signals = {day: signal for day, signal in _short_entry2_signals(
                daily_chart, signal_end, short_entry2,
            ).items() if day >= first_signal_day}
        short_entry2_calendar = calendar
        if short_entry2_signals:
            last_signal_day = date.fromisoformat(max(short_entry2_signals))
            last_signal_index = next(i for i, session in enumerate(calendar) if session.date == last_signal_day)
            remaining = len(calendar) - last_signal_index - 1
            if remaining < short_entry2.valid_sessions:
                try:
                    horizon = last + timedelta(days=3 * (short_entry2.valid_sessions - remaining) + 14)
                    short_entry2_calendar = calendar + sessions(last + timedelta(days=1), horizon)
                except (ValueError, OverflowError) as exc:
                    raise ValueError("entry2.valid_sessions extends beyond the supported NYSE calendar.") from exc
                if len(short_entry2_calendar) - last_signal_index - 1 < short_entry2.valid_sessions:
                    raise ValueError("entry2.valid_sessions extends beyond the supported NYSE calendar.")
        rid_days_by_date = {bar["time"]: bar["rid_days"] for bar in daily_chart["bars"]}
        session_dates = daily_chart["session_dates"]
        previous_session = dict(zip(session_dates[1:], session_dates))
        session_index = {session.date.isoformat(): i for i, session in enumerate(days)}
        bars = _verified_bars(db, days[0], ticker)
        for i, session in enumerate(days):
            following = days[i + 1] if i + 1 < len(days) else None
            next_bars = (tail_bars if following == tail else _verified_bars(db, following, ticker)) if following else None
            _fingerprint_bars(digest, bars)
            atrs = [atr.update(bar) for bar in bars]
            volume_averages = _volume_averages(bars, volumes)
            day = session.date.isoformat()
            prior_rid_days = rid_days_by_date.get(previous_session.get(day), 0)
            entry2_prior = previous_entry2
            entry3_prior = entry4_prior = None
            if ema_entries:
                stats = daily_stats.get(day) or {}
                if any(f"entry{number}_signal_time" in stats for number in ema_entries):
                    # A missing chart reading does not disqualify the signal.
                    rid_days = rid_days_by_date.get(stats["date"], 0)
                    prior_row = daily[stats["date"]]
                    opening = prior_intraday_open if prior_intraday_open is not None else prior_row["open"]
                    prior_upper, _, _ = _levels(prior_row, opening)
                    if prior_upper is not None:
                        prior_high = float(prior_row["high"])
                        if "entry3_signal_time" in stats and rid_days <= settings.entry3.max_days_in_rid_range:
                            entry3_prior = Entry3Prior(stats["entry3_signal_time"], prior_upper,
                                                       stats["entry3_atr_close_ratio"], prior_high)
                        if "entry4_signal_time" in stats and rid_days <= settings.entry4.max_days_in_rid_range:
                            entry4_prior = Entry4Prior(stats["entry4_signal_time"], prior_upper, prior_high,
                                                       stats["entry4_fast_ema"], stats["entry4_slow_ema"])
                prior_intraday_open = bars[0].open
            if settings.managed_entry2 and following is not None and following != tail:
                previous_entry2 = entry2_qualification(day, following, bars, volume_averages)
            priors = list(prior_levels)
            if settings.trailing_stop and session != tail:
                prior_levels.appendleft(_prior_level(day, daily.get(day, {}), bars[0].open, prior_kind))
            if session.date < start:
                warmup_bars += len(bars)
                if session.date in chart_prior_dates:
                    chart_context.append(_chart_session(session, daily, bars, atrs, volume_averages))
                bars = next_bars
                continue
            chart_session = _chart_session(session, daily, bars, atrs, volume_averages, exit_only=session == tail)
            if settings.trailing_stop and session != tail:
                chart_session[f"prior_{prior_kind}s"] = priors
            months.setdefault(day[:7], []).append(chart_session)
            if session != tail:
                signal_bars += len(bars)
                if benchmark_open is None:
                    benchmark_open = bars[0].open
                    _point(benchmark, session.open_utc, initial)
                _point(benchmark, session.close_utc, initial * bars[-1].close / benchmark_open)
                next_open = (following.open_utc, next_bars[0].open) if following else None
                for case in cases:
                    case_id = case["id"]
                    mode = case["exit_mode"]
                    equity = balances[case_id]
                    position = positions[case_id]
                    if not case["equity"]:
                        _point(case["equity"], session.open_utc, equity)
                    trailing = mode == "trailing_stop"
                    use_entry2 = (not short and 2 in case["entry_numbers"]
                                  and prior_rid_days <= settings.entry2.max_days_in_rid_range)
                    use_entry3 = 3 in case["entry_numbers"]
                    use_entry4 = 4 in case["entry_numbers"]
                    upcoming = following or candidate
                    levels = tuple(item[prior_kind] for item in priors) if trailing else (None, None)
                    result = replay_day(
                        session, bars, atrs, chart_session["upper"], equity, settings.entry, settings.account, mode,
                        session_lower=chart_session["lower"], next_open=next_open, position=position if trailing else None,
                        prior_lowers=levels if not short else (None, None),
                        prior_uppers=levels if short else (None, None),
                        next_bar_open=upcoming.open_utc if upcoming else None,
                        pending_entry=pending_entries[case_id],
                        holding_day=i - session_index[_ny_date(position.entry_time)] + 1 if trailing and position else None,
                        exit3_enabled=settings.trailing_stop, exit3_max_holding_days=settings.exit3_max_holding_days,
                        opening_stop_candidates=opening_stops.get(day, ()) if trailing else (),
                        entry2=settings.entry2 if use_entry2 else None,
                        entry2_prior=entry2_prior if use_entry2 else None,
                        entry3=settings.entry3 if use_entry3 else None,
                        entry3_prior=entry3_prior if use_entry3 else None,
                        entry4_order_rules=entry4_order if use_entry4 else None,
                        entry4_prior=entry4_prior if use_entry4 else None,
                        blocked_through=blocked_through[case_id],
                        entry1_enabled=(1 in case["entry_numbers"]
                                        and prior_rid_days <= settings.entry.max_days_in_rid_range),
                        direction=settings.direction,
                    )
                    if result.position is None and result.pending_entry is None:
                        daily_entry = None
                        if 2 in case["entry_numbers"] and day in short_entry2_signals:
                            daily_entry = 2
                            prepare, signal, daily_calendar, rules, validity = (
                                prepare_short_entry2, short_entry2_signals[day], short_entry2_calendar,
                                short_entry2, short_entry2.valid_sessions,
                            )
                        elif (5 in case["entry_numbers"] and day in entry5_signals
                              and rid_days_by_date.get(day, 0) <= settings.entry5.max_days_in_rid_range):
                            daily_entry = 5
                            prepare, signal, daily_calendar, rules, validity = (
                                prepare_entry5, entry5_signals[day], entry5_calendar, settings.entry5, 3,
                            )
                        if daily_entry is not None:
                            close_equity = equity + sum(trade.pnl for trade in result.completed_trades)
                            order, events, reason = prepare(
                                signal, session, daily_calendar[i + 1].open_utc, daily_calendar[i + validity].close_utc,
                                rules, close_equity, settings.account,
                            )
                            skips = {**result.skip_reasons, daily_entry: reason} if reason else result.skip_reasons
                            result = replace(result, pending_entry=order, events=result.events + events, skip_reasons=skips)
                    pending_entries[case_id] = result.pending_entry
                    positions[case_id] = result.position
                    if session.date == signal_end:
                        if result.position is not None:
                            case["open_position"] = _position_mark(result.position, session, bars[-1].close)
                        if result.pending_entry is not None:
                            order = result.pending_entry
                            case["pending_entry"] = {"trigger": order.trigger, "expiry_time": order.expiry_time,
                                                     "entry_number": order.entry_number,
                                                     "mark_time": max(bars[-1].time, order.bear_time + STEP)}
                    level_status = chart_session["levels_status"]
                    for number, reason in result.skip_reasons.items():
                        if (not short and reason == "daily_upper_unavailable") or (
                            short and reason == "daily_lower_unavailable"
                            and level_status in {"opening_price_mismatch", "daily_open_unavailable"}
                        ):
                            reason = level_status
                        case["skips"][reason] += 1
                        if "skips_by_entry" in case:
                            case["skips_by_entry"][str(number)][reason] += 1
                    for event in result.events:
                        record = {**asdict(event), "date": _ny_date(event.time)}
                        if (event.entry_number == 5 or (short and event.entry_number == 2)) and event.action == "submitted":
                            record.update(activation_time=result.pending_entry.activation_time,
                                          expiry_time=result.pending_entry.expiry_time)
                        if event.adjustment is None:
                            del record["adjustment"]
                        if event.order_id is None:
                            del record["order_id"]
                        if event.prior_signal_time is None:
                            del record["prior_signal_time"], record["prior_upper"]
                        if event.prior_atr_close_ratio is None:
                            del record["prior_atr_close_ratio"]
                        if event.prior_fast_ema is None:
                            del record["prior_fast_ema"], record["prior_slow_ema"]
                        if event.short_entry2_signal is None:
                            del record["short_entry2_signal"]
                        case["events"].append(record)
                    for trade in result.completed_trades:
                        if trade.exit_time > session.close_utc:
                            _point(case["equity"], session.close_utc, equity)
                            blocked_through[case_id] = trade.exit_time
                        equity += trade.pnl
                        entry_date = _ny_date(trade.entry_time)
                        exit_date = _ny_date(trade.exit_time)
                        signal_date = _ny_date(trade.signal_time)
                        if trade.entry_number == 5 or (short and trade.entry_number == 2):
                            reference_day = days[session_index[signal_date] + 1].date.isoformat()
                        elif trade.entry_number in (3, 4):
                            reference_day = _ny_date(trade.bear_time)
                        else:
                            reference_day = signal_date
                        prior_daily = daily_stats.get(reference_day)
                        if prior_daily is not None and prior_daily["volume_sma20_ratio"] is not None:
                            prior_daily = {**prior_daily, "volume_sma20_ratio": float(prior_daily["volume_sma20_ratio"])}
                        case["trades"].append({**asdict(trade), "date": entry_date,
                                                "exit_date": exit_date, "signal_date": signal_date,
                                                "holding_days": session_index[exit_date] - session_index[entry_date] + 1,
                                                "prior_daily": prior_daily,
                                                "pnl": float(trade.pnl), "equity_after": float(equity)})
                        _point(case["equity"], trade.exit_time, equity)
                        balances[case_id] = equity
                    if not result.completed_trades or result.completed_trades[-1].exit_time <= session.close_utc:
                        _point(case["equity"], session.close_utc, equity)
            bars = next_bars
        chart_end = days[-1].date
        future_sessions = sessions(chart_end + timedelta(days=1), chart_end + timedelta(days=45))
        for session in future_sessions[:TRADE_CHART_SESSIONS_AFTER]:
            try:
                bars = _verified_bars(db, session, ticker)
            except ValueError:
                break
            chart_context.append(_chart_session(
                session, daily, bars, [atr.update(bar) for bar in bars], _volume_averages(bars, volumes),
            ))
    for case in cases:
        case["stats"] = _stats(case, initial)
        if case["id"] == "trailing_stop":
            case["entry_breakdown"] = entry_breakdown(case)
    exit_only_bars = len(tail_bars) if tail_bars is not None else 0
    fingerprinted_bars = sum(item["bars"] for item in retained_inputs) + warmup_bars + signal_bars + exit_only_bars
    for case in cases:
        for trade in case["trades"]:
            reference = trade["prior_daily"]
            trade["daily_rid_days"] = rid_days_by_date.get(reference["date"]) if reference else None
    return {
        "ticker": settings.ticker, "settings": _wire(settings), "scenarios": cases, "months": months, "benchmark": benchmark,
        **({"direction": "short"} if short else {}),
        "chart_context": chart_context, "trade_chart_sessions_before": TRADE_CHART_SESSIONS_BEFORE,
        "trade_chart_sessions_after": TRADE_CHART_SESSIONS_AFTER,
        "daily_chart": daily_chart,
        "earnings_dates": stock_earnings_dates(settings.intraday_cache, ticker),
        "fingerprints": {"intraday_sha256": digest.hexdigest(), "daily_sha256": daily_digest},
        "coverage": {"start": signal_days[0].date.isoformat(), "end": signal_days[-1].date.isoformat(),
                     "cache_start": first.isoformat(), "cache_end": last.isoformat(), "signal_sessions": len(signal_days),
                     "signal_bars": signal_bars, "warmup_bars": warmup_bars,
                     "retained_inputs": retained_inputs, "exit_only_bars": exit_only_bars,
                     "fingerprinted_bars": fingerprinted_bars,
                     "next_open_tail": tail.date.isoformat() if tail else None, "volume_unit": volume_unit,
                     **({"next_open_tail_unavailable": tail_error} if tail_error else {})},
    }


def output_path(path: Path | None, settings: BacktestSettings, coverage: dict | None = None, *,
                config_path: Path | None = None) -> Path:
    use_default = path is None
    if use_default:
        if coverage is None:
            raise ValueError("Coverage is needed to name the default report.")
        entries = "_".join(f"entry{number}" for number in settings.managed_entries) or "no_entries"
        side = "short_" if settings.direction == "short" else ""
        path = Path("output") / f"{_ticker(settings.ticker)}_5m_{side}{entries}_{coverage['start']}_{coverage['end']}.html"
    if os.name == "nt":
        _validate_windows_output_name(path)
    if use_default:
        candidate = path.parent.resolve() / path.name
        if candidate.is_symlink():
            raise ValueError("The default report path cannot be a symbolic link.")
    else:
        candidate = path.resolve()
    if os.name == "nt":
        _validate_windows_output_name(candidate)
    protected = [settings.intraday_cache, settings.daily_cache]
    protected.extend(Path(str(settings.intraday_cache) + suffix) for suffix in SQLITE_SIDECARS)
    for source in protected:
        if candidate == source.resolve() or (candidate.exists() and source.exists() and candidate.samefile(source)):
            raise ValueError("Report output cannot overwrite an input cache or its sidecars.")
    if config_path is not None and (
        candidate == config_path.resolve()
        or (candidate.exists() and config_path.exists() and candidate.samefile(config_path))
    ):
        raise ValueError("Report output cannot overwrite the settings file.")
    if candidate.suffix.lower() != ".html":
        raise ValueError("Report output must be an .html file.")
    if candidate.exists():
        if not use_default:
            raise ValueError("Report already exists; use a different --output to keep the previous run.")
        if not candidate.is_file():
            raise ValueError("The default report path must be a regular file.")
    for parent in candidate.parents:
        if parent.exists():
            if not parent.is_dir():
                raise ValueError(f"Report output parent is not a directory: {parent}")
            break
    return candidate


def _combined_summary_line(label, stats):
    def dollars(value):
        return f"{'-' if value < 0 else ''}${abs(value):,.2f}"

    win_rate = "n/a" if stats["win_rate"] is None else f"{stats['win_rate']:.2f}%"
    factor = stats["profit_factor"]
    profit_factor = f"{factor:.2f}" if isinstance(factor, (int, float)) else factor or "n/a"
    open_note = "; open position" if stats.get("open_position") else ""
    return (
        f"{label}: {stats['trades']:,} closed trades; realized net P&L {dollars(stats['net_pnl'])}; "
        f"win rate {win_rate}; profit factor {profit_factor}{open_note}."
    )


def _published_bundle(ticker: str, data_root: Path) -> tuple[int, Path, Path]:
    candidates = []
    rejected = []
    for family in ("etf_history", "stock_history"):
        for path in (data_root / family).glob(f"*/replay/{ticker}/config.toml"):
            try:
                with path.open("rb") as file:
                    source = tomllib.load(file)
                if source.get("ticker") != ticker:
                    raise ValueError(f"The publication config does not identify {ticker}.")
                contract_id = _contract_id(ticker, source.get("contract_id"))
                intraday, daily = _cache_paths(source, path)
                with read_snapshot(intraday) as db:
                    first, last, _ = _published_inputs(db, ticker, contract_id)
                if not sessions(first, first) or not sessions(last, last):
                    raise ValueError(f"Published {ticker} endpoints must both be NYSE trading sessions.")
                daily_rows, _, _ = _daily_snapshot(daily, ticker)
                if not any(first.isoformat() <= day <= last.isoformat() for day in daily_rows):
                    raise ValueError(f"The {ticker} daily snapshot has no bars in the published range.")
            except (OSError, ValueError, sqlite3.Error) as exc:
                rejected.append(f"{path}: {exc}")
                continue
            rank = (-last.toordinal(), first, path.as_posix())
            candidates.append((rank, (contract_id, intraday, daily)))
    for rank, bundle in sorted(candidates):
        contract_id, intraday, _ = bundle
        try:
            with read_snapshot(intraday) as db:
                first, last, _ = _published_inputs(db, ticker, contract_id)
                if (-last.toordinal(), first) != rank[:2]:
                    raise ValueError("Published bounds changed during discovery; retry when the cache is stable.")
                for session in sessions(first, last):
                    _verified_bars(db, session, ticker)
        except (OSError, ValueError, sqlite3.Error) as exc:
            rejected.append(f"{intraday}: {exc}")
        else:
            return bundle
    details = "\n" + "\n".join(sorted(rejected)) if rejected else ""
    raise ValueError(f"No compatible published local data for {ticker}. "
                     f"Searched ETF and stock replay bundles under {data_root}.{details}")


def _short_input_bundle(ticker: str, long_path: Path) -> tuple[int, Path, Path]:
    if not long_path.exists():
        return _published_bundle(ticker, Path("data").resolve())
    with long_path.open("rb") as file:
        data = tomllib.load(file, parse_float=Decimal)
    if data.get("ticker") != ticker:
        raise ValueError(f"{long_path} does not identify the requested ticker {ticker}.")
    return _contract_id(ticker, data.get("contract_id")), *_cache_paths(data, long_path)


def _new_ticker_config(ticker: str, config_path: Path, bundle: tuple[int, Path, Path], *,
                       direction: Direction = "long") -> str:
    template_path = config_path.with_name("common.toml")
    template = template_path.read_text(encoding="utf-8")
    try:
        common = tomllib.loads(template, parse_float=Decimal)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{template_path}: {exc}") from exc
    if set(common) - SETTINGS_TABLES or any(not isinstance(table, dict) for table in common.values()):
        raise ValueError(f"{template_path} may contain only strategy, exit, account and chart settings tables.")

    contract_id, intraday, daily = bundle
    lines = [f'ticker = "{ticker}"', f"contract_id = {contract_id}"]
    if direction == "short":
        lines.append('direction = "short"')
    for key, cache in (("intraday_cache", intraday), ("daily_cache", daily)):
        try:
            name = Path(os.path.relpath(cache, config_path.parent)).as_posix()
        except ValueError:  # Windows paths on separate drives cannot be made relative.
            name = cache.as_posix()
        lines.append(f"{key} = {json.dumps(name, ensure_ascii=False)}")
    return "\n".join(lines) + "\n\n" + template


def _save_new_ticker_config(path: Path, text: str) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(text)
            file.close()
            os.link(temporary, path)  # Publish the complete file without replacing a concurrent writer's config.
        except FileExistsError as exc:
            raise ValueError(f"{path} was created by another run; rerun to use it.") from exc
        finally:
            file.close()
            temporary.unlink(missing_ok=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker", nargs="?", help="Ticker with published local data (default: SPY).")
    parser.add_argument("--config", type=Path, help="Use an explicit settings TOML instead of a ticker.")
    parser.add_argument("--short", action="store_true", help="Run short Entry 1 with independent short settings.")
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--output", type=Path,
                        help="Write to an unused HTML path. Omit to replace the default report.")
    args = parser.parse_args(argv)
    if args.ticker is not None and args.config is not None:
        parser.error("a positional ticker cannot be used with --config")
    try:
        from .report_5m import write_report

        ticker = _ticker(args.ticker.upper()) if args.ticker is not None else None
        if args.short and args.config is None:
            ticker = ticker or "SPY"
        long_path = Path("config") / f"{ticker or 'SPY'}.toml"
        config_path = args.config or (long_path.parent / "short" / long_path.name if args.short else long_path)
        new_config = None
        if ticker is not None and not (config_path.exists() or config_path.is_symlink()):
            bundle = (_short_input_bundle(ticker, long_path) if args.short
                      else _published_bundle(ticker, Path("data").resolve()))
            new_config = _new_ticker_config(ticker, config_path, bundle, direction="short" if args.short else "long")
            settings = _parse_settings(tomllib.loads(new_config, parse_float=Decimal), config_path)
            print(f"{ticker} local bundle: {bundle[1].parent}", file=sys.stderr)
        else:
            settings = load_settings(config_path)
        if ticker is not None and settings.ticker != ticker:
            raise ValueError(f"{config_path} identifies {settings.ticker}, not the requested ticker {ticker}.")
        if args.short and settings.direction != "short":
            raise ValueError(f'{config_path} must declare direction = "short" for --short.')
        if not args.short and args.config is None and settings.direction == "short":
            raise ValueError(f'{config_path} declares direction = "short"; use --short or an explicit --config.')
        path = output_path(args.output, settings, config_path=config_path) if args.output is not None else None
        data = run(settings, args.start, args.end)
        if path is None:
            path = output_path(None, settings, data["coverage"], config_path=config_path)
        if new_config is not None:
            _save_new_ticker_config(config_path, new_config)
            print(f"Saved ticker settings: {config_path}", file=sys.stderr)
        write_report(path, data, replace_existing=args.output is None)
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"Five-minute backtest: {exc}", file=sys.stderr)
        return 1
    combined = next((case for case in data["scenarios"] if case["id"] == "trailing_stop"), None)
    label_prefix = "Short " if settings.direction == "short" else ""
    if combined is None:
        for case in data["scenarios"]:
            stats = case["stats"]
            print(f"{label_prefix}{case['label']}: {stats['trades']:,} trades; net P&L ${stats['net_pnl']:,.2f}.")
    else:
        rows = [(combined["label"], combined["stats"])]
        rows.extend((f"Entry {row['entry_number']}", row) for row in combined["entry_breakdown"])
        for label, stats in rows:
            print(_combined_summary_line(label_prefix + label, stats))
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
