import pandas as pd
import pytest

from nifty_strategy.live_market_data import LiveMarketCache,validate_fresh_manifest
from nifty_strategy import live_market_data as market_data
from nifty_strategy.live_signals import SessionCalendar
from nifty_strategy.rupeezy_readonly import BrokerCheckError

NOW=pd.Timestamp('2026-10-09T09:17:05+05:30')
DAYS=pd.bdate_range(end='2026-10-09',periods=300)


def sources():
    index=pd.date_range('2026-10-08T09:15:00+05:30',periods=375,freq='min').append(
        pd.date_range('2026-10-09T09:15:00+05:30',periods=3,freq='min'))
    minutes=pd.DataFrame(dict(open=100.,high=101.,low=99.,close=100.,volume=1000.),index=index.rename('timestamp'))
    daily=pd.DataFrame(dict(date=DAYS,open=100.,high=101.,low=99.,close=100.,volume=1000.))
    return minutes,daily


def cache(tmp_path,verified=True,reserve=0):
    return LiveMarketCache(tmp_path/'cache',SessionCalendar(DAYS,source='synthetic test only'),
        ['TEST'],['ETF'],calendar_verified=verified,reserve_bytes=reserve)


def ingest(c,minutes=None,daily=None):
    stock,etf=sources()
    c.ingest('stocks','TEST',stock if minutes is None else minutes,available_at=NOW,now=NOW,source='canonical_seed')
    c.ingest('etfs','ETF',etf if daily is None else daily,available_at=NOW,now=NOW,source='canonical_seed')


def test_only_completed_bars_are_published_with_hash_and_private_permissions(tmp_path):
    c=cache(tmp_path)
    ingest(c)
    result=c.publish(asof=NOW)
    assert result['qa_status']=='passed' and result['broker_mutations_sent']==0
    stock=pd.read_parquet(result['stocks']['TEST']['path'])
    assert stock.index[-1]==NOW.floor('min')-pd.Timedelta(minutes=1)
    assert pd.read_csv(result['etfs']['ETF']['path']).date.iloc[-1]=='2026-10-08'
    assert (c.root/'manifest.local.json').stat().st_mode&0o077==0
    assert cache(tmp_path).catalog==c.catalog
    assert result['corporate_actions_independently_certified'] is False


@pytest.mark.parametrize('kind',['minute_gap','prior_session_gap','daily_gap','missing_symbol','unreviewed_calendar'])
def test_incomplete_or_unverified_sources_never_pass_whole_universe_qa(tmp_path,kind):
    c=cache(tmp_path,verified=kind!='unreviewed_calendar')
    minutes,daily=sources()
    if kind=='minute_gap':minutes=minutes.drop(minutes.index[-2])
    if kind=='prior_session_gap':minutes=minutes.drop(minutes.index[100])
    if kind=='daily_gap':daily=daily.drop(daily.index[-20])
    if kind!='missing_symbol':ingest(c,minutes,daily)
    manifest=c.publish(asof=NOW)
    assert manifest['qa_status']=='blocked' and manifest['issues']
    with pytest.raises(ValueError,match='QA is blocked'):
        validate_fresh_manifest(manifest,now=NOW)


def test_opening_bell_does_not_allow_a_stale_previous_session(tmp_path):
    c=cache(tmp_path)
    minutes,daily=sources()
    minutes=minutes.loc[minutes.index.hour!=15]
    ingest(c,minutes,daily)
    manifest=c.publish(asof='2026-10-09T09:15:00+05:30')
    # Later source publication is itself disqualifying.
    assert manifest['qa_status']=='blocked'
    for items in c.catalog.values():
        if isinstance(items,dict):
            for item in items.values():item['available_at']='2026-10-09T09:14:00+05:30'
    from nifty_strategy.live_market_data import atomic_json
    atomic_json(c.root/'catalog.local.json',c.catalog)
    manifest=c.publish(asof='2026-10-09T09:15:00+05:30')
    assert any(i['reason']=='current_completed_minutes_missing' for i in manifest['issues'])


