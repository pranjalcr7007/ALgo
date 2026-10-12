from dataclasses import replace
import numpy as np
import pandas as pd
import pytest

from nifty_strategy.live_feature_cache import SessionFeatureCache
from nifty_strategy.strategy import resample_closed, signals
from nifty_strategy.indicators import rma, ema
from nifty_strategy.fundamental_screen import apply_screen
from tests.test_live_signals import minutes, engine


def original_resample(frame, interval, asof):
    idx = frame.index
    opening = idx.normalize()+pd.Timedelta(hours=9, minutes=15)
    slot = ((idx-opening).total_seconds()//(interval*60)).astype(int)
    ends = opening+pd.to_timedelta((slot+1)*interval, unit='min')
    close = idx.normalize()+pd.Timedelta(hours=15, minutes=30)
    ends = ends.where(ends <= close, close)
    grouped = frame.groupby(ends)
    out = grouped.agg(dict(open='first', high='max', low='min', close='last', volume='sum'))
    expected = pd.Series(np.minimum(interval,375-slot*interval),index=ends).groupby(level=0).first()
    out = out.loc[grouped.size().eq(expected)]
    out = out.loc[out.index <= asof]
    out.index.name = 'timestamp'
    return out


@pytest.mark.parametrize('interval', [5,15,60,120,375])
def test_integer_resample_matches_original_with_gaps_and_partial_session(interval):
    data = minutes().drop(minutes().index[[3,500,2800]])
    now = data.index[-1]-pd.Timedelta(minutes=12)
    for unit in ['ns','us','ms']:
        frame = data.copy()
        frame.index = frame.index.as_unit(unit)
        pd.testing.assert_frame_equal(resample_closed(frame,interval,now),
            original_resample(frame,interval,now),check_index_type=False)


def test_cache_matches_recompute_through_new_bar_correction_and_future_changes():
    data = minutes()
    e = engine()
    cache = SessionFeatureCache(e.calendar)
    for asof in ['2026-09-07 14:15','2026-09-07 14:30','2026-09-08 10:15',
                 '2026-09-04 11:15']:
        now = pd.Timestamp(asof,tz='Asia/Kolkata')
        frame,bars = cache.prepare('TEST',data,now)
        plain = e.completed_minutes(data,now)
        pd.testing.assert_frame_equal(frame,plain)
        cfg = replace(e.config,fundamental_screen='none')
        pd.testing.assert_frame_equal(signals(frame,cfg,asof=now,resampler=bars),signals(plain,cfg,asof=now))
        for interval in [15,60,375]:
            pd.testing.assert_frame_equal(bars(interval,now),resample_closed(plain,interval,now))
    changed = data.copy()
    changed.iloc[0,changed.columns.get_loc('volume')] += 10
    now = pd.Timestamp('2026-09-07 14:30',tz='Asia/Kolkata')
    _,bars = cache.prepare('TEST',changed,now)
    pd.testing.assert_frame_equal(bars(60),resample_closed(e.completed_minutes(changed,now),60))
    changed.loc[changed.index >= now,['open','high','low','close']] *= 100
    _,future_bars = cache.prepare('TEST',changed,now)
    pd.testing.assert_frame_equal(bars(60),future_bars(60))
    changed.iloc[0,changed.columns.get_loc('volume')] = -1
    with pytest.raises(ValueError,match='nonnegative'):
        cache.prepare('TEST',changed,now)


def test_warm_engine_matches_cold_engine_and_latest_screen_matches_full():
    data = minutes()
    e = engine()
    for now in ['2026-09-07 14:15+05:30','2026-09-07 14:30+05:30','2026-09-08 10:15+05:30']:
        cold = engine()
        assert e.swing('TEST',data,now) == cold.swing('TEST',data,now)
        assert e.last_checks == cold.last_checks
    cfg = replace(e.config,fundamental_screen='none')
    rows = signals(data,cfg)
    pd.testing.assert_frame_equal(apply_screen(rows.tail(1),data,None,'quality_reversion'),
        apply_screen(rows,data,None,'quality_reversion').tail(1))


def test_smoothing_keeps_original_recurrence_and_nan_reset():
    s = pd.Series([float('nan'),1.,2.,3.,4.,5.,float('nan'),8.,9.,10.,11.])
    expected = pd.Series([np.nan,np.nan,np.nan,2.,8/3,31/9,np.nan,np.nan,np.nan,9.,29/3])
    pd.testing.assert_series_equal(rma(s,3),expected,check_exact=False,rtol=1e-15)
    a = pd.Series(np.arange(500,dtype=float)+np.sin(np.arange(500)))
    out = np.full(len(a),np.nan)
    out[19] = a.iloc[:20].mean()
    for i in range(20,len(a)):
        out[i] = out[i-1]+2/21*(a.iloc[i]-out[i-1])
    pd.testing.assert_series_equal(ema(a,20),pd.Series(out),check_exact=True)
