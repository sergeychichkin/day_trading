"""Five-minute entry replay using only data observable at each decision."""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Literal

from .execution import commission, order_price
from .market_time import NEW_YORK, Session
from .history_5m import STEP, FiveMinuteBar, sessions

ExitMode = Literal["same_day_close", "next_session_open", "trailing_stop"]
StopSource = Literal[3, 4, 5]


@dataclass(frozen=True)
class EntrySettings:
    entry1_start_time: time = time(9, 30)
    entry1_end_time: time = time(9, 40)
    entry_atr_buffer: float = 0.25


@dataclass(frozen=True)
class Entry2Settings:
    enabled: bool = False
    start_time: time = time(10, 30)
    end_time: time = time(14, 30)
    min_volume_ratio: float = 5.0
    entry_atr_buffer: float = 0.25
    stop_atr_buffer: float = 0.25


@dataclass(frozen=True)
class AccountSettings:
    starting_balance: float | Decimal = 100_000
    risk_pct: float | Decimal = 1
    cash_cap: float | Decimal = 1
    tick_size: float = 0.01
    slippage_bps: float | Decimal = 1
    slippage_floor: float | Decimal = 0.01


@dataclass(frozen=True)
class StopCandidate:
    source: StopSource
    trigger_time: int
    price: float


@dataclass(frozen=True)
class StopAdjustment:
    candle_time: int
    effective_time: int
    old_stop: float
    new_stop: float
    prior_session_count: int
    source: StopSource


@dataclass(frozen=True)
class OrderEvent:
    time: int
    action: str
    detail: str
    trigger: float | None = None
    stop: float | None = None
    shares: int | None = None
    adjustment: StopAdjustment | None = None
    order_id: int | None = None
    entry_number: int = 1


@dataclass(frozen=True)
class PendingEntry:
    signal_time: int
    bear_time: int
    trigger: float
    stop: float
    shares: int
    budget: Decimal
    activation_time: int
    expiry_time: int
    entry_number: int = 1

    def event(self, when, action, detail) -> OrderEvent:
        return OrderEvent(when, action, detail, self.trigger, self.stop, self.shares,
                          order_id=self.bear_time + STEP, entry_number=self.entry_number)


@dataclass
class OpenPosition:
    signal_time: int
    bear_time: int
    entry_time: int
    entry_trigger: float
    initial_stop: float
    shares: int
    entry_price: Decimal
    entry_reference: float
    active_stop: float
    high: Decimal
    low: Decimal
    pending_stop: StopCandidate | None = None
    stop_adjustments: tuple[StopAdjustment, ...] = ()
    active_stop_source: StopSource | None = None
    entry_number: int = 1

    def observe(self, *prices: float | Decimal) -> None:
        values = [_decimal(price) for price in prices]
        self.high = max(self.high, *values)
        self.low = min(self.low, *values)


@dataclass(frozen=True)
class Trade:
    signal_time: int
    bear_time: int
    entry_time: int
    exit_time: int
    entry_trigger: float
    initial_stop: float
    entry_price: float
    exit_price: float
    shares: int
    pnl: Decimal
    commission: float
    slippage: float
    gap_slippage: float
    exit_reason: str
    ambiguous: bool
    mfe_r: float
    mae_r: float
    stop_adjustments: tuple[StopAdjustment, ...]
    stop_source: StopSource | None = None
    entry_number: int = 1


@dataclass(frozen=True)
class DayResult:
    completed_trades: tuple[Trade, ...]
    events: list[OrderEvent]
    skip_reason: str | None = None
    position: OpenPosition | None = None
    pending_entry: PendingEntry | None = None

    @property
    def trade(self) -> Trade | None:
        return self.completed_trades[0] if self.completed_trades else None


def _decimal(value) -> Decimal:
    return Decimal(str(value))


def _slip(reference: float, account: AccountSettings) -> Decimal:
    return max(_decimal(account.slippage_floor), _decimal(reference) * _decimal(account.slippage_bps) / 10_000)


