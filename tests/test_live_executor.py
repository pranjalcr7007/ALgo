import pandas as pd
import pytest

from nifty_strategy.live_coordinator import LiveStrategyCoordinator
from nifty_strategy.live_executor import OperatorExecutionLoop
from nifty_strategy.live_service import SupervisedStrategyService
from nifty_strategy.live_signals import SessionCalendar, decision
from tests.test_live_coordinator import Engine, coordinator
from tests.test_live_execution import (ACCOUNT, SPEC, TIME, FakeTransport, broker_books,
                                       context, execute, filled_position, gtt, setup)


def loop(c, transport=None):
    c.engine.calendar=SessionCalendar(pd.bdate_range('2026-10-08',periods=25),source='synthetic test only')
    return OperatorExecutionLoop(c,{'TEST':SPEC},
        lambda signal,now:{**context(),'unit_margin':25},
        lambda action,now:(c.engine.calendar,context()),transport or FakeTransport(),operator_enabled=True)


def test_loop_requires_explicit_operator_arming(tmp_path):
    c=coordinator(tmp_path)
    with pytest.raises(ValueError,match='arming'):
        OperatorExecutionLoop(c,{},None,None,FakeTransport())
    c.journal.close()


def test_unmapped_entry_is_skipped_without_reading_broker_context_or_blocking_next_stock(tmp_path):
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('AAA_UNMAPPED',None,TIME))
    c.queue(c.engine.swing('TEST',None,TIME))
    transport=FakeTransport()
    runner=loop(c,transport)
    first=runner.advance(gttbook={'data':[]},now=TIME,allow_entries=True)
    assert first['status']=='candidate_instrument_unavailable_skipped' and not first['blocks_entries']
    assert transport.calls==[]
    second=runner.advance(gttbook={'data':[]},now=TIME,allow_entries=True)
    assert second['broker_mutations_sent']==1 and second['kind']=='entry'
    assert transport.calls[0][2]['token']==SPEC['token']
    c.journal.close()


@pytest.mark.parametrize('cause',['quote','quantity'])
def test_unavailable_entry_candidate_does_not_repeat_and_starve_other_signals(tmp_path,cause):
    from nifty_strategy.rupeezy_events import InstrumentQuoteUnavailable
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('AAA',None,TIME))
    c.queue(c.engine.swing('TEST',None,TIME))
    transport=FakeTransport()
    runner=loop(c,transport)
    runner.specs['AAA']=SPEC
    original=runner.candidate_context
    def candidate(signal,now):
        if signal['symbol']=='AAA':
            if cause=='quote':raise InstrumentQuoteUnavailable('Missing quote')
            return {**context(),'unit_margin':25,'quotes':{'AAA':{**context()['quotes']['TEST'],'ask_quantity':0}}}
        return original(signal,now)
    runner.candidate_context=candidate
    first=runner.advance(gttbook={'data':[]},now=TIME,allow_entries=True)
    assert not first['blocks_entries'] and transport.calls==[]
    assert c.next_signal(now=TIME)['symbol']=='TEST'
    assert runner.advance(gttbook={'data':[]},now=TIME,allow_entries=True)['broker_mutations_sent']==1
    c.journal.close()


def test_causal_signal_dispatches_once_then_waits_for_books(tmp_path):
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('TEST',None,TIME))
    transport=FakeTransport()
    runner=loop(c,transport)
    first=runner.advance(gttbook={'data':[]},now=TIME,allow_entries=True)
    second=runner.advance(gttbook={'data':[]},now=TIME,allow_entries=True)
    assert first['kind']=='entry' and first['broker_mutations_sent']==1
    assert second['status']=='uncertain_send_or_native_child_requires_reconciliation'
    assert len(transport.calls)==1 and c.journal.rows('live_fills')==[]
    c.journal.close()


