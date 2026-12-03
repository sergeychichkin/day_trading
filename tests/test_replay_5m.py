from dataclasses import replace
from datetime import date, time

import pytest

from equity_backtest.history_5m import FiveMinuteBar, expected_times, sessions


@pytest.fixture
def replay():
    from equity_backtest import replay_5m
    return replay_5m


def tape(overrides=None, day=date(2025, 11, 26)):
    session, = sessions(day, day)
    values = {0: (100, 101, 98, 100), 1: (100, 101, 99, 99),
              2: (100, 102, 99, 101.5), 3: (101.5, 102, 100, 101)}
    values.update(overrides or {})
    bars = []
    for i, timestamp in enumerate(expected_times(session)):
        opening, high, low, close = values.get(i, (100, 101, 99, 100))
        bars.append(FiveMinuteBar(timestamp, opening, high, low, close, 10, min(max(101.5, low), high)))
    return session, bars


def simulate(replay, overrides=None, *, entry=None, account=None, mode="same_day_close",
             day=date(2025, 11, 26), next_open=None, session_lower=97.5):
    session, bars = tape(overrides, day)
    return replay.replay_day(session, bars, [2] * len(bars), 101, 100000,
                             entry or replay.EntrySettings(), account or replay.AccountSettings(), mode,
                               next_open=next_open, session_lower=session_lower)


def test_short_entry1_requires_strict_vwap_and_first_bull(replay):
    session, bars = tape({0: (101, 101.5, 98, 99), 1: (99, 101, 98.1, 100)})
    bars[0] = replace(bars[0], wap=99)
    bars[1] = replace(bars[1], wap=99.5)
    following, _ = tape(day=date(2025, 11, 28))

    def run():
        return replay.replay_day(session, bars, [2.04] * len(bars), 104.001, 100000,
                                 replay.EntrySettings(), replay.AccountSettings(), "trailing_stop",
                                 session_lower=100, direction="short")

    order = run().pending_entry
    assert order.direction == "short"
    assert (order.trigger, order.stop) == (97.49, 104.01)
    assert (order.signal_time, order.bear_time) == (session.open_utc, session.open_utc + 300)
    assert (order.activation_time, order.expiry_time) == (session.open_utc + 600, following.open_utc + 300)
    bars[1] = replace(bars[1], wap=101)
    rejected = run()
    assert rejected.pending_entry is None and rejected.position is None
    assert rejected.skip_reason == "vwap_above_lower_at_bull"


@pytest.mark.parametrize(("opening", "low", "close", "entry", "pnl", "gap", "ambiguous"), [
    (99, 98, 103, 98.99, -1206, 200, False),
    (102, 99, 103, 99.99, -1006, 0, True),
])
def test_short_fill_costs_and_ambiguity(replay, opening, low, close, entry, pnl, gap, ambiguous):
    session, bars = tape({0: (opening, 106, low, close)})
    order = replay.PendingEntry(session.open_utc - 600, session.open_utc - 300, 100, 105, 200, 100000,
                                session.open_utc, session.open_utc + 300, direction="short")
    account = replace(replay.AccountSettings(), slippage_bps=0)
    result = replay.replay_day(session, bars, [2] * len(bars), None, 100000,
                               replay.EntrySettings(), account, "trailing_stop", session_lower=None,
                               pending_entry=order, entry1_enabled=False, direction="short")
    trade = result.trade
    assert (trade.entry_price, trade.exit_price, trade.pnl) == (entry, 105.01, pnl)
    assert (trade.commission, trade.slippage, trade.gap_slippage, trade.ambiguous) == (2, 4, gap, ambiguous)
    expected_fill = "sell-stop" if ambiguous else "opening"
    assert expected_fill in result.events[1].detail


def test_short_size_is_capped_by_gross_exposure(replay):
    account = replace(replay.AccountSettings(), risk_pct=10, cash_cap=0.25, slippage_bps=0)
    shares, budget = replay._size(100, 101, 1000, account, "short")
    assert (shares, budget) == (2, 250)
    assert replay._size(0.01, 1, 1000, account, "short")[0] == 0


def test_short_trigger_rounds_a_sub_tick_low_down(replay):
    session, bars = tape()
    order, reason = replay._prepare_entry(
        1, session.open_utc, bars[1], 0, 99.699999999997, 101,
        replay.EntrySettings(), 100000, replay.AccountSettings(), session, None, [], direction="short",
    )
    assert reason is None and order.trigger == 99.69


def test_prepare_short_entry2_rounds_prices_and_sizes(replay):
    signal_day, first, second, last = sessions(date(2025, 11, 26), date(2025, 12, 2))
    signal = replay.ShortEntry2Signal(98.01, 108.01, 2.02, 5, 100, 102, 104)
    settings = replay.ShortEntry2Settings(enabled=True)
    account = replay.AccountSettings()
    order, events, reason = replay.prepare_short_entry2(
        signal, signal_day, first.open_utc, last.close_utc, settings, 100000, account,
    )
    assert reason is None
    assert (order.entry_number, order.direction, order.trigger, order.stop, order.shares) == (2, "short", 97.50, 108.52, 90)
    assert (order.signal_time, order.activation_time, order.expiry_time) == (
        signal_day.close_utc, first.open_utc, last.close_utc,
    )
    assert [(event.action, event.time) for event in events] == [
        ("signal", signal_day.close_utc), ("submitted", signal_day.close_utc),
    ]
    different, _, _ = replay.prepare_short_entry2(
        signal, signal_day, first.open_utc, second.close_utc, replace(settings, stop_atr_buffer=0), 100000, account,
    )
    assert (different.trigger, different.stop) == (97.50, 108.01)
    assert replay.prepare_short_entry2(
        signal, signal_day, first.open_utc, last.close_utc, replace(settings, entry_atr_buffer=100), 100000, account,
    )[2] == "invalid_trigger"


@pytest.mark.parametrize(("mode", "reference", "reason"), [
    ("same_day_close", 95, "same_day_close"),
    ("next_session_open", 96, "next_session_open"),
])
def test_short_legacy_covers_profitably(replay, mode, reference, reason):
    session, bars = tape()
    bars[-1] = replace(bars[-1], low=95, close=95)
    following, _ = tape(day=date(2025, 11, 28))
    position = replay.OpenPosition(session.open_utc, session.open_utc, session.open_utc - 300,
                                   100, 105, 200, replay.Decimal("99.99"), 100, 105,
                                   replay.Decimal(100), replay.Decimal("99.99"), direction="short")
    account = replace(replay.AccountSettings(), slippage_bps=0)
    result = replay._advance(position, session, bars, [2] * len(bars), 0, account,
                              mode, (following.open_utc, 96), [])
    assert result.exit_reason == reason
    assert result.exit_time == (session.close_utc if mode == "same_day_close" else following.open_utc)
    assert result.exit_price == pytest.approx(reference + 0.01)
    assert float(result.pnl) == pytest.approx((99.99 - reference - 0.01) * 200 - 2)
    assert result.mfe_r == pytest.approx(4.99 / 5.01)
    assert result.mae_r == pytest.approx(2.01 / 5.01)


