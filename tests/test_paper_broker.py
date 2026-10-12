from dataclasses import replace
import json
from pathlib import Path

import pandas as pd
import pytest

from nifty_strategy.execution import ExecutionLedger,Fill
from nifty_strategy.live_signals import LiveSignalEngine,SessionCalendar,decision
from nifty_strategy.paper_broker import QuotedPaperBroker
from nifty_strategy.runtime_safety import PaperSessionRiskGuard
from nifty_strategy.trading_runtime import BookQuote,TradingRuntime

ROOT=Path(__file__).resolve().parents[1]
TIME='2026-10-08T10:15:00+05:30'


def setup(tmp_path):
    cfg=json.loads((ROOT/'config/rupeezy-production.json').read_text())
    ledger=ExecutionLedger(tmp_path/'paper.sqlite3',cfg)
    ledger.reconcile_paper()
    days=['2026-10-08','2026-10-09','2026-10-12','2026-10-13']
    engine=LiveSignalEngine(cfg,ROOT/cfg['signal_config'],SessionCalendar(days,source='synthetic test calendar'))
    spec=dict(verified=True,exchange='NSE_EQ',series='EQ',instrument_name='EQUITIES',isin='TESTISIN',
        tick_inr=.05,lot_size=1,fee_reserve_inr=250)
    margin=lambda s,p,q,price,t:dict(verified=True,as_of=t,required_margin=q*price*(1 if p=='DELIVERY' else .25))
    rt=TradingRuntime(ledger,engine,{'TEST':spec},margin)
    return rt,QuotedPaperBroker(rt)


def quote(time=TIME,**changes):
    return replace(BookQuote('TEST',99.95,100.,10000,10000,1000000,time,time,80.,120.),**changes)


def queue_buy(rt):
    rt.queue(decision('swing','TEST','BUY','test',TIME,rt.engine.calendar,
        signal_close=100.,median_volume=100000.,support=None))


def test_new_intent_needs_a_later_market_quote_not_same_event(tmp_path):
    rt,broker=setup(tmp_path)
    queue_buy(rt)
    result=broker.on_quote(quote())
    assert len(result['intents'])==1 and result['fills']==[]
    assert rt.ledger.positions()==[]
    assert broker.on_quote(quote())['fills']==[]
    result=broker.on_quote(quote('2026-10-08T10:15:01+05:30'))
    assert result['fills'][0]['quantity']==1000
    p=rt.ledger.positions()[0]
    assert p['protection_state']=='ACKNOWLEDGED'
    assert p['acknowledged_protection'].startswith('paper:auto:')
    assert rt.ledger.snapshot()['reconciliation_error']==pytest.approx(0,abs=1e-8)
    assert rt.ledger.snapshot()['live_orders_sent']==0
    rt.ledger.close()


def test_repeated_book_cannot_create_duplicate_partial_fills_after_restart(tmp_path):
    rt,broker=setup(tmp_path)
    queue_buy(rt)
    broker.on_quote(quote())
    partial=quote('2026-10-08T10:15:01+05:30',ask_quantity=1000)
    assert broker.on_quote(partial)['fills'][0]['quantity']==100
    again=replace(partial,observed_at='2026-10-08T10:15:02+05:30')
    assert broker.on_quote(again)['fills']==[]
    broker=QuotedPaperBroker(rt)
    assert broker.on_quote(again)['fills']==[]
    later=quote('2026-10-08T10:15:03+05:30',ask_quantity=1000)
    assert broker.on_quote(later)['fills'][0]['quantity']==100
    key=rt.ledger.orders()[0]['intent_id']
    charged=rt.ledger.db.execute('SELECT amount FROM paper_fee_use WHERE id=?',(f'brokerage:{key}',)).fetchone()[0]
    assert float(charged)==20
    assert rt.ledger.positions()[0]['quantity']==200
    rt.ledger.close()


def test_market_gap_worse_than_limit_is_not_a_guaranteed_paper_fill(tmp_path):
    rt,broker=setup(tmp_path)
    queue_buy(rt)
    broker.on_quote(quote())
    assert broker.on_quote(quote('2026-10-08T10:15:01+05:30',bid=100.95,ask=101.))['fills']==[]
    broker.on_quote(quote('2026-10-08T10:15:31+05:30',bid=100.95,ask=101.))
    assert rt.ledger.orders()[0]['state']=='CANCELLED'
    assert rt.ledger.snapshot()['reserve']==0 and rt.ledger.positions()==[]
    rt.ledger.close()


