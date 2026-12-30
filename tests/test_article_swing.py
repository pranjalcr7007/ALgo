import numpy as np
import pandas as pd
import pytest

from nifty_strategy.article_swing import STRATEGIES, decisions, features
from nifty_strategy.daily_pullback import simulate
from nifty_strategy.rupeezy_costs import RupeezyCosts


def walk(seed, n=700):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range('2021-01-01', periods=n)
    close = 100*np.exp(np.cumsum(rng.normal(.0003, .018, n)))
    open_ = close*np.exp(rng.normal(0, .008, n))
    high = np.maximum(open_, close)*np.exp(np.abs(rng.normal(0, .008, n)))
    low = np.minimum(open_, close)*np.exp(-np.abs(rng.normal(0, .008, n)))
    return pd.DataFrame(dict(open=open_, high=high, low=low, close=close,
                             volume=rng.uniform(5e5, 2e6, n)), index=idx)


@pytest.mark.parametrize('name', STRATEGIES)
def test_signals_exist_and_ignore_future_bars(name):
    total = 0
    for seed in range(12):
        full = walk(seed)
        signals = decisions(full, name)
        total += signals.buy.sum()
        for cut in [450, 573, *(np.flatnonzero(signals.buy)[:3]+1)]:
            pd.testing.assert_frame_equal(signals.iloc[:cut], decisions(full.iloc[:cut], name), check_freq=False)
        hit = signals[signals.buy]
        assert (hit.stop_reference < hit.close).all() and (hit.close < hit.target_reference).all()
    assert total > 0


def bars(closes, wick=.5, volume=1e6):
    c = pd.Series(np.asarray(closes, float), index=pd.bdate_range('2023-01-02', periods=len(closes)))
    o = c.shift().fillna(c.iloc[0])
    return pd.DataFrame(dict(open=o, high=np.maximum(o, c)+wick, low=np.minimum(o, c)-wick, close=c, volume=volume))


def test_breakout_retest_buys_the_retest_with_measured_target():
    # Quiet base with 101.5 as its high, breakout close at 103, then a return to the level.
    base = [100+(i % 2) for i in range(60)]
    f = bars(base+[103, 103.4, 102.2, 103.2, 104])
    f.loc[f.index[63], 'low'] = 101.6
    signals = decisions(f, 'breakout_retest')
    assert np.flatnonzero(signals.buy).tolist() == [63]
    assert signals.target_reference.iloc[63] == pytest.approx(101.5+(101.5-99.5))
    assert signals.stop_reference.iloc[63] < 101.6


def test_breakout_that_closes_back_inside_is_skipped():
    base = [100+(i % 2) for i in range(60)]
    assert not decisions(bars(base+[103, 101, 101.2, 101.4]), 'breakout_retest').buy.any()


def test_flag_breakout_and_deep_flag_rejection():
    base = [100+(i % 2)*.5 for i in range(50)]
    pole = [103, 106, 109, 112]
    good = bars(base+pole+[111, 110.4, 109.8, 109.2, 113])
    good.loc[good.index[54:], 'volume'] = 4e5
    assert np.flatnonzero(decisions(good, 'flag').buy).tolist() == [58]
    deep = bars(base+pole+[108, 104, 102, 101, 112])
    deep.loc[deep.index[54:], 'volume'] = 4e5
    assert not decisions(deep, 'flag').buy.any()


def test_rsi_stays_in_bounds():
    r = features(walk(3)).rsi.dropna()
    assert r.between(0, 100).all() and len(r) > 600


def test_partial_target_sells_half_and_ledger_balances():
    idx = pd.bdate_range('2024-01-01', periods=4)
    f = pd.DataFrame(dict(open=[100., 100., 103., 108.], high=[101., 106., 104., 111.],
        low=[99., 99., 102., 107.], close=[100., 103., 103., 110.], volume=1e6,
        buy=[True, False, False, False], stop_reference=95., target_reference=110.,
        partial_reference=105., volume_reference=1e6, setup_time=idx[0]), index=idx)
    summary, trades, _, _ = simulate({'A': f}, f.index, RupeezyCosts(set(), {}, 'trader'))
    assert trades.exit_reason.tolist() == ['partial_target', 'target']
    assert abs(trades.quantity.iloc[0]-trades.quantity.iloc[1]) <= 1
    assert abs(summary['ledger_reconciliation_error']) < 1e-6