@pytest.mark.parametrize("entry_number", [1, 2])
def test_short_exit3_lowers_cover_stop_on_next_bar(replay, entry_number):
    session, bars = tape({3: (101, 102, 100, 100.5), 4: (104, 105, 103, 104)})
    position = replay.OpenPosition(session.open_utc - 600, session.open_utc - 600, session.open_utc - 300,
                                   95, 110, 10, replay.Decimal(95), 95, 110,
                                   replay.Decimal(95), replay.Decimal(95), entry_number=entry_number, direction="short")
    result = replay.replay_day(session, bars, [2] * len(bars), None, 100000,
                               replay.EntrySettings(), replay.AccountSettings(), "trailing_stop",
                               session_lower=None, prior_uppers=(99, 102), position=position,
                               holding_day=3, direction="short")
    trade = result.trade
    adjustment, = trade.stop_adjustments
    assert (adjustment.source, adjustment.new_stop, adjustment.effective_time) == (3, 103, bars[4].time)
    assert trade.stop_source == 3 and trade.exit_time == bars[4].time
    assert trade.entry_number == entry_number
    assert trade.gap_slippage == 10
    assert "lowered stop" in next(event.detail for event in result.events if event.adjustment)


def test_short_stop_selection_preserves_ties(replay):
    position = replay.OpenPosition(0, 0, 0, 95, 110, 10, replay.Decimal(95), 95, 110,
                                   replay.Decimal(95), replay.Decimal(95), direction="short")
    events = []
    assert replay._apply_stop(position, 100, (
        replay.StopCandidate(3, 10, 108), replay.StopCandidate(5, 10, 105), replay.StopCandidate(4, 10, 105),
    ), events) == 4
    assert replay._apply_stop(position, 200, (replay.StopCandidate(3, 150, 105),), events) is None
    assert (position.active_stop, position.active_stop_source, len(events)) == (105, 4, 1)


@pytest.mark.parametrize("source", [4, 5])
def test_short_entry2_opening_daily_stop_covers(replay, source):
    session, bars = tape({0: (106, 107, 104, 105)})
    position = replay.OpenPosition(session.open_utc - 600, session.open_utc - 600, session.open_utc - 300,
                                   95, 110, 10, replay.Decimal(95), 95, 110,
                                   replay.Decimal(95), replay.Decimal(95), entry_number=2, direction="short")
    result = replay.replay_day(
        session, bars, [2] * len(bars), None, 100000, replay.EntrySettings(), replay.AccountSettings(), "trailing_stop",
        session_lower=None, position=position, holding_day=2, direction="short",
        opening_stop_candidates=(replay.StopCandidate(source, session.open_utc - 3600, 105),),
    )
    trade = result.trade
    assert (trade.entry_number, trade.stop_source, trade.exit_time, trade.gap_slippage) == (2, source, session.open_utc, 10)


@pytest.mark.parametrize("fill", [False, True])
def test_entry5_carries_unchanged_until_fill_or_expiry(replay, fill):
    monday, tuesday, wednesday, friday = sessions(date(2025, 11, 24), date(2025, 11, 28))
    order = replay.PendingEntry(monday.close_utc, monday.close_utc - 300, 105, 97, 100, 100000,
                                tuesday.open_utc, friday.close_utc, 5)
    events = []
    for session in (tuesday, wednesday, friday):
        overrides = {41: (104, 105, 103, 104)} if session == friday and fill else {}
        _, bars = tape(overrides, day=session.date)
        outcome = replay.replay_day(session, bars, [2] * len(bars), None, 100000,
                                    replay.EntrySettings(), replay.AccountSettings(), "trailing_stop",
                                    session_lower=None, pending_entry=order, entry1_enabled=False)
        events.extend(outcome.events)
        if session != friday:
            assert outcome.pending_entry == order
    assert outcome.pending_entry is None
    assert [event.action for event in events] == ["activated", "filled" if fill else "expired"]
    assert (events[0].time, events[-1].time) == (tuesday.open_utc, friday.close_utc - (300 if fill else 0))
    assert all((event.trigger, event.stop, event.shares, event.order_id) ==
               (105, 97, 100, monday.close_utc) for event in events)


def test_prepare_entry5_rounds_and_sizes_daily_order(replay):
    signal, first, _, last = sessions(date(2025, 11, 24), date(2025, 11, 28))
    daily = replay.Entry5Signal(high=105, atr=2.02, stop_low=99.999)
    settings, account = replay.Entry5Settings(), replay.AccountSettings()
    order, events, reason = replay.prepare_entry5(daily, signal, first.open_utc, last.close_utc,
                                                   settings, 100000, account)
    assert reason is None
    assert (order.trigger, order.stop, order.shares, order.entry_number) == (105.51, 99.99, 181, 5)
    assert [(event.action, event.time) for event in events] == [
        ("signal", signal.close_utc), ("submitted", signal.close_utc),
    ]
    order, events, reason = replay.prepare_entry5(daily, signal, first.open_utc, last.close_utc,
                                                   settings, 1, account)
    assert order is None and reason == "cash_unavailable"
    assert events[-1].action == "rejected"
    order, events, reason = replay.prepare_entry5(daily, signal, first.open_utc, last.close_utc,
                                                   replace(settings, entry_atr_buffer=1e308), 100000, account)
    assert order is None and reason == "invalid_trigger"
    assert events[-1].action == "rejected"
    just_above_tick = replay.Entry5Signal(high=105.000000000002, atr=2.02, stop_low=99)
    order, _, _ = replay.prepare_entry5(just_above_tick, signal, first.open_utc, last.close_utc,
                                        replace(settings, entry_atr_buffer=0), 100000, account)
    assert order.trigger == 105.01


def test_first_bull_and_first_later_bear_own_the_only_setup(replay):
    session, _ = tape()
    result = simulate(replay, {0: (100, 101, 98, 101), 4: (100, 102, 97, 100),
                              5: (101, 103, 98, 102)})
    trade = result.trade
    assert (trade.signal_time, trade.bear_time) == (session.open_utc + 600, session.open_utc + 900)
    assert (trade.entry_trigger, trade.initial_stop, trade.shares) == (102.5, 97.5, 200)
    assert simulate(replay, {2: (100, 101, 99, 100), 3: (100, 103, 99, 102)}).trade is None


@pytest.mark.parametrize("mode", ["same_day_close", "next_session_open", "trailing_stop"])
@pytest.mark.parametrize("lower", [97.509, 97.509999999999])
def test_session_lower_sets_initial_stop_and_size(replay, mode, lower):
    for low in (98, 95):
        session, bars = tape({0: (100, 101, low, 100), 4: (103, 105, 100, 104)})
        following, _ = tape(day=date(2025, 11, 28))
        result = replay.replay_day(session, bars, [2] * len(bars), 101, 100000,
                                   replay.EntrySettings(), replay.AccountSettings(), mode,
                                   session_lower=lower, next_open=(following.open_utc, 104))
        trade = result.trade or result.position
        assert (trade.entry_trigger, trade.initial_stop, trade.shares) == (102.5, 97.5, 200)


