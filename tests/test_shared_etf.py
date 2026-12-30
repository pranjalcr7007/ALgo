import pandas as pd
import pytest

from nifty_strategy.shared_etf import SharedETF, review_dates


def account():
    dates = pd.bdate_range('2024-01-01', periods=50)
    frame = pd.DataFrame({'open': 100., 'close': 100.}, index=dates)
    return SharedETF({'A': frame, 'B': frame}, pd.DataFrame(), dates)


def target(symbol):
    return dict(symbol=symbol, entry_gate=True, median_volume=1000000, close=100.)


def test_shared_capacity_counts_other_strategy_positions():
    etf = account()
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    etf.pending = dict(targets=[target('A'), target('B')], signal=pd.Timestamp('2024-01-01'))
    cost = -etf.entries(stamp, 500000., 1900000.)
    nav = 500000.-cost+etf.gross()
    assert 1900000.+etf.gross() <= 4*nav
    assert cost < 100000.


def test_exit_proceeds_repay_external_cash_without_creating_capital():
    etf = account()
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    etf.pending = dict(targets=[target('A')], signal=pd.Timestamp('2024-01-01'))
    cash = 500000.+etf.entries(stamp, 500000., 0.)
    etf.momentum_pending = {'A': pd.Timestamp('2024-01-02')}
    cash += etf.exits(stamp+pd.Timedelta(days=1))
    assert cash == pytest.approx(500000.+etf.trades[0]['pnl'])
    assert not etf.positions
    etf.pending = dict(targets=[target('A')], signal=pd.Timestamp('2024-01-02'))
    assert etf.entries(stamp, cash, 0.) == 0.


def test_no_pending_order_uses_no_funding():
    assert account().entries(pd.Timestamp('2024-01-02', tz='Asia/Kolkata'), 500000., 0.) == 0.


def test_disabled_sma_exit_does_not_queue_exit():
    etf = account()
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    etf.pending = dict(targets=[target('A')], signal=pd.Timestamp('2024-01-01'))
    etf.entries(stamp, 500000., 0.)
    etf.flags['A'].loc[pd.Timestamp('2024-01-02')] = True
    etf.signals(stamp)
    assert 'A' in etf.momentum_pending
    etf.momentum_exit_enabled = False
    etf.signals(stamp)
    assert not etf.momentum_pending
    assert 'A' in etf.positions


def test_weekly_review_holiday_and_monthly_stop_separation():
    dates = pd.bdate_range('2024-01-01', periods=50).difference(pd.DatetimeIndex(['2024-01-08']))
    frame = pd.DataFrame({'open': 100., 'close': 100.}, index=dates)
    scores = pd.DataFrame([dict(signal_date='2024-01-09', rank=1, target=True, **target('A'))])
    etf = SharedETF({'A': frame}, scores, dates, review_frequency='weekly')
    assert pd.Timestamp('2024-01-09') in etf.reviews
    assert pd.Timestamp('2024-01-10') not in etf.reviews
    etf.positions['A'] = dict(entry_price=100., peak=100.)
    etf.marks['A'] = 80.
    etf.signals(pd.Timestamp('2024-01-09 15:29', tz='Asia/Kolkata'))
    assert etf.pending['exits'] == []  # Weekly review cannot trigger a monthly stop.
    etf.signals(pd.Timestamp('2024-02-01 15:29', tz='Asia/Kolkata'))
    assert etf.pending['exits'] == [('A', 'SL')]
    assert etf.pending['targets'] == []


def test_weekly_rotation_exits_non_targets():
    original = account()
    scores = pd.DataFrame([dict(signal_date='2024-01-08', rank=1, target=True, **target('B'))])
    etf = SharedETF(original.frames, scores, original.sessions, review_frequency='weekly')
    etf.positions['A'] = dict(entry_price=100., peak=100.)
    etf.marks['A'] = 100.
    etf.signals(pd.Timestamp('2024-01-08 15:29', tz='Asia/Kolkata'))
    assert etf.pending['exits'] == [('A', 'Rotation')]


def test_alternate_reviews_use_fixed_anchor_and_holiday_shift():
    dates = pd.bdate_range('2023-05-01', '2023-06-02').difference(pd.DatetimeIndex(['2023-05-01']))
    reviews = list(review_dates(dates, 'alternate_weekly'))
    assert reviews == list(pd.to_datetime(['2023-05-02', '2023-05-15', '2023-05-29']))
    trimmed = dates[dates >= pd.Timestamp('2023-05-08')]
    assert list(review_dates(trimmed, 'alternate_weekly')) == reviews[1:]


