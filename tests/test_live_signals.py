from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from nifty_strategy.live_signals import LiveSignalEngine, SessionCalendar
from nifty_strategy.strategy import signals

ROOT = Path(__file__).resolve().parents[1]


def minutes(days=8):
    dates = pd.bdate_range('2026-09-01',periods=days)
    index = pd.DatetimeIndex([t for d in dates for t in pd.date_range(f'{d.date()} 09:15',periods=375,freq='min',tz='Asia/Kolkata')])
    close = 100+np.arange(len(index))*.001+np.sin(np.arange(len(index))*.04)
    return pd.DataFrame(dict(open=close,high=close+.2,low=close-.2,close=close,volume=500000.),index=index.rename('timestamp'))


def engine(days=8,etf_universe=None):
    cfg = json.loads((ROOT/'config/rupeezy-production.json').read_text())
    calendar = SessionCalendar(pd.bdate_range('2026-09-01',periods=days+2),source='synthetic test sessions, not NSE certification')
    return LiveSignalEngine(cfg,ROOT/cfg['signal_config'],calendar,etf_universe=etf_universe)


def test_future_minutes_do_not_change_swing_signal_or_diagnostics():
    data = minutes()
    cutoff = pd.Timestamp('2026-09-07 12:15',tz='Asia/Kolkata')
    first, second = engine(),engine()
    result = first.swing('TEST',data,cutoff)
    changed = data.copy()
    changed.loc[changed.index>=cutoff,['open','high','low','close']] *= 3
    assert second.swing('TEST',changed,cutoff) == result
    assert first.last_checks == second.last_checks
    partial = first.completed_minutes(data,cutoff)
    expected = signals(partial,replace(first.config,fundamental_screen='none'),asof=cutoff).iloc[-1]
    assert first.last_checks['TEST']['technical_buy'] == bool(expected.buy)
    assert first.last_checks['TEST']['fundamental_status'] == 'skipped_missing'


def test_completed_hour_support_break_uses_entry_frozen_boundary():
    data = minutes(1)
    e = engine(1)
    position = dict(id='p',symbol='TEST',entry_at='2026-09-01T09:15:00+05:30',support=dict(lower=105,atr=2))
    assert e.swing_exit(position,data,'2026-09-01T10:14:59+05:30') is None
    result = e.swing_exit(position,data,'2026-09-01T10:15:00+05:30')
    assert result['reason']=='support_break'
    assert result['available_at']=='2026-09-01T10:15:00+05:30'


def test_holidays_move_weekly_review_to_first_supplied_session():
    from nifty_strategy.shared_etf import review_dates
    sessions = pd.DatetimeIndex(['2026-09-01','2026-09-02','2026-09-04','2026-09-08','2026-09-09'])
    assert list(review_dates(sessions,'weekly')) == [pd.Timestamp('2026-09-01'),pd.Timestamp('2026-09-08')]


def test_etf_daily_signal_requires_publication_and_next_session_execution():
    days = pd.bdate_range('2025-06-02',periods=300)
    # Use a Monday signal and a known next session, with more than 262 observations.
    day = next(d for d in days[270:-1] if d.weekday()==0)
    cfg = json.loads((ROOT/'config/rupeezy-production.json').read_text())
    e = LiveSignalEngine(cfg,ROOT/cfg['signal_config'],SessionCalendar(days,source='test only'),etf_universe=['NIFTYBEES'])
    close = 100+np.arange(len(days))*.1
    frame = pd.DataFrame(dict(date=days,open=close,high=close+.1,low=close-.1,close=close,volume=100000))
    when = day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30)
    with pytest.raises(ValueError,match='publication'):
        e.etfs({'NIFTYBEES':frame},when,[])
    result = e.etfs({'NIFTYBEES':frame},when,[],availability={'NIFTYBEES':when})
    assert len(result)==1 and result[0]['side']=='BUY'
    assert pd.Timestamp(result[0]['executable_at']) == days[days.get_loc(day)+1].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=9,minutes=15)
    with pytest.raises(ValueError,match='before'):
        e.etfs({'NIFTYBEES':frame},when,[],availability={'NIFTYBEES':when-pd.Timedelta(seconds=1)})


def test_etf_competitors_are_not_silently_dropped():
    e = engine(etf_universe=['NIFTYBEES','BANKBEES'])
    with pytest.raises(ValueError,match='whole frozen universe'):
        e.etfs({},'2026-09-07T15:30:00+05:30',[],availability={})
