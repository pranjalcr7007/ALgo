from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from nifty_strategy.live_coordinator import LiveStrategyCoordinator
from nifty_strategy.live_execution import LiveOrderJournal
from nifty_strategy.live_market_data import LiveMarketCache,validate_fresh_manifest
from nifty_strategy.live_service import SupervisedStrategyService
from nifty_strategy.live_signals import LiveSignalEngine,SessionCalendar
from scripts.rupeezy_strategy import read_inputs
from tests.test_live_coordinator import Engine
from tests.test_live_execution import ACCOUNT,CONFIG,TIME,filled_position
from tests.test_live_market_data import NOW,DAYS,sources
from tests.test_live_service import ReadOnlyClient

ROOT=Path(__file__).resolve().parents[1]


class PartialEngine(Engine):
    etf_data_omissions=[]
    def swing(self,symbol,frame,asof):
        if symbol=='BROKEN':raise ValueError('Invalid observed bars')
        return super().swing(symbol,frame,asof)
    def etfs(self,frames,asof,positions,availability,allow_partial=False):return []


def test_partial_publication_and_reader_keep_gaps_and_omit_only_bad_sources(tmp_path):
    cache=LiveMarketCache(tmp_path/'cache',SessionCalendar(DAYS,source='test'),['TEST','MISSING'],['ETF'],
        calendar_verified=True,reserve_bytes=0)
    minutes,daily=sources()
    missing=minutes.index[100]
    cache.ingest('stocks','TEST',minutes.drop(missing),available_at=NOW,now=NOW,source='rupeezy_history')
    cache.ingest('etfs','ETF',daily,available_at=NOW,now=NOW,source='rupeezy_history')
    assert cache.publish(asof=NOW)['qa_status']=='blocked'
    manifest=cache.publish(asof=NOW,data_policy='available')
    validate_fresh_manifest(manifest,now=NOW)
    inputs,_,_=read_inputs(manifest,now=NOW,allow_partial=True)
    assert set(inputs['stocks'])=={'TEST'} and missing not in inputs['stocks']['TEST'].index
    assert manifest['issues']==[] and manifest['skipped_sources'][0]['symbol']=='MISSING'
    with pytest.raises(ValueError,match='stale'):
        validate_fresh_manifest(manifest,now=NOW+pd.Timedelta(seconds=31))
    # A source changing between publication and consumption is isolated too.
    Path(manifest['etfs']['ETF']['path']).write_bytes(b'changed')
    inputs,availability,_=read_inputs(manifest,now=NOW,allow_partial=True)
    assert set(inputs['stocks'])=={'TEST'} and inputs['etfs']=={} and availability=={}
    assert manifest['skipped_sources'][-1]['symbol']=='ETF'


def test_all_absent_sources_and_future_sources_still_block_publication(tmp_path):
    cache=LiveMarketCache(tmp_path/'cache',SessionCalendar(DAYS,source='test'),['TEST'],['ETF'],
        calendar_verified=True,reserve_bytes=0)
    manifest=cache.publish(asof=NOW,data_policy='available')
    assert manifest['qa_status']=='blocked'
    with pytest.raises(ValueError):validate_fresh_manifest(manifest,now=NOW)
    minutes,_=sources()
    cache.ingest('stocks','TEST',minutes,available_at=NOW,now=NOW,source='rupeezy_history')
    early=cache.publish(asof=NOW-pd.Timedelta(seconds=5),data_policy='available')
    assert early['qa_status']=='blocked' and early['stocks']=={}


def test_live_service_can_allow_a_usable_candidate_with_incomplete_universe(tmp_path):
    journal=LiveOrderJournal(tmp_path/'live.sqlite3',ACCOUNT,CONFIG)
    coordinator=LiveStrategyCoordinator(journal,PartialEngine(),['TEST','MISSING','BROKEN'],allow_partial_data=True)
    calls=[]
    class Executor:
        def advance(self,**kwargs):
            calls.append(kwargs)
            return dict(status='fake_only',blocks_entries=False,broker_mutations_sent=0)
    market=lambda now:(dict(as_of=TIME,qa_status='passed',issues=[],data_policy='available'),
        dict(stocks={'TEST':None,'BROKEN':None},etfs={}),{},TIME)
    report=SupervisedStrategyService(coordinator,market,lambda now:{},executor=Executor()).cycle(ReadOnlyClient(),now=TIME)
    assert report['entry_permission'] and calls[-1]['allow_entries']
    assert [s['symbol'] for s in report['signals']]==['TEST']
    assert {s['symbol'] for s in report['skipped_calculations']}=={'MISSING','BROKEN'}
    assert report['data_status']=='current_available_sources_qa_passed'
    assert journal.rows('live_actions')==[]
    with pytest.raises(ValueError,match='outside'):
        coordinator.scan({'ALIEN':None},{},asof=TIME,availability={})
    journal.close()


