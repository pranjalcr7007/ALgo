from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from nifty_strategy.execution import encoded
from nifty_strategy.live_execution import LiveOrderJournal,RupeezyMutationTransport
from nifty_strategy.live_pretrade import check_request,load_financial_statement
from nifty_strategy.live_signals import SessionCalendar
from nifty_strategy.production import OrderIntent
from nifty_strategy.rupeezy_readonly import RupeezyReadOnly

ROOT=Path(__file__).resolve().parents[1]
TIME='2026-10-08T10:15:00+05:30'
LATER='2026-10-08T10:15:01+05:30'
CONFIG=json.loads((ROOT/'config/rupeezy-production.json').read_text())
SPEC=dict(verified=True,exchange='NSE_EQ',token=1,series='EQ',instrument_name='EQUITIES',
    isin='TESTISIN',tick_inr=.05,lot_size=1,fee_reserve_inr=250)
ACCOUNT='a'*64


class FakeTransport:
    def __init__(self,response=None,error=False):
        self.calls=[]
        self.response=response if response is not None else dict(status='success',data=dict(order_id='OWNED_ORDER'))
        self.error=error

    def dispatch(self,*args):
        self.calls.append(args)
        if self.error:
            raise TimeoutError('secret must not be echoed')
        return self.response


def setup(tmp_path,quantity=10):
    book=LiveOrderJournal(tmp_path/'live.sqlite3',ACCOUNT,CONFIG)
    action=book.regular(OrderIntent('entry','swing','TEST','BUY',quantity,100),SPEC,now=TIME)
    return book,action


def execute(book,action,transport=None):
    return book.execute(action['id'],action['digest'],now=TIME,
        validate=lambda a:dict(account=ACCOUNT,as_of=TIME,safe_to_dispatch=True),transport=transport or FakeTransport())


def broker_books(quantity=10,filled=10,status='EXECUTED',price=100,*,fills=None):
    order=dict(order_id='OWNED_ORDER',order_identifier='entry',exchange='NSE_EQ',token=1,transaction_type='BUY',
        product='MTF',total_quantity=quantity,traded_quantity=filled,status=status,order_price=100,symbol='TEST')
    rows=fills if fills is not None else ([dict(order_id='OWNED_ORDER',trade_no='fill-1',traded_at=LATER,
        trade_quantity=filled,trade_price=price)] if filled else [])
    return dict(orders=[order]),dict(trades=rows)


def filled_position(tmp_path):
    book,action=setup(tmp_path)
    execute(book,action)
    orders,trades=broker_books()
    book.reconcile_regular(action['id'],orders,trades)
    return book,action


def context():
    return dict(account=ACCOUNT,as_of=TIME,account_as_of=TIME,protection_as_of=TIME,verified_protected_positions=[],
        network_permissions_reviewed=True,mtf_terms_reviewed=True,
        available_funds=100000,collateral=0,required_margin=250,
        finance=dict(source='operator_reviewed_broker_cash_and_loan_statement',account=ACCOUNT,
            as_of=TIME,cash_balance=100000,loan_principal=0,unreconciled_fees=False,positions=[]),
        account_positions=[],quotes=dict(TEST=dict(bid=99.95,ask=100,band_low=80,band_high=120,as_of=TIME,
            ask_quantity=100000,cumulative_volume=1000000)))


def test_estimated_fees_require_explicit_conservative_reserve_and_never_become_actual(tmp_path):
    from nifty_strategy.live_pretrade import reconciled_finances
    book,action=setup(tmp_path)
    ctx=deepcopy(context())
    ctx['finance'].update(unreconciled_fees=True,estimated_fees_accepted=True,unreconciled_fee_reserve_inr=500)
    balance=reconciled_finances(book,ctx,now=TIME)
    assert balance['nav']==99500 and balance['cash']==99500 and balance['fees_estimated']
    assert check_request(action,book,ctx,calendar=calendar(),now=TIME)['fees_estimated']
    assert book.rows('live_charges')==[] and book.rows('live_fills')==[]
    ctx['finance']['estimated_fees_accepted']=False
    with pytest.raises(ValueError,match='explicitly accepted'):
        reconciled_finances(book,ctx,now=TIME)
    ctx['finance'].update(estimated_fees_accepted=True,unreconciled_fee_reserve_inr=0)
    with pytest.raises(ValueError,match='Positive reserve'):
        reconciled_finances(book,ctx,now=TIME)
    book.close()