def test_complete_fill_installs_exact_protection_before_other_entries(tmp_path):
    book,entry=filled_position(tmp_path)
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    transport=FakeTransport(dict(status='success',data=dict(order_id='OWNED_GTT')))
    runner=loop(c,transport)
    result=runner.advance(gttbook={'data':[]},now=TIME,safety_only=True)
    assert result['kind']=='protect' and len(transport.calls)==1
    action=book.get('live_actions',result['action_id'])
    assert action['payload']['stoploss']['quantity']==10
    runner.supervisor.reconcile(*broker_books(),gtt(action),now=TIME)
    assert book.get('live_positions','entry')['protection_id']=='OWNED_GTT'
    assert runner.advance(gttbook=gtt(action),now=TIME,safety_only=True)['blocks_entries'] is False
    book.close()


@pytest.mark.parametrize('strategy',['swing','etf'])
def test_partial_entry_cancels_remainder_then_protects_final_swing_quantity(tmp_path,strategy):
    book,entry=setup(tmp_path)
    # Fixture change before dispatch, not a mutable live request.
    if strategy=='etf':
        book.abandon_preview(entry['id'])
        from nifty_strategy.production import OrderIntent
        entry=book.regular(OrderIntent('etf-entry','etf','TEST','BUY',10,100),SPEC,now=TIME)
    execute(book,entry)
    orders,trades=broker_books(filled=4,status='PARTIAL')
    orders['orders'][0]['order_identifier']=entry['logical_id']
    book.reconcile_regular(entry['id'],orders,trades)
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    transport=FakeTransport()
    runner=loop(c,transport)
    result=runner.advance(gttbook={'data':[]},now=TIME,safety_only=True)
    assert result['kind']=='cancel_entry' and transport.calls[0][0]=='DELETE'
    orders['orders'][0].update(status='CANCELLED',traded_quantity=5)
    trades['trades'].append(dict(trades['trades'][0],trade_no='late-fill',trade_quantity=1))
    runner.supervisor.reconcile(orders,trades,{'data':[]},now=TIME)
    if strategy=='swing':
        result=runner.advance(gttbook={'data':[]},now=TIME,safety_only=True)
        assert book.get('live_actions',result['action_id'])['payload']['stoploss']['quantity']==5
    else:
        assert not runner.advance(gttbook={'data':[]},now=TIME,safety_only=True)['blocks_entries']
    book.close()


def test_strategy_exit_cancels_gtt_and_waits_for_terminal_evidence(tmp_path):
    book,entry=filled_position(tmp_path)
    protect=book.protection('entry',now=TIME,valid_until='2026-10-25T15:30:00+05:30')
    execute(book,protect,FakeTransport(dict(status='success',data=dict(order_id='OWNED_GTT'))))
    book.reconcile_protection(protect['id'],gtt(protect),now=TIME)
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    c.queue(decision('swing','TEST','SELL','support_break',TIME,c.engine.calendar,position_id='entry'))
    transport=FakeTransport()
    runner=loop(c,transport)
    assert runner.advance(gttbook=gtt(protect),now=TIME,safety_only=True)['kind']=='cancel_protection'
    runner.supervisor.reconcile(*broker_books(),gtt(protect),now=TIME)
    assert runner.advance(gttbook=gtt(protect),now=TIME,safety_only=True)['broker_mutations_sent']==0
    assert len(transport.calls)==1
    runner.supervisor.reconcile(*broker_books(),{'data':[]},now=TIME)
    result=runner.advance(gttbook={'data':[]},now=TIME,safety_only=True)
    assert result['kind']=='exit' and len(transport.calls)==2
    assert transport.calls[-1][2]['quantity']==10
    book.close()


def test_unknown_send_survives_restart_without_duplicate(tmp_path):
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('TEST',None,TIME))
    first=loop(c,FakeTransport(error=True)).advance(gttbook={'data':[]},now=TIME,allow_entries=True)
    assert first['state']=='UNKNOWN_RECONCILE'
    transport=FakeTransport()
    restarted=loop(c,transport)
    assert restarted.advance(gttbook={'data':[]},now=TIME,allow_entries=True)['broker_mutations_sent']==0
    assert transport.calls==[]
    c.journal.close()


def test_individually_prepared_preview_cannot_be_adopted_by_daemon(tmp_path):
    book,entry=setup(tmp_path)
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    transport=FakeTransport()
    result=loop(c,transport).advance(gttbook={'data':[]},now=TIME,allow_entries=True)
    assert result['status']=='preexisting_operator_preview_requires_review' and transport.calls==[]
    book.close()


