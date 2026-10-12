from types import SimpleNamespace
import json
import pandas as pd
import pytest
from nifty_strategy import data
from nifty_strategy.config import Config
from nifty_strategy.strategy import signals
from test_strategy import minutes, fundamental_row, bar, sim_config
from nifty_strategy.backtest import simulate


def test_upstox_chunks_resume_and_closed_candles(tmp_path, monkeypatch):
    monkeypatch.setenv('UPSTOX_ACCESS_TOKEN','fake-test-token')
    monkeypatch.setattr(data.time,'sleep',lambda n: None)
    calls=[]
    def fake_get(url,token):
        calls.append(url)
        stamp = url.rsplit('/',1)[-1] + 'T09:15:00+05:30'
        return SimpleNamespace(json=lambda: {'data':{'candles':[[stamp,100,101,99,100,1000,0]]}})
    monkeypatch.setattr(data,'get',fake_get)
    universe=pd.DataFrame({'symbol':['A'],'instrument_key':['NSE_EQ|123']})
    data.download(tmp_path,universe,'2025-01-01','2025-02-10')
    assert len(calls)==2
    assert '/NSE_EQ%7C123/minutes/1/2025-01-28/2025-01-01' in calls[0]
    assert '/2025-02-10/2025-01-29' in calls[1]
    assert len(data.read_symbol(tmp_path,'A'))==2
    data.download(tmp_path,universe,'2025-01-01','2025-02-10')
    assert len(calls)==2


def test_storage_roundtrip_overlaps_and_path_validation(tmp_path):
    frame=minutes(1)
    data.store_symbol(tmp_path,'A',frame)
    latest=frame.iloc[:2].copy()
    latest['volume']=2
    data.store_symbol(tmp_path,'A',latest)
    out=data.read_symbol(tmp_path,'A')
    assert len(out)==375
    assert out.volume.iloc[0]==2
    with pytest.raises(ValueError,match='symbol'):
        data.read_symbol(tmp_path,'../bad')


def test_universe_html_fails_with_actionable_message(monkeypatch):
    monkeypatch.setattr(data,'get',lambda url: SimpleNamespace(text='<html>404</html>'))
    with pytest.raises(ValueError,match='constituents'):
        data.load_constituents()


def test_membership_is_exclusive_at_end():
    m=pd.DataFrame({'symbol':['A'],'effective_from':['2025-01-01'],'effective_to':['2025-01-02']})
    out=signals(minutes(3),Config(fundamentals_enabled=False),membership=m)
    assert not out.loc[out.index >= pd.Timestamp('2025-01-02',tz='Asia/Kolkata'),'buy'].any()


def test_costs_reduce_pnl_and_intraday_exits():
    from dataclasses import replace
    rows=[bar('2025-01-01 10:15',buy=True),bar('2025-01-01 15:20'),bar('2025-01-01 15:29',last=True)]
    cfg=sim_config(intraday=True)
    _,trades,_=simulate({'A':rows},cfg)
    assert trades.iloc[0].exit_reason=='session_exit'
    assert trades.iloc[0].exit_time.strftime('%H:%M')=='15:20'
    _,costly,_=simulate({'A':rows},replace(cfg,fee_bps_per_side=10,slippage_bps=5))
    assert costly.iloc[0].pnl < trades.iloc[0].pnl


def test_daily_timeframe_has_one_bar_per_session():
    from nifty_strategy.strategy import resample_closed
    out=resample_closed(minutes(3),375)
    assert len(out)==3
    assert set(out.index.strftime('%H:%M'))=={'15:30'}


def test_fundamental_naive_dates_rejected():
    f=pd.DataFrame([{**fundamental_row(),'published_at':'2025-01-01'}])
    with pytest.raises(ValueError,match='timezone'):
        signals(minutes(1),Config(),f)