def test_estimated_fees_cannot_replace_missing_borrowing_or_post_fill_reconciliation(tmp_path):
    from nifty_strategy.live_pretrade import reconciled_finances
    book,entry=filled_position(tmp_path)
    ctx=deepcopy(context())
    ctx['finance'].update(unreconciled_fees=True,estimated_fees_accepted=True,unreconciled_fee_reserve_inr=500)
    with pytest.raises(ValueError,match='latest real fill'):
        reconciled_finances(book,ctx,now=TIME)
    ctx['finance']['as_of']=LATER
    ctx.update(as_of=LATER,account_as_of=LATER)
    ctx['finance']['positions']=ctx['account_positions']=[dict(symbol='TEST',product='MTF',quantity=10)]
    ctx['quotes']['TEST']['as_of']=LATER
    ctx['finance']['loan_principal']=None
    with pytest.raises(ValueError):reconciled_finances(book,ctx,now=LATER)
    book.close()


def calendar():
    return SessionCalendar(['2026-10-08','2026-10-09'],source='synthetic test')


def gtt(action,group='OWNED_GTT'):
    return dict(data=[dict(id=group,exchange='NSE_EQ',token=1,transaction_type='SELL',product='MTF',trigger_type='oco',
        orders=[dict(**action['payload'][kind],status='active',created_at=LATER,expires_at='2027-10-08T15:30:00+05:30') for kind in ('stoploss','profit')])])


def test_gtt_ack_id_can_bind_to_unique_exact_new_group_from_observed_before_book(tmp_path):
    book,_=filled_position(tmp_path)
    action=book.protection('entry',now=TIME,valid_until='2026-10-25T15:30:00+05:30',before_ids=['MANUAL_GROUP'])
    execute(book,action,FakeTransport(dict(status='success',data=dict(order_id='ACK_ID_NOT_GROUP_ID'))))
    groups=gtt(action)
    groups['data'].append({**groups['data'][0],'id':'MANUAL_GROUP'})
    result=book.reconcile_protection(action['id'],groups,now=LATER)
    assert result['broker_id']=='OWNED_GTT' and result['state']=='PROTECTED'
    assert result['metadata']['group_binding']['association']=='unique_new_exact_group_after_ack'
    book.close()


@pytest.mark.parametrize('case',['duplicate_new_group','no_before_book','preexisting_group','unacknowledged_timeout'])
def test_gtt_group_recovery_requires_unambiguous_observed_dispatch_evidence(tmp_path,case):
    book,_=filled_position(tmp_path)
    before=None if case=='no_before_book' else ['OWNED_GTT'] if case=='preexisting_group' else []
    action=book.protection('entry',now=TIME,valid_until='2026-10-25T15:30:00+05:30',before_ids=before)
    execute(book,action,FakeTransport(dict(status='success',data=dict(order_id='ACK_DIFFERENT')),
        error=case=='unacknowledged_timeout'))
    groups=gtt(action)
    if case=='duplicate_new_group':groups['data'].append({**groups['data'][0],'id':'ALSO_NEW'})
    with pytest.raises(ValueError):book.reconcile_protection(action['id'],groups,now=LATER)
    assert book.get('live_positions','entry')['protection_id'] is None
    book.close()


def test_request_review_acceptance_is_not_a_fill_and_send_is_never_reused(tmp_path):
    book,action=setup(tmp_path)
    transport=FakeTransport()
    result=execute(book,action,transport)
    assert result['state']=='ACK_AWAITING_RECONCILIATION' and len(transport.calls)==1
    assert book.rows('live_positions')==[] and book.rows('live_fills')==[]
    with pytest.raises(ValueError,match='Unused'):
        execute(book,action,transport)
    assert len(transport.calls)==1
    book.close()


