import pandas as pd
import pytest

from nifty_strategy.rupeezy_costs import RupeezyCosts
from nifty_strategy.zerodha_costs import approval_snapshot


@pytest.mark.parametrize('plan,brokerage,annual', [('investor',200.,.1099),('trader',20.,.1499)])
def test_plan_rates_and_fees(plan, brokerage, annual):
    broker = RupeezyCosts({'ABC'}, {'ABC': .2}, plan)
    stamp = pd.Timestamp('2026-01-02', tz='Asia/Kolkata')
    parts = broker.quote('ABC','swing','buy',100,1000.,stamp)
    assert parts['brokerage'] == brokerage
    assert parts['pledge'] == 25
    assert parts['exchange'] == pytest.approx(3.0699)
    assert broker.daily_rate(100000) == pytest.approx(annual/365*1.18)
    assert broker.daily_rate(100000)*100000 == pytest.approx(annual/365*118000)
    sale = broker.quote('ABC','swing','sell',100,1000.,stamp,
        entry={'entry_time':'2026-01-01','entry_price':1000})
    assert sale['dp'] == 29
    assert broker.liquidation_fee('ABC','swing',stamp) == 29.5


def test_cash_only_and_invalid_plan():
    broker = RupeezyCosts(set(), {}, 'trader')
    stamp = pd.Timestamp('2026-01-02',tz='Asia/Kolkata')
    parts = broker.quote('ABC','swing','buy',100,1000.,stamp)
    assert parts['brokerage'] == 100
    assert parts['pledge'] == 0
    with pytest.raises(ValueError):
        RupeezyCosts(set(),{},'missing')


def test_public_snapshot_symbol_alias(tmp_path):
    path = tmp_path/'approved.csv'
    pd.DataFrame({'symbol':['ABC'],'tradingsymbol':['ABC'],'margin':[20.],'leverage':[5.]}).to_csv(path,index=False)
    result = approval_snapshot(path,['ABC'])
    assert result.symbol.tolist() == ['ABC']
    assert result.margin_fraction.iloc[0] == .2
