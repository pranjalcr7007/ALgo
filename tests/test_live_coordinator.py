from copy import deepcopy
import json
from pathlib import Path

import pandas as pd
import pytest

from nifty_strategy.live_coordinator import LiveStrategyCoordinator
from nifty_strategy.live_execution import LiveOrderJournal
from nifty_strategy.live_signals import SessionCalendar,LiveSignalEngine,decision
from nifty_strategy.live_pretrade import check_request
from tests.test_live_execution import ACCOUNT,CONFIG,SPEC,TIME,context,filled_position

ROOT=Path(__file__).resolve().parents[1]


class Engine:
    calendar=SessionCalendar(['2026-10-08','2026-10-09'],source='synthetic test only')
    def swing(self,symbol,frame,asof):
        return decision('swing',symbol,'BUY','test_signal',TIME,self.calendar,signal_close=100,
            median_volume=100000,support=dict(lower=95,upper=96,atr=1))
    def swing_exit(self,position,frame,asof):return None
    def etfs(self,frames,asof,positions,availability):
        return [decision('etf','ETF','BUY','test_rotation',TIME,self.calendar,signal_close=100,median_volume=100000)]


def coordinator(tmp_path):
    book=LiveOrderJournal(tmp_path/'live.sqlite3',ACCOUNT,CONFIG)
    return LiveStrategyCoordinator(book,Engine(),['TEST'])


def test_whole_universe_and_signal_conflict_replay_are_fail_closed(tmp_path):
    c=coordinator(tmp_path)
    with pytest.raises(ValueError,match='Whole frozen stock'):
        c.scan({}, {},asof=TIME,availability={})
    assert c.signals()==[]
    result=c.scan({'TEST':None},{},asof=TIME,availability={})
    assert [s['strategy'] for s in result]==['etf','swing']
    c.scan({'TEST':None},{},asof=TIME,availability={})
    assert len(c.signals())==2
    with pytest.raises(ValueError,match='Conflicting'):
        c.queue({**result[0],'signal_close':999})
    c.journal.close()


def test_exit_priority_and_expired_entries_do_not_wait_for_later_prices(tmp_path):
    c=coordinator(tmp_path)
    c.scan({'TEST':None},{},asof=TIME,availability={})
    exit_signal=decision('swing','TEST','SELL','max_holding',TIME,c.engine.calendar,position_id='owned')
    c.queue(exit_signal)
    assert c.next_signal(now=TIME)['side']=='SELL'
    assert c.next_signal(now='2026-10-08T10:16:00+05:30')['side']=='SELL'
    assert sum(r['state']=='EXPIRED_NO_POSTPONED_ENTRY' for r in c.signals())==2
    c.journal.close()


def test_real_finance_not_paper_capital_sizes_immutable_strategy_packet(tmp_path):
    c=coordinator(tmp_path)
    signal=c.engine.swing('TEST',None,TIME)
    c.queue(signal)
    ctx={**context(),'unit_margin':25}
    result=c.prepare_next({'TEST':SPEC},ctx,now=TIME)
    action=result['action']
    assert result['broker_mutations_sent']==0
    assert action['payload']['quantity']==1000  # The signal median-volume cap binds.
    assert action['metadata']['support']==signal['support'] and action['metadata']['signal']==signal
    assert check_request(action,c.journal,{**ctx,'required_margin':25000},calendar=c.engine.calendar,now=TIME)['safe_to_dispatch']
    assert c.journal.rows('live_fills')==[]
    c.journal.close()
    book=LiveOrderJournal(tmp_path/'live.sqlite3',ACCOUNT,CONFIG)
    restarted=LiveStrategyCoordinator(book,Engine(),['TEST'])
    assert restarted.next_signal(now=TIME) is None
    assert len(book.rows('live_actions'))==1
    book.close()


