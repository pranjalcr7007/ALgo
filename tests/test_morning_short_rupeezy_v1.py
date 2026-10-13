import numpy as np
import pandas as pd
import pytest

from scripts.backtest_morning_short_rupeezy_v1 import replay,fees


def fixture(names,late=False):
    day=pd.Timestamp('2025-01-06',tz='Asia/Kolkata')
    times=pd.date_range(day+pd.Timedelta(hours=9,minutes=45),day+pd.Timedelta(hours=10,minutes=17),freq='min')
    candidates=[];frames=[];margins={}
    for symbol in names:
        ident=symbol+':'+str(day.date())
        candidates.append(dict(id=ident,symbol=symbol,date=day.date(),entry_time=times[15] if late and symbol=='D' else times[0],
            first_high=101.,first_low=99.,known_volume_per_minute=1000000))
        frames.append(pd.DataFrame(dict(timestamp=times,id=ident,symbol=symbol,open=100.,high=100.,low=100.,close=100.,volume=1000000)))
        margins[symbol]=dict(status='accepted',margin_fraction=.2)
    return pd.DataFrame(candidates),pd.concat(frames,ignore_index=True),margins


def test_statutory_charges_use_the_correct_short_entry_and_cover_sides():
    sell=fees('SELL',100,1000);buy=fees('BUY',100,1000)
    assert sell['stt']==25
    assert sell['stamp']==0
    assert buy['stt']==0
    assert buy['stamp']==3
    assert sell['brokerage']==20
    assert buy['brokerage']==20


def test_short_sale_proceeds_do_not_inflate_spendable_margin():
    c,m,r=fixture([f'S{i:03}' for i in range(40)])
    result,t,curve,skips=replay(c,m,r,capital=500000,slippage_bps=0)
    assert result['peak_short_notional']<=2500000
    assert result['peak_margin']<=500000
    assert result['peak_positions']<40
    assert result['minimum_free_margin']>=0
    assert abs(result['reconciliation_error'])<1e-6


def test_realized_loss_kill_switch_keeps_already_open_positions():
    c,m,r=fixture(['A','B','C','D'],late=True)
    late=m.timestamp.dt.time>=pd.Timestamp('10:00').time()
    m.loc[late,['open','high','low','close']]=103
    mark=m.timestamp.dt.time==pd.Timestamp('09:59').time()
    m.loc[mark,['high','close']]=103
    result,t,curve,skips=replay(c,m,r,capital=500000,slippage_bps=0)
    assert set(t.symbol)=={'A','B','C'}
    assert len(t)==3
    assert skips.reason.eq('two_realized_losses_kill_switch').any()
    assert result['kill_switch_days']==1
    assert all(pd.to_datetime(t.exit_time).dt.strftime('%H:%M')=='10:00')
    assert result['final_equity']==pytest.approx(500000+t.net_pnl.sum())


def test_rejected_or_missing_broker_margin_never_becomes_assumed_five_x():
    c,m,r=fixture(['A','B'])
    r.pop('A');r['B']=dict(status='excluded')
    result,t,curve,skips=replay(c,m,r)
    assert result['trades']==0
    assert result['final_equity']==500000
    assert len(skips)==2


def test_closing_stop_exits_at_next_open_and_absorbs_a_gap():
    c,m,r=fixture(['A'])
    close=m.timestamp.dt.strftime('%H:%M').eq('09:59')
    m.loc[close,['high','close']]=102
    after=m.timestamp.dt.strftime('%H:%M').ge('10:00')
    m.loc[after,['open','high','low','close']]=110
    result,t,_,_=replay(c,m,r,slippage_bps=0)
    assert t.iloc[0].reason=='closing_stop'
    assert t.iloc[0].exit_time.strftime('%H:%M')=='10:00'
    assert t.iloc[0].exit_price==110
    assert t.iloc[0].gross_pnl==-10000
    assert result['final_equity']==pytest.approx(500000+t.net_pnl.sum())


def test_future_minutes_cannot_change_an_earlier_trade():
    c,m,r=fixture(['A'])
    first=replay(c,m,r,slippage_bps=0)[1]
    future=m.timestamp.dt.strftime('%H:%M').ge('10:16')
    m.loc[future,['open','high','low','close']]=1000000
    second=replay(c,m,r,slippage_bps=0)[1]
    pd.testing.assert_frame_equal(first,second)


def test_margin_fraction_above_twenty_percent_reduces_total_deployment():
    c,m,r=fixture([f'S{i:03}' for i in range(40)])
    for record in r.values():record['margin_fraction']=.5
    result,_,_,_=replay(c,m,r,slippage_bps=0)
    assert result['peak_short_notional']<1000000
    assert result['peak_margin']==pytest.approx(result['peak_short_notional']*.5)
    assert result['peak_margin']<500000*.98


def test_intraday_gains_cannot_fund_extra_same_day_margin():
    early=[f'A{i:03}' for i in range(7)]
    later=[f'B{i:03}' for i in range(20)]
    c,m,r=fixture(early+later)
    c.loc[c.symbol.isin(later),'entry_time']+=pd.Timedelta(minutes=15)
    close=m.timestamp.dt.strftime('%H:%M').eq('09:59')
    m.loc[close,['low']]=89
    m.loc[close,['close']]=90
    after=m.timestamp.dt.strftime('%H:%M').ge('10:00')
    m.loc[after,['open','high','low','close']]=90
    result,_,curve,_=replay(c,m,r,capital=100000,slippage_bps=0)
    assert result['final_equity']>100000
    assert result['peak_margin']<98000
    assert curve.settlement_usable_cash.max()<=100000
