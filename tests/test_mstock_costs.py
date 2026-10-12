import pandas as pd
import pytest

from nifty_strategy.config import Config
from nifty_strategy.mstock_costs import MStockCosts, daily_mstock_rate, limit_quantity, mstock_snapshot
from nifty_strategy.sr_backtest import ExitPolicy, simulate_sr
from nifty_strategy.support_resistance import SRSettings


def test_funding_is_broker_share_not_client_margin(tmp_path):
    path = tmp_path/'mtf.csv'
    pd.DataFrame({'Company Name': ['A', 'B'], 'Symbol': ['A', 'B'],
        '% Funding provided under Pay Later (MTF)': [80, 50],
        'Maximum Exposure Allowed (₹)': [1000000, 500000]}).to_csv(path, index=False)
    margins, caps, audit = mstock_snapshot(path, ['A', 'B', 'C'])
    assert margins == {'A': .25, 'B': .5, 'C': 1.}
    assert caps['A'] == 1000000
    assert audit.approved.tolist() == [True, True, False]


@pytest.mark.parametrize('debit,rate', [(0, .000411), (2500000, .000411),
    (2500001, .000274), (50000000, .000274), (50000001, .000246)])
def test_daily_rate_boundaries(debit, rate):
    assert daily_mstock_rate(debit) == rate


def test_itemized_fees_and_intraday_buy_tax_adjustment():
    costs = MStockCosts({'A'})
    start = pd.Timestamp('2024-01-01 10:00', tz='Asia/Kolkata')
    buy = costs.quote('A', 'swing', 'buy', 100, 100., start)
    entry = dict(entry_time=start, entry_price=100.)
    sell = costs.quote('A', 'swing', 'sell', 100, 100., start+pd.Timedelta(minutes=15), entry=entry)
    assert buy['stt']+sell['stt']+sell['provisional_buy_tax_refund']+buy['stamp_duty'] == pytest.approx(2.8)
    assert sell['dp'] == 0
    assert buy['brokerage'] == 10
    assert buy['pledge'] == 32
    assert not costs.items
    charged = costs.fee('A', 'swing', 'buy', 100, 100., start, record=True)
    assert charged == pytest.approx(sum(buy.values()))
    assert costs.items[0]['total'] == charged


def test_gold_and_domestic_etf_tax_distinction():
    costs = MStockCosts(set())
    stamp = pd.Timestamp('2024-01-02', tz='Asia/Kolkata')
    entry = dict(entry_time=stamp-pd.Timedelta(days=1), entry_price=100.)
    assert costs.quote('GOLDBEES', 'etf', 'sell', 100, 100., stamp, entry=entry)['stt'] == 0
    assert costs.quote('NIFTYBEES', 'etf', 'sell', 100, 100., stamp, entry=entry)['stt'] == pytest.approx(.1)
    assert costs.quote('GOLDBEES', 'etf', 'sell', 100, 100., stamp, entry=entry)['dp'] == 18


def test_quantity_solver_accounts_for_fixed_fee():
    assert limit_quantity(100, lambda q: 10*q+50 <= 500) == 45
    assert limit_quantity(100, lambda q: False) == 0


def test_swing_actual_costs_reconcile_and_cash_only_prevents_funding():
    class Book:
        def nearest(self, *args):
            return None
    start = pd.Timestamp('2024-01-01 09:15', tz='Asia/Kolkata')
    rows = [(start, 100., 100., 100., 100., 100000., True, False, 1., 100000., False, 100., 99.),
            (start+pd.Timedelta(days=1), 100., 100., 100., 100., 100000., False, False, 1., 100000., True, 100., 99.)]
    cfg = Config(initial_cash=500000., stop_loss_pct=.06, target_pct=.06,
        trailing_stop_enabled=False, trend_exit=False, max_holding_sessions=10,
        risk_per_trade=.024, max_position_fraction=.4)
    costs = MStockCosts(set())
    summary, trades, curve, fills, _ = simulate_sr({'A': iter(rows)}, {'A': Book()}, cfg,
        SRSettings(), ExitPolicy('support_only', support_exit=True),
        mtf=dict(virtual_capital=5000000., leverage=4., annual_rate=None, risk_fraction=.1),
        broker=costs, swing_margins={'A': 1.}, swing_limits={'A': 100000.})
    assert fills.loc[fills.side.eq('buy'), 'price'].iloc[0]*trades.quantity.iloc[0] <= 100000.
    assert curve.cash.min() >= 0
    assert summary['interest_paid'] == 0
    assert summary['final_equity']-500000. == pytest.approx(trades.pnl.sum())
    assert sum(x['total'] for x in costs.items) == pytest.approx(fills.fees.sum())