@pytest.mark.parametrize(("lower", "reason"), [
    (None, "daily_lower_unavailable"), (102.5, "invalid_stop"),
    (0.001, "invalid_stop"), (float("nan"), "invalid_stop"),
])
def test_unusable_session_lower_rejects_new_order(replay, lower, reason):
    session, bars = tape({4: (103, 105, 100, 104)})
    result = replay.replay_day(session, bars, [2] * len(bars), 101, 100000,
                               replay.EntrySettings(), replay.AccountSettings(), "same_day_close",
                               session_lower=lower)
    assert result.skip_reason == reason
    assert result.trade is None
    assert [event.action for event in result.events] == ["signal", "rejected"]


def test_carried_stop_executes_without_current_session_lower(replay):
    session, bars = tape({0: (97, 100, 96, 100)}, day=date(2025, 11, 28))
    result = replay.replay_day(session, bars, [2] * len(bars), 101, 100000,
                               replay.EntrySettings(), replay.AccountSettings(), "trailing_stop",
                               session_lower=None, position=entered_wednesday(replay))
    trade, = result.completed_trades
    assert (trade.exit_reason, trade.exit_time) == ("protective_stop", session.open_utc)


@pytest.mark.parametrize(("vwaps", "bear_index"), [
    ([102, 102, 102, 102, 102, 102], 3),
    ([100, 100, 100, 102, 102, 102], 3),
    ([100, 100, 100, 100, 102, 102], 5),
    ([100, 100, 102, 100, 102, 102], None),
    ([100, 100, 101, 101, 101, 101], None),
])
def test_vwap_sequence_uses_running_high_and_requires_confirmation_at_bear_close(replay, vwaps, bear_index):
    session, bars = tape({0: (104, 105, 100, 104), 5: (101.5, 102, 99, 101),
                          6: (105, 106, 100, 105.5)})
    for i, wap in enumerate(vwaps):
        bars[i] = replace(bars[i], wap=wap, volume=100 ** i)
    result = replay.replay_day(session, bars, [2] * len(bars), 101, 100000,
                               replay.EntrySettings(), replay.AccountSettings(), "same_day_close",
                               session_lower=97.5)
    if bear_index is None:
        assert result.trade is None
        assert not any(event.action == "submitted" for event in result.events)
    else:
        assert result.trade.bear_time == bars[bear_index].time
        assert result.trade.entry_trigger == 105.5


def test_vwap_equal_to_upper_after_confirmation_rejects_first_bear(replay):
    session, bars = tape({5: (103, 104, 100, 102), 6: (104, 106, 100, 105)})
    for index, wap in enumerate((101, 101, 102, 100, 104, 104)):
        bars[index] = replace(bars[index], wap=wap)
    result = replay.replay_day(session, bars, [2] * len(bars), 101, 100000,
                               replay.EntrySettings(), replay.AccountSettings(), "same_day_close",
                               session_lower=97.5)
    assert result.skip_reason == "vwap_below_upper_at_bear"
    assert not any(event.action == "submitted" for event in result.events)


def test_fractional_vwap_equal_to_upper_never_confirms(replay):
    session, bars = tape({4: (103, 105, 101, 104)})
    bars = [replace(bar, wap=100.03, volume=3 if index == 0 else 0) for index, bar in enumerate(bars)]
    result = replay.replay_day(session, bars, [2] * len(bars), 100.03, 100000,
                               replay.EntrySettings(), replay.AccountSettings(), "same_day_close",
                               session_lower=97.5)
    assert result.skip_reason == "no_vwap_confirmation"
    assert not any(event.action == "submitted" for event in result.events)


@pytest.mark.parametrize(("first_high", "fill"), [(106, True), (105, False)])
def test_order_carries_over_weekend_and_expires_before_935(replay, first_high, fill):
    early_day = date(2025, 11, 28)
    early, _ = tape(day=early_day)
    monday, bars = tape({0: (104, first_high, 100, 104), 1: (104, 107, 100, 105)}, day=date(2025, 12, 1))
    result = simulate(replay, {3: (100, 101, 99, 100), 41: (102, 105, 99, 100)}, day=early_day)
    assert result.trade is None
    order = result.pending_entry
    assert order.activation_time == monday.open_utc
    assert order.expiry_time == monday.open_utc + 300
    assert next(event.time for event in result.events if event.action == "submitted") == early.close_utc
    result = replay.replay_day(monday, bars, [2] * len(bars), None, 100000,
                               replay.EntrySettings(), replay.AccountSettings(), "same_day_close",
                               pending_entry=order, session_lower=None)
    assert result.pending_entry is None
    if fill:
        assert result.trade.entry_time == monday.open_utc
        assert result.trade.exit_time == monday.close_utc
        assert result.trade.initial_stop == 97.5
    else:
        assert result.trade is None
        assert [event.time for event in result.events if event.action == "expired"] == [monday.open_utc + 300]


def test_exit3_waits_until_second_session_after_overnight_fill(replay):
    friday = simulate(replay, day=date(2025, 11, 28), mode="trailing_stop")
    monday, bars = tape({0: (105, 106, 102, 105)}, day=date(2025, 12, 1))
    opened = replay.replay_day(monday, bars, [2] * len(bars), None, 100000,
                               replay.EntrySettings(), replay.AccountSettings(), "trailing_stop",
                               pending_entry=friday.pending_entry, session_lower=107,
                               prior_lowers=(107, 107))
    assert opened.position.entry_time == monday.open_utc
    assert opened.position.active_stop == 97.5
    first = trail(replay, {3: (102, 106, 101, 105)}, day=date(2025, 12, 2),
                  position=opened.position, lowers=(107, 97.5), upper=None)
    assert first.position.active_stop == 97.5
    assert first.position.stop_adjustments == ()
    second = trail(replay, {3: (102, 106, 101, 105)}, day=date(2025, 12, 3),
                   position=first.position, lowers=(107, 107), upper=None)
    trade, = second.completed_trades
    adjustment, = trade.stop_adjustments
    assert adjustment.prior_session_count == 2
    assert adjustment.effective_time == adjustment.candle_time + 300


def test_size_and_costs_use_only_submission_inputs(replay):
    trade = simulate(replay, {4: (103, 105, 101, 104)}).trade
    assert trade.shares == 200 and trade.entry_price == pytest.approx(103.0103)
    assert trade.commission == 2 and trade.gap_slippage == pytest.approx(100)
    tight = {0: (104.7, 105, 104.6, 104.7), 1: (104.7, 105, 104.6, 104.7),
             2: (104.7, 105.5, 104.7, 105.25), 3: (105.2, 105.5, 104.8, 105),
             4: (105.5, 106.1, 104.5, 105.8)}
    no_entry_buffer = replace(replay.EntrySettings(), entry_atr_buffer=0)
    affordable = simulate(replay, tight, entry=no_entry_buffer, session_lower=104.6).trade
    assert affordable.shares == 947
    tight[4] = (120, 121, 119, 120)
    rejected = simulate(replay, tight, entry=no_entry_buffer, session_lower=104.6)
    assert rejected.trade is None and any(event.action == "rejected" for event in rejected.events)


