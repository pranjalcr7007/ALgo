import pandas as pd
import pytest

from nifty_strategy.sleep_strangle import option_fee, simulate_pair


def pair():
    idx=pd.date_range('2026-08-03 09:22','2026-08-03 15:15',freq='min',tz='Asia/Kolkata')
    f=pd.DataFrame(dict(open=75.,high=76.,low=74.,close=75.,volume=100000.),index=idx)
    return f,f.copy(),idx[0]


def test_time_exit_and_fee_reconciliation():
    call,put,stamp=pair()
    t,c,curve,_=simulate_pair(call,put,stamp,'NIFTY',65)
    assert len(t)==2 and all(r['exit_reason']=='time_exit' for r in t)
    assert abs(sum(r['pnl'] for r in t)-curve.pnl.iloc[-1])<1e-9
    assert abs(sum(r['fees'] for r in t)-sum(r['total'] for r in c))<1e-9


def test_survivor_cost_stop_cannot_use_previous_bar_high():
    call,put,stamp=pair()
    call.loc[stamp,'high']=120.
    # Put high exceeds cost on the first bar but not later; next-bar stop stays causal.
    put.loc[put.index[1]:,['open','high','low','close']]=[60.,65.,59.,60.]
    t,_,_,_=simulate_pair(call,put,stamp,'NIFTY',65,mode='next_bar')
    assert [r for r in t if r['option_type']=='PE'][0]['exit_reason']=='time_exit'
    t,_,_,ambiguity=simulate_pair(call,put,stamp,'NIFTY',65,mode='same_bar_conservative')
    assert ambiguity==1
    assert [r for r in t if r['option_type']=='PE'][0]['exit_reason']=='ambiguous_same_bar_cost_stop'


def test_gap_stop_can_exceed_fifty_percent():
    call,put,stamp=pair()
    call.loc[call.index[1],['open','high','low','close']]=[200.,205.,195.,200.]
    t,_,_,_=simulate_pair(call,put,stamp,'NIFTY',65)
    row=[r for r in t if r['option_type']=='CE'][0]
    assert row['exit_reason']=='gap_stop' and row['exit_price']>200.


def test_missing_minute_is_rejected():
    call,put,stamp=pair()
    with pytest.raises(ValueError,match='missing execution'):
        simulate_pair(call.drop(call.index[20]),put,stamp,'NIFTY',65)


def test_august_nse_fees_use_march_ipft_and_april_stt():
    fees = option_fee(100., 65, True, 'NIFTY')
    assert fees['exchange'] == pytest.approx(6500 * .000355299)
    assert fees['ipft'] == pytest.approx(6500 * .000000001)
    assert fees['stt'] == pytest.approx(6500 * .0015)
    assert fees['stamp'] == 0
    assert fees['gst'] == pytest.approx(.18 * sum(
        fees[k] for k in ['brokerage', 'exchange', 'sebi', 'ipft']))


def test_tick_rounding_is_adverse_and_pnl_reconciles():
    call, put, stamp = pair()
    call.loc[stamp, 'open'] = 75.03
    trades, _, curve, _ = simulate_pair(call, put, stamp, 'NIFTY', 65, tick=.05)
    for row in trades:
        assert row['entry_price'] / .05 == pytest.approx(round(row['entry_price'] / .05))
        assert row['exit_price'] / .05 == pytest.approx(round(row['exit_price'] / .05))
    assert trades[0]['entry_price'] <= 75.03 * .992
    assert sum(row['pnl'] for row in trades) == pytest.approx(curve.pnl.iloc[-1])