def test_unknown_submission_survives_restart_and_blocks_retry(tmp_path):
    book,action=setup(tmp_path)
    assert execute(book,action,FakeTransport(error=True))['state']=='UNKNOWN_RECONCILE'
    book.close()
    book=LiveOrderJournal(tmp_path/'live.sqlite3',ACCOUNT,CONFIG)
    calls=FakeTransport()
    with pytest.raises(ValueError,match='Unused'):
        execute(book,action,calls)
    assert calls.calls==[]
    book.close()


def test_ed_is_is_not_accepted_or_retried_automatically(tmp_path):
    book,action=setup(tmp_path)
    result=execute(book,action,FakeTransport(dict(status='success',url='https://requires-human.example',data=dict(order_id='OWNED_ORDER'))))
    assert result['state']=='REQUIRES_EDIS_RECONCILIATION'
    assert 'requires-human' not in json.dumps(book.status())
    book.close()


def test_real_fills_are_deduplicated_and_manual_trades_not_adopted(tmp_path):
    book,action=setup(tmp_path)
    execute(book,action)
    orders,trades=broker_books(filled=4,status='PARTIAL')
    orders['orders'].append(dict(orders['orders'][0],order_id='MANUAL',order_identifier='manual',symbol='BERGEPAINT',token=2,traded_quantity=1))
    trades['trades'].append(dict(trades['trades'][0],order_id='MANUAL',trade_no='manual-fill',trade_quantity=1))
    assert book.reconcile_regular(action['id'],orders,trades)['state']=='PARTIAL'
    book.reconcile_regular(action['id'],orders,trades)
    assert book.rows('live_positions')[0]['quantity']==4 and len(book.rows('live_fills'))==1
    assert book.status()['nav'] is None and book.status()['loan_principal'] is None
    assert not book.status()['fees_complete']
    assert 'BERGEPAINT' not in json.dumps(book.rows('live_positions'))
    book.close()


def test_missing_trade_records_and_wrong_order_identity_roll_back_all_changes(tmp_path):
    book,action=setup(tmp_path)
    execute(book,action)
    orders,trades=broker_books()
    with pytest.raises(ValueError,match='disagree'):
        book.reconcile_regular(action['id'],orders,dict(trades=[]))
    assert book.rows('live_positions')==[]
    orders['orders'][0]['token']=2
    with pytest.raises(ValueError,match='differs'):
        book.reconcile_regular(action['id'],orders,trades)
    assert book.rows('live_fills')==[]
    book.close()


def test_conflicting_trade_ids_cannot_rewrite_owned_positions(tmp_path):
    book,action=filled_position(tmp_path)
    orders,trades=broker_books(price=101)
    with pytest.raises(ValueError,match='Conflicting'):
        book.reconcile_regular(action['id'],orders,trades)
    assert book.rows('live_positions')[0]['average_price']=='100'
    book.close()


def test_native_protection_requires_exact_active_long_enough_broker_group(tmp_path):
    book,entry=filled_position(tmp_path)
    action=book.protection('entry',now=TIME,valid_until='2026-10-25T15:30:00+05:30')
    execute(book,action,FakeTransport(dict(status='success',data=dict(order_id='OWNED_GTT'))))
    data=gtt(action)
    bad=deepcopy(data)
    bad['data'][0]['orders'][0]['expires_at']='2026-10-08T15:30:00+05:30'
    with pytest.raises(ValueError,match='short-lived'):
        book.reconcile_protection(action['id'],bad,now=LATER)
    assert book.rows('live_positions')[0]['protection_uncertain']
    result=book.reconcile_protection(action['id'],data,now=LATER)
    assert result['state']=='PROTECTED' and book.rows('live_positions')[0]['protection_id']=='OWNED_GTT'
    with pytest.raises(ValueError,match='cancellation'):
        book.regular(OrderIntent('sell','swing','TEST','SELL',10,100),SPEC,now=LATER,position_id='entry')
    book.close()


def test_broker_ack_id_is_not_blindly_assumed_to_be_gtt_group_id(tmp_path):
    book,entry=filled_position(tmp_path)
    action=book.protection('entry',now=TIME,valid_until='2026-10-25T15:30:00+05:30')
    execute(book,action,FakeTransport())
    with pytest.raises(ValueError,match='association'):
        book.reconcile_protection(action['id'],gtt(action),now=LATER)
    assert book.reconcile_protection(action['id'],gtt(action),now=LATER,confirmed_group_id='OWNED_GTT')['state']=='PROTECTED'
    book.close()