def test_configurable_exit_period_and_reason():
    original = account()
    etf = SharedETF(original.frames, pd.DataFrame(), original.sessions, momentum_exit_period=10)
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    etf.pending = dict(targets=[target('A')], signal=pd.Timestamp('2024-01-01'))
    etf.entries(stamp, 500000., 0.)
    etf.momentum_pending = {'A': pd.Timestamp('2024-01-02')}
    etf.exits(stamp+pd.Timedelta(days=1))
    assert etf.trades[0]['exit_reason'] == 'daily_momentum_sma10'
    with pytest.raises(ValueError):
        SharedETF(original.frames, pd.DataFrame(), original.sessions, momentum_exit_period=0)


def test_cash_only_threshold_latches_and_reserves_full_margin():
    original = account()
    etf = SharedETF(original.frames, pd.DataFrame(), original.sessions, leverage=5.,
                    margin_fractions={'A': .2, 'B': .2}, cash_only_nav_threshold=2000000.)
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    etf.observe_nav(stamp, 1999999.)
    assert etf.cash_only_since is None
    etf.observe_nav(stamp, 2000000.)
    etf.pending = dict(targets=[target('A')], signal=pd.Timestamp('2024-01-01'))
    cost = -etf.entries(stamp, 1000000., 0.)
    assert 166000 < cost <= 1000000/6
    assert etf.positions['A']['cash_funded']
    assert etf.extra_margin() == pytest.approx(etf.gross()*.8)
    assert etf.cash_only_since == stamp


def test_cash_etf_creates_no_broker_debt_or_pledge_and_keeps_swing_funding():
    from nifty_strategy.rupeezy_costs import RupeezyCosts
    original = account()
    broker = RupeezyCosts({'A', 'B'}, {'A': .2, 'B': .2}, 'trader')
    etf = SharedETF(original.frames, pd.DataFrame(), original.sessions, leverage=5.,
                    margin_fractions={'A': .2, 'B': .2}, broker=broker, cash_only_nav_threshold=2000000.)
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    etf.pending = dict(targets=[target('A')], signal=pd.Timestamp('2024-01-01'))
    etf.entries(stamp, 2000000., 0.)
    assert not broker.lots
    assert broker.items[-1]['pledge'] == 0
    assert broker.funded_debit(stamp+pd.Timedelta(days=1)) == 0
    broker.fee('B', 'swing', 'buy', 100, 100., stamp, record=True)
    assert broker.funded_debit(stamp+pd.Timedelta(days=1)) == 8000.
    etf.sell('A', stamp+pd.Timedelta(days=1), 'test')
    assert etf.trades[-1]['cash_funded']
    assert broker.items[-1]['pledge'] == 0


def test_transition_does_not_convert_existing_mtf_position():
    original = account()
    etf = SharedETF(original.frames, pd.DataFrame(), original.sessions, leverage=5.,
                    margin_fractions={'A': .2, 'B': .2}, cash_only_nav_threshold=2000000.)
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    etf.pending = dict(targets=[target('A')], signal=pd.Timestamp('2024-01-01'))
    etf.entries(stamp, 500000., 0.)
    etf.observe_nav(stamp, 2000000.)
    assert not etf.positions['A'].get('cash_funded', False)
    assert etf.extra_margin() == 0


def test_allocation_reference_is_independent_of_funding_ceiling():
    original = account()
    etf = SharedETF(original.frames, pd.DataFrame(), original.sessions,
                    leverage=5., allocation_leverage=4.)
    stamp = pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata')
    etf.pending = dict(targets=[target('A')], signal=pd.Timestamp('2024-01-01'))
    cost = -etf.entries(stamp, 500000., 0.)
    assert 333000 < cost <= 4*500000/6
    assert etf.leverage == 5
    assert etf.allocation_leverage == 4


def test_entry_order_and_entry_slippage_are_optional():
    def bought(**options):
        dates = pd.bdate_range('2024-01-01', periods=50)
        frame = pd.DataFrame({'open': 100., 'close': 100.}, index=dates)
        etf = SharedETF({'A': frame, 'B': frame}, pd.DataFrame(), dates, mtf_eligible_only=True,
                        margin_fractions={'A': .25, 'B': .25}, **options)
        etf.pending = dict(targets=[target('B'), target('A')], signal=pd.Timestamp('2024-01-01'))
        etf.entries(pd.Timestamp('2024-01-02 09:15', tz='Asia/Kolkata'), 500000., 0.)
        return etf.positions
    assert list(bought()) == ['A', 'B']
    assert list(bought(entry_order='rank')) == ['B', 'A']
    assert {tuple(bought(entry_order=seed)) for seed in range(8)} == {('A', 'B'), ('B', 'A')}
    assert bought(entry_slippage=.005)['A']['quantity'] < bought()['A']['quantity']
    with pytest.raises(ValueError):
        bought(entry_order='size')