def test_stop_at_open_and_ambiguous_entry_bar_have_distinct_fills(replay):
    inside = simulate(replay, {4: (101, 105, 97, 104)}).trade
    assert inside.ambiguous and inside.exit_price == pytest.approx(97.49)
    opening = simulate(replay, {4: (103, 105, 97, 104)}).trade
    assert not opening.ambiguous and opening.exit_price == pytest.approx(97.49)
    stopped = simulate(replay, {4: (103, 105, 102, 104), 5: (95, 100, 94, 98)}).trade
    assert stopped.exit_price == pytest.approx(94.99)
    assert stopped.gap_slippage == pytest.approx(600)
    early, _ = tape(day=date(2025, 11, 28))
    same = simulate(replay, {4: (103, 105, 102, 104)}, day=early.date).trade
    assert same.exit_time == early.close_utc
    protected = simulate(replay, {4: (103, 105, 102, 104), 41: (100, 105, 96, 104)}, day=early.date).trade
    assert protected.exit_reason == "protective_stop" and protected.exit_time < early.close_utc
    next_session, _ = tape(day=date(2025, 12, 1))
    overnight = simulate(replay, {4: (103, 105, 102, 104)}, day=early.date,
                         mode="next_session_open", next_open=(next_session.open_utc, 95)).trade
    assert (overnight.exit_time, overnight.exit_reason) == (next_session.open_utc, "next_session_open")
    assert overnight.exit_price == pytest.approx(94.99)
    boundary = simulate(replay, {4: (103, 105, 102, 104)}, mode="next_session_open")
    assert boundary.trade is None and boundary.skip_reason == "next_open_unavailable"


def test_exact_cash_boundary_is_affordable_at_submission_and_fill(replay):
    day, bars = tape({0: (98, 99, 97, 98), 1: (98, 99, 97, 98), 2: (98, 100, 98, 99.5),
                      3: (99.5, 100.01, 98, 99), 4: (100.01, 101, 99, 100.5)})
    entry = replace(replay.EntrySettings(), entry_atr_buffer=0)
    account = replace(replay.AccountSettings(), risk_pct=100, slippage_bps=0)
    result = replay.replay_day(day, bars, [2] * len(bars), 99, 101.02, entry, account, "same_day_close",
                               session_lower=97)
    assert result.trade.shares == 1 and result.trade.entry_price == 100.02


@pytest.mark.parametrize(("close", "ambiguous"), [(97, False), (97.5, False), (98, True)])
def test_ambiguity_requires_a_close_above_the_stop(replay, close, ambiguous):
    trade = simulate(replay, {4: (101, 105, 96, close)}).trade
    assert trade.exit_price == pytest.approx(97.49)
    assert trade.ambiguous is ambiguous


@pytest.mark.parametrize("outcome", ["stop", "rejection"])
def test_no_rearm_after_a_stop_or_gap_rejection(replay, outcome):
    later = {5: (100, 104, 98, 103), 6: (103, 104, 98, 100), 7: (105, 110, 102, 109)}
    fill = (103, 105, 96, 101) if outcome == "stop" else (800, 801, 799, 800)
    result = simulate(replay, {4: fill, **later}, entry=replace(replay.EntrySettings(), entry1_end_time=time(10, 30)))
    assert sum(event.action == "submitted" for event in result.events) == 1
    assert bool(result.trade) == (outcome == "stop")


def trail(replay, overrides, *, day=date(2025, 11, 28), atr=1.01, lowers=(105, 107),
          next_bar_open=None, position=None, upper=101, session_lower=98, **rules):
    session, bars = tape(overrides, day)
    return replay.replay_day(
        session, bars, [atr] * len(bars), upper, 100000,
        replace(replay.EntrySettings(), entry_atr_buffer=0),
        replace(replay.AccountSettings(), slippage_bps=0, slippage_floor=0),
        "trailing_stop", session_lower=session_lower, position=position, prior_lowers=lowers, next_bar_open=next_bar_open,
        **rules,
    )


def entered_wednesday(replay):
    return trail(replay, {4: (103, 105, 99, 103)}, day=date(2025, 11, 26)).position


def entry2_day(replay, overrides, *, day=date(2025, 11, 26), prior_upper=100.009,
               prior_close=101, upper=None, lower=None, atrs=None, **state):
    session, bars = tape(overrides, day)
    prior_day, = sessions(date(2025, 11, 25), date(2025, 11, 25))
    prior = (replay.Entry2Prior(prior_upper, prior_day.open_utc + 3600, prior_close)
             if prior_upper is not None else None)
    return replay.replay_day(
        session, bars, atrs or [1.01] * len(bars), upper, 100000,
        replay.EntrySettings(), replay.AccountSettings(), "trailing_stop", session_lower=lower,
        entry2=replay.Entry2Settings(enabled=True), entry2_prior=prior,
        entry1_enabled=upper is not None, **state,
    )


@pytest.mark.parametrize(("index", "volume", "sma", "qualifies"), [
    (11, 100, 15, False), (12, 100, 15, True), (60, 100, 15, True), (61, 100, 15, False),
    (12, 27.44, 5.488, False), (12, 95.01, (19 * 15 + 95.01) / 20, True),
    (12, 100, None, False), (12, 100, 0, False),
])
def test_qualify_entry2_prior_window_and_strict_threshold(replay, index, volume, sma, qualifies):
    _, bars = tape({index: (100, 103, 99, 102), 77: (100, 103, 99, 102)})
    bars[index] = replace(bars[index], volume=volume)
    averages = [sma if offset == index else None for offset in range(len(bars))]
    result = replay.qualify_entry2_prior(bars, averages, 101, replay.Entry2Settings(enabled=True),
                                         daily_volume_ratio=1.01)
    assert result == (replay.Entry2Prior(101, bars[index].time, 102) if qualifies else None)


@pytest.mark.parametrize(("ratio", "qualifies"), [(None, False), (0.0, False), (1.0, False), (1.01, True)])
def test_qualify_entry2_prior_requires_daily_volume_above_sma(replay, ratio, qualifies):
    _, bars = tape({12: (100, 103, 99, 102), 77: (100, 103, 99, 102)})
    bars[12] = replace(bars[12], volume=100)
    averages = [15 if index == 12 else None for index in range(len(bars))]
    result = replay.qualify_entry2_prior(bars, averages, 101, replay.Entry2Settings(enabled=True),
                                         daily_volume_ratio=ratio)
    assert (result is not None) == qualifies


@pytest.mark.parametrize(("upper", "close", "qualifies"), [(None, 102, False), (101, 101, False), (101, 102, True)])
def test_qualify_entry2_prior_requires_final_close_above_valid_upper(replay, upper, close, qualifies):
    session, bars = tape({12: (100, 103, 99, 102), 41: (100, 103, 99, close)}, day=date(2025, 11, 28))
    assert bars[-1].time == session.close_utc - 300
    bars[12] = replace(bars[12], volume=100)
    averages = [15 if index == 12 else None for index in range(len(bars))]
    result = replay.qualify_entry2_prior(bars, averages, upper, replay.Entry2Settings(enabled=True),
                                         daily_volume_ratio=1.01)
    assert bool(result) == qualifies


