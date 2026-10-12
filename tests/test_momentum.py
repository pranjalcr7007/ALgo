from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from nifty_strategy.config import Config
from nifty_strategy.momentum import MomentumSettings, daily_features, momentum_rows, rank_candidates
from nifty_strategy.sr_backtest import ExitPolicy, SR_COLUMNS, simulate_sr
from nifty_strategy.support_resistance import LevelBook, SRSettings


def stamp(value):
    return pd.Timestamp(value, tz='Asia/Kolkata')


def minute(time, o=100, h=101, l=99, c=100, buy=False, exit=False, last=False, rank=.9):
    return (stamp(time), o, h, l, c, 10000, buy, exit, 1, 10000, last, np.nan, rank)


def cfg():
    return Config(fundamentals_enabled=False, initial_cash=10000, risk_per_trade=.024,
                  max_position_fraction=.4, stop_loss_pct=.06, target_pct=.20,
                  trailing_stop_enabled=False, trend_exit=False, max_holding_sessions=60,
                  slippage_bps=0, fee_bps_per_side=0)


def run(streams, config=None):
    return simulate_sr(streams, {s: LevelBook() for s in streams}, config or cfg(), SRSettings(),
                       ExitPolicy('momentum_daily'), momentum=dict(partial_fraction=.5, breakeven_gain=.10))


def test_daily_reference_excludes_current_volume_and_high():
    dates = pd.bdate_range('2025-01-01 15:30', periods=100, tz='Asia/Kolkata')
    close = np.arange(100)*.2+100
    daily = pd.DataFrame(dict(open=close, high=close+.1, low=close-.1, close=close, volume=100.), index=dates)
    daily.iloc[-1, daily.columns.get_loc('volume')] = 300
    daily.iloc[-1, daily.columns.get_loc('high')] = 1000
    features = daily_features(daily, MomentumSettings())
    assert features.relative_volume.iloc[-1] == 3
    assert features.breakout_high.iloc[-1] == pytest.approx(daily.high.iloc[-21:-1].max())
    assert features.breakout_ok.iloc[-1]
    assert features.ema_stack_ok.iloc[-1]


def test_ranking_is_time_local_and_requires_positive_returns():
    t = stamp('2025-08-01 15:30')
    frame = pd.DataFrame(dict(timestamp=[t, t], symbol=['A', 'B'], strength_return=[.2, -.1],
                             breakout_ok=True, ema_stack_ok=True, ema_slope_ok=True,
                             volume_ok=True, liquidity_ok=True))
    original = rank_candidates(frame, MomentumSettings())
    future = frame.assign(timestamp=stamp('2025-08-04 15:30'), strength_return=99)
    extended = rank_candidates(pd.concat([frame, future], ignore_index=True), MomentumSettings())
    pd.testing.assert_frame_equal(original, extended.iloc[:2].reset_index(drop=True))
    assert original.buy.tolist() == [True, False]


def test_momentum_replaces_old_flags_and_executes_after_completed_daily_close(tmp_path):
    bars = [minute('2025-08-01 15:29', buy=True), minute('2025-08-04 09:15'),
            minute('2025-08-04 09:16', last=True)]
    path = tmp_path/'minutes.parquet'
    pd.DataFrame(bars, columns=SR_COLUMNS).to_parquet(path, index=False)
    events = pd.DataFrame(dict(timestamp=[stamp('2025-07-31 15:30'), stamp('2025-08-01 15:30')],
                               buy=[False, True], exit=False, atr=2., ema20=99., strength_percentile=.95))
    result = list(momentum_rows(path, events, stamp('2025-08-01'), stamp('2025-08-05')))
    assert [r[6] for r in result] == [False, True, False]
    assert result[-1][10]


def test_half_target_then_daily_exit_combines_position_pnl():
    rows = [minute('2025-08-01 09:15', buy=True),
            minute('2025-08-01 09:16', h=121, l=101, c=119),
            minute('2025-08-04 09:15', o=130, h=131, l=129, c=130, exit=True, last=True)]
    summary, trades, _, fills, _ = run({'A': rows})
    assert fills.reason.tolist() == ['entry', 'momentum_partial_target', 'daily_ema_exit']
    assert fills.quantity.tolist() == [40, 20, 20]
    assert trades.iloc[0].pnl == 1000
    assert summary['final_equity'] == 11000


def test_new_breakeven_stop_cannot_use_same_bar_high_to_avoid_old_low():
    rows = [minute('2025-08-01 09:15', buy=True),
            minute('2025-08-01 09:16', h=111, l=95, c=105),
            minute('2025-08-01 09:17', o=99, h=100, l=98, c=99, last=True)]
    _, trades, _, _, _ = run({'A': rows})
    assert trades.iloc[0].exit_reason == 'gap_stop'
    assert trades.iloc[0].exit_time == stamp('2025-08-01 09:17')
    assert trades.iloc[0].exit_price == 99


def test_stop_first_when_partial_target_and_stop_touched():
    _, trades, _, fills, _ = run({'A': [minute('2025-08-01 09:15', buy=True, h=125, l=90, last=True)]})
    assert trades.iloc[0].exit_price == 94
    assert fills.reason.tolist() == ['entry', 'stop']


def test_simultaneous_candidates_prioritize_strength_over_symbol_name():
    rows_a = [minute('2025-08-01 09:15', buy=True, rank=.8), minute('2025-08-01 09:16', last=True)]
    rows_b = [minute('2025-08-01 09:15', buy=True, rank=.99), minute('2025-08-01 09:16', last=True)]
    _, trades, _, fills, _ = run({'A': rows_a, 'B': rows_b}, replace(cfg(), max_positions=1))
    assert fills.iloc[0].symbol == 'B'
    assert trades.symbol.tolist() == ['B']
