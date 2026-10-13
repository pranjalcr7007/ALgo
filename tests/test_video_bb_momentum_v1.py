import numpy as np
import pandas as pd
import pytest

from scripts.backtest_video_bb_momentum_v1 import bb,eligibility,normalize,period_state
from scripts import backtest_video_bb_momentum_v1 as runner


def test_bollinger_is_causal_and_uses_population_standard_deviation():
    close=pd.Series(np.arange(30,dtype=float))
    mid,upper=bb(close)
    assert np.isnan(mid.iloc[18])
    assert upper.iloc[19]==pytest.approx(close.iloc[:20].mean()+2*close.iloc[:20].std(ddof=0))
    changed=close.copy();changed.iloc[21:]=10000
    assert bb(changed)[1].iloc[20]==upper.iloc[20]


def test_monthly_state_not_available_during_its_own_month():
    state=pd.DataFrame({'eligible':[True],'warm':[True]},
        index=pd.DatetimeIndex(['2024-01-31'],tz='Asia/Kolkata'))
    days=pd.DatetimeIndex(['2024-01-31','2024-02-01'],tz='Asia/Kolkata')
    result=period_state(state,days)
    assert not result.eligible.iloc[0]
    assert result.eligible.iloc[1]


def test_missing_final_session_invalidates_monthly_period():
    dates=pd.date_range('2022-01-03','2024-01-31',freq='B',tz='Asia/Kolkata')
    close=pd.Series(np.linspace(100,300,len(dates)),index=dates)
    daily=pd.DataFrame({k:close for k in ['open','high','low','close','volume']})
    daily=daily.drop(dates[dates.strftime('%Y-%m')=='2023-12'][-1])
    result=eligibility(daily,dates,'ME')
    assert not result.loc[pd.Timestamp('2023-12-31',tz='Asia/Kolkata'),'warm']


def test_reader_rejects_duplicate_and_off_minute_rows():
    idx=pd.DatetimeIndex(['2024-01-01 09:15:01'],tz='Asia/Kolkata')
    frame=pd.DataFrame({'open':[100],'high':[101],'low':[99],'close':[100],'volume':[1]},index=idx)
    with pytest.raises(ValueError,match='off_minute'):normalize(frame)
    with pytest.raises(ValueError,match='duplicate'):normalize(pd.concat([frame,frame]))


def test_basket_uses_shared_cash_reconciles_fees_and_stops_new_entries(monkeypatch,tmp_path):
    day=pd.Timestamp('2025-02-03',tz='Asia/Kolkata')
    times=pd.date_range(day+pd.Timedelta(hours=9,minutes=15),periods=375,freq='min')
    prices=np.full(len(times),100.)
    prices[times>=day+pd.Timedelta(hours=11,minutes=15)]=98.
    frame=pd.DataFrame({'open':prices,'high':prices,'low':prices,'close':prices,
        'volume':1000000},index=times)
    # Signal at 11:15, then a second event which must be blocked after stop-out.
    folder=tmp_path/'prepared'/'TEST';folder.mkdir(parents=True)
    pd.DataFrame({'signal_at':[day+pd.Timedelta(hours=11,minutes=15),
        day+pd.Timedelta(hours=12,minutes=15)]}).to_parquet(folder/'triggers.parquet')
    # First mark falls, and the next executable open supplies the real exit price.
    frame.loc[day+pd.Timedelta(hours=11,minutes=15),'open']=100
    frame.loc[day+pd.Timedelta(hours=11,minutes=15),'high']=100
    monkeypatch.setattr(runner,'month_frame',lambda *_:frame)
    result=runner.cash_baskets(tmp_path,pd.DatetimeIndex([day]),500000,.01,.025,0)
    trades=pd.read_csv(tmp_path/'cash-sl0.01-tp0.025/trades.csv')
    assert result['trades']==1
    assert trades.reason.iloc[0]=='basket_stop'
    assert result['final_equity']==pytest.approx(500000+trades.net_pnl.sum())
    assert trades.quantity.iloc[0]*trades.entry_price.iloc[0]+runner.cost(
        trades.quantity.iloc[0]*trades.entry_price.iloc[0])<=500000