def test_prepared_strategy_packet_rechecks_expiry_and_exit_priority_at_dispatch(tmp_path):
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('TEST',None,TIME))
    ctx={**context(),'unit_margin':25}
    action=c.prepare_next({'TEST':SPEC},ctx,now=TIME)['action']
    c.queue(decision('etf','ETF','SELL','daily_momentum_sma40',TIME,c.engine.calendar,position_id='owned-etf'))
    with pytest.raises(ValueError,match='Queued strategy exits'):
        check_request(action,c.journal,ctx,calendar=c.engine.calendar,now=TIME)
    late='2026-10-08T10:15:31+05:30'
    ctx={**ctx,'as_of':late,'account_as_of':late}
    with pytest.raises(ValueError,match='entry signal expired'):
        check_request(action,c.journal,ctx,calendar=c.engine.calendar,now=late)
    c.journal.close()


def test_cash_or_debt_is_never_inferred_from_available_funds(tmp_path):
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('TEST',None,TIME))
    ctx={**context(),'unit_margin':25,'finance':None}
    with pytest.raises(ValueError,match='not NAV'):
        c.prepare_next({'TEST':SPEC},ctx,now=TIME)
    assert c.journal.rows('live_actions')==[]
    c.journal.close()


def test_partial_fill_requires_protection_before_another_strategy_entry(tmp_path):
    book,entry=filled_position(tmp_path)
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    c.queue(c.engine.swing('OTHER',None,TIME))
    ctx={**context(),'unit_margin':25}
    ctx['quotes']['OTHER']=ctx['quotes']['TEST']
    result=c.prepare_next({'OTHER':SPEC},ctx,now=TIME)
    assert result['status']=='ownership_or_protection_reconciliation_required'
    assert c.safety_plan()[0]['operation']=='protect_exact_filled_quantity'
    assert len(book.rows('live_actions'))==1
    book.close()


def test_existing_native_protection_is_not_bypassed_for_strategy_exit(tmp_path):
    book,entry=filled_position(tmp_path)
    position=book.get('live_positions','entry')
    with book.db:
        book.put('live_positions','entry',{**position,'protection_id':'OWNED_GTT'})
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    c.queue(decision('swing','TEST','SELL','support_break',TIME,c.engine.calendar,position_id='entry'))
    result=c.prepare_next({'TEST':SPEC},context(),now=TIME)
    assert result['status']=='owned_protection_cancel_and_reconcile_before_exit'
    book.close()


def test_stale_quote_and_closed_market_cannot_prepare_strategy_requests(tmp_path):
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('TEST',None,TIME))
    with pytest.raises(ValueError,match='exchange session'):
        c.prepare_next({'TEST':SPEC},context(),now='2026-10-08T16:00:00+05:30')
    ctx=deepcopy(context())
    ctx['quotes']['TEST']['as_of']='2026-10-08T10:14:57+05:30'
    with pytest.raises(ValueError,match='Fresh quote'):
        c.prepare_next({'TEST':SPEC},ctx,now=TIME)
    c.journal.close()


def test_real_etf_engine_does_not_apply_yesterdays_exit_to_todays_entry():
    days=pd.bdate_range('2025-06-02',periods=300)
    day=days[280]
    while day.weekday()!=2:day+=pd.Timedelta(days=1)
    when=day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30)
    close=pd.Series(100.,index=days)
    close.loc[days[275]:]=70
    frame=pd.DataFrame(dict(date=days,open=close.values,high=close.values+.1,low=close.values-.1,
        close=close.values,volume=100000))
    engine=LiveSignalEngine(CONFIG,ROOT/CONFIG['signal_config'],SessionCalendar(days,source='synthetic test'),etf_universe=['ETF'])
    position=dict(id='owned',symbol='ETF',strategy='etf',average_price='100',peak='100',
        entry_at=(when+pd.Timedelta(hours=18)).isoformat())
    signals=engine.etfs({'ETF':frame},when+pd.Timedelta(hours=19),[position],availability={'ETF':when})
    assert signals==[] and 'next_monthly_peak' not in position