def test_entry2_first_bear_can_be_opening_candle(replay):
    session, _ = tape()
    result = entry2_day(replay, {0: (104, 105, 100.02, 103)})
    order = result.pending_entry
    assert (order.entry_number, order.trigger, order.stop, order.shares) == (2, 105.26, 100.00, 190)
    assert order.budget == 100000
    assert order.activation_time == session.open_utc + 300
    assert order.signal_time == order.bear_time == session.open_utc
    signal = result.events[0]
    assert signal.time == order.activation_time
    assert signal.prior_signal_time < session.open_utc
    assert signal.prior_upper == 100.009


@pytest.mark.parametrize(("prior_close", "trigger"), [(104, 105.25), (106.001, 106.01)])
def test_entry2_buy_stop_uses_higher_price_at_bear_close(replay, prior_close, trigger):
    _, bars = tape()
    result = entry2_day(replay, {0: (104, 105, 101, 103), 1: (104, 107, 102, 106)},
                        prior_close=prior_close, atrs=[1.0] * len(bars))
    submitted, = [event for event in result.events if event.action == "submitted"]
    filled, = [event for event in result.events if event.action == "filled"]
    assert (submitted.trigger, submitted.stop) == (trigger, 100.0)
    assert filled.trigger == trigger


@pytest.mark.parametrize("low", [100, 100.009, 100.02])
def test_entry2_waits_until_account_is_free(replay, low):
    friday, monday = date(2025, 11, 28), date(2025, 12, 1)
    carried = entry2_day(replay, {0: (110, 111, 101, 109)}, day=friday).pending_entry
    session, _ = tape(day=monday)
    result = entry2_day(replay, {0: (105, 110, low, 104), 1: (104, 106, 101, 103)},
                        day=monday, pending_entry=carried)
    assert [event.time for event in result.events] == sorted(event.time for event in result.events)
    expired, = [event for event in result.events if event.action == "expired"]
    assert expired.time == session.open_utc + 300
    if low > 100.009:
        assert result.pending_entry.bear_time == session.open_utc + 300
        assert result.pending_entry.trigger == 110.26
        assert result.pending_entry.signal_time == session.open_utc
    else:
        assert result.pending_entry is None
        assert result.skip_reason == "entry2_opening_low_not_above_prior_upper"


def test_entry1_wins_entry2_tie(replay):
    result = entry2_day(replay, {
        0: (103, 104, 101, 104), 1: (104, 105, 102, 103),
        2: (105, 106, 97, 103), 3: (104, 110, 102, 103),
    }, upper=101, lower=98)
    assert [event.entry_number for event in result.events if event.action == "submitted"] == [1, 2]
    assert result.completed_trades[0].entry_number == 1
    assert result.pending_entry.trigger == 110.26


def test_entry2_rejected_submission_consumes_attempt(replay):
    _, bars = tape()
    result = entry2_day(replay, {0: (104, 105, 101, 103), 1: (105, 107, 102, 103)},
                        atrs=[None] + [1.01] * (len(bars) - 1))
    assert [event.action for event in result.events] == ["signal", "rejected"]
    assert result.skip_reason == "atr_unavailable"


def test_combined_records_the_same_skip_for_both_entries(replay):
    _, bars = tape()
    result = entry2_day(replay, {
        0: (103, 104, 101, 104), 1: (104, 105, 102, 103),
    }, upper=101, lower=98, atrs=[1.01, None] + [1.01] * (len(bars) - 2))
    assert result.skip_reasons == {1: "atr_unavailable", 2: "atr_unavailable"}
    assert [(event.entry_number, event.action) for event in result.events if event.action == "rejected"] == [
        (1, "rejected"), (2, "rejected"),
    ]


def test_entry2_overnight_fill_preserves_entry_identity_and_exit_source(replay):
    friday = date(2025, 11, 28)
    order = entry2_day(replay, {41: (104, 105, 101, 103), 0: (103, 104, 101, 104),
                              1: (103, 104, 101, 104), 3: (103, 104, 101, 104)}, day=friday).pending_entry
    monday, _ = tape(day=date(2025, 12, 1))
    assert order.activation_time == monday.open_utc
    assert order.expiry_time == monday.open_utc + 300
    held = entry2_day(replay, dict.fromkeys(range(78), (106, 107, 104, 106)),
                      day=monday.date, prior_upper=None, pending_entry=order).position
    assert held.entry_time == monday.open_utc and held.entry_number == 2
    exited = entry2_day(replay, {}, day=date(2025, 12, 2), prior_upper=None, position=held,
                       opening_stop_candidates=(replay.StopCandidate(4, monday.close_utc, 103),))
    trade, = exited.completed_trades
    assert (trade.entry_number, trade.stop_source, trade.initial_stop) == (2, 4, 100)
    assert trade.signal_time == tape(day=friday)[0].open_utc


def entry3_day(replay, overrides, *, day=date(2025, 11, 26), prior_upper=100.009,
               prior_high=103, upper=None, lower=101, atr=2, next_day_entry=True, start_time=time(9, 30), **state):
    session, bars = tape(overrides, day)
    prior = replay.Entry3Prior(session.open_utc - 63000, prior_upper, 0.8, prior_high) if prior_upper is not None else None
    return replay.replay_day(
        session, bars, [atr] * len(bars), upper, 100000,
        replay.EntrySettings(), replay.AccountSettings(), "trailing_stop", session_lower=lower,
        entry3=replay.Entry3Settings(enabled=True, next_day_entry=next_day_entry, start_time=start_time), entry3_prior=prior,
        entry1_enabled=upper is not None, **state,
    )


@pytest.mark.parametrize("next_day_entry", [False, True])
def test_entry3_opening_bear_below_prior_upper(replay, next_day_entry):
    session, _ = tape()
    result = entry3_day(replay, {0: (103, 104, 99, 102), 1: (104, 105, 103, 104)}, next_day_entry=next_day_entry)
    order, = [event for event in result.events if event.action == "submitted"]
    fill, = [event for event in result.events if event.action == "filled"]
    size, _ = replay._size(104.50, 100.00, 100000, replay.AccountSettings())
    assert (order.entry_number, order.trigger, order.stop, order.shares) == (3, 104.50, 100.00, size)
    assert fill.time == session.open_utc + 300
    signal, = [event for event in result.events if event.action == "signal"]
    assert (signal.prior_upper, signal.prior_atr_close_ratio) == (100.009, 0.8)


def test_entry3_start_time_uses_inclusive_candle_start_and_keeps_opening_high(replay):
    session, _ = tape()
    result = entry3_day(replay, {
        0: (114, 115, 109, 110), 6: (104, 106, 101, 103), 7: (105, 107, 102, 103),
    }, start_time=time(10, 5))
    order, = [event for event in result.events if event.action == "submitted"]
    assert order.time == session.open_utc + 8 * 300
    assert order.trigger == 115.50


def test_entry3_start_time_after_early_close_submits_no_order(replay):
    result = entry3_day(replay, {0: (104, 105, 101, 103)}, day=date(2025, 11, 28), start_time=time(13))
    assert result.events == []
    assert result.skip_reasons == {3: "no_bear"}


