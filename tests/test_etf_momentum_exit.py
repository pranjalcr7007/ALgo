import pandas as pd

from nifty_strategy.etf_rotation import momentum_exit_flags


def test_requires_two_completed_below_average_closes():
    dates = pd.bdate_range('2024-01-01', periods=54)
    close = pd.Series([100]*50 + [90, 89, 120, 90], index=dates)
    flags = momentum_exit_flags(close, dates)
    assert not flags.iloc[50]
    assert flags.iloc[51]
    assert not flags.iloc[52]
    assert not flags.iloc[53]


def test_future_values_cannot_change_past_flags():
    dates = pd.bdate_range('2024-01-01', periods=60)
    close = pd.Series([100]*50 + [90]*10, index=dates)
    full = momentum_exit_flags(close, dates)
    truncated = momentum_exit_flags(close.iloc[:53], dates[:53])
    pd.testing.assert_series_equal(full.iloc[:53], truncated)


def test_missing_session_interrupts_confirmation():
    dates = pd.bdate_range('2024-01-01', periods=54)
    close = pd.Series([100]*50 + [90]*4, index=dates).drop(dates[51])
    assert not momentum_exit_flags(close, dates).iloc[52]


def test_custom_period_is_used():
    dates = pd.bdate_range('2024-01-01', periods=8)
    close = pd.Series([100]*5 + [90, 89, 88], index=dates)
    assert momentum_exit_flags(close, dates, period=5).iloc[6]
    assert not momentum_exit_flags(close, dates, period=50).any()