def test_partial_entry_is_cancelled_before_stop_exit_and_debt_repaid(tmp_path):
    rt,broker=setup(tmp_path)
    queue_buy(rt)
    broker.on_quote(quote())
    broker.on_quote(quote('2026-10-08T10:15:01+05:30',ask_quantity=1000))
    result=broker.on_quote(quote('2026-10-08T10:15:02+05:30',bid=93.95,ask=94.))
    assert result['intents'][0]['side']=='SELL'
    assert rt.ledger.orders()[0]['state'] in {'CANCELLED','PAPER_PENDING'}
    result=broker.on_quote(quote('2026-10-08T10:15:03+05:30',bid=93.95,ask=94.))
    assert result['fills'][0]['quantity']==100
    assert rt.ledger.positions()==[] and rt.ledger.snapshot()['debt']==0
    rt.ledger.close()


def test_entry_halt_cancels_unfilled_paper_buys_without_fills(tmp_path):
    rt,broker=setup(tmp_path)
    queue_buy(rt)
    broker.on_quote(quote())
    rt.ledger.halt_entries('operator_kill')
    assert broker.on_quote(quote('2026-10-08T10:15:01+05:30'))['fills']==[]
    assert rt.ledger.orders()[0]['state']=='CANCELLED'
    rt.ledger.close()


def test_calendar_day_interest_and_gst_are_idempotent_across_weekend(tmp_path):
    rt,broker=setup(tmp_path)
    queue_buy(rt)
    broker.on_quote(quote())
    broker.on_quote(quote('2026-10-08T10:15:01+05:30'))
    debt=rt.ledger.snapshot()['debt']
    broker.on_quote(quote('2026-10-12T09:15:00+05:30'))
    charges=rt.ledger._all('rt_charges')
    assert sum(float(r['amount']) for r in charges)==pytest.approx(debt*.1499/365*1.18*4)
    before=rt.ledger.snapshot()['cash']
    broker=QuotedPaperBroker(rt)
    broker.on_quote(quote('2026-10-12T09:15:00+05:30'))
    assert rt.ledger.snapshot()['cash']==before
    rt.ledger.close()


def test_quote_clock_regressions_are_rejected(tmp_path):
    rt,broker=setup(tmp_path)
    broker.on_quote(quote('2026-10-08T10:15:01+05:30'))
    with pytest.raises(ValueError,match='clock|Out-of-order'):
        broker.on_quote(quote())
    rt.ledger.close()


def test_fill_and_simulator_checkpoint_roll_back_together(tmp_path):
    rt,broker=setup(tmp_path)
    queue_buy(rt)
    order=broker.on_quote(quote())['intents'][0]
    before=rt.ledger.snapshot()
    fill=Fill('atomic-test',order['intent_id'],100,100,20,'2026-10-08T10:15:01+05:30')
    def failed_checkpoint(db):
        db.execute('INSERT INTO paper_fee_use VALUES (?,?)',('fault-test','20'))
        raise RuntimeError('simulated checkpoint failure')
    with pytest.raises(RuntimeError,match='checkpoint'):
        rt.ledger.apply_fill(fill,after_fill=failed_checkpoint)
    assert rt.ledger.snapshot()==before
    assert rt.ledger.db.execute('SELECT amount FROM paper_fee_use WHERE id=?',('fault-test',)).fetchone() is None
    assert rt.ledger._get('rt_fills',fill.fill_id) is None
    assert rt.ledger.apply_fill(fill)=='PARTIAL'
    rt.ledger.close()


def test_daily_halt_cancels_pending_buys_but_normal_stop_exit_remains_possible(tmp_path):
    rt,broker=setup(tmp_path)
    rt.risk_guard=PaperSessionRiskGuard(rt.ledger,rt.engine.calendar,.01)
    rt.risk_guard.observe('2026-10-08T09:15:00+05:30')
    queue_buy(rt)
    broker.on_quote(quote())
    broker.on_quote(quote('2026-10-08T10:15:01+05:30',ask_quantity=3000))
    assert rt.ledger.positions()[0]['quantity']==300
    event=broker.on_quote(quote('2026-10-08T10:15:02+05:30',bid=93.95,ask=94.))
    assert rt.ledger._account()['entry_halt']=='paper_session_risk:daily_loss_limit'
    assert event['intents'][0]['side']=='SELL'
    event=broker.on_quote(quote('2026-10-08T10:15:03+05:30',bid=93.95,ask=94.))
    assert event['fills'][0]['quantity']==300 and rt.ledger.positions()==[]
    assert not rt.ledger._get('paper_session_risk','latest')['entry_permission']
    assert rt.ledger.snapshot()['live_orders_sent']==0
    rt.ledger.close()
