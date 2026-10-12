from dataclasses import replace

import numpy as np
import pandas as pd

from nifty_strategy.momentum_exit import MomentumExitSettings, overlay_rows, weakening_features
from nifty_strategy.sr_backtest import ExitPolicy, SR_COLUMNS, simulate_sr
from nifty_strategy.support_resistance import LevelBook, SRSettings
from tests.test_momentum import cfg, minute, stamp


def run(rows, enabled=True):
    return simulate_sr({'A': rows}, {'A': LevelBook()}, replace(cfg(), target_pct=.06, max_holding_sessions=10),
                       SRSettings(), ExitPolicy('support_only', support_exit=True),
                       momentum_exit={'min_hold_minutes': 60} if enabled else None)


def test_false_overlay_matches_original_engine_exactly():
    rows = [minute('2025-08-01 09:15', buy=True), minute('2025-08-01 10:15', last=True)]
    original = run(rows, enabled=False)
    overlay = run([(*r, False) for r in rows])
    assert original[0] == overlay[0]
    for left, right in zip(original[1:], overlay[1:]):
        pd.testing.assert_frame_equal(left, right)


def test_fade_early_exit_preserves_entry_and_uses_observed_open():
    rows = [(*minute('2025-08-01 09:15', buy=True), False),
            (*minute('2025-08-01 10:15', o=102, h=103, l=101, c=102, last=True), True)]
    _, trades, _, fills, _ = run(rows)
    assert fills.reason.tolist() == ['entry', 'momentum_fade']
    assert trades.iloc[0].exit_time == stamp('2025-08-01 10:15')
    assert trades.iloc[0].exit_price == 102


def test_initial_stop_and_target_retain_priority():
    for price, reason in [(90, 'gap_stop'), (107, 'target')]:
        rows = [(*minute('2025-08-01 09:15', buy=True), False),
                (*minute('2025-08-01 10:15', o=price, h=price+1, l=price-1, c=price, last=True), True)]
        _, trades, _, _, _ = run(rows)
        assert trades.iloc[0].exit_reason == reason


def test_minimum_hold_does_not_force_exit_on_entry_or_before_one_hour():
    rows = [(*minute('2025-08-01 09:15', buy=True), True),
            (*minute('2025-08-01 09:45'), True),
            (*minute('2025-08-01 10:15', last=True), True)]
    _, trades, _, _, _ = run(rows)
    assert trades.iloc[0].exit_time == stamp('2025-08-01 10:15')


def test_overlay_preserves_all_cached_columns_and_is_point_in_time(tmp_path):
    rows = [minute('2025-08-01 10:14', buy=True), minute('2025-08-01 10:15'),
            minute('2025-08-01 10:16', last=True)]
    path = tmp_path/'bars.parquet'
    pd.DataFrame(rows, columns=SR_COLUMNS).to_parquet(path, index=False)
    events = pd.DataFrame({'momentum_fade': [False, True]},
                          index=[stamp('2025-08-01 09:15'), stamp('2025-08-01 10:15')])
    result = list(overlay_rows(path, events, stamp('2025-08-01'), stamp('2025-08-02')))
    assert [r[13] for r in result] == [False, True, False]
    for original, new in zip(rows, result):
        np.testing.assert_equal(original[:11], new[:11])
        assert original[12] == new[12]


def test_weakness_calculation_seeds_macd_and_does_not_use_future_data():
    dates = pd.date_range('2025-08-01 10:15', periods=100, freq='h', tz='Asia/Kolkata')
    close = np.r_[np.linspace(100, 120, 65), np.linspace(120, 90, 35)]
    bars = pd.DataFrame({'close': close}, index=dates)
    settings = MomentumExitSettings()
    full = weakening_features(bars, settings)
    partial = weakening_features(bars.iloc[:80], settings)
    pd.testing.assert_frame_equal(full.iloc[:80], partial)
    assert full.macd_histogram.notna().sum() > 50
    assert full.momentum_fade.any()
    fades = full.loc[full.momentum_fade]
    assert fades.close.lt(fades.exit_ema).all()
    assert fades.macd_histogram.lt(0).all()