def test_stale_context_never_reaches_transport(tmp_path):
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('TEST',None,TIME))
    transport=FakeTransport()
    runner=loop(c,transport)
    bad={**context(),'as_of':'2026-10-08T10:14:50+05:30'}
    runner.request_context=lambda action,now:(c.engine.calendar,bad)
    result=runner.advance(gttbook={'data':[]},now=TIME,allow_entries=True)
    assert result['status']=='execution_inputs_or_owned_lifecycle_require_attention'
    assert transport.calls==[]
    c.journal.close()


def test_unprotected_fill_is_processed_before_slow_or_bad_market_reader(tmp_path):
    book,entry=filled_position(tmp_path)
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    transport=FakeTransport()
    runner=loop(c,transport)
    class Client:
        def request(self,method,path):
            assert method=='GET'
            return {'/trading/orders':broker_books()[0],'/trading/trades':broker_books()[1],
                    '/trading/orders/gtt':{'data':[]}}[path]
    def slow(now):pytest.fail('Heavy scan must not precede protection installation')
    service=SupervisedStrategyService(c,slow,lambda now:context()['quotes'],executor=runner)
    result=service.cycle(Client(),now=TIME)
    assert result['execution']['kind']=='protect' and result['broker_mutations_sent']==1
    assert not result['entry_permission']
    book.close()


def test_drain_cancels_accepted_entry_even_before_timeout(tmp_path):
    book,entry=setup(tmp_path)
    execute(book,entry)
    book.reconcile_regular(entry['id'],*broker_books(filled=0,status='OPEN'))
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    result=loop(c).advance(gttbook={'data':[]},now=TIME,draining=True)
    assert result['kind']=='cancel_entry'
    book.close()


def test_entry_halt_prevents_new_entry_without_disabling_owned_exit(tmp_path):
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('TEST',None,TIME))
    transport=FakeTransport()
    result=loop(c,transport).advance(gttbook={'data':[]},now=TIME,allow_entries=False)
    assert result['status']=='new_entries_halted' and transport.calls==[]
    c.journal.close()
    book,entry=filled_position(tmp_path/'exit')
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    c.queue(decision('swing','TEST','SELL','stop',TIME,c.engine.calendar,position_id='entry'))
    transport=FakeTransport()
    result=loop(c,transport).advance(gttbook={'data':[]},now=TIME,allow_entries=False)
    assert result['kind']=='exit' and transport.calls[-1][2]['transaction_type']=='SELL'
    book.close()


def test_stopped_native_group_is_not_guessed_from_a_different_ack_id(tmp_path):
    book,entry=filled_position(tmp_path)
    c=LiveStrategyCoordinator(book,Engine(),['TEST'])
    runner=loop(c)
    result=runner.advance(gttbook={'data':[]},now=TIME,safety_only=True)
    protective=book.get('live_actions',result['action_id'])
    runner.supervisor.reconcile(*broker_books(),gtt(protective),now=TIME)
    next_step=runner.advance(gttbook=gtt(protective),now=TIME,safety_only=True)
    assert next_step['status']=='uncertain_send_or_native_child_requires_reconciliation'
    assert runner.attempts==1 and book.get('live_positions','entry')['protection_uncertain']
    book.close()


def test_halt_that_arrives_during_pretrade_reads_prevents_transport_call(tmp_path):
    c=coordinator(tmp_path)
    c.queue(c.engine.swing('TEST',None,TIME))
    transport=FakeTransport()
    runner=loop(c,transport)
    halt=[]
    runner.entry_halt=lambda:bool(halt)
    def before_send(action,now):
        halt.append(True)
        return c.engine.calendar,context()
    runner.request_context=before_send
    result=runner.advance(gttbook={'data':[]},now=TIME,allow_entries=True)
    assert result['broker_mutations_sent']==0 and transport.calls==[]
    assert c.journal.rows('live_actions')[0]['state']=='AWAITING_OPERATOR'
    c.journal.close()
