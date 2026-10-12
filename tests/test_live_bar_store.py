import pandas as pd
import pytest

from nifty_strategy.live_bar_store import LiveBarStore
from nifty_strategy.live_signals import SessionCalendar


def store(tmp_path):
    return LiveBarStore(tmp_path/'bars.sqlite3',['TEST'],SessionCalendar(['2026-10-09'],source='synthetic'))


def tick(at,price,volume,last_quantity=10):
    t=pd.Timestamp('2026-10-09T'+at+'+05:30')
    return dict(received_unix_ns=t.value+100_000_000,last_update_time=int(t.timestamp()),
        last_trade_time=int(t.timestamp()),last_trade_price=price,volume=volume,last_trade_quantity=last_quantity)


def window(s,verified=True):
    return s.frame('TEST',start='2026-10-09T09:15:00+05:30',end='2026-10-09T09:19:00+05:30',verified_only=verified)


def test_tick_candles_are_local_provisional_and_never_promoted_without_history(tmp_path):
    s=store(tmp_path)
    s.tick('TEST',tick('09:15:01',100,10))
    s.tick('TEST',tick('09:15:30',102,20))
    s.tick('TEST',tick('09:15:50',99,30))
    assert s.flush(now='2026-10-09T09:15:59+05:30')==0
    assert s.flush(now='2026-10-09T09:16:00+05:30')==1
    assert window(s).empty
    observed=window(s,False)
    assert observed.iloc[0].to_dict()==dict(open=100,high=102,low=99,close=99,volume=20)
    official=observed.copy();official.loc[:,'volume']=30;official.loc[:,'high']=103
    assert s.reconcile('TEST',official,available_at='2026-10-09T09:16:05+05:30')==dict(confirmed=0,repaired=1,backfilled=0)
    assert window(s).iloc[0].high==103
    s.close()
    s=store(tmp_path)
    assert window(s).iloc[0].volume==30
    s.close()


def test_gaps_are_not_flat_filled_and_disconnect_resets_volume_baseline(tmp_path):
    s=store(tmp_path)
    s.tick('TEST',tick('09:15:01',100,10))
    s.disconnected()
    s.tick('TEST',tick('09:17:01',102,1000))
    s.flush(now='2026-10-09T09:18:00+05:30')
    f=window(s,False)
    assert len(f)==2 and f.iloc[-1].volume==0
    assert pd.Timestamp('2026-10-09T09:16:00+05:30') not in f.index
    assert s.status()['generation']==1
    s.close()


def test_repeated_quotes_do_not_inflate_trade_volume_and_bad_source_ticks_reject(tmp_path):
    s=store(tmp_path)
    s.tick('TEST',tick('09:15:01',100,10))
    s.tick('TEST',tick('09:15:02',100,10))
    with pytest.raises(ValueError,match='Out-of-order'):s.tick('TEST',tick('09:15:01',100,10))
    with pytest.raises(ValueError,match='backwards'):s.tick('TEST',tick('09:15:03',100,9))
    s.flush(now='2026-10-09T09:16:00+05:30')
    assert window(s,False).iloc[0].volume==0
    s.close()


def test_future_history_and_conflicting_verified_revisions_rollback(tmp_path):
    s=store(tmp_path)
    idx=pd.DatetimeIndex(['2026-10-09T09:15:00+05:30'],name='timestamp')
    f=pd.DataFrame(dict(open=100,high=102,low=99,close=101,volume=100),index=idx)
    with pytest.raises(ValueError,match='Unfinished'):s.reconcile('TEST',f,available_at='2026-10-09T09:15:59+05:30')
    assert s.reconcile('TEST',f,available_at='2026-10-09T09:16:01+05:30')['backfilled']==1
    f.loc[:,'high']=103
    with pytest.raises(ValueError,match='revised'):s.reconcile('TEST',f,available_at='2026-10-09T09:17:00+05:30')
    assert window(s).iloc[0].high==102
    s.close()
