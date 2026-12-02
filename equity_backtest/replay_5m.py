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
    max_days_in_rid_range: int = 24


@dataclass(frozen=True)
class Entry2Settings:
    enabled: bool = False
    start_time: time = time(10, 30)
    end_time: time = time(14, 30)
    min_volume_ratio: float = 5.0
    entry_atr_buffer: float = 0.25
    max_days_in_rid_range: int = 24


@dataclass(frozen=True)
class Entry2Prior:
    upper: float
    bull_time: int
    close: float


def qualify_entry2_prior(
    bars: Sequence[FiveMinuteBar], volume_averages: Sequence[Decimal | float | None],
    upper: float | None, settings: Entry2Settings, *, daily_volume_ratio: Fraction | float | None,
) -> Entry2Prior | None:
    if len(bars) != len(volume_averages):
        raise ValueError("Volume SMA and five-minute bars must be aligned for Entry 2.")
    if not settings.enabled or not bars or upper is None or bars[-1].close <= upper:
        return None
    if daily_volume_ratio is None or not daily_volume_ratio > 1:
        return None
    minimum_ratio = _decimal(settings.min_volume_ratio)
    for bar, average in zip(bars, volume_averages, strict=True):
        local = datetime.fromtimestamp(bar.time, NEW_YORK).time()
        if local > settings.end_time:
            break
        if (local >= settings.start_time and bar.close > bar.open and average is not None and average > 0
                and _decimal(bar.volume) > minimum_ratio * _decimal(average)):
            return Entry2Prior(upper, bar.time, bars[-1].close)
    return None


@dataclass(frozen=True)
class Entry3Settings:
    enabled: bool = False
    ema_period: int = 20
    atr_sma_period: int = 60
    entry_atr_buffer: float = 0.25
    next_day_entry: bool = True
    start_time: time = time(9, 30)
    max_days_in_rid_range: int = 24


@dataclass(frozen=True)
class Entry3Prior:
    signal_time: int
    upper: float
    atr_close_ratio: float
    high: float


@dataclass(frozen=True)
class Entry4Settings:
    enabled: bool = False
    fast_ema_period: int = 20
    slow_ema_period: int = 50
    start_time: time | None = None
    entry_atr_buffer: float | None = None
    next_day_entry: bool | None = None
    max_days_in_rid_range: int = 24

    def order_rules(self, defaults: Entry3Settings) -> Entry3Settings:
        return replace(
            defaults,
            start_time=defaults.start_time if self.start_time is None else self.start_time,
            entry_atr_buffer=defaults.entry_atr_buffer if self.entry_atr_buffer is None else self.entry_atr_buffer,
            next_day_entry=defaults.next_day_entry if self.next_day_entry is None else self.next_day_entry,
        )


@dataclass(frozen=True)
class Entry4Prior:
    signal_time: int
    upper: float
    high: float
    fast_ema: float
    slow_ema: float


@dataclass(frozen=True)
class Entry5Settings:
    enabled: bool = False
    ema_period: int = 50
    entry_atr_buffer: float = 0.25
    stop_lookback_days: int = 1
    max_days_in_rid_range: int = 24


@dataclass(frozen=True)
class Entry5Signal:
    high: float
    atr: float
    stop_low: float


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
    prior_signal_time: int | None = None
    prior_upper: float | None = None
    prior_atr_close_ratio: float | None = None
    prior_fast_ema: float | None = None
    prior_slow_ema: float | None = None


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
    skip_reasons: dict[int, str]
    position: OpenPosition | None = None
    pending_entry: PendingEntry | None = None

    @property
    def skip_reason(self) -> str | None:
        return self.skip_reasons.get(2) or self.skip_reasons.get(1)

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