def _affordable(shares: int, price: Decimal, budget: Decimal) -> bool:
    return price * shares + _decimal(commission(shares, price)) <= budget


def _size(trigger: float, stop: float, equity: float | Decimal, account: AccountSettings) -> tuple[int, Decimal]:
    money = _decimal(equity)
    budget = money * _decimal(account.cash_cap)
    risk = money * _decimal(account.risk_pct) / 100
    risk_limit = int(risk // (_decimal(trigger) - _decimal(stop)))
    expense = _decimal(trigger) + _slip(trigger, account)
    lo, hi = 0, min(risk_limit, int(budget // expense))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _affordable(mid, expense, budget):
            lo = mid
        else:
            hi = mid - 1
    return lo, budget


def session_vwap_totals(bars: list[FiveMinuteBar]):
    weighted = volume = Decimal(0)
    for bar in bars:
        if bar.volume:
            count = _decimal(bar.volume)
            weighted += _decimal(bar.wap) * count
            volume += count
        yield weighted, volume


def _fill_entry(order, bars, offset, account, events):
    for index in range(offset, len(bars)):
        bar = bars[index]
        if bar.time >= order.expiry_time:
            break
        if bar.time < order.activation_time or bar.high < order.trigger:
            continue
        reference = max(bar.open, order.trigger)
        entry_price = _decimal(reference) + _slip(reference, account)
        if not _affordable(order.shares, entry_price, order.budget):
            events.append(order.event(bar.time, "rejected", "Opening gap exceeds buying power"))
            return None, index
        detail = "Filled at opening reference" if bar.open >= order.trigger else "Intrabar buy-stop touch; time is bar start"
        events.append(order.event(bar.time, "filled", detail))
        position = OpenPosition(order.signal_time, order.bear_time, bar.time, order.trigger, order.stop,
                                order.shares, entry_price, reference, order.stop, entry_price, entry_price,
                                entry_number=order.entry_number)
        position.observe(reference)
        return position, index
    return None, None


def _prepare_entry(number, signal, bar, atr, session_high, session_low, session_lower, rules, equity,
                   account, session, next_bar_open, events):
    submitted = bar.time + STEP

    def reject(reason, detail, trigger=None, stop=None, shares=None):
        events.append(OrderEvent(submitted, "rejected", detail, trigger, stop, shares, entry_number=number))
        return None, reason

    if atr is None or not math.isfinite(atr) or atr < 0:
        return reject("atr_unavailable", "ATR(20) not available at the bear close")
    trigger = order_price(session_high + rules.entry_atr_buffer * atr, account.tick_size, up=True)
    if number == 1 and session_lower is None:
        return reject("daily_lower_unavailable", "Signal session daily Lower is unavailable", trigger)
    if number == 1:
        tick = Fraction(str(account.tick_size))
        stop = float((Fraction(str(session_lower)) // tick) * tick) if math.isfinite(session_lower) else None
        stop_label = "Daily Lower"
    else:
        stop = order_price(session_low - rules.stop_atr_buffer * atr, account.tick_size, up=False)
        stop_label = "Session low minus the ATR buffer"
    if stop is None or not 0 < stop < trigger:
        return reject("invalid_stop", f"{stop_label} must round to a positive stop below the trigger", trigger, stop)
    shares, budget = _size(trigger, stop, equity, account)
    if not shares:
        return reject("cash_unavailable", "Position rounds to zero shares", trigger, stop, shares)

    upcoming = next_bar_open
    if upcoming is None:
        day = session.date
        upcoming = sessions(day + timedelta(days=1), day + timedelta(days=14))[0].open_utc
    activate = submitted if submitted < session.close_utc else upcoming
    order = PendingEntry(signal, bar.time, trigger, stop, shares, budget, activate, upcoming + STEP, number)
    events.append(order.event(submitted, "submitted", "Buy stop and fixed protective stop"))
    return order, None


def replay_day(session: Session, bars: list[FiveMinuteBar], atrs: list[float | None],
               upper: float | None, equity: float | Decimal, entry: EntrySettings, account: AccountSettings,
               exit_mode: ExitMode, *, session_lower: float | None, next_open: tuple[int, float] | None = None,
               position: OpenPosition | None = None,
               prior_lowers: tuple[float | None, float | None] = (None, None),
               next_bar_open: int | None = None, pending_entry: PendingEntry | None = None,
               holding_day: int | None = None, exit3_enabled: bool = True, exit3_max_holding_days: int = 9,
               opening_stop_candidates: tuple[StopCandidate, ...] = (),
               entry2: Entry2Settings | None = None, volume_averages: Sequence[float | Decimal | None] | None = None,
               blocked_through: int | None = None) -> DayResult:
    events: list[OrderEvent] = []
    trades: list[Trade] = []

    def result(reason=None, open_position=None, pending=None):
        return DayResult(tuple(trades), events, reason, open_position, pending)

    if exit_mode not in {"same_day_close", "next_session_open", "trailing_stop"}:
        raise ValueError(f"Unknown five-minute exit mode: {exit_mode}")
    if len(atrs) != len(bars):
        raise ValueError("ATR and five-minute bars must be aligned.")
    if exit_mode != "trailing_stop" or entry2 is None or not entry2.enabled:
        entry2 = None
    if entry2 is not None and (volume_averages is None or len(volume_averages) != len(bars)):
        raise ValueError("Volume SMA and five-minute bars must be aligned for Entry 2.")
    if exit_mode == "next_session_open" and next_open is None and pending_entry is None:
        return result("next_open_unavailable")
    if position is not None and exit_mode != "trailing_stop":
        raise ValueError("Only the managed-stop scenario carries an open position.")
    if position is not None and pending_entry is not None:
        raise ValueError("An open position and a working entry order cannot coexist.")

    first_signal_time = session.open_utc if blocked_through is None else max(session.open_utc, blocked_through + STEP)
    if position is not None:
        position = replace(position)
        if holding_day is None:
            entry_date = datetime.fromtimestamp(position.entry_time, NEW_YORK).date()
            holding_day = len(sessions(entry_date, session.date))
        level = None
        if exit3_enabled and 3 <= holding_day <= exit3_max_holding_days:
            level = max((value for value in prior_lowers if value is not None), default=None)
        trade = _advance(position, session, bars, atrs, 0, account, exit_mode, next_open, events,
                         level=level, last_exit3_day=holding_day == exit3_max_holding_days,
                         opening_stop_candidates=opening_stop_candidates)
        if trade is None:
            return result(open_position=position)
        trades.append(trade)
        first_signal_time = max(first_signal_time, trade.exit_time + STEP)
        equity = _decimal(equity) + trade.pnl

    if pending_entry is not None:
        if pending_entry.activation_time == session.open_utc:
            events.append(pending_entry.event(session.open_utc, "activated", "Eligible from this bar's open"))
        position, fill_index = _fill_entry(pending_entry, bars, 0, account, events)
        if fill_index is None:
            events.append(pending_entry.event(pending_entry.expiry_time, "expired", "Buy stop expired without a fill"))
            first_signal_time = max(first_signal_time, pending_entry.expiry_time)
        elif position is None:
            first_signal_time = max(first_signal_time, bars[fill_index].time + STEP)
        else:
            trade = _advance(position, session, bars, atrs, fill_index, account, exit_mode, next_open, events)
            if trade is None:
                return result(open_position=position)
            trades.append(trade)
            first_signal_time = max(first_signal_time, trade.exit_time + STEP)
            equity = _decimal(equity) + trade.pnl
            if first_signal_time >= session.close_utc:
                return result()

    if exit_mode == "next_session_open" and next_open is None:
        return result("next_open_unavailable")
    if upper is None and entry2 is None:
        return result("daily_upper_unavailable")
    if equity <= 0:
        return result("cash_unavailable")

    daily_upper = _decimal(upper) if upper is not None else None
    minimum_ratio = _decimal(entry2.min_volume_ratio) if entry2 is not None else None
    signal1 = signal2 = None
    confirmed = False
    entry1_done = upper is None
    reason = "daily_upper_unavailable" if entry1_done else "no_signal"
    order_resolved = False
    session_high, session_low = 0.0, math.inf
    for index, (bar, atr, (weighted, volume)) in enumerate(zip(bars, atrs, session_vwap_totals(bars), strict=True)):
        session_high = max(session_high, bar.high)
        session_low = min(session_low, bar.low)
        if bar.time < first_signal_time:
            continue
        local = datetime.fromtimestamp(bar.time, NEW_YORK).time()
        bear = bar.close < bar.open
        if not entry1_done:
            if signal1 is None and entry.entry1_start_time <= local <= entry.entry1_end_time and bar.close > max(bar.open, upper):
                signal1 = bar.time
                events.append(OrderEvent(bar.time + STEP, "signal", "Bull closed above the daily upper level"))
            if signal1 is not None:
                above_upper = volume > 0 and weighted > daily_upper * volume
                confirmed = confirmed or above_upper
                reason = "no_bear" if confirmed else "no_vwap_confirmation"

        if entry2 is not None and signal2 is None and entry2.start_time <= local <= entry2.end_time and bar.close > bar.open:
            average = volume_averages[index]
            if average is not None and average > 0 and _decimal(bar.volume) > minimum_ratio * _decimal(average):
                signal2 = bar.time
                events.append(OrderEvent(bar.time + STEP, "signal", "Bull exceeded the Volume Ratio threshold",
                                         entry_number=2))

        if not bear:
            continue
        order = None
        if not entry1_done and signal1 is not None and confirmed:
            entry1_done = True
            if not above_upper:
                reason = "vwap_below_upper_at_bear"
            else:
                order, reason = _prepare_entry(1, signal1, bar, atr, session_high, session_low, session_lower,
                                               entry, equity, account, session, next_bar_open, events)
        if order is None and signal2 is not None:
            order, reason = _prepare_entry(2, signal2, bar, atr, session_high, session_low, session_lower,
                                           entry2, equity, account, session, next_bar_open, events)
            signal2 = None
        if order is None:
            if entry1_done and entry2 is None:
                return result(reason)
            continue

        signal1 = signal2 = None
        confirmed = False
        if order.activation_time >= session.close_utc:
            return result(pending=order)
        events.append(order.event(order.activation_time, "activated", "Eligible from this bar's open"))
        position, fill_index = _fill_entry(order, bars, index + 1, account, events)
        if fill_index is None:
            return result(pending=order)
        if position is None:
            reason = "unaffordable_gap"
            first_signal_time = bars[fill_index].time + STEP
        else:
            trade = _advance(position, session, bars, atrs, fill_index, account, exit_mode, next_open, events)
            if trade is None:
                return result(open_position=position)
            trades.append(trade)
            order_resolved = True
            first_signal_time = trade.exit_time + STEP
            equity = _decimal(equity) + trade.pnl
        if entry2 is None or first_signal_time >= session.close_utc:
            return result(None if position is not None else reason)
        if equity <= 0:
            return result("cash_unavailable")
    if signal2 is not None:
        reason = "no_bear"
    return result(None if order_resolved else reason)


def _apply_stop(position, time, candidates, events):
    winner = max(candidates, key=lambda item: (item.price, -item.source), default=None)
    if winner is None or winner.price <= position.active_stop:
        return None
    old_stop = position.active_stop
    position.active_stop = winner.price
    position.active_stop_source = winner.source
    adjustment = StopAdjustment(winner.trigger_time, time, old_stop, winner.price,
                                2 if winner.source == 3 else 0, winner.source)
    position.stop_adjustments += (adjustment,)
    events.append(OrderEvent(time, "stop_adjusted", f"Exit {winner.source} raised stop from {old_stop} to {winner.price}",
                             position.entry_trigger, winner.price, position.shares, adjustment,
                             entry_number=position.entry_number))
    return winner.source


def _advance(position, session, bars, atrs, offset, account, exit_mode, next_open, events, *,
             level=None, last_exit3_day=False, opening_stop_candidates=()) -> Trade | None:
    first_eligible = datetime.combine(session.date, time(9, 45), NEW_YORK).timestamp() if level is not None else None
    queued = opening_stop_candidates
    for index in range(offset, len(bars)):
        bar = bars[index]
        if position.pending_stop is not None:
            queued += (position.pending_stop,)
            position.pending_stop = None
        if queued:
            if _apply_stop(position, bar.time, queued, events) == 3:
                first_eligible = None
            queued = ()
        stop = position.active_stop
        entry_bar = bar.time == position.entry_time
        intrabar_entry = entry_bar and bar.open < position.entry_trigger
        if bar.low <= stop:
            reference = stop if entry_bar else min(bar.open, stop)
            if not intrabar_entry:
                position.observe(bar.open)
            return _finish(position, bar.time, reference, account, events, "protective_stop",
                           gap_possible=not entry_bar, ambiguous=intrabar_entry and bar.close > stop)
        position.observe(bar.high, bar.close if intrabar_entry else bar.low)
        atr = atrs[index]
        if (first_eligible is not None and bar.time >= first_eligible and bar.close > bar.open
                and bar.high < level and atr is not None and math.isfinite(atr) and atr >= 0):
            if last_exit3_day and bar.time + STEP >= session.close_utc:
                continue
            tick = Fraction(str(account.tick_size))
            raw_stop = Fraction(str(bar.low)) - Fraction(str(atr)) / 2
            candidate = float((raw_stop // tick) * tick)
            if candidate > stop:
                position.pending_stop = StopCandidate(3, bar.time, candidate)
                first_eligible = None
    if exit_mode == "trailing_stop" or (exit_mode == "next_session_open" and next_open is None):
        return None
    if exit_mode == "same_day_close":
        return _finish(position, session.close_utc, bars[-1].close, account, events, exit_mode)
    exit_time, exit_reference = next_open
    return _finish(position, exit_time, exit_reference, account, events, exit_mode, gap_possible=True)


def _finish(position, exit_time, exit_reference, account, events, reason, *,
            gap_possible=False, ambiguous=False) -> Trade:
    stop, shares, entry_price = position.active_stop, position.shares, position.entry_price
    exit_raw = _decimal(exit_reference)
    exit_price = exit_raw - _slip(exit_reference, account)
    if exit_price <= 0:
        raise ValueError("Modeled exit price is nonpositive; check the slippage settings.")
    fees = _decimal(commission(shares, entry_price)) + _decimal(commission(shares, exit_price))
    exit_gap = max(Decimal(0), _decimal(stop) - exit_raw) if gap_possible else Decimal(0)
    entry_raw = _decimal(position.entry_reference)
    position.observe(exit_raw, exit_price)
    risk = entry_price - _decimal(position.initial_stop)
    source = position.active_stop_source if reason == "protective_stop" else None
    detail = (f"Exit {source}" if source is not None else "Initial SL") if reason == "protective_stop" else reason
    events.append(OrderEvent(exit_time, "closed", detail, position.entry_trigger, stop, shares,
                             entry_number=position.entry_number))
    return Trade(
        position.signal_time, position.bear_time, position.entry_time, exit_time, position.entry_trigger,
        position.initial_stop, float(entry_price), float(exit_price), shares,
        (exit_price - entry_price) * shares - fees, float(fees),
        float((entry_price - entry_raw + exit_raw - exit_price) * shares),
        float((entry_raw - _decimal(position.entry_trigger) + exit_gap) * shares), reason, ambiguous,
        float((position.high - entry_price) / risk), float((entry_price - position.low) / risk),
        position.stop_adjustments, source, position.entry_number,
    )
