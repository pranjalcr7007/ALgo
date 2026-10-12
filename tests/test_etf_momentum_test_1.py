"""Independent accounting, timing and report checks using synthetic candles only."""
import importlib.util
from pathlib import Path
import numpy as np
import pandas as pd
import openpyxl

SCRIPT = Path(__file__).resolve().parents[1] / 'ETF_Momentum_Test_1.py'
spec = importlib.util.spec_from_file_location('etf_momentum_test_1', SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def test_exact_lookbacks_and_future_invariance():
    days = pd.bdate_range('2019-01-01', periods=400)
    series = pd.Series(np.arange(100, 500, dtype=float), index=days)
    today = days[300]
    expected = sum((400/(400-k)-1)*100*w for k,w in zip([21,63,126,252],[.15,.40,.30,.15]))
    assert np.isclose(m.momentum_scores({'NIFTYBEES':series},today)['NIFTYBEES'],expected)
    changed = series.copy()
    changed.loc[changed.index>today] = 10_000
    assert m.momentum_scores({'NIFTYBEES':changed},today) == m.momentum_scores({'NIFTYBEES':series},today)
    assert not m.momentum_scores({'NIFTYBEES':series}, days[260])


def test_stops_cash_integer_units_and_daily_segments(monkeypatch):
    monkeypatch.setattr(m, 'START_DATE', '2021-01-01')
    monkeypatch.setattr(m, 'END_DATE', '2021-04-30')
    monkeypatch.setattr(m, 'INITIAL_CAPITAL', 12_000)
    names = list(m.UNIVERSE)[:7]
    dates = pd.bdate_range('2019-11-01','2021-04-30')
    benchmark = pd.Series(100., index=dates)
    prices = {s:pd.Series(100.,index=dates) for s in names}
    # Entry gate is above DMA in January. Exactly 10 units per slot at ₹200.
    for series in prices.values():
        series.loc['2021-01-01':] = 200.
    prices[names[0]].loc['2021-02-01':] = 160.  # hard stop, still passes DMA, immediate re-entry
    prices[names[1]].loc['2021-02-01':] = 250.  # monthly peak
    prices[names[1]].loc['2021-03-01':] = 190.  # trail; not hard stop from ₹200 entry
    prices[names[2]].loc['2021-01-15'] = 20.   # intramonth crash: chart only, no stop/peak update
    def scores(_prices, day):
        target = names[:6] if day.month<4 else names[1:]
        return {s:100-i for i,s in enumerate(target)}
    monkeypatch.setattr(m, 'momentum_scores', scores)
    monthly,trades,positions,_,daily = m.backtest(prices,benchmark)
    first = monthly.iloc[0]
    assert first.cash == 0
    assert first.n_held == 6
    assert first.port_state == {s:10 for s in names[:6]}
    assert np.isclose(daily.loc['2021-01-15','portfolio_value'],10_200)
    assert np.isclose(daily.loc['2021-01-15','dd_pct'],-15)
    assert len(trades.loc[trades.exit_date<pd.Timestamp('2021-02-01')]) == 0
    assert trades.iloc[0].exit_reason == 'SL'
    assert trades.iloc[0].symbol == names[0]
    assert trades.iloc[0].pnl_inr == -400
    assert trades.loc[trades.symbol==names[1],'exit_reason'].iloc[0] == 'Trail'
    assert trades.loc[trades.symbol==names[0],'exit_reason'].iloc[-1] == 'Rotation'
    assert (monthly.cash >= -1e-8).all()
    assert all(isinstance(p,int) for state in monthly.port_state for p in state.values())
    for _,row in monthly.iterrows():
        assert np.isclose(daily.loc[row.rebal_date,'portfolio_value'],row.portfolio_value)
    assert np.isclose(positions.current_value.sum()+monthly.iloc[-1].cash,daily.iloc[-1].portfolio_value)
    assert trades.trade_id.is_unique
    assert (monthly.n_held<=6).all()


def test_cash_interest_and_no_rank_seven_substitution(monkeypatch):
    monkeypatch.setattr(m, 'START_DATE','2021-01-01')
    monkeypatch.setattr(m, 'END_DATE','2021-02-28')
    monkeypatch.setattr(m, 'INITIAL_CAPITAL',12_000)
    dates = pd.bdate_range('2019-01-01','2021-02-28')
    names = list(m.UNIVERSE)[:7]
    prices = {s:pd.Series(100.,index=dates) for s in names}
    prices[names[-1]].loc['2021-01-01':] = 200.  # rank 7 passes gate, may not substitute
    monkeypatch.setattr(m,'momentum_scores',lambda _,day:{s:100-i for i,s in enumerate(names)})
    monthly, trades, positions, scores, daily = m.backtest(prices,pd.Series(100.,index=dates))
    assert monthly.n_held.tolist()==[0,0]
    assert trades.empty and positions.empty
    assert monthly.iloc[0].cash==12_000
    expected = 12_000*(1+.05/365*31)
    assert np.isclose(monthly.iloc[1].cash,expected)
    assert daily.loc['2021-01-29','portfolio_value']==12_000
    assert np.isclose(daily.loc['2021-02-26','portfolio_value'],expected)


def test_cache_gap_ranges():
    dates = pd.bdate_range('2021-01-01','2021-01-15')
    assert m.missing_ranges(dates)==[(dates[0],dates[-1])]
    present = dates[5:7]
    missing = dates.difference(present)
    assert m.missing_ranges(missing,present)==[(dates[0],dates[4]),(dates[7],dates[-1])]
    assert all((right-left).days<365 for left,right in m.missing_ranges(pd.date_range('2019-01-01','2026-01-01')))


def test_report_files_empty_trade_case(tmp_path,monkeypatch):
    monkeypatch.setattr(m,'START_DATE','2021-01-01')
    monkeypatch.setattr(m,'END_DATE','2021-03-31')
    monkeypatch.setattr(m,'INITIAL_CAPITAL',12_000)
    monkeypatch.setattr(m,'EXCEL_PATH',tmp_path/'results.xlsx')
    monkeypatch.setattr(m,'HTML_PATH',tmp_path/'report.html')
    dates=pd.bdate_range('2019-01-01','2021-03-31')
    prices={'NIFTYBEES':pd.Series(100.,index=dates)}
    monthly,trades,positions,scores,daily=m.backtest(prices,pd.Series(100.,index=dates))
    summary,annual=m.metrics(monthly,trades,daily)
    monthly.attrs['daily_max_dd']=daily.dd_pct.min()
    m.save_excel(monthly,trades,positions,scores,summary,annual)
    m.save_html(monthly,trades,positions,daily,summary,annual,1)
    workbook=openpyxl.load_workbook(m.EXCEL_PATH)
    assert workbook.sheetnames==['Summary','Monthly_Portfolio','Closed_Trades','Open_Positions','Momentum_Scores']
    assert workbook['Monthly_Portfolio'].max_row==4
    document=m.HTML_PATH.read_text()
    assert 'cdn.plot.ly' not in document.split('<head>')[1].split('</head>')[0]
    assert '<script src=' not in document
    assert 'plotly.js v' in document
    assert 'sortTable' in document and 'No records' in document
    assert np.isclose(summary['Final_Value'],daily.portfolio_value.iloc[-1])


def test_daily_cache_downloads_only_missing_sessions(tmp_path,monkeypatch):
    monkeypatch.setattr(m,'DAILY_CACHE',tmp_path)
    monkeypatch.setattr(m,'MINUTE_ROOTS',[])
    monkeypatch.setattr(m.time,'sleep',lambda _:None)
    dates=pd.bdate_range('2021-01-01','2021-01-15')
    dest=tmp_path/'NIFTYBEES'
    dest.mkdir()
    available=dates[:5].append(dates[7:])
    pd.DataFrame({'close':100.},index=available).rename_axis('date').to_csv(dest/'daily.csv')
    calls=[]
    def fake(provider,start,end):
        calls.append((start,end))
        selected=dates[(dates>=start)&(dates<=end)]
        return pd.DataFrame({'close':110.},index=selected)
    monkeypatch.setattr(m,'fyers_history',fake)
    close=m.load_instrument('NIFTYBEES','NSE:NIFTYBEES-EQ',dates[0],dates[-1],dates)
    assert calls==[(dates[5],dates[6])]
    assert len(close)==len(dates)
    assert close.loc[dates[5]]==110
    calls.clear()
    second=m.load_instrument('NIFTYBEES','NSE:NIFTYBEES-EQ',dates[0],dates[-1],dates)
    assert calls==[]
    pd.testing.assert_series_equal(close,second)


def test_trade_rows_are_colored_and_final_cagr_matches(tmp_path,monkeypatch):
    monkeypatch.setattr(m,'EXCEL_PATH',tmp_path/'results.xlsx')
    monthly=pd.DataFrame([{c:0 for c in m.MONTH_FIELDS}])
    monthly.attrs['daily_max_dd']=-20
    trades=pd.DataFrame([dict(trade_id=i,symbol='NIFTYBEES',category='Broad_Equity',
                              entry_date=pd.Timestamp('2021-01-01'),exit_date=pd.Timestamp('2021-02-01'),
                              entry_price=100,exit_price=100+pnl,qty=1,cost=100,proceeds=100+pnl,
                              pnl_inr=pnl,pnl_pct=pnl,hold_days=31,peak_price=120,
                              exit_reason='Rotation',momentum_score_at_entry=5)
                         for i,pnl in [(1,10),(2,-10)]],columns=m.TRADE_FIELDS)
    m.save_excel(monthly,trades,pd.DataFrame(columns=m.OPEN_FIELDS),pd.DataFrame(),{'CAGR%':5},{2021:5})
    workbook=openpyxl.load_workbook(m.EXCEL_PATH)
    assert workbook['Closed_Trades']['A2'].fill.fgColor.rgb.endswith('DCFCE7')
    assert workbook['Closed_Trades']['A3'].fill.fgColor.rgb.endswith('FEE2E2')


def test_non_api_rejection_is_not_mislabeled_as_token_error(monkeypatch):
    import pytest
    monkeypatch.setattr(m,'credentials',lambda:('synthetic_app','synthetic_token'))
    class Response:
        status_code=403
        def json(self):
            raise ValueError('not JSON')
    monkeypatch.setattr(m.requests,'get',lambda *a,**k:Response())
    with pytest.raises(m.FyersUnavailable,match='non-API response'):
        m.fyers_history('NSE:NIFTY500-INDEX',pd.Timestamp('2021-01-01'),pd.Timestamp('2021-01-31'))


def test_fyers_explicit_no_data_is_a_valid_prelisting_gap(monkeypatch):
    monkeypatch.setattr(m,'credentials',lambda:('synthetic_app','synthetic_token'))
    class Response:
        status_code=200
        def json(self):
            return {'s':'no_data','message':'','candles':[]}
    monkeypatch.setattr(m.requests,'get',lambda *a,**k:Response())
    frame=m.fyers_history('NSE:MIDSELIETF-EQ',pd.Timestamp('2019-11-28'),pd.Timestamp('2020-11-26'))
    assert frame.empty
    assert list(frame.columns)==['open','high','low','close','volume']
