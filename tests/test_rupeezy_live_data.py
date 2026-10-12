import json
from pathlib import Path

import pandas as pd

from scripts.rupeezy_live_data import prepare_calendar,select_instruments,failure_status,session_coverage
from nifty_strategy.rupeezy_readonly import BrokerCheckError
from nifty_strategy.live_signals import SessionCalendar
from scripts import rupeezy_live_data as module


def test_failure_status_exposes_only_known_safe_codes():
    assert failure_status(BrokerCheckError('disk_reserve_reached'))['reason']=='disk_reserve_reached'
    assert failure_status(BrokerCheckError('secret bearer token'))['reason']=='BrokerCheckError'
    assert failure_status(ValueError('private account data'))['reason']=='ValueError'


def test_history_coverage_reports_missing_minutes_without_inventing_bars():
    calendar=SessionCalendar(['2026-10-09'],source='test')
    expected=pd.date_range('2026-10-09T09:15:00+05:30',periods=375,freq='min')
    frame=pd.DataFrame(index=expected[15:])
    result=session_coverage(frame,'2026-10-09','2026-10-10T01:30:00+05:30',calendar)
    assert result['expected_minutes']==375 and result['observed_minutes']==360
    assert result['missing_minutes']==15 and not result['complete']
    assert result['missing_timestamps'][0]==expected[0].isoformat()
    current=session_coverage(pd.DataFrame(index=expected[:2]),'2026-10-09','2026-10-09T09:17:30+05:30',calendar)
    assert current['expected_minutes']==2 and current['complete']


def test_history_requests_are_bounded_and_boundary_candles_not_duplicated(monkeypatch):
    calls=[]
    class Client:
        def request(self,method,path,params):
            assert method=='GET' and path=='/data/history'
            calls.append(params)
            return params
    def parse(body,start,end,category):
        index=pd.date_range(pd.Timestamp(start,unit='s',tz='UTC'),pd.Timestamp(end,unit='s',tz='UTC'),freq='min')
        return pd.DataFrame(dict(close=100),index=index)
    monkeypatch.setattr(module,'history_frame',parse)
    start=int(pd.Timestamp('2026-10-09T09:15:00+05:30').timestamp())
    frame=module.bounded_history(Client(),'NSE_EQ-1',start,start+375*60)
    assert len(calls)==4 and len(frame)==375 and not frame.index.has_duplicates
    assert all(c['to']-c['from']<=120*60 for c in calls)


def test_explicit_no_data_remains_empty_for_coverage_reporting():
    class Client:
        def request(self,*args,**kwargs):return {'s':'no_data'}
    frame=module.bounded_history(Client(),'NSE_EQ-1',0,60)
    assert frame.empty and str(frame.index.tz)=='Asia/Kolkata'


def test_cited_calendar_holidays_and_budget_sessions():
    source=json.loads((Path(__file__).resolve().parents[1]/'config/nse-ordinary-sessions-2025-2026.json').read_text())
    data=prepare_calendar(source)
    calendar=SessionCalendar(data['sessions'],source=data['source'])
    assert not calendar.is_open('2026-01-15T10:00:00+05:30')
    assert calendar.is_open('2026-02-01T10:00:00+05:30')
    assert not calendar.is_open('2026-11-08T10:00:00+05:30')
    assert not calendar.is_open('2027-01-04T10:00:00+05:30')
    assert calendar.next_execution('2026-10-09T15:30:00+05:30')==pd.Timestamp('2026-10-12T09:15:00+05:30')


def test_unmapped_or_wrong_isin_symbols_remain_visible_in_mapping_report():
    master=pd.DataFrame([
        dict(symbol='A',exchange='NSE_EQ',series='EQ',isin_code='ISIN_A'),
        dict(symbol='B',exchange='NSE_EQ',series='BE',isin_code='ISIN_B'),
        dict(symbol='ETF',exchange='NSE_EQ',series='EQ',isin_code='ISIN_ETF')])
    universe=pd.DataFrame([dict(symbol='A',isin='WRONG'),dict(symbol='B',isin='ISIN_B'),dict(symbol='MISSING',isin='ISIN_C')])
    chosen,missing=select_instruments(master,universe,['ETF'])
    assert chosen.symbol.tolist()==['ETF']
    assert {r['symbol'] for r in missing}=={'A','B','MISSING'}


def test_etf_name_collision_does_not_select_an_index():
    master=pd.DataFrame([
        dict(symbol='MNC',exchange='NSE_EQ',series='EQ',instrument_name='EQUITIES',isin_code='ETF_ISIN',token='1'),
        dict(symbol='MNC',exchange='NSE_EQ',series='EQ',instrument_name='INDEX',isin_code=None,token='2')])
    selected,missing=select_instruments(master,pd.DataFrame(columns=['symbol','isin']),['MNC'])
    assert selected.token.tolist()==['1'] and missing==[]