def test_protection_cancel_ack_does_not_allow_exit_until_books_confirm(tmp_path):
    book,entry=filled_position(tmp_path)
    protect=book.protection('entry',now=TIME,valid_until='2026-10-25T15:30:00+05:30')
    execute(book,protect,FakeTransport(dict(status='success',data=dict(order_id='OWNED_GTT'))))
    book.reconcile_protection(protect['id'],gtt(protect),now=LATER)
    cancel=book.cancellation(protect['id'],now=TIME)
    execute(book,cancel)
    orders,trades=broker_books()
    with pytest.raises(ValueError,match='not confirmed'):
        book.reconcile_cancel(cancel['id'],orders,gtt(protect),trades)
    assert book.rows('live_positions')[0]['protection_id']=='OWNED_GTT'
    assert book.reconcile_cancel(cancel['id'],orders,dict(data=[]),trades)['state']=='CANCELLED_CONFIRMED'
    assert book.exit_quantity('entry',10)==10
    book.close()


def test_possible_triggered_sell_blocks_cancel_reconciliation_and_oversell(tmp_path):
    book,entry=filled_position(tmp_path)
    protect=book.protection('entry',now=TIME,valid_until='2026-10-25T15:30:00+05:30')
    execute(book,protect,FakeTransport(dict(status='success',data=dict(order_id='OWNED_GTT'))))
    book.reconcile_protection(protect['id'],gtt(protect),now=LATER)
    cancel=book.cancellation(protect['id'],now=TIME)
    execute(book,cancel)
    orders,trades=broker_books()
    orders['orders'].append(dict(orders['orders'][0],order_id='POTENTIAL_TRIGGER',transaction_type='SELL',status='PENDING'))
    with pytest.raises(ValueError,match='triggered/manual'):
        book.reconcile_cancel(cancel['id'],orders,dict(data=[]),trades)
    assert book.rows('live_positions')[0]['protection_id']=='OWNED_GTT'
    book.close()


def test_cancellation_race_includes_fills_and_leaves_exact_remaining_position(tmp_path):
    book,entry=setup(tmp_path)
    execute(book,entry)
    orders,trades=broker_books(filled=2,status='PARTIAL')
    book.reconcile_regular(entry['id'],orders,trades)
    cancel=book.cancellation(entry['id'],now=TIME)
    execute(book,cancel)
    orders['orders'][0].update(status='CANCELLED',traded_quantity=3)
    trades['trades'].append(dict(trades['trades'][0],trade_no='race-fill',trade_quantity=1))
    book.reconcile_cancel(cancel['id'],orders,dict(data=[]),trades)
    assert book.rows('live_positions')[0]['quantity']==3
    book.close()


def test_actual_fees_and_charges_are_idempotent_not_modeled_as_confirmed(tmp_path):
    book,entry=filled_position(tmp_path)
    fill=book.rows('live_fills')[0]
    book.import_actual_fees(fill['fill_id'],20,'b'*64)
    book.import_actual_fees(fill['fill_id'],20,'b'*64)
    orders,trades=broker_books()
    book.reconcile_regular(entry['id'],orders,trades)
    assert book.status()['fees_complete']
    with pytest.raises(ValueError,match='revision'):
        book.import_actual_fees(fill['fill_id'],21,'b'*64)
    book.import_actual_charge('interest-2026-10-08',10,'interest','b'*64)
    book.import_actual_charge('interest-2026-10-08',10,'interest','b'*64)
    assert len(book.rows('live_charges'))==1
    book.close()


def test_pretrade_keeps_original_proportions_and_unknown_finance_blocks(tmp_path):
    book,action=setup(tmp_path)
    c=context()
    assert check_request(action,book,c,calendar=calendar(),now=TIME)['safe_to_dispatch']
    c['finance']=None
    with pytest.raises(ValueError,match='not NAV'):
        check_request(action,book,c,calendar=calendar(),now=TIME)
    book.close()


