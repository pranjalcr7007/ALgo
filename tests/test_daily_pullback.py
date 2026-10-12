import pandas as pd

from nifty_strategy.daily_pullback import decisions, simulate
from nifty_strategy.rupeezy_costs import RupeezyCosts


def test_features_do_not_use_future_bars():
    idx = pd.bdate_range('2022-01-01', periods=300, tz='Asia/Kolkata')
    close = pd.Series([100+i*.1 for i in range(300)], index=idx)
    frame = pd.DataFrame(dict(open=close, high=close+1, low=close-1, close=close, volume=100000))
    pd.testing.assert_frame_equal(decisions(frame).iloc[:260], decisions(frame.iloc[:260]))


def test_setup_confirmation_has_timezone_and_frozen_target():
    idx = pd.bdate_range('2022-01-01', periods=240, tz='Asia/Kolkata')
    values = [100+i*.2 for i in range(240)]
    values[-3:] = [138., 137., 140.]
    c = pd.Series(values, index=idx)
    f = pd.DataFrame(dict(open=c, high=c+.5, low=c-.5, close=c, volume=100000.))
    signals = decisions(f)
    assert signals.buy.iloc[-1]
    # The next lower low invalidates the first setup, creating a fresh one.
    assert signals.setup_time.iloc[-1] == idx[-2]
    assert signals.target_reference.iloc[-1] == signals.sma50.iloc[-2]


def frame():
    idx = pd.bdate_range('2024-01-01', periods=3)
    f = pd.DataFrame(dict(open=[100.,100.,105.], high=[101.,111.,106.],
        low=[99.,94.,104.], close=[100.,105.,105.], volume=100000., buy=[True,False,False],
        stop_reference=95., target_reference=110., volume_reference=100000., setup_time=idx[0]), index=idx)
    return f


def test_next_open_stop_first_and_cash_reconciliation():
    f = frame()
    summary, trades, equity, _ = simulate({'A':f}, f.index, RupeezyCosts(set(), {}, 'trader'))
    assert trades.iloc[0].entry_time.date() == f.index[1].date()
    assert trades.iloc[0].exit_reason == 'stop'
    assert trades.iloc[0].exit_price == 95*(1-.0005)
    assert summary['interest_paid'] == 0
    assert abs(summary['ledger_reconciliation_error']) < 1e-6
    assert equity.cash.min() >= 0


def test_wide_stop_rejected():
    f = frame()
    f['stop_reference'] = 80.
    summary, trades, _, audit = simulate({'A':f}, f.index, RupeezyCosts(set(), {}, 'trader'))
    assert trades.empty
    assert summary['final_equity'] == 500000
    assert audit.iloc[0].reason == 'invalid_or_wide_stop_or_target'


def test_missing_next_session_does_not_delay_entry():
    f = frame()
    summary, trades, _, audit = simulate({'A':f.drop(f.index[1])}, f.index, RupeezyCosts(set(), {}, 'trader'))
    assert trades.empty
    assert audit.iloc[0].reason == 'missing_next_session_bar'
