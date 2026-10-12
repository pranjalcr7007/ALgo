import numpy as np
import pandas as pd

from nifty_strategy.support_pullback import decisions, support_at
from nifty_strategy.support_resistance import confirmed_pivots
from nifty_strategy.daily_pullback import simulate
from nifty_strategy.rupeezy_costs import RupeezyCosts


def test_support_requires_three_completed_separated_bounces():
    idx = pd.bdate_range('2024-01-01', periods=90)
    c = pd.Series(105., index=idx)
    lo = c-1
    for i in (15,35,55):
        lo.iloc[i] = 100.
    bars = pd.DataFrame(dict(open=c, high=c+1, low=lo, close=c, volume=100000))
    pivots = confirmed_pivots(bars, 3)
    assert not support_at(bars, pivots, 40, 1.)
    zones = support_at(bars, pivots, 70, 1.)
    assert len(zones) == 1 and zones[0]['reactions'] == 3
    bars.loc[idx[75], 'close'] = 98.
    assert not support_at(bars, pivots, 80, 1.)


def test_break_on_touch_day_cannot_count_as_a_post_break_reaction():
    idx = pd.bdate_range('2024-01-01', periods=90)
    c = pd.Series(105., index=idx)
    lo = c-1
    for i in (15,35,55):
        lo.iloc[i] = 100.
    lo.iloc[15] = 99.5
    c.iloc[15] = 99.6
    bars = pd.DataFrame(dict(open=c, high=c+1, low=lo, close=c, volume=100000))
    assert not support_at(bars, confirmed_pivots(bars,3),70,1.)


def test_strict_signals_are_prefix_invariant():
    idx = pd.bdate_range('2022-01-01', periods=320)
    c = pd.Series(100+np.arange(320)*.1+np.sin(np.arange(320)/5)*3, index=idx)
    bars = pd.DataFrame(dict(open=c-.2, high=c+.5, low=c-.5, close=c, volume=100000))
    pd.testing.assert_frame_equal(decisions(bars).iloc[:290], decisions(bars.iloc[:290]))


def test_confirmed_bounce_freezes_support_stop_and_mean(monkeypatch):
    import nifty_strategy.support_pullback as module
    idx = pd.bdate_range('2024-01-01', periods=30)
    c = pd.Series(125., index=idx)
    bars = pd.DataFrame(dict(open=c, high=c+1, low=c-1, close=c, volume=100000.,
        sma50=120., sma200=100+np.arange(30)*.1, atr=2.), index=idx)
    bars.loc[idx[25], ['open','high','low','close']] = [101.5,102.,100.,101.]
    bars.loc[idx[26], ['open','high','low','close','volume']] = [102.,105.,101.,104.,200000.]
    monkeypatch.setattr(module, 'support_at', lambda *args: [dict(lower=99.5,upper=100.5,
        atr=2., reactions=3,last_reaction=idx[23])])
    signals = module.decisions(bars)
    assert signals.buy.iloc[26]
    assert signals.stop_reference.iloc[26] == 99.
    assert signals.target_reference.iloc[26] == 120.
    assert signals.setup_time.iloc[26] == idx[25]
    pd.testing.assert_frame_equal(signals.iloc[:27], module.decisions(bars.iloc[:27]))


def test_monthly_cap_counts_fills_and_uses_current_score():
    idx = pd.bdate_range('2024-01-01', periods=3)
    f = pd.DataFrame(dict(open=100., high=101., low=99., close=100., buy=[True,False,False],
        stop_reference=97., target_reference=110., volume_reference=100000., setup_time=idx[0]), index=idx)
    frames = {s:f.assign(selection_score=score) for s,score in [('A',1),('B',3),('C',2)]}
    _, trades, _, audit = simulate(frames, idx, RupeezyCosts(set(),{},'trader'),
        monthly_entry_limit=2, min_reward_risk=2)
    assert set(trades.symbol) == {'B','C'}
    assert len(audit.loc[audit.event.eq('entry_selected')]) == 2
    assert 'monthly_entry_limit' in audit.reason.dropna().tolist()


def test_next_open_gap_must_still_offer_two_to_one():
    idx = pd.bdate_range('2024-01-01', periods=3)
    f = pd.DataFrame(dict(open=[100.,108.,108.], high=109., low=99., close=108.,
        buy=[True,False,False], stop_reference=100., target_reference=111.,
        volume_reference=100000., setup_time=idx[0]), index=idx)
    summary, trades, _, audit = simulate({'A':f}, idx, RupeezyCosts(set(),{},'trader'), min_reward_risk=2)
    assert trades.empty and summary['final_equity'] == 500000
    assert audit.iloc[0].reason == 'insufficient_reward_risk'