@pytest.mark.parametrize('change,reason',[
    ({'network_permissions_reviewed':False},'network'),({'as_of':'2026-10-08T10:14:00+05:30'},'Current'),
    ({'available_funds':100},'cash/margin'),({'mtf_terms_reviewed':False},'MTF'),
    ({'account_positions':[dict(symbol='OTHER',product='DELIVERY',quantity=1)]},'quantities'),
])
def test_pretrade_refuses_missing_permissions_stale_context_and_wrong_funds(tmp_path,change,reason):
    book,action=setup(tmp_path)
    c={**context(),**change}
    with pytest.raises(ValueError,match=reason):
        check_request(action,book,c,calendar=calendar(),now=TIME)
    book.close()


def test_real_risk_cap_uses_real_nav_not_virtual_reference(tmp_path):
    book,action=setup(tmp_path,quantity=2000)
    c=context()
    c['required_margin']=50000
    with pytest.raises(ValueError,match='risk ceiling'):
        check_request(action,book,c,calendar=calendar(),now=TIME)
    book.close()


def test_private_financial_statement_requires_account_date_and_source_digest(tmp_path):
    document=tmp_path/'broker-source.txt'
    document.write_text('synthetic source fixture, not a real statement')
    source=hashlib.sha256(document.read_bytes()).hexdigest()
    data={**context()['finance'],'source_document':str(document),'source_sha256':source}
    path=tmp_path/'finance.json'
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='Private'):
        load_financial_statement(path,ACCOUNT,now=TIME)
    path.chmod(0o600)
    assert load_financial_statement(path,ACCOUNT,now=TIME)['cash_balance']==100000
    document.write_text('changed')
    with pytest.raises(ValueError,match='digest'):
        load_financial_statement(path,ACCOUNT,now=TIME)


def test_mutation_transport_is_explicit_fixed_host_and_no_retry(tmp_path):
    class Response:
        status_code=200
        def json(self):return dict(status='success',data=dict(order_id='FAKE_ONLY'))
    class Session:
        calls=[]
        def request(self,*args,**kwargs):self.calls.append((args,kwargs));return Response()
        def close(self):pass
    client=RupeezyReadOnly('secret',Session())
    client._token='token'
    client._identity=dict(application_id='fixture',expected_user='fixture',expected_account=True)
    client._pace=lambda:None
    with pytest.raises(ValueError,match='Explicit'):
        RupeezyMutationTransport(client)
    transport=RupeezyMutationTransport(client,operator_enabled=True,clock=lambda:TIME)
    request=dict(method='POST',path='/trading/orders/regular',payload={'fixture':True})
    permit=dict(account=transport.account,operator_reviewed=True,
        request_hash=hashlib.sha256(encoded(request).encode()).hexdigest(),deadline=LATER)
    assert transport.dispatch(**request,permit=permit)['status']=='success'
    assert client._session.calls[0][1]['allow_redirects'] is False
    assert client._session.calls[0][0][1].startswith('https://vortex-api.rupeezy.in/v2/')
    with pytest.raises(ValueError,match='allowlist'):
        transport.dispatch('POST','/user/withdraw',None,permit)
    with pytest.raises(ValueError,match='permit'):
        transport.dispatch(**request,permit={**permit,'account':'c'*64})
    client.close()


@pytest.mark.parametrize('change,reason',[
    ({'account_as_of':'2026-10-08T10:14:30+05:30'},'snapshot window'),
    ({'protection_as_of':'2026-10-08T10:14:30+05:30'},'protection evidence'),
])
def test_later_quote_does_not_refresh_stale_account_evidence(tmp_path,change,reason):
    book,action=setup(tmp_path)
    with pytest.raises(ValueError,match=reason):
        check_request(action,book,{**context(),**change},calendar=calendar(),now=TIME)
    book.close()


def test_entry_liquidity_and_price_band_checks_are_not_bypassed(tmp_path):
    book,action=setup(tmp_path)
    c=context()
    c['quotes']['TEST']['ask_quantity']=50
    with pytest.raises(ValueError,match='safeguards'):
        check_request(action,book,c,calendar=calendar(),now=TIME)
    c=context()
    action=deepcopy(action)
    action['payload']['price']=150
    with pytest.raises(ValueError,match='price bands'):
        check_request(action,book,c,calendar=calendar(),now=TIME)
    book.close()