@pytest.mark.parametrize("bear_index", [0, 41])
def test_entry3_same_session_expiry_on_early_close(replay, bear_index):
    day = date(2025, 11, 28)
    session, bars = tape(day=day)
    quiet = dict.fromkeys(range(len(bars)), (103, 104, 101, 103))
    quiet[bear_index] = (104, 105, 101, 103)
    result = entry3_day(replay, quiet, day=day, next_day_entry=False)
    assert result.pending_entry is None
    assert result.position is None
    actions = [event.action for event in result.events]
    assert actions == (["signal", "submitted", "activated", "expired"] if bear_index == 0
                       else ["signal", "submitted", "expired"])
    assert result.events[-1].time == session.close_utc
    assert result.events[-1].order_id == result.events[1].order_id


def test_entry3_buffers_prior_high_when_above_high_through_bear(replay):
    session, _ = tape()
    result = entry3_day(replay, {
        0: (103, 104, 99, 102), 1: (104, 106, 103, 104), 2: (106, 110, 104, 107),
    }, prior_high=105.511)
    submitted, = [event for event in result.events if event.action == "submitted"]
    filled, = [event for event in result.events if event.action == "filled"]
    shares, _ = replay._size(106.02, 100.00, 100000, replay.AccountSettings())
    assert (submitted.trigger, submitted.stop, submitted.shares) == (106.02, 100, shares)
    assert (filled.trigger, filled.time) == (106.02, session.open_utc + 600)


def test_entry3_uses_unbuffered_prior_upper_when_above_both_buffered_highs(replay):
    session, _ = tape()
    result = entry3_day(replay, {
        0: (103, 104, 99, 102), 1: (104, 106, 103, 104), 2: (106, 110, 104, 107),
    }, prior_high=105, prior_upper=106.011)
    submitted, = [event for event in result.events if event.action == "submitted"]
    filled, = [event for event in result.events if event.action == "filled"]
    shares, _ = replay._size(106.02, 101.00, 100000, replay.AccountSettings())
    assert (submitted.trigger, submitted.stop, submitted.shares) == (106.02, 101.00, shares)
    assert (filled.trigger, filled.time) == (106.02, session.open_utc + 600)


def test_entry3_invalid_stop_consumes_attempt(replay):
    result = entry3_day(replay, {0: (104.50, 104.50, 99, 102), 1: (105, 108, 103, 104)},
                        prior_upper=106, lower=106)
    assert [event.action for event in result.events] == ["signal", "rejected"]
    assert (result.events[-1].trigger, result.events[-1].stop) == (106, 106)
    assert result.skip_reasons == {3: "invalid_stop"}


@pytest.mark.parametrize(("lower", "prior_upper", "stop", "source"), [
    (99.009, 100.009, 99.00, "Daily Lower"),
    (101, 100.009, 100.00, "Previous session Daily Upper"),
    (100.009, 100.009, 100.00, "Daily Lower and previous session Daily Upper (equal)"),
    (100.009, 100.008, 100.00, "Previous session Daily Upper"),
])
def test_entry3_selects_and_sizes_from_lower_stop_level(replay, lower, prior_upper, stop, source):
    result = entry3_day(replay, {0: (103, 104, 99, 102)}, lower=lower, prior_upper=prior_upper)
    submitted, = [event for event in result.events if event.action == "submitted"]
    shares, _ = replay._size(104.50, stop, 100000, replay.AccountSettings())
    assert (submitted.trigger, submitted.stop, submitted.shares) == (104.50, stop, shares)
    assert submitted.detail.endswith(f"initial stop from {source}")


def test_entry3_missing_daily_lower_consumes_attempt(replay):
    result = entry3_day(replay, {0: (103, 104, 99, 102), 1: (105, 108, 103, 104)}, lower=None)
    assert [(event.entry_number, event.action) for event in result.events] == [(3, "signal"), (3, "rejected")]
    assert result.skip_reasons == {3: "daily_lower_unavailable"}
    assert result.events[-1].detail == "Order session Daily Lower is unavailable"


@pytest.mark.parametrize("prior_upper", [float("nan"), float("inf"), 0])
def test_entry3_invalid_prior_upper_prevents_qualification(replay, prior_upper):
    result = entry3_day(replay, {0: (103, 104, 99, 102)}, lower=99, prior_upper=prior_upper)
    assert result.events == []
    assert result.skip_reasons == {3: "entry3_prior_unqualified"}


@pytest.mark.parametrize("earlier", [1, 2])
@pytest.mark.parametrize("valid_stop", [False, True])
def test_entry3_waits_for_shared_account(replay, earlier, valid_stop):
    state = ({"upper": 101, "lower": 98 if valid_stop else 108} if earlier == 1 else {
        "entry2": replay.Entry2Settings(enabled=True),
        "entry2_prior": replay.Entry2Prior(100 if valid_stop else 101.01, 1, 103),
    })
    result = entry3_day(replay, {
        0: (103, 104, 101, 104), 1: (104, 105, 102, 103),
        2: (105, 106, 97, 103), 3: (104, 110, 102, 103),
    }, **state)
    submitted = [event.entry_number for event in result.events if event.action == "submitted"]
    assert submitted == ([earlier, 3] if valid_stop else [3])
    if valid_stop:
        assert result.completed_trades[0].entry_number == earlier
        assert result.pending_entry.bear_time == tape()[0].open_utc + 900


@pytest.mark.parametrize("source", [4, 5])
def test_entry3_overnight_lifecycle(replay, source):
    friday, monday = date(2025, 11, 28), date(2025, 12, 1)
    tape_values = dict.fromkeys(range(41), (103, 104, 101, 103))
    tape_values[41] = (104, 105, 101, 103)
    order = entry3_day(replay, tape_values, day=friday, lower=99.009).pending_entry
    monday_session, _ = tape(day=monday)
    assert (order.activation_time, order.expiry_time) == (monday_session.open_utc, monday_session.open_utc + 300)
    assert order.stop == 99.00
    expired = entry3_day(replay, {1: (105, 108, 103, 106)}, day=monday, prior_upper=None, pending_entry=order)
    assert [event.time for event in expired.events if event.action == "expired"] == [order.expiry_time]
    held = entry3_day(replay, dict.fromkeys(range(78), (106, 107, 104, 106)),
                      day=monday, prior_upper=None, lower=102, pending_entry=order).position
    assert (held.entry_time, held.entry_number) == (monday_session.open_utc, 3)
    assert (held.initial_stop, held.shares) == (order.stop, order.shares)
    carried = entry3_day(replay, dict.fromkeys(range(78), (106, 107, 105, 107)),
                         day=date(2025, 12, 3), prior_upper=None, position=held, holding_day=3,
                         prior_lowers=(110, 111), opening_stop_candidates=(replay.StopCandidate(source, 1, 103),))
    assert carried.position.active_stop == 103
    assert [event.adjustment.source for event in carried.events if event.adjustment] == [source]
    assert carried.position.pending_stop is None


