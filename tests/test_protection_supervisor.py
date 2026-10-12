from copy import deepcopy

import pandas as pd
import pytest

from nifty_strategy.live_coordinator import LiveStrategyCoordinator
from nifty_strategy.live_signals import SessionCalendar
from nifty_strategy.protection_supervisor import ProtectionSupervisor
from nifty_strategy.live_execution import LiveOrderJournal
from tests.test_live_execution import (TIME,LATER,ACCOUNT,CONFIG,FakeTransport,setup,execute,broker_books,filled_position,gtt)


def supervisor(book):
    days=pd.bdate_range('2026-10-08',periods=25)
    return ProtectionSupervisor(book,SessionCalendar(days,source='synthetic fixture'))


def send_later(book,action,transport=None):
    return book.execute(action['id'],action['digest'],now=LATER,
        validate=lambda _:dict(account=book.account,as_of=LATER,safe_to_dispatch=True),
        transport=transport or FakeTransport())


def protected(tmp_path):
    book,_=filled_position(tmp_path)
    action=book.protection('entry',now=TIME,valid_until='2026-10-25T15:30:00+05:30')
    execute(book,action,FakeTransport(dict(status='success',data=dict(order_id='OWNED_GTT'))))
    book.reconcile_protection(action['id'],gtt(action),now=LATER)
    return book,action


def native_books(action,quantity=10,status='EXECUTED'):
    groups=gtt(action)
    leg=groups['data'][0]['orders'][0]
    leg.update(id=100,status='triggered',triggered_at=LATER)
    groups['data'][0]['orders'][1].update(id=101,status='cancelled')
    child=dict(order_id='NATIVE_CHILD',order_identifier='',exchange='NSE_EQ',token=1,
        transaction_type='SELL',product='MTF',symbol='TEST',variety='RL',
        total_quantity=leg['quantity'],traded_quantity=quantity,status=status,order_price=leg['price'])
    orders,trades=broker_books()
    orders['orders'].append(child)
    trades['trades'].append(dict(order_id='NATIVE_CHILD',trade_no='native-fill',traded_at=LATER,
        trade_quantity=quantity,trade_price=leg['price']))
    return orders,trades,groups


def test_explicit_broker_leg_child_link_is_automatically_reconciled_once(tmp_path):
    book,action=protected(tmp_path)
    orders,trades,groups=native_books(action)
    groups['data'][0]['orders'][0]['order_id']='NATIVE_CHILD'
    s=supervisor(book)
    s.reconcile(orders,trades,groups,now=LATER)
    assert book.get('live_positions','entry')['quantity']==0
    assert book.get('live_actions',action['id'])['state']=='CLOSED_AFTER_TRIGGER'
    children=[a for a in book.rows('live_actions') if a['metadata'].get('native_child_binding')]
    assert children[0]['metadata']['native_child_binding']['association']=='explicit_broker_leg_order_id'
    s.reconcile(orders,trades,groups,now=LATER)
    assert len(book.rows('live_fills'))==2
    book.close()


def test_entry_parent_id_is_never_used_to_guess_native_exit_identity(tmp_path):
    book,action=protected(tmp_path)
    orders,trades,groups=native_books(action)
    groups['data'][0]['parent_middleware_id']='NATIVE_CHILD'
    s=supervisor(book)
    result=s.reconcile(orders,trades,groups,now=LATER)
    assert book.get('live_positions','entry')['quantity']==10
    assert any(not r['verified'] for r in result['results'])
    assert len(book.rows('live_fills'))==1
    book.close()


def test_missing_child_id_recovers_unique_new_broker_gtt_order_and_survives_restart(tmp_path):
    book,action=protected(tmp_path)
    s=supervisor(book)
    before,_=broker_books()
    s.reconcile(before,broker_books()[1],gtt(action),now=LATER)
    book.close()
    book=LiveOrderJournal(tmp_path/'live.sqlite3',ACCOUNT,CONFIG)
    orders,trades,groups=native_books(action)
    orders['orders'][-1].update(initiated_by='GTT',order_created_at=LATER)
    result=supervisor(book).reconcile(orders,trades,groups,now=LATER)
    assert book.get('live_positions','entry')['quantity']==0
    assert book.get('live_actions',action['id'])['state']=='CLOSED_AFTER_TRIGGER'
    assert result['steps']==[] and all(r['verified'] for r in result['results'])
    children=[a for a in book.rows('live_actions') if a['metadata'].get('native_child_binding')]
    assert children[0]['metadata']['native_child_binding']['association']=='unique_broker_gtt_order_delta'
    supervisor(book).reconcile(orders,trades,groups,now=LATER)
    assert len(book.rows('live_fills'))==2
    book.close()