def test_source_revisions_and_nonoverlapping_merge_require_explicit_repair(tmp_path):
    c=cache(tmp_path)
    ingest(c)
    minutes,_=sources()
    altered=minutes.copy()
    altered.loc[altered.index[0],'volume']+=1
    with pytest.raises(ValueError,match='overlap mismatch'):
        c.ingest('stocks','TEST',altered,available_at=NOW,now=NOW,source='rupeezy_history')
    with pytest.raises(ValueError,match='overlapping'):
        c.ingest('stocks','TEST',minutes.iloc[-1:],available_at=NOW+pd.Timedelta(minutes=1),
            now=NOW+pd.Timedelta(minutes=1),source='rupeezy_history')
    c.ingest('stocks','TEST',minutes,available_at=NOW,now=NOW,source='rupeezy_history')
    assert c.catalog['stocks']['TEST']['sources']==['canonical_seed','rupeezy_history']


def test_future_bars_fractional_volume_corruption_and_disk_guard_fail_closed(tmp_path):
    c=cache(tmp_path)
    minutes,_=sources()
    with pytest.raises(ValueError,match='future bars'):
        c.ingest('stocks','TEST',minutes,available_at=NOW-pd.Timedelta(minutes=1),
            now=NOW-pd.Timedelta(minutes=1),source='canonical_seed')
    minutes.iloc[0,minutes.columns.get_loc('volume')]=.5
    with pytest.raises(ValueError,match='Whole share-volume'):
        c.ingest('stocks','TEST',minutes,available_at=NOW,now=NOW,source='canonical_seed')
    c=cache(tmp_path,reserve=10**30)
    with pytest.raises(BrokerCheckError,match='disk_reserve'):
        ingest(c)
    assert not c.catalog['stocks']
    c=cache(tmp_path)
    ingest(c)
    path=c.root/'stocks/TEST.parquet'
    path.write_bytes(b'corrupt')
    assert c.publish(asof=NOW)['qa_status']=='blocked'


def test_calendar_universe_binding_and_freshness_cannot_be_relaxed(tmp_path):
    c=cache(tmp_path)
    ingest(c)
    manifest=c.publish(asof=NOW)
    for when in [NOW-pd.Timedelta(seconds=1),NOW+pd.Timedelta(seconds=31)]:
        with pytest.raises(ValueError,match='stale or future'):
            validate_fresh_manifest(manifest,now=when)
    with pytest.raises(ValueError,match='cannot be relaxed'):
        validate_fresh_manifest(manifest,now=NOW,max_age_seconds=999)
    with pytest.raises(ValueError,match='explicit migration'):
        cache(tmp_path,verified=False)
    catalog=c.root/'catalog.local.json'
    catalog.unlink()
    catalog.symlink_to(tmp_path/'outside')
    with pytest.raises(ValueError,match='symlink'):
        cache(tmp_path)


def test_projected_write_checks_preserve_the_five_gib_reserve(tmp_path,monkeypatch):
    c=cache(tmp_path,reserve=5*1024**3)
    stock,_=sources()
    requested=[]
    def space(root,reserve):
        requested.append(reserve)
        if reserve>5*1024**3:
            raise BrokerCheckError('disk_reserve_reached')
    monkeypatch.setattr(market_data,'ensure_space',space)
    with pytest.raises(BrokerCheckError,match='disk_reserve'):
        c.ingest('stocks','TEST',stock,available_at=NOW,now=NOW,source='canonical_seed')
    assert requested[0]==5*1024**3
    assert requested[1]>requested[0]
    assert not c.catalog['stocks'] and not list(c.root.glob('stocks/*'))


def test_space_consumed_during_temp_write_does_not_replace_verified_source(tmp_path,monkeypatch):
    c=cache(tmp_path)
    ingest(c)
    path=c.root/'stocks/TEST.parquet'
    original=path.read_bytes()
    stock,_=sources()
    calls=[]
    def space(root,reserve):
        calls.append(reserve)
        if len(calls)==3:raise BrokerCheckError('disk_reserve_reached')
    monkeypatch.setattr(market_data,'ensure_space',space)
    with pytest.raises(BrokerCheckError,match='disk_reserve'):
        c.ingest('stocks','TEST',stock,available_at=NOW,now=NOW,source='rupeezy_history')
    assert path.read_bytes()==original and not list(path.parent.glob('.bars-*'))
