import pandas as pd
import pytest

from nifty_strategy.live_bar_store import LiveBarStore
from nifty_strategy.live_market_data import LiveMarketCache
from nifty_strategy.live_data_pipeline import VerifiedBarPublisher
from nifty_strategy.live_signals import SessionCalendar
from scripts.rupeezy_strategy import read_inputs


def setup(tmp_path):
    calendar=SessionCalendar(['2026-10-08','2026-10-09'],source='synthetic')
    store=LiveBarStore(tmp_path/'bars.sqlite3',['STOCK','ETF'],calendar)
    cache=LiveMarketCache(tmp_path/'cache',calendar,['STOCK'],['ETF'],calendar_verified=True,reserve_bytes=0)
    index=pd.date_range('2026-10-08 09:15',periods=375,freq='min',tz='Asia/Kolkata',name='timestamp')
    frame=pd.DataFrame(dict(open=100.,high=102.,low=99.,close=101.,volume=100),index=index)
    return store,cache,frame


def test_verified_store_to_strategy_input_end_to_end(tmp_path):
    store,cache,frame=setup(tmp_path)
    for symbol in ['STOCK','ETF']:
        store.reconcile(symbol,frame,available_at='2026-10-08T15:31:00+05:30')
    now='2026-10-09T09:15:00+05:30'
    result=VerifiedBarPublisher(store,cache).promote(['STOCK','ETF'],start=frame.index[0],
        end='2026-10-09T00:00:00+05:30',now=now)
    assert result['status']=='passed'
    manifest=cache.publish(asof=now)
    frames,availability,when=read_inputs(manifest,now=now)
    assert len(frames['stocks']['STOCK'])==375
    assert frames['etfs']['ETF'].iloc[0].volume==37500
    store.close()


def test_missing_etf_minutes_cannot_become_daily_data(tmp_path):
    store,cache,frame=setup(tmp_path)
    store.reconcile('ETF',frame.iloc[:-1],available_at='2026-10-08T15:31:00+05:30')
    result=VerifiedBarPublisher(store,cache).promote(['ETF'],start=frame.index[0],
        end='2026-10-09T00:00:00+05:30',now='2026-10-09T09:15:00+05:30')
    assert result['status']=='blocked' and not cache.catalog['etfs']
    assert result['symbols']['ETF']['incomplete_etf_sessions']==['2026-10-08']
    store.close()


def test_history_not_yet_available_and_unknown_symbols_are_rejected(tmp_path):
    store,cache,frame=setup(tmp_path)
    store.reconcile('STOCK',frame,available_at='2026-10-09T10:00:00+05:30')
    publisher=VerifiedBarPublisher(store,cache)
    args=dict(start=frame.index[0],end='2026-10-09T00:00:00+05:30',now='2026-10-09T09:15:00+05:30')
    result=publisher.promote(['STOCK'],**args)
    assert result['symbols']['STOCK']['status']=='no_available_verified_bars'
    assert not cache.catalog['stocks']
    with pytest.raises(ValueError):publisher.promote(['OTHER'],**args)
    store.close()


def test_separate_publishers_reload_catalog_without_losing_other_symbols(tmp_path):
    store,cache,frame=setup(tmp_path)
    other=LiveMarketCache(cache.root,cache.calendar,['STOCK'],['ETF'],calendar_verified=True,reserve_bytes=0)
    cache.ingest('stocks','STOCK',frame,available_at='2026-10-08T15:31:00+05:30',
        source='rupeezy_history',now='2026-10-08T15:31:00+05:30')
    daily=pd.DataFrame([dict(date='2026-10-08',open=100,high=102,low=99,close=101,volume=37500)])
    other.ingest('etfs','ETF',daily,available_at='2026-10-08T15:31:00+05:30',
        source='rupeezy_history',now='2026-10-08T15:31:00+05:30')
    assert cache.publish(asof='2026-10-09T09:15:00+05:30')['qa_status']=='passed'
    assert set(cache.catalog['stocks'])=={'STOCK'} and set(cache.catalog['etfs'])=={'ETF'}
    store.close()
