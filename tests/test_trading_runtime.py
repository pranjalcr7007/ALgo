from dataclasses import replace
import json
from pathlib import Path

import pandas as pd
import pytest

from nifty_strategy.execution import ExecutionLedger, Fill
from nifty_strategy.live_signals import LiveSignalEngine, SessionCalendar, decision
from nifty_strategy.trading_runtime import BookQuote, TradingRuntime

ROOT = Path(__file__).resolve().parents[1]
TIME = '2026-10-07T10:15:00+05:30'


def runtime(tmp_path, **overrides):
    config = json.loads((ROOT/'config/rupeezy-production.json').read_text())
    config.update(overrides)
    ledger = ExecutionLedger(tmp_path/'orders.sqlite3',config)
    ledger.reconcile_paper()
    calendar = SessionCalendar(pd.DatetimeIndex(['2026-10-07','2026-10-08']),source='test only')
    engine = LiveSignalEngine(config,ROOT/config['signal_config'],calendar)
    specs = {'TEST':dict(exchange='NSE_EQ',series='EQ',instrument_name='EQUITIES',isin='TESTISIN',
        verified=True,tick_inr=.05,lot_size=1,fee_reserve_inr=50)}
    margin = lambda symbol,product,q,price,now:dict(verified=True,as_of=now,required_margin=q*price*(1 if product=='DELIVERY' else .25))
    return TradingRuntime(ledger,engine,specs,margin)


def quote():
    return BookQuote('TEST',99.95,100,10000,10000,1000000,TIME,TIME,80,120)


def test_signal_to_intent_partial_fills_protection_and_exit_workflow(tmp_path):
    rt = runtime(tmp_path)
    signal = decision('swing','TEST','BUY','test',TIME,rt.engine.calendar,signal_close=100.,median_volume=100000.,support=None)
    rt.queue(signal)
    created = rt.on_quote(quote())
    assert len(created)==1 and created[0]['quantity']==1000
    key = created[0]['intent_id']
    assert rt.ledger.snapshot()['positions']==[]
    rt.ledger.apply_fill(Fill('f1',key,500,100,20,TIME))
    assert rt.ledger.protection_commands()[0]['quantity']==500
    rt.ledger.acknowledge_protection(key,1,'paper:group-1')
    rt.ledger.apply_fill(Fill('f2',key,500,100,20,TIME))
    rt.ledger.confirm_protection_cancelled(key,'paper:group-1')
    rt.ledger.acknowledge_protection(key,2,'paper:group-2')
    later = '2026-10-07T10:16:00+05:30'
    stop_quote = replace(quote(),bid=93.95,ask=94.,updated_at=later,observed_at=later)
    assert rt.on_quote(stop_quote)==[]
    assert any('cancellation' in e['reason'] for e in rt.errors)
    rt.ledger.confirm_protection_cancelled(key,'paper:group-2')
    exits = rt.on_quote(stop_quote)
    assert len(exits)==1 and exits[0]['side']=='SELL'
    rt.ledger.apply_fill(Fill('sell',exits[0]['intent_id'],1000,93.95,20,later))
    assert rt.ledger.snapshot()['positions']==[]
    assert rt.ledger.snapshot()['debt']==0
    rt.ledger.close()


def test_kill_switch_blocks_entries_but_not_exits(tmp_path):
    rt = runtime(tmp_path)
    signal = decision('swing','TEST','BUY','test',TIME,rt.engine.calendar,signal_close=100.,median_volume=100000.,support=None)
    rt.queue(signal)
    rt.ledger.halt_entries('operator_kill_switch')
    assert rt.on_quote(quote())==[]
    assert any('halted' in e['reason'] for e in rt.errors)
    rt.ledger.close()


def test_existing_position_can_exit_with_operator_entry_halt(tmp_path):
    rt = runtime(tmp_path)
    rt.queue(decision('swing','TEST','BUY','test',TIME,rt.engine.calendar,
        signal_close=100.,median_volume=100000.,support=None))
    entry = rt.on_quote(quote())[0]
    rt.ledger.apply_fill(Fill('entry',entry['intent_id'],entry['quantity'],100,20,TIME))
    rt.ledger.acknowledge_protection(entry['intent_id'],1,'paper:initial')
    rt.ledger.halt_entries('operator_kill_switch')
    later = '2026-10-07T10:16:00+05:30'
    stop = replace(quote(),bid=93.95,ask=94.,updated_at=later,observed_at=later)
    assert rt.on_quote(stop)==[]
    rt.ledger.confirm_protection_cancelled(entry['intent_id'],'paper:initial')
    exit_order = rt.on_quote(stop)[0]
    assert exit_order['side']=='SELL' and exit_order['quantity']==entry['quantity']
    rt.ledger.apply_fill(Fill('exit',exit_order['intent_id'],exit_order['quantity'],93.95,20,later))
    assert rt.ledger.snapshot()['positions']==[]
    assert rt.ledger.snapshot()['account']['entry_halt']=='operator_kill_switch'
    rt.ledger.close()


def test_restart_between_reservation_and_signal_update_does_not_duplicate_order(tmp_path):
    rt = runtime(tmp_path)
    signal = decision('swing','TEST','BUY','test',TIME,rt.engine.calendar,
        signal_close=100.,median_volume=100000.,support=None)
    rt.queue(signal)
    rt.on_quote(quote())
    before = rt.ledger.snapshot()['reserve']
    rt._state(signal['signal_id'],'WAITING')
    rt.ledger.close()
    restarted = runtime(tmp_path)
    assert restarted.on_quote(quote())==[]
    assert len(restarted.ledger.orders())==1
    assert restarted.ledger.snapshot()['reserve']==before
    assert restarted.pending_signals()[0]['state']=='RESERVED_PAPER_INTENT'
    restarted.ledger.close()


def test_etf_router_uses_cash_delivery_after_persistent_nav_threshold(tmp_path):
    rt = runtime(tmp_path,initial_real_capital=2000000)
    rt.queue(decision('etf','TEST','BUY','weekly_rotation',TIME,rt.engine.calendar,
        signal_close=100.,median_volume=100000000.,support=None))
    order = rt.on_quote(replace(quote(),ask_quantity=100000))[0]
    assert order['product']=='DELIVERY' and order['quantity']==3332
    assert float(order['margin_fraction'])==1.
    rt.ledger.apply_fill(Fill('cash-entry',order['intent_id'],3332,100,20,TIME))
    assert rt.ledger.snapshot()['debt']==0
    rt.ledger.close()


def test_stale_quotes_never_route_or_mark_positions(tmp_path):
    rt = runtime(tmp_path)
    with pytest.raises(ValueError,match='Stale'):
        rt.on_quote(replace(quote(),observed_at='2026-10-07T10:15:03+05:30'))
    assert rt.ledger.snapshot()['orders']==[]
    rt.ledger.close()