def etf_fixture(universe):
    days=pd.bdate_range('2025-06-02',periods=300)
    day=next(d for d in days[270:-1] if d.weekday()==0)
    when=day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30)
    engine=LiveSignalEngine(CONFIG,ROOT/CONFIG['signal_config'],SessionCalendar(days,source='test'),etf_universe=universe)
    close=100+np.arange(len(days))*.1
    frame=pd.DataFrame(dict(date=days,open=close,high=close+.1,low=close-.1,close=close,volume=100000))
    return engine,frame,when


def test_etf_available_ranking_skips_gapped_competitor_and_does_not_sell_missing_holding():
    engine,frame,when=etf_fixture(['GOOD','GAPPED','MISSING'])
    held=dict(id='held',symbol='MISSING',strategy='etf',average_price='100',peak='100')
    broken=frame.drop(20)
    result=engine.etfs({'GOOD':frame,'GAPPED':broken},when,[held],
        availability={'GOOD':when,'GAPPED':when},allow_partial=True)
    assert [(s['symbol'],s['side']) for s in result]==[('GOOD','BUY')]
    assert {s['symbol'] for s in engine.etf_data_omissions}=={'GAPPED','MISSING'}
    assert 'next_monthly_peak' not in held


def test_sma_exit_still_runs_when_held_etf_cannot_be_ranked():
    engine,frame,when=etf_fixture(['HELD','MISSING'])
    # Gap inside the long ranking window; recent SMA history is complete.
    frame=frame.drop(20)
    current=pd.to_datetime(frame.date)<=when.tz_localize(None).normalize()
    tail=frame.loc[current].tail(2).index
    frame.loc[tail,['open','high','low','close']]=[70,70.1,69.9,70]
    position=dict(id='held',symbol='HELD',strategy='etf',average_price='100',peak='100')
    result=engine.etfs({'HELD':frame},when,[position],availability={'HELD':when},allow_partial=True)
    assert len(result)==1 and result[0]['side']=='SELL' and result[0]['reason']=='daily_momentum_sma40'


def test_max_holding_exit_is_queued_once_even_without_market_inputs(tmp_path):
    book,_=filled_position(tmp_path)
    days=pd.bdate_range('2026-09-01',end='2026-10-09')
    engine=LiveSignalEngine(CONFIG,ROOT/CONFIG['signal_config'],SessionCalendar(days,source='test'),etf_universe=['ETF'])
    position=book.get('live_positions','entry')
    position['entry_at']='2026-09-01T09:15:00+05:30'
    with book.db:book.put('live_positions','entry',position)
    coordinator=LiveStrategyCoordinator(book,engine,['TEST'],allow_partial_data=True)
    def no_market(now):raise ValueError('No usable market sources')
    service=SupervisedStrategyService(coordinator,no_market,lambda now:{})
    service.cycle(ReadOnlyClient(),now=TIME)
    service.cycle(ReadOnlyClient(),now=pd.Timestamp(TIME)+pd.Timedelta(seconds=5))
    events=coordinator.signals()
    assert len(events)==1 and events[0]['signal']['reason']=='max_holding'
    assert events[0]['signal']['side']=='SELL'
    book.close()


@pytest.mark.parametrize('review, closes, entry, expected', [
    ('monthly', [150., 150., 118.], 125., None),
    ('daily', [150., 150., 121.], 125., None),
    ('daily', [150., 150., 120.], 125., 'Trail'),       # 20% below the highest close since the purchase.
    ('daily', [140., 140., 118.], 139., 'SL'),        # 15% below the average purchase price.
])
def test_etf_stops_can_be_checked_at_every_close(review, closes, entry, expected):
    engine,frame,_=etf_fixture(['HELD'])
    engine=LiveSignalEngine(CONFIG,ROOT/CONFIG['signal_config'],engine.calendar,etf_universe=['HELD'],etf_stop_review=review)
    days=pd.DatetimeIndex(frame.date)
    at=next(i for i in range(275,299) if days[i].weekday()==3 and 8<days[i].day<25)  # Neither a review nor a month start.
    for offset,close in zip((2,1,0),closes):
        frame.loc[at-offset,['open','high','low','close']]=[close]*4
    close_time=lambda day:day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30)
    # The stored peak is still the purchase price: the two days before were never reviewed.
    held=dict(id='held',symbol='HELD',strategy='etf',average_price=str(entry),peak=str(entry),
        entry_at=(close_time(days[at-2])-pd.Timedelta(hours=5)).isoformat())
    when=close_time(days[at])
    result=engine.etfs({'HELD':frame},when,[held],availability={'HELD':when},allow_partial=True)
    assert [(s['side'],s['reason']) for s in result]==([('SELL',expected)] if expected else [])
    if expected:
        assert pd.Timestamp(result[0]['executable_at'])==days[at+1].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=9,minutes=15)
    assert held['next_monthly_peak']==(max(closes[:2]+[entry]) if review=='daily' else entry)


def test_the_paper_runner_checks_etf_stops_daily():
    from scripts import rupeezy_paper
    assert rupeezy_paper.ETF_STOP_REVIEW=='daily' and CONFIG['etf_percentage_stop_review']=='monthly'
