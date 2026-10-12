import pandas as pd
import pytest

from nifty_strategy.zerodha_costs import ZerodhaCosts, approval_snapshot


def test_current_tariff():
    broker = ZerodhaCosts({'ABC'})
    stamp = pd.Timestamp('2025-01-02', tz='Asia/Kolkata')
    q = broker.quote('ABC', 'swing', 'buy', 100, 1000., stamp)
    assert q['brokerage'] == 20
    assert q['pledge'] == 15
    assert q['stt'] == 100
    assert q['stamp_duty'] == pytest.approx(15)
    assert broker.daily_rate(3000000) == .0004
    q = broker.quote('XYZ', 'swing', 'buy', 100, 1000., stamp)
    assert q['brokerage'] == q['pledge'] == 0
    sell = broker.quote('XYZ', 'swing', 'sell', 100, 1000., stamp,
                        entry={'entry_time': '2025-01-01', 'entry_price': 1000})
    assert sell['dp'] == 13


def test_same_day_and_liquidation():
    broker = ZerodhaCosts({'ABC'})
    stamp = pd.Timestamp('2025-01-02', tz='Asia/Kolkata')
    q = broker.quote('ABC', 'swing', 'sell', 100, 1000., stamp,
                     entry={'entry_time': stamp, 'entry_price': 1000})
    assert q['dp'] == 0
    assert q['stt'] == 25
    assert q['provisional_buy_tax_refund'] == pytest.approx(-112)
    assert broker.liquidation_fee('ABC', 'swing', stamp) == 59
    assert broker.items[-1]['total'] == 59


def test_no_strategy_leverage_ceiling(tmp_path):
    file = tmp_path/'approved.csv'
    pd.DataFrame({'tradingsymbol': ['ABC'], 'margin': [20], 'leverage': [5]}).to_csv(file, index=False)
    result = approval_snapshot(file, ['ABC', 'MISSING']).set_index('symbol')
    assert result.loc['ABC', 'effective_leverage'] == 5
    assert result.loc['MISSING', 'margin_fraction'] == 1


def test_funding_sale_day_interest_and_settlement():
    broker = ZerodhaCosts({'ABC'}, {'ABC': .25})
    buy = pd.Timestamp('2025-01-02 09:15', tz='Asia/Kolkata')
    sell = pd.Timestamp('2025-01-06 09:15', tz='Asia/Kolkata')
    broker.advance(buy)
    broker.fee('ABC', 'swing', 'buy', 100, 1000., buy, record=True)
    assert broker.funded_debit(buy) == 0
    assert broker.funded_debit(buy+pd.Timedelta(days=1)) == 75000
    broker.advance(sell)
    broker.fee('ABC', 'swing', 'sell', 100, 1100., sell,
               entry={'entry_time': buy, 'entry_price': 1000.}, record=True)
    assert broker.funded_debit(sell) == 75000
    assert broker.funded_debit(sell+pd.Timedelta(days=1)) == 0
    assert broker.reserved_margin() > 34000
    broker.advance(sell+pd.Timedelta(days=1))
    assert broker.reserved_margin() == 0


def test_funded_principal_interest_even_with_positive_account_cash():
    from nifty_strategy.config import Config
    from nifty_strategy.sr_backtest import ExitPolicy, simulate_sr
    from nifty_strategy.support_resistance import SRSettings
    class Book:
        def nearest(self, *args):
            return None
    start = pd.Timestamp('2024-01-01 09:15', tz='Asia/Kolkata')
    rows = [(start, 100., 100., 100., 100., 100000., True, False, 1., 100000., False, 100., 99.),
            (start+pd.Timedelta(days=1), 100., 100., 100., 100., 100000., False, False, 1., 100000., True, 100., 99.)]
    cfg = Config(initial_cash=500000., stop_loss_pct=.06, target_pct=.06,
        trailing_stop_enabled=False, trend_exit=False, max_holding_sessions=10,
        risk_per_trade=.024, max_position_fraction=.4)
    broker = ZerodhaCosts({'A'}, {'A': .25})
    summary, trades, curve, fills, _ = simulate_sr({'A': iter(rows)}, {'A': Book()}, cfg,
        SRSettings(), ExitPolicy('support_only', support_exit=True),
        mtf=dict(virtual_capital=5000000., leverage=4., annual_rate=None, risk_fraction=.1),
        broker=broker, swing_margins={'A': .25}, swing_limits={'A': 100000.})
    entry = fills.loc[fills.side.eq('buy')].iloc[0]
    assert curve.cash.min() > 0
    assert summary['interest_paid'] == pytest.approx(entry.quantity*entry.price*.75*.0004)
    assert summary['final_equity']-500000. == pytest.approx(trades.pnl.sum()-summary['interest_paid'])