def entry4_day(replay, overrides, *, day=date(2025, 11, 26), lower=101, rules=None,
               prior_upper=100.009, prior_high=103, **state):
    session, bars = tape(overrides, day)
    prior = replay.Entry4Prior(session.open_utc - 63000, prior_upper, prior_high, 102, 101)
    return replay.replay_day(
        session, bars, [2] * len(bars), None, 100000, replay.EntrySettings(), replay.AccountSettings(),
        "trailing_stop", session_lower=lower, entry1_enabled=False,
        entry4_order_rules=rules or replay.Entry3Settings(), entry4_prior=prior, **state,
    )


@pytest.mark.parametrize("next_day_entry", [False, True])
@pytest.mark.parametrize(("prior_high", "trigger"), [(110, 111.01), (111, 111.50)])
def test_entry4_shares_entry3_order_rules(replay, next_day_entry, prior_high, trigger):
    session, bars = tape()
    rules = replay.Entry3Settings(start_time=time(14, 30), next_day_entry=next_day_entry)
    result = entry4_day(replay, {60: (104, 105, 101, 102)}, lower=99.009, rules=rules,
                        prior_upper=111.001, prior_high=prior_high)
    submitted, = [event for event in result.events if event.action == "submitted"]
    shares, _ = replay._size(trigger, 99, 100000, replay.AccountSettings())
    assert (submitted.time, submitted.entry_number, submitted.trigger, submitted.stop, submitted.shares) == (
        bars[60].time + 300, 4, trigger, 99, shares,
    )
    if next_day_entry:
        friday = date(2025, 11, 28)
        next_session, _ = tape(day=friday)
        assert result.pending_entry.expiry_time == next_session.open_utc + 300
        held = entry4_day(replay, dict.fromkeys(range(42), (112, 113, 110, 112)),
                          day=friday, pending_entry=result.pending_entry).position
        assert (held.entry_number, held.initial_stop, held.shares) == (4, 99, shares)
    else:
        assert result.pending_entry is None
        assert result.events[-1].time == session.close_utc and result.events[-1].action == "expired"


@pytest.mark.parametrize("lower", [None, 100])
def test_entry4_shared_account_priority(replay, lower):
    session, _ = tape()
    result = entry4_day(replay, {0: (103, 104, 99, 102), 1: (105, 106, 99, 105), 2: (106, 107, 103, 105)},
                        lower=lower, entry3=replay.Entry3Settings(enabled=True),
                        entry3_prior=replay.Entry3Prior(session.open_utc - 63000, 100.009, 0.8, 103))
    if lower is None:
        assert [(e.entry_number, e.action) for e in result.events] == [
            (3, "signal"), (3, "rejected"), (4, "signal"), (4, "rejected"),
        ]
        assert result.skip_reasons == {3: "daily_lower_unavailable", 4: "daily_lower_unavailable"}
    else:
        assert [(e.entry_number, e.time) for e in result.events if e.action == "submitted"] == [
            (3, session.open_utc + 300), (4, session.open_utc + 900),
        ]
        assert result.completed_trades[0].entry_number == 3


@pytest.mark.parametrize("source", [4, 5])
def test_entry4_carried_position_uses_only_daily_stop_raises(replay, source):
    bars = dict.fromkeys(range(78), (106, 107, 104, 106))
    bars[0] = (105, 106, 102, 104)
    held = entry4_day(replay, bars).position
    assert held.entry_number == 4
    carried = entry4_day(replay, dict.fromkeys(range(78), (106, 107, 105, 107)), day=date(2025, 12, 1),
                         position=held, holding_day=3, prior_lowers=(110, 111),
                         opening_stop_candidates=(replay.StopCandidate(source, 1, 103),))
    assert carried.position.active_stop == 103
    assert [event.adjustment.source for event in carried.events if event.adjustment] == [source]
    assert carried.position.pending_stop is None


def test_exit3_ignores_first_three_bars_and_raises_once(replay):
    monday = date(2025, 12, 1)
    session, _ = tape(day=monday)
    result = trail(replay, {0: (100, 101, 99, 100), 2: (104, 106, 104, 105), 3: (102, 104, 98.5, 103),
                            4: (103, 104, 102, 104), 5: (105, 106, 104, 106),
                            6: (104, 106, 103, 105), 7: (103, 104, 101, 103)},
                   day=monday, position=entered_wednesday(replay), upper=None)
    trade, = result.completed_trades
    adjustment, = trade.stop_adjustments
    assert (adjustment.candle_time, adjustment.effective_time) == (session.open_utc + 1200, session.open_utc + 1500)
    assert trade.exit_price == 101.49 and trade.stop_source == adjustment.source == 3


@pytest.mark.parametrize("source", [4, 5])
def test_entry5_uses_daily_stop_sources_but_not_exit3(replay, source):
    monday = date(2025, 12, 1)
    held = replace(entered_wednesday(replay), entry_number=5)
    result = trail(replay, {0: (100, 101, 99, 100), 3: (103, 104, 102, 104), 4: (104, 105, 103, 105)},
                   day=monday, position=held, upper=None, holding_day=3, lowers=(110, 111),
                   opening_stop_candidates=(replay.StopCandidate(source, 1, 98.25),))
    assert result.position.active_stop == 98.25
    assert [adjustment.source for adjustment in result.position.stop_adjustments] == [source]


@pytest.mark.parametrize(("day", "last_day", "queues"), [(8, 9, True), (9, 9, False), (10, 9, False), (3, 4, True)])
def test_exit3_last_candle_can_queue_only_before_final_eligible_day(replay, day, last_day, queues):
    result = trail(replay, {0: (100, 101, 99, 100), 41: (103, 104, 102, 104)},
                   position=entered_wednesday(replay), upper=None,
                   holding_day=day, exit3_max_holding_days=last_day)
    assert result.position.active_stop == 98
    assert result.position.stop_adjustments == ()
    assert (result.position.pending_stop is not None) == queues


@pytest.mark.parametrize(("four", "five", "source"), [(105, 104, 4), (103, 103, 3), (105, 105, 4), (104, 105, 5)])
def test_one_opening_stop_uses_highest_candidate_and_attributes_gap(replay, four, five, source):
    session, _ = tape()
    friday = trail(replay, {0: (97, 104, 96, 104)}, position=replace(entered_wednesday(replay),
                   pending_stop=replay.StopCandidate(3, session.close_utc - 300, 103)), upper=None,
                   opening_stop_candidates=(replay.StopCandidate(4, session.close_utc, four),
                                            replay.StopCandidate(5, session.close_utc, five)))
    trade, = friday.completed_trades
    adjustment, = trade.stop_adjustments
    assert trade.exit_price == 97 and trade.stop_source == adjustment.source == source
    assert adjustment.new_stop == max(103, four, five)
    assert [event.action for event in friday.events] == ["stop_adjusted", "closed"]


def test_stop_source_is_retained_when_proposal_matches_active_stop(replay):
    session, _ = tape()
    position = replace(entered_wednesday(replay), active_stop=103, active_stop_source=5)
    result = trail(replay, {0: (103, 104, 102, 103)}, position=position, upper=None,
                   opening_stop_candidates=(replay.StopCandidate(4, session.close_utc, 103),))
    trade, = result.completed_trades
    assert trade.stop_source == 5 and not trade.stop_adjustments