@pytest.mark.parametrize('problem',['manual','duplicate','stale_baseline','old_order','wrong_price'])
def test_missing_link_does_not_adopt_ambiguous_or_manual_orders(tmp_path,problem):
    book,action=protected(tmp_path)
    s=supervisor(book)
    before,entry_trades=broker_books()
    s.reconcile(before,entry_trades,gtt(action),now=LATER)
    orders,trades,groups=native_books(action)
    child=orders['orders'][-1]
    child.update(initiated_by='GTT',order_created_at=LATER)
    if problem=='manual':child['initiated_by']='MOBILE-Ex'
    if problem=='duplicate':orders['orders'].append({**child,'order_id':'ANOTHER_CHILD'})
    if problem=='stale_baseline':
        groups['data'][0]['orders'][0]['triggered_at']='2026-10-08T10:16:00+05:30'
    if problem=='old_order':child['order_created_at']='2026-10-08T10:14:00+05:30'
    if problem=='wrong_price':child['order_price']=999
    s.reconcile(orders,trades,groups,now='2026-10-08T10:16:01+05:30')
    assert book.get('live_positions','entry')['quantity']==10 and len(book.rows('live_fills'))==1
    book.close()


def test_explicit_reverse_group_link_resolves_missing_leg_order_id_without_baseline(tmp_path):
    book,action=protected(tmp_path)
    orders,trades,groups=native_books(action)
    orders['orders'][-1].update(gtt_group_id='OWNED_GTT',gtt_leg_id=100)
    supervisor(book).reconcile(orders,trades,groups,now=LATER)
    assert book.get('live_positions','entry')['quantity']==0
    book.close()


def test_persisted_terminal_fills_survive_a_new_day_order_book_without_old_orders(tmp_path):
    book,action=protected(tmp_path)
    result=supervisor(book).reconcile({'orders':[]},{'trades':[]},gtt(action),now=LATER)
    assert result['steps']==[] and all(r['verified'] for r in result['results'])
    assert book.get('live_positions','entry')['quantity']==10 and len(book.rows('live_fills'))==1
    assert any(r.get('source')=='persisted_terminal_fill_reconciliation' for r in result['results'])
    book.close()


def test_partial_fill_first_cancels_residual_then_protects_exact_quantity(tmp_path):
    book,entry=setup(tmp_path)
    execute(book,entry)
    orders,trades=broker_books(filled=4,status='PARTIAL')
    book.reconcile_regular(entry['id'],orders,trades)
    s=supervisor(book)
    step=s.plan(now=LATER)[0]
    assert step['operation']=='cancel_remaining_entry'
    cancel=s.prepare(step,now=LATER,gttbook=dict(data=[]))
    assert s.prepare(step,now=LATER,gttbook=dict(data=[]))['id']==cancel['id']
    send_later(book,cancel)
    orders['orders'][0]['status']='CANCELLED'
    book.reconcile_cancel(cancel['id'],orders,dict(data=[]),trades)
    step=s.plan(now=LATER)[0]
    assert step['operation']=='protect_exact_filled_quantity' and step['quantity']==4
    protection=s.prepare(step,now=LATER,gttbook=dict(data=[]))
    assert protection['payload']['stoploss']['quantity']==4
    assert s.prepare(step,now=LATER,gttbook=dict(data=[]))['id']==protection['id']
    assert len(book.rows('live_actions'))==3
    book.close()


def test_unknown_dispatch_requests_reconciliation_not_duplicate_protection(tmp_path):
    book,_=filled_position(tmp_path)
    s=supervisor(book)
    action=s.prepare(s.plan(now=LATER)[0],now=LATER,gttbook=dict(data=[]))
    send_later(book,action,FakeTransport(error=True))
    plan=s.plan(now=LATER)
    assert len(plan)==1 and plan[0]['operation']=='reconcile_without_retry'
    with pytest.raises(ValueError,match='broker evidence'):
        s.prepare(plan[0],now=LATER,gttbook=dict(data=[]))
    book.close()


def test_explicit_native_child_mapping_imports_real_exit_only_once(tmp_path):
    book,action=protected(tmp_path)
    orders,trades,groups=native_books(action)
    child=book.bind_native_child(action['id'],'NATIVE_CHILD',100,orders,groups,now=LATER,source_sha256='b'*64)
    assert child['method'] is None and child['state']=='NATIVE_CHILD_RECONCILE'
    assert book.reconcile_regular(child['id'],orders,trades)['state']=='FILLED'
    book.reconcile_regular(child['id'],orders,trades)
    assert book.get('live_positions','entry')['quantity']==0
    assert len(book.rows('live_fills'))==2
    assert book.get('live_positions','entry')['protection_uncertain']
    # Zero holding does not erase a possible competing protective SELL.
    class Engine:pass
    coordinator=LiveStrategyCoordinator(book,Engine(),['TEST'])
    assert coordinator.safety_plan()[0]['blocks_entries']
    with pytest.raises(ValueError,match='Unused'):
        execute(book,child)
    book.close()


