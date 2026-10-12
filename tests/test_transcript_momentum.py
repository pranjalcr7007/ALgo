from dataclasses import replace

import numpy as np
import pandas as pd

from nifty_strategy.sr_backtest import ExitPolicy, simulate_sr
from nifty_strategy.support_resistance import LevelBook, SRSettings
from nifty_strategy.transcript_momentum import transcript_features
from tests.test_momentum import cfg, minute


def run(rows):
    return simulate_sr({'A': rows}, {'A': LevelBook()}, replace(cfg(), stop_loss_pct=.02),
                       SRSettings(), ExitPolicy('transcript'),
                       momentum={'partial_fraction': .5, 'breakeven_gain': .1, 'transcript': True})


def test_no_fixed_target_or_automatic_breakeven():
    rows = [(*minute('2025-08-01 09:15', buy=True), False, 100, 100),
            (*minute('2025-08-01 09:16', h=125, l=99, c=120), False, 100, 100),
            (*minute('2025-08-01 09:17', o=99, h=100, l=98.5, c=99, last=True), False, 100, 100)]
    _, trades, _, fills, _ = run(rows)
    assert fills.reason.tolist() == ['entry', 'end_of_data']
    assert trades.iloc[0].exit_price == 99


def test_first_session_failed_followthrough():
    rows = [(*minute('2025-08-01 09:15', buy=True), True, 100, 99),
            (*minute('2025-08-04 09:15', o=99, h=100, l=98.5, c=99, last=True), True, 99, 100)]
    _, trades, _, _, _ = run(rows)
    assert trades.iloc[0].exit_reason == 'failed_follow_through'


def test_failed_followthrough_not_reapplied_after_first_session():
    rows = [(*minute('2025-08-01 09:15', buy=True), False, 100, 100),
            (*minute('2025-08-04 09:15'), True, 101, 100),
            (*minute('2025-08-05 09:15', last=True), True, 99, 100)]
    _, trades, _, _, _ = run(rows)
    assert trades.iloc[0].exit_reason == 'end_of_data'


def test_fresh_breakout_and_causal_references():
    index = pd.bdate_range('2024-01-01 15:30', periods=300, tz='Asia/Kolkata')
    close = 100+np.arange(300)*.5
    daily = pd.DataFrame(dict(open=close, high=close+.1, low=close-.1, close=close, volume=2e7), index=index)
    features = transcript_features(daily)
    assert features.buy.sum() == 1
    assert features.buy.iloc[252]
    pd.testing.assert_frame_equal(features.iloc[:280], transcript_features(daily.iloc[:280]))