@pytest.mark.parametrize("daily_wins", [False, True])
def test_opening_exit3_raise_counts_for_effective_session(replay, daily_wins):
    monday = date(2025, 12, 1)
    friday, _ = tape(day=date(2025, 11, 28))
    position = replace(entered_wednesday(replay), pending_stop=replay.StopCandidate(3, friday.close_utc - 300, 100))
    result = trail(replay, {**{i: (105, 106, 104, 105) for i in range(78)}, 3: (105, 106, 104, 106)},
                   day=monday, position=position, upper=None,
                   opening_stop_candidates=(replay.StopCandidate(4, friday.close_utc, 101 if daily_wins else 99),))
    assert [adjustment.source for adjustment in result.position.stop_adjustments] == ([4, 3] if daily_wins else [3])
    assert result.position.active_stop == (103.49 if daily_wins else 100)


@pytest.mark.parametrize("stopped", [False, True])
def test_entry_session_uses_only_original_stop(replay, stopped):
    result = trail(replay, {
        4: (103, 105, 99, 103), 5: (104, 106, 104, 105),
        6: (104, 105, 98 if stopped else 103, 104),
    })
    if stopped:
        trade, = result.completed_trades
        assert trade.exit_price == 98 and not trade.stop_adjustments
        assert trade.stop_source is None
    else:
        assert result.completed_trades == ()
        assert result.position.active_stop == 98
        assert result.position.stop_adjustments == ()


@pytest.mark.parametrize("recent", [105, None])
def test_first_following_session_ignores_older_lower(replay, recent):
    friday = trail(replay, {0: (104, 106, 104, 105), 3: (104, 106, 104, 105)}, position=entered_wednesday(replay),
                   lowers=(recent, 107))
    assert friday.position.active_stop == 98
    assert friday.position.stop_adjustments == ()
    monday = trail(replay, {0: (100, 101, 99, 100), 3: (104, 106, 104, 105), 4: (104, 105, 103.49, 104)},
                   day=date(2025, 12, 1), position=friday.position, lowers=(recent, 107))
    trade, = monday.completed_trades
    adjustment, = trade.stop_adjustments
    assert trade.exit_price == 103.49
    assert adjustment.prior_session_count == 2


def test_trailing_stop_starts_next_bar_and_only_rises(replay):
    result = trail(replay, {
        0: (100, 101, 99, 100),
        2: (100, 101, 99, 100),
        4: (103, 105, 99, 103),
        5: (104, 106, 104, 105),
        6: (104, 107, 104, 106),  # Equal to the higher level.
        7: (105, 106, 105, 105),  # Doji.
        8: (104.1, 105, 103.6, 104.5),  # Lower candidate.
        9: (104, 105, 103, 104),
    }, day=date(2025, 12, 1), position=entered_wednesday(replay))
    trade, = result.completed_trades
    adjustment, = trade.stop_adjustments
    assert adjustment.effective_time == adjustment.candle_time + 300
    assert (adjustment.old_stop, adjustment.new_stop) == (98, 103.49)
    assert trade.exit_price == 103.49
    assert trade.exit_time == adjustment.candle_time + 4 * 300


@pytest.mark.parametrize(("atr", "next_low", "expected_stop", "closes"), [
    (1.02, 103.49, 103.49, True),
    (1.020000000002, 103.49, 103.48, False),
    (1e-30, 104, 103.99, False),
])
def test_trailing_stop_floors_at_tick_boundary(replay, atr, next_low, expected_stop, closes):
    overrides = {index: (104, 105, 104, 104) for index in range(7, 78)}
    overrides.update({0: (100, 101, 99, 100), 4: (103, 105, 99, 103),
                      5: (104, 106, 104, 105), 6: (104, 105, next_low, 104)})
    result = trail(replay, overrides, day=date(2025, 12, 1), atr=atr, lowers=(107, 105),
                   position=entered_wednesday(replay))
    if closes:
        trade, = result.completed_trades
        assert trade.exit_price == expected_stop
    else:
        assert result.completed_trades == ()
        assert result.position.active_stop == expected_stop


def test_closing_bar_adjustment_survives_weekend(replay):
    monday = date(2025, 12, 1)
    session, _ = tape(day=monday)
    entered_tuesday = trail(replay, {4: (103, 105, 99, 103)}, day=date(2025, 11, 25)).position
    friday = trail(replay, {0: (100, 101, 99, 100), 2: (100, 101, 99, 100), 41: (104, 106, 104, 105)},
                   next_bar_open=session.open_utc, position=entered_tuesday, lowers=(107, 105))
    assert friday.position.active_stop == 98
    assert friday.position.pending_stop.price == 103.49
    assert friday.position.stop_adjustments == ()
    assert friday.completed_trades == ()
    result = trail(replay, {0: (97, 105, 96, 104), 1: (101, 105, 99, 104),
                            2: (107, 108, 100, 106), 3: (107, 109, 105, 108),
                            4: (107, 108, 95, 106)},
                   day=monday, position=friday.position, lowers=(110, 111), session_lower=96)
    first, second = result.completed_trades
    assert first.exit_time == session.open_utc and first.exit_price == 97
    assert first.stop_adjustments[-1].prior_session_count == 2
    assert first.gap_slippage == pytest.approx((103 - 102 + 103.49 - 97) * first.shares)
    assert first.mae_r == pytest.approx(6 / 5)
    assert second.signal_time == session.open_utc + 300
    assert second.exit_price == 96 and second.stop_adjustments == ()
    assert result.position is None
    assert sum(event.action == "submitted" for event in result.events) == 1
    carried = trail(replay, {0: (100, 101, 99, 100)}, lowers=(None, None), day=monday, position=replace(
        friday.position, pending_stop=None))
    assert carried.position is not None
    assert not any(event.action == "signal" for event in carried.events)
    no_atr = trail(replay, {0: (104, 106, 104, 105)}, atr=None, day=monday,
                   position=replace(friday.position, pending_stop=None))
    assert no_atr.position.stop_adjustments == friday.position.stop_adjustments


@pytest.mark.parametrize(("low", "mode", "expected"), [
    (99, "same_day_close", (2, 0)),
    (97, "same_day_close", (0, 1)),
    (99, "next_session_open", (2, 1.5)),
])
def test_excursions_use_only_execution_interval(replay, low, mode, expected):
    session, bars = tape({
        0: (99, 100, 98, 99), 1: (99, 100, 98, 99), 2: (99, 100, 98, 99.5),
        3: (99.5, 100, 98, 99), 4: (99, 104, low, 101),
        **{index: (101, 102, 100, 101) for index in range(5, 78)},
    })
    entry = replace(replay.EntrySettings(), entry_atr_buffer=0)
    account = replace(replay.AccountSettings(), slippage_floor=0, slippage_bps=0)
    result = replay.replay_day(session, bars, [2] * len(bars), 99, 100000, entry, account,
                               mode, session_lower=98, next_open=(session.close_utc + 60000, 97))
    assert (result.trade.mfe_r, result.trade.mae_r) == expected