@pytest.mark.parametrize('change', ['manual','untriggered','wrong_quantity','wrong_price','future_trigger'])
def test_similarity_or_invalid_native_mapping_never_adopts_a_manual_sell(tmp_path,change):
    book,action=protected(tmp_path)
    orders,_,groups=native_books(action)
    if change=='manual':orders['orders'][-1]['token']=2
    if change=='untriggered':groups['data'][0]['orders'][0]['status']='active'
    if change=='wrong_quantity':orders['orders'][-1]['total_quantity']=11
    if change=='wrong_price':orders['orders'][-1]['order_price']=999
    if change=='future_trigger':groups['data'][0]['orders'][0]['triggered_at']='2026-10-08T11:15:00+05:30'
    with pytest.raises(ValueError):
        book.bind_native_child(action['id'],'NATIVE_CHILD',100,orders,groups,now=LATER,source_sha256='b'*64)
    assert len(book.rows('live_actions'))==2 and book.get('live_positions','entry')['quantity']==10
    book.close()


def test_partial_native_exit_can_cancel_only_owned_remaining_child(tmp_path):
    book,action=protected(tmp_path)
    orders,trades,groups=native_books(action,quantity=4,status='PARTIAL')
    child=book.bind_native_child(action['id'],'NATIVE_CHILD',100,orders,groups,now=LATER,source_sha256='b'*64)
    book.reconcile_regular(child['id'],orders,trades)
    cancel=book.cancellation(child['id'],now=LATER)
    assert cancel['kind']=='cancel_exit' and cancel['path'].endswith('/NATIVE_CHILD')
    send_later(book,cancel)
    orders['orders'][-1]['status']='CANCELLED'
    book.reconcile_cancel(cancel['id'],orders,groups,trades)
    assert book.get('live_positions','entry')['quantity']==6
    assert book.get('live_actions',child['id'])['state']=='CANCELLED'
    assert book.get('live_positions','entry')['protection_uncertain']
    book.close()


def test_short_calendar_and_changed_plan_do_not_create_protection(tmp_path):
    book,_=filled_position(tmp_path)
    short=ProtectionSupervisor(book,SessionCalendar(['2026-10-08'],source='synthetic fixture'))
    step=short.plan(now=LATER)[0]
    with pytest.raises(ValueError,match='Calendar must cover'):
        short.prepare(step,now=LATER,gttbook=dict(data=[]))
    with pytest.raises(ValueError,match='plan changed'):
        supervisor(book).prepare({**step,'quantity':999},now=LATER,gttbook=dict(data=[]))
    book.close()


def test_native_child_terminal_group_can_retire_and_remainder_requires_new_protection(tmp_path):
    book,action=protected(tmp_path)
    orders,trades,groups=native_books(action,quantity=4,status='PARTIAL')
    child=book.bind_native_child(action['id'],'NATIVE_CHILD',100,orders,groups,now=LATER,source_sha256='b'*64)
    book.reconcile_regular(child['id'],orders,trades)
    s=supervisor(book)
    assert s.plan(now=LATER)[0]['operation']=='cancel_remaining_native_exit'
    with pytest.raises(ValueError,match='executable remaining'):
        book.reconcile_native_group(action['id'],orders,trades,groups)
    orders['orders'][-1]['status']='CANCELLED'
    closed=book.reconcile_native_group(action['id'],orders,trades,groups)
    assert closed['state']=='CLOSED_AFTER_TRIGGER'
    assert book.get('live_positions','entry')['quantity']==6
    assert not book.get('live_positions','entry')['protection_uncertain']
    assert s.plan(now=LATER)[0]['operation']=='protect_exact_filled_quantity'
    book.reconcile_native_group(action['id'],orders,trades,groups)
    assert len(book.rows('live_fills'))==2
    book.close()


@pytest.mark.parametrize('failure',['missing_group','active_sibling','unowned_sell'])
def test_zero_quantity_does_not_prove_native_group_safety(tmp_path,failure):
    book,action=protected(tmp_path)
    orders,trades,groups=native_books(action)
    child=book.bind_native_child(action['id'],'NATIVE_CHILD',100,orders,groups,now=LATER,source_sha256='b'*64)
    book.reconcile_regular(child['id'],orders,trades)
    if failure=='missing_group':groups['data']=[]
    if failure=='active_sibling':groups['data'][0]['orders'][1]['status']='active'
    if failure=='unowned_sell':orders['orders'].append({**orders['orders'][-1],'order_id':'UNOWNED'})
    with pytest.raises(ValueError):
        book.reconcile_native_group(action['id'],orders,trades,groups)
    assert book.get('live_positions','entry')['protection_uncertain']
    assert book.get('live_actions',action['id'])['state']=='PROTECTED'
    book.close()