def _prepare_entry(number, signal, bar, atr, session_high, stop_level, rules, equity,
                   account, session, next_bar_open, events, *, trigger_floor: float | None = None,
                   stop_source: str | None = None, next_day_entry: bool = True):
    submitted = bar.time + STEP

    def reject(reason, detail, trigger=None, stop=None, shares=None):
        events.append(OrderEvent(submitted, "rejected", detail, trigger, stop, shares, entry_number=number))
        return None, reason

    if atr is None or not math.isfinite(atr) or atr < 0:
        return reject("atr_unavailable", "ATR(20) not available at the bear close")
    buffered_high = session_high + rules.entry_atr_buffer * atr
    trigger = order_price(buffered_high if trigger_floor is None else max(buffered_high, trigger_floor),
                          account.tick_size, up=True)
    if number in (1, 3, 4) and stop_level is None:
        detail = "Signal session daily Lower is unavailable" if number == 1 else "Order session Daily Lower is unavailable"
        return reject("daily_lower_unavailable", detail, trigger)
    tick = Fraction(str(account.tick_size))
    stop = float((Fraction(str(stop_level)) // tick) * tick) if math.isfinite(stop_level) else None
    stop_label = stop_source or ("Daily Lower" if number == 1 else "Previous session Daily Upper")
    if stop is None or not 0 < stop < trigger:
        return reject("invalid_stop", f"{stop_label} must round to a positive stop below the trigger", trigger, stop)
    shares, budget = _size(trigger, stop, equity, account)
    if not shares:
        return reject("cash_unavailable", "Position rounds to zero shares", trigger, stop, shares)

    activate, expires = submitted, session.close_utc
    if next_day_entry:
        upcoming = next_bar_open
        if upcoming is None:
            day = session.date
            upcoming = sessions(day + timedelta(days=1), day + timedelta(days=14))[0].open_utc
        if submitted >= session.close_utc:
            activate = upcoming
        expires = upcoming + STEP
    order = PendingEntry(signal, bar.time, trigger, stop, shares, budget, activate, expires, number)
    detail = "Buy stop and fixed protective stop" if stop_source is None else f"Buy stop with initial stop from {stop_source}"
    events.append(order.event(submitted, "submitted", detail))
    return order, None


def prepare_entry5(signal: Entry5Signal, session: Session, activation_time: int, expiry_time: int,
                   settings: Entry5Settings, equity: float | Decimal,
                   account: AccountSettings) -> tuple[PendingEntry | None, list[OrderEvent], str | None]:
    close = session.close_utc
    events = [OrderEvent(close, "signal", "Daily bear closed above its EMA", entry_number=5)]
    tick = Fraction(str(account.tick_size))
    try:
        buffered_high = Fraction(str(signal.high)) + Fraction(str(settings.entry_atr_buffer)) * Fraction(str(signal.atr))
        trigger = float(math.ceil(buffered_high / tick) * tick)
    except (OverflowError, ValueError):
        events.append(OrderEvent(close, "rejected", "Buffered daily high is outside the supported price range",
                                 entry_number=5))
        return None, events, "invalid_trigger"
    stop = float((Fraction(str(signal.stop_low)) // tick) * tick)
    if not 0 < stop < trigger:
        events.append(OrderEvent(close, "rejected", "Daily low must round to a positive stop below the trigger",
                                 trigger, stop, entry_number=5))
        return None, events, "invalid_stop"
    shares, budget = _size(trigger, stop, equity, account)
    if not shares:
        events.append(OrderEvent(close, "rejected", "Position rounds to zero shares", trigger, stop, shares,
                                 entry_number=5))
        return None, events, "cash_unavailable"
    order = PendingEntry(close, close - STEP, trigger, stop, shares, budget, activation_time, expiry_time, 5)
    events.append(order.event(close, "submitted", "Daily buy stop with fixed protective stop"))
    return order, events, None


def _prepare_ema_entry(number, prior, bar, atr, session_high, session_lower, rules, equity,
                       account, session, next_bar_open, events):
    if number == 3:
        detail = "Prior daily ATR/Close and EMA qualified"
        indicators = {"prior_atr_close_ratio": prior.atr_close_ratio}
    else:
        detail = "Prior daily fast EMA turned green above the slow EMA"
        indicators = {"prior_fast_ema": prior.fast_ema, "prior_slow_ema": prior.slow_ema}
    events.append(OrderEvent(bar.time + STEP, "signal", detail, entry_number=number,
                             prior_signal_time=prior.signal_time, prior_upper=prior.upper, **indicators))
    stop_level = session_lower
    stop_source = "Daily Lower"
    if stop_level is not None:
        if not math.isfinite(stop_level) or stop_level <= 0:
            stop_level = None
        elif prior.upper < stop_level:
            stop_level = prior.upper
            stop_source = "Previous session Daily Upper"
        elif prior.upper == stop_level:
            stop_source = "Daily Lower and previous session Daily Upper (equal)"
    return _prepare_entry(number, prior.signal_time, bar, atr, max(session_high, prior.high), stop_level,
                          rules, equity, account, session, next_bar_open, events, trigger_floor=prior.upper,
                          stop_source=stop_source, next_day_entry=rules.next_day_entry)


def replay_day(session: Session, bars: list[FiveMinuteBar], atrs: list[float | None],
               upper: float | None, equity: float | Decimal, entry: EntrySettings, account: AccountSettings,
               exit_mode: ExitMode, *, session_lower: float | None, next_open: tuple[int, float] | None = None,
               position: OpenPosition | None = None,
               prior_lowers: tuple[float | None, float | None] = (None, None),
               next_bar_open: int | None = None, pending_entry: PendingEntry | None = None,
               holding_day: int | None = None, exit3_enabled: bool = True, exit3_max_holding_days: int = 9,
               opening_stop_candidates: tuple[StopCandidate, ...] = (),
               entry2: Entry2Settings | None = None, entry2_prior: Entry2Prior | None = None,
               entry3: Entry3Settings | None = None, entry3_prior: Entry3Prior | None = None,
               entry4_order_rules: Entry3Settings | None = None, entry4_prior: Entry4Prior | None = None,
               blocked_through: int | None = None, entry1_enabled: bool = True) -> DayResult:
    events: list[OrderEvent] = []
    trades: list[Trade] = []
    entry1_reason = entry2_reason = None
    ema_reasons = {}

    def result(open_position=None, pending=None):
        if opening_event is not None:
            # An opening confirmation can share its timestamp with a submission.
            events.insert(0, opening_event)
            events.sort(key=lambda event: event.time)
        skips = {number: reason for number, reason in ((1, entry1_reason), (2, entry2_reason), *ema_reasons.items())
                 if reason}
        return DayResult(tuple(trades), events, skips, open_position, pending)

    opening_event = None
    if exit_mode not in {"same_day_close", "next_session_open", "trailing_stop"}:
        raise ValueError(f"Unknown five-minute exit mode: {exit_mode}")
    if len(atrs) != len(bars):
        raise ValueError("ATR and five-minute bars must be aligned.")
    if exit_mode != "trailing_stop" or entry2 is None or not entry2.enabled:
        entry2 = None
    ema_entries = {}
    ema_ready = {}
    if exit_mode == "trailing_stop":
        if entry3 is not None and entry3.enabled:
            ema_entries[3] = (entry3, entry3_prior)
        if entry4_order_rules is not None:
            ema_entries[4] = (entry4_order_rules, entry4_prior)
        for number, (rules, prior) in ema_entries.items():
            if prior is not None and all(math.isfinite(price) and price > 0 for price in (prior.upper, prior.high)):
                ema_ready[number] = (rules, prior)
            else:
                ema_reasons[number] = f"entry{number}_prior_unqualified"
    if exit_mode == "next_session_open" and next_open is None and pending_entry is None:
        entry1_reason = "next_open_unavailable"
        return result()
    if position is not None and exit_mode != "trailing_stop":
        raise ValueError("Only the managed-stop scenario carries an open position.")
    if position is not None and pending_entry is not None:
        raise ValueError("An open position and a working entry order cannot coexist.")

    entry2_ready = False
    if entry2 is not None:
        if entry2_prior is None:
            entry2_reason = "entry2_prior_unqualified"
        elif bars[0].low <= entry2_prior.upper:
            entry2_reason = "entry2_opening_low_not_above_prior_upper"
            opening_event = OrderEvent(
                bars[0].time + STEP, "rejected", "Opening candle low did not exceed the previous session's Daily Upper",
                entry_number=2, prior_signal_time=entry2_prior.bull_time, prior_upper=entry2_prior.upper,
            )
        else:
            entry2_ready = True
            opening_event = OrderEvent(
                bars[0].time + STEP, "signal", "Opening candle low exceeded the previous session's Daily Upper",
                entry_number=2, prior_signal_time=entry2_prior.bull_time, prior_upper=entry2_prior.upper,
            )

    first_signal_time = session.open_utc if blocked_through is None else max(session.open_utc, blocked_through + STEP)
    if position is not None:
        position = replace(position)
        if holding_day is None:
            entry_date = datetime.fromtimestamp(position.entry_time, NEW_YORK).date()
            holding_day = len(sessions(entry_date, session.date))
        level = None
        if exit3_enabled and position.entry_number in (1, 2) and 3 <= holding_day <= exit3_max_holding_days:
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
            if pending_entry.expiry_time > session.close_utc:
                return result(pending=pending_entry)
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
        entry1_reason = "next_open_unavailable"
        return result()
    if entry1_enabled and upper is None and entry2 is None and not ema_entries:
        entry1_reason = "daily_upper_unavailable"
        return result()
    if equity <= 0:
        if entry1_enabled:
            entry1_reason = "cash_unavailable"
        if entry2 is not None:
            entry2_reason = entry2_reason or "cash_unavailable"
        ema_reasons.update(dict.fromkeys(ema_ready, "cash_unavailable"))
        return result()

    daily_upper = _decimal(upper) if upper is not None else None
    signal1 = None
    confirmed = False
    entry1_done = not entry1_enabled or upper is None
    if entry1_enabled:
        entry1_reason = "daily_upper_unavailable" if upper is None else "no_signal"
    if entry2_ready:
        entry2_reason = "no_bear"
    ema_reasons.update(dict.fromkeys(ema_ready, "no_bear"))
    session_high = 0.0
    for index, (bar, atr, (weighted, volume)) in enumerate(zip(bars, atrs, session_vwap_totals(bars), strict=True)):
        session_high = max(session_high, bar.high)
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
                entry1_reason = "no_bear" if confirmed else "no_vwap_confirmation"

        if not bear:
            continue
        order = None
        if not entry1_done and signal1 is not None and confirmed:
            entry1_done = True
            if not above_upper:
                entry1_reason = "vwap_below_upper_at_bear"
            else:
                order, entry1_reason = _prepare_entry(1, signal1, bar, atr, session_high, session_lower,
                                                     entry, equity, account, session, next_bar_open, events)
        if order is None and entry2_ready:
            entry2_ready = False
            order, entry2_reason = _prepare_entry(2, bars[0].time, bar, atr, session_high, entry2_prior.upper,
                                                  entry2, equity, account, session, next_bar_open, events,
                                                  trigger_floor=entry2_prior.close)
        if order is None:
            for number, (rules, prior) in tuple(ema_ready.items()):
                if local < rules.start_time:
                    continue
                del ema_ready[number]
                order, ema_reasons[number] = _prepare_ema_entry(
                    number, prior, bar, atr, session_high, session_lower, rules, equity,
                    account, session, next_bar_open, events,
                )
                if order is not None:
                    break
        if order is None:
            if entry1_done and not entry2_ready and not ema_ready:
                return result()
            continue

        signal1 = None
        confirmed = False
        position, fill_index = None, None
        if order.activation_time < session.close_utc:
            events.append(order.event(order.activation_time, "activated", "Eligible from this bar's open"))
            position, fill_index = _fill_entry(order, bars, index + 1, account, events)
        if fill_index is None:
            if order.expiry_time <= session.close_utc:
                events.append(order.event(order.expiry_time, "expired", "Buy stop expired without a fill"))
                return result()
            return result(pending=order)
        if position is None:
            if order.entry_number == 1:
                entry1_reason = "unaffordable_gap"
            elif order.entry_number == 2:
                entry2_reason = "unaffordable_gap"
            else:
                ema_reasons[order.entry_number] = "unaffordable_gap"
            first_signal_time = bars[fill_index].time + STEP
        else:
            trade = _advance(position, session, bars, atrs, fill_index, account, exit_mode, next_open, events)
            if trade is None:
                return result(open_position=position)
            trades.append(trade)
            first_signal_time = trade.exit_time + STEP
            equity = _decimal(equity) + trade.pnl
        if (entry1_done and not entry2_ready and not ema_ready) or first_signal_time >= session.close_utc:
            return result()
        if equity <= 0:
            if not entry1_done:
                entry1_reason = "cash_unavailable"
            if entry2_ready:
                entry2_reason = "cash_unavailable"
            ema_reasons.update(dict.fromkeys(ema_ready, "cash_unavailable"))
            return result()
    return result()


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
