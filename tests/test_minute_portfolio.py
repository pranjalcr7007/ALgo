import numpy as np
import pandas as pd
import pytest

from nifty_strategy.minute_portfolio import SLIP, portfolio, walk_exit


def bars(rows, session=None):
    o, h, l, c = map(np.array, zip(*[map(float, r) for r in rows]))
    return dict(open=o, high=h, low=l, close=c, session=np.array(session or [0]*len(rows)),
                hour_close=np.full(len(rows), np.nan))


FLAT = (100, 100.5, 99.5, 100)


def test_order_inside_a_minute_and_between_minutes():
    both = (100, 111, 94, 100)
    assert walk_exit(bars([FLAT, both]), 0, 95, 110, 5)[:3] == (1, 95, 'stop')
    first_target = [FLAT, (100, 111, 99, 110), (110, 110, 90, 91)]
    assert walk_exit(bars(first_target), 0, 95, 110, 5)[:3] == (1, 110, 'target')
    assert walk_exit(bars([FLAT, (90, 91, 89, 90)]), 0, 95, 110, 5)[:4] == (1, 90., 'gap_stop', True)
    # The entry minute can stop out, but not at its own open.
    assert walk_exit(bars([(100, 100, 94, 96), FLAT]), 0, 95, 110, 5)[:3] == (0, 95, 'stop')


def test_holding_limit_and_support_break():
    b = bars([FLAT]*6, [0, 0, 1, 1, 2, 2])
    assert walk_exit(b, 0, 90, 110, 1)[:3] == (3, 100., 'max_holding')
    assert walk_exit(b, 0, 90, 110, 1, hold_exit='open')[:4] == (2, 100., 'max_holding', True)
    assert walk_exit(b, 0, 90, 110, 9)[:3] == (5, 100., 'end_of_data')
    b['hour_close'][2] = 97.
    assert walk_exit(b, 0, 90, 110, 9, support=98.)[:4] == (2, 100., 'support_break', True)


def test_partial_needs_to_precede_a_stop():
    up = (100, 106, 100, 105)
    assert walk_exit(bars([FLAT, up, (100, 100, 90, 91)]), 0, 95, 110, 5, partial=105.)[4] == 1
    assert walk_exit(bars([FLAT, (100, 106, 90, 91)]), 0, 95, 110, 5, partial=105.)[4] is None
    assert walk_exit(bars([FLAT, (100, 111, 100, 105)]), 0, 95, 110, 5, partial=105.)[4] == 1


def test_portfolio_ledger_slots_and_locked_proceeds():
    days = pd.bdate_range('2024-01-01', periods=3)
    at = lambda d, t: pd.Timestamp(f'{days[d].date()} {t}', tz='Asia/Kolkata')
    base = dict(entry_open=100., stop=95., target=110., volume_limit=1e9, exit_price=110., exit_reason='target',
                partial_time=pd.NaT, partial_price=np.nan)
    rows = pd.DataFrame([dict(base, symbol='A', entry_time=at(0, '09:15'), exit_time=at(0, '11:00')),
                         dict(base, symbol='B', entry_time=at(0, '12:00'), exit_time=at(1, '11:00')),
                         dict(base, symbol='C', entry_time=at(1, '09:15'), exit_time=at(2, '11:00'),
                              partial_time=at(1, '12:00'), partial_price=105.)])
    rows['partial_time'] = pd.to_datetime(rows.partial_time, utc=True).dt.tz_convert('Asia/Kolkata')
    closes = pd.DataFrame(100., index=days, columns=list('ABC'))
    summary, trades, curve = portfolio(rows, closes, risk=1., cap=1.)
    # A uses all cash, so its same-day proceeds cannot buy B; C can use them the next day.
    assert trades.symbol.tolist() == ['A', 'C']
    assert trades.entry_price.iloc[0] == pytest.approx(100*(1+SLIP))
    assert curve.equity.iloc[-1] == pytest.approx(500000+trades.pnl.sum())
    assert portfolio(rows, closes, risk=.01, cap=.1, max_positions=1)[0]['positions'] == 2