def test_tampered_and_future_validation_packets_never_reach_transport(tmp_path):
    book,action=setup(tmp_path)
    calls=FakeTransport()
    bad=deepcopy(action)
    bad['payload']['quantity']=99
    with book.db:
        book.put('live_actions',action['id'],bad)
    with pytest.raises(ValueError,match='integrity'):
        execute(book,bad,calls)
    assert calls.calls==[]
    with book.db:
        book.put('live_actions',action['id'],action)
    with pytest.raises(ValueError,match='future-dated'):
        book.execute(action['id'],action['digest'],now=TIME,
            validate=lambda a:dict(account=ACCOUNT,as_of=LATER,safe_to_dispatch=True),transport=calls)
    assert calls.calls==[] and book.get('live_actions',action['id'])['state']=='AWAITING_OPERATOR'
    book.close()


def test_prepared_exit_reserves_ownership_before_another_exit_can_be_prepared(tmp_path):
    book,entry=filled_position(tmp_path)
    first=book.regular(OrderIntent('exit-one','swing','TEST','SELL',10,100),SPEC,now=LATER,position_id='entry')
    assert book.exit_quantity('entry',10,action_id=first['id'])==10
    with pytest.raises(ValueError,match='remaining regular'):
        book.regular(OrderIntent('exit-two','swing','TEST','SELL',10,100),SPEC,now=LATER,position_id='entry')
    with pytest.raises(ValueError,match='Competing'):
        book.protection('entry',now=LATER,valid_until='2026-10-25T15:30:00+05:30')
    assert book.abandon_preview(first['id'])['state']=='ABANDONED_PREVIEW'
    assert book.exit_quantity('entry',10)==10
    with pytest.raises(ValueError,match='unsubmitted'):
        book.abandon_preview(entry['id'])
    book.close()


def test_etf_cash_only_latch_survives_nav_falling_back_below_threshold(tmp_path):
    book=LiveOrderJournal(tmp_path/'live.sqlite3',ACCOUNT,CONFIG)
    action=book.regular(OrderIntent('etf-entry','etf','TEST','BUY',10,100,product='DELIVERY'),SPEC,now=TIME)
    c=context()
    c['finance']['cash_balance']=c['available_funds']=2000000
    assert check_request(action,book,c,calendar=calendar(),now=TIME)['safe_to_dispatch']
    assert book.get('live_meta','etf_cash_only_since')
    c=context()
    assert check_request(action,book,c,calendar=calendar(),now=TIME)['safe_to_dispatch']
    mtf=book.regular(OrderIntent('etf-mtf','etf','TEST','BUY',10,100),SPEC,now=TIME)
    with pytest.raises(ValueError,match='funding latch'):
        check_request(mtf,book,c,calendar=calendar(),now=TIME)
    book.close()


def test_additional_partial_fills_invalidate_old_native_protection_quantity(tmp_path):
    book,entry=setup(tmp_path)
    execute(book,entry)
    orders,trades=broker_books(filled=4,status='PARTIAL')
    book.reconcile_regular(entry['id'],orders,trades)
    protect=book.protection('entry',now=TIME,valid_until='2026-10-25T15:30:00+05:30')
    execute(book,protect,FakeTransport(dict(status='success',data=dict(order_id='OWNED_GTT'))))
    data=gtt(protect)
    book.reconcile_protection(protect['id'],data,now=LATER)
    orders['orders'][0].update(status='EXECUTED',traded_quantity=10)
    trades['trades'].append(dict(trades['trades'][0],trade_no='additional-fill',trade_quantity=6))
    book.reconcile_regular(entry['id'],orders,trades)
    position=book.get('live_positions','entry')
    assert position['quantity']==10 and position['protection_uncertain']
    with pytest.raises(ValueError,match='replacement'):
        book.reconcile_protection(protect['id'],data,now=LATER)
    with pytest.raises(ValueError,match='Prior protection'):
        book.protection('entry',now=LATER,valid_until='2026-10-25T15:30:00+05:30')
    assert book.cancellation(protect['id'],now=LATER)['kind']=='cancel_protection'
    book.close()
