import pytest

from nifty_strategy.hedge_allocation import funded_lots, implied_delta, partial_lots, put_model


def test_model_iv_inversion():
    premium, delta = put_model(25000, 24500, 30/365.25, .22)
    iv, absolute_delta = implied_delta(25000, 24500, 30/365.25, premium)
    assert iv == pytest.approx(.22)
    assert absolute_delta == pytest.approx(abs(delta))


def test_invalid_model_premium_is_not_fabricated():
    with pytest.raises(ValueError):
        implied_delta(25000, 24500, 30/365.25, -1)


def test_delta_target_cannot_break_cash_budget_or_notional_cap():
    assert funded_lots(25000, 5000, 2000000, 25000, 65, 100, 100000, .25, .5) == 0
    assert funded_lots(25000, 25000, 2000000, 25000, 65, 100, 100000, .25, .5) == 1
    assert funded_lots(25000, 25000, 100000, 25000, 65, 100, 100000, .25, .5) == 0


def test_partials_are_whole_lots_and_do_not_force_full_sale():
    assert partial_lots(1, .5) == 0
    assert partial_lots(2, .5) == 1
    assert partial_lots(3, .25) == 0
    assert partial_lots(1, 1.) == 1


def test_higher_slippage_cannot_increase_affordable_lots():
    inputs = (25000, 25000, 4000000, 25000, 65, 180, 100000, .5, .5)
    assert funded_lots(*inputs, .04) <= funded_lots(*inputs, .02)


def test_expanded_notional_cap_still_obeys_delta_cap():
    # A small-delta put may have a larger nominal value than the portfolio.
    assert funded_lots(25000, 25000, 500000, 25000, 65, 50, 100000, .2, .5, .02, 4.) == 1
    # But high-delta contracts may not overhedge the portfolio's assumed beta-1 risk.
    assert funded_lots(25000, 25000, 500000, 25000, 65, 50, 100000, .9, .5, .02, 4.) == 0


def test_allocation_simulator_causality_and_reconciliation():
    import pandas as pd
    from scripts.research_hedge_allocation import configs, experiment

    days = pd.bdate_range('2024-01-02', periods=5)
    exposure = pd.DataFrame(dict(cash_control=500000., domestic_notional=100000.,
                                entry_stop_risk=20000.), index=days)
    signals = pd.DataFrame(dict(bear_regime=[True, True, True, False, False],
                               bull20=False, bull50=[False, False, True, True, True], close=100.), index=days)
    item = dict(expiry='2024-01-25', strike=100., file='fixture.csv')
    discovery = {str(days[0].date()): dict(contracts={'otm3': item})}
    frame = pd.DataFrame(dict(FH_EXPIRY_DT='25-Jan-2024', FH_STRIKE_PRICE=100., FH_SYMBOL='NIFTY',
        FH_OPTION_TYPE='PE', FH_MARKET_LOT=50, FH_TOT_TRADED_QTY=100000., FH_OPENING_PRICE=10.,
        FH_TRADE_HIGH_PRICE=12., FH_TRADE_LOW_PRICE=8., FH_CLOSING_PRICE=10.), index=days)
    config = next(configs())[1]
    path, trades, _, audit = experiment(exposure, signals, discovery, {'fixture.csv': frame}, config)
    assert audit['invalid'] is None
    assert len(trades) == 1
    assert trades[0]['entry'] == str(days[1].date())
    assert trades[0]['exit'] == str(days[3].date())
    assert path.hedge_cash.min() >= 0
    assert path.equity.iloc[-1] - 500000 == pytest.approx(trades[0]['pnl'])
    modified = exposure.copy()
    modified.loc[days[3]:, 'cash_control'] = 1000000.
    changed, _, _, _ = experiment(modified, signals, discovery, {'fixture.csv': frame}, config)
    pd.testing.assert_frame_equal(path.iloc[:3], changed.iloc[:3])