def test_stop_check_frequency_decides_when_a_crash_is_sold():
    dates = pd.bdate_range('2024-01-01', '2024-03-29')
    crash = pd.Timestamp('2024-01-24')    # a Wednesday, three weeks into the month
    price = pd.Series(100., index=dates)
    price[crash:] = 70.
    frame = pd.DataFrame({'open': price, 'close': price})
    scores = pd.DataFrame([dict(signal_date=str(d.date()), symbol='A', target=True, rank=1, entry_gate=True, median_volume=1000000, close=100.)
                           for d in dates])

    def sold(check):
        etf = SharedETF({'A': frame}, scores, dates, momentum_exit_enabled=False, review_frequency='weekly', stop_check=check)
        etf.pending = dict(targets=[target('A')], exits=[], signal=dates[0])
        for date in dates[1:]:
            stamp = date.tz_localize('Asia/Kolkata')
            opening, closing = stamp+pd.Timedelta(hours=9, minutes=15), stamp+pd.Timedelta(hours=15, minutes=29)
            etf.mark(opening, 'open')
            etf.exits(opening)
            etf.entries(opening, 500000., etf.gross())
            etf.mark(closing, 'close')
            etf.signals(closing)
            if etf.trades:
                assert not etf.positions, 'bought back at the open it was sold'
                return etf.trades[0]['exit_time'].date().isoformat(), etf.trades[0]['exit_reason']
    assert sold('daily') == ('2024-01-25', 'SL')
    assert sold('weekly') == ('2024-01-30', 'SL')
    assert sold('monthly') == ('2024-02-02', 'SL')
    with pytest.raises(ValueError):
        sold('hourly')


def test_live_stops_fill_at_the_level_or_at_a_lower_open():
    dates = pd.bdate_range('2024-01-01', periods=50)

    def run(days, **options):
        frame = pd.DataFrame({'open': 100., 'high': 100., 'low': 100., 'close': 100.}, index=dates)
        for i, row in days.items():
            frame.iloc[i] = row
        etf = SharedETF({'A': frame}, pd.DataFrame(), dates, slippage=0., momentum_exit_enabled=False, **options)
        etf.pending = dict(targets=[target('A')], exits=[], signal=dates[0])
        for date in dates[1:4]:
            opening, closing = (date.tz_localize('Asia/Kolkata')+pd.Timedelta(minutes=m) for m in (555, 929))
            etf.mark(opening, 'open')
            etf.exits(opening)
            etf.entries(opening, 500000., etf.gross())
            etf.intraday_stops(closing)
        return [(t['exit_time'].strftime('%d %H:%M'), round(t['exit_price'], 6), t['exit_reason']) for t in etf.trades]
    assert run({1: (100, 100, 89, 95)}, live_stop=.10) == [('02 15:29', 90., 'live_stop')]    # active on the day of entry
    assert run({2: (80, 85, 78, 84)}, live_stop=.10) == [('03 09:15', 80., 'live_stop')]      # opens below the stop
    assert run({2: (100, 120, 95, 118), 3: (118, 118, 105, 106)}, live_stop=.10) == []
    assert run({2: (100, 120, 95, 118), 3: (118, 118, 105, 106)}, live_trail=.10) == [('04 15:29', 108., 'live_trailing_stop')]
    # That day's high counts from the next day, whose open is already below the raised stop.
    assert run({2: (100, 120, 95, 118)}, live_trail=.10) == [('04 09:15', 100., 'live_trailing_stop')]
    assert run({1: (100, 100, 50, 95)}) == []


def test_etf_already_due_for_the_sma_exit_can_be_skipped_or_replaced():
    dates = pd.bdate_range('2024-01-01', periods=60)
    steady = pd.Series(100., index=dates)
    falling = steady.copy()
    falling.iloc[45:] = 90.
    names = list('ABCDEFGH')
    frames = {s: pd.DataFrame({'open': p, 'close': p}) for s, p in ((s, falling if s == 'B' else steady) for s in names)}
    day = next(d for d in dates[50:] if d.weekday() == 0)
    scores = pd.DataFrame([dict(signal_date=str(day.date()), symbol=s, rank=i, target=i <= 6, entry_gate=True, median_volume=1e6, close=100.)
                           for i, s in enumerate(names, 1)])

    def picks(rule):
        etf = SharedETF(frames, scores, dates, review_frequency='weekly', entry_sma=rule)
        etf.signals(day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15, minutes=29))
        return ''.join(r['symbol'] for r in etf.pending['targets'])
    assert (picks(None), picks('skip'), picks('next')) == ('ABCDEF', 'ACDEF', 'ACDEFG')
