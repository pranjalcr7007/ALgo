from copy import deepcopy

import pandas as pd
import pytest

from nifty_strategy.operator_workflow import OperatorQueue,regular_payload,swing_protection_preview
from nifty_strategy.production import OrderIntent

TIME='2026-10-08T10:15:00+05:30'
SPEC=dict(verified=True,exchange='NSE_EQ',series='EQ',instrument_name='EQUITIES',isin='TESTISIN',
    token=1,tick_inr=.05,lot_size=1)
INTENT=OrderIntent('test-intent','swing','TEST','BUY',10,100)


def ticket(queue,*,basis='reconciled_broker_ledger'):
    return queue.prepare(INTENT,SPEC,now=TIME,config={'fixture':True},account_fingerprint='a'*64,sizing_basis=basis)


def release(t):
    return dict(status='production_release_ready',entry_permission=True,blockers=[],as_of=TIME,
        account_fingerprint=t['account_fingerprint'],config_hash=t['config_hash'])


def test_prepare_has_no_transport_and_prices_lots_are_explicit(tmp_path):
    q=OperatorQueue(tmp_path/'operator.sqlite3')
    t=ticket(q)
    assert t['state']=='AWAITING_REVIEW'
    assert t['request']['quantity']==10 and t['request']['variety']=='RL' and t['request']['is_amo'] is False
    assert 'gtt' not in t['request']
    with pytest.raises(ValueError,match='tick'):
        regular_payload(OrderIntent('bad','swing','TEST','BUY',10,100.01),SPEC)
    with pytest.raises(ValueError,match='lot'):
        regular_payload(INTENT,{**SPEC,'lot_size':3})
    q.close()


def test_exact_digest_expiry_and_approval_are_not_silent_defaults(tmp_path):
    q=OperatorQueue(tmp_path/'operator.sqlite3')
    t=ticket(q)
    with pytest.raises(ValueError,match='digest'):
        q.approve(t['ticket_id'],'b'*64,now=TIME)
    with pytest.raises(ValueError,match='expired'):
        q.approve(t['ticket_id'],t['digest'],now='2026-10-08T10:15:31+05:30')
    with pytest.raises(ValueError,match='unused'):
        q.submit_reviewed(t['ticket_id'],t['digest'],now=TIME,release=release(t),transport=lambda *a:None)
    q.close()


def test_paper_sizing_and_current_blocked_release_cannot_reach_transport(tmp_path):
    q=OperatorQueue(tmp_path/'operator.sqlite3')
    t=ticket(q,basis='paper_hypothesis')
    q.approve(t['ticket_id'],t['digest'],now=TIME)
    calls=[]
    with pytest.raises(ValueError,match='release'):
        q.submit_reviewed(t['ticket_id'],t['digest'],now=TIME,release={'status':'production_release_blocked'},transport=lambda *a:calls.append(a))
    with pytest.raises(ValueError,match='Paper sizing'):
        q.submit_reviewed(t['ticket_id'],t['digest'],now=TIME,release=release(t),transport=lambda *a:calls.append(a))
    assert calls==[]
    q.close()


def test_single_fake_acceptance_is_not_a_fill_or_reusable_approval(tmp_path):
    q=OperatorQueue(tmp_path/'operator.sqlite3')
    t=ticket(q)
    q.approve(t['ticket_id'],t['digest'],now=TIME)
    calls=[]
    def fake(method,path,payload):
        assert q.get(t['ticket_id'])['state']=='DISPATCHING_RECONCILE_BEFORE_RETRY'
        calls.append((method,path,payload))
        return {'status':'Success','data':{'order_id':'FAKE_BROKER_ONLY'}}
    result=q.submit_reviewed(t['ticket_id'],t['digest'],now=TIME,release=release(t),transport=fake)
    assert result['state']=='ACCEPTED_NOT_A_FILL' and len(calls)==1
    with pytest.raises(ValueError,match='unused'):
        q.submit_reviewed(t['ticket_id'],t['digest'],now=TIME,release=release(t),transport=fake)
    with pytest.raises(ValueError,match='already'):
        q.prepare(INTENT,SPEC,now='2026-10-08T10:16:00+05:30',config={'fixture':True},
            account_fingerprint='a'*64,sizing_basis='reconciled_broker_ledger')
    q.close()


def test_corrupt_packet_cannot_keep_an_old_approval_digest(tmp_path):
    q=OperatorQueue(tmp_path/'operator.sqlite3')
    t=ticket(q)
    q.approve(t['ticket_id'],t['digest'],now=TIME)
    row=q.db.execute('SELECT payload FROM operator_tickets WHERE id=?',(t['ticket_id'],)).fetchone()[0]
    changed=row.replace('"quantity": 10','"quantity": 100')
    assert changed!=row
    q.db.execute('UPDATE operator_tickets SET payload=? WHERE id=?',(changed,t['ticket_id']))
    q.db.commit()
    with pytest.raises(ValueError,match='integrity'):
        q.get(t['ticket_id'])
    q.close()


def test_timeout_uncertainty_persists_across_restart_and_never_retries(tmp_path):
    path=tmp_path/'operator.sqlite3'
    q=OperatorQueue(path)
    t=ticket(q)
    q.approve(t['ticket_id'],t['digest'],now=TIME)
    def timeout(*args):
        raise TimeoutError('not echoed')
    assert q.submit_reviewed(t['ticket_id'],t['digest'],now=TIME,release=release(t),transport=timeout)['state']=='UNKNOWN_RECONCILE'
    q.close()
    q=OperatorQueue(path)
    calls=[]
    with pytest.raises(ValueError,match='unused'):
        q.submit_reviewed(t['ticket_id'],t['digest'],now=TIME,release=release(t),transport=lambda *a:calls.append(a))
    assert calls==[]
    q.close()


def test_uncertain_regular_order_requires_exact_identity_match(tmp_path):
    q=OperatorQueue(tmp_path/'operator.sqlite3')
    t=ticket(q)
    q.approve(t['ticket_id'],t['digest'],now=TIME)
    q.submit_reviewed(t['ticket_id'],t['digest'],now=TIME,release=release(t),transport=lambda *a:{})
    assert q.reconcile_regular(t['ticket_id'],{'orders':[]})['state']=='UNKNOWN_RECONCILE'
    row=dict(order_identifier=INTENT.intent_id,order_id='FAKE_ONLY',exchange='NSE_EQ',token=1,
        product='MTF',transaction_type='BUY',total_quantity=10)
    with pytest.raises(ValueError,match='differs'):
        q.reconcile_regular(t['ticket_id'],{'orders':[{**row,'token':2}]})
    assert q.reconcile_regular(t['ticket_id'],{'orders':[row]})['state']=='ACCEPTED_NOT_A_FILL'
    q.close()


def test_protection_preview_uses_filled_quantity_and_refuses_competing_group():
    p=dict(strategy='swing',quantity=4,stop=94,target=106,product='MTF',acknowledged_protection=None)
    request=swing_protection_preview(p,SPEC)
    assert request['transaction_type']=='SELL' and request['gtt_trigger_type']=='oco'
    assert request['stoploss']['quantity']==request['profit']['quantity']==4
    assert request['stoploss']['price']<request['stoploss']['trigger_price']
    with pytest.raises(ValueError,match='cancellation'):
        swing_protection_preview({**p,'acknowledged_protection':'existing'},SPEC)
    with pytest.raises(ValueError,match='identity'):
        swing_protection_preview(p,{**SPEC,'series':'BE'})
    with pytest.raises(ValueError,match='token'):
        swing_protection_preview(p,{**SPEC,'token':True})
    with pytest.raises(ValueError,match='lot'):
        swing_protection_preview(p,{**SPEC,'lot_size':3})
    with pytest.raises(ValueError,match='product'):
        swing_protection_preview({**p,'product':'INTRADAY'},SPEC)


@pytest.mark.parametrize('change',[
    {'account_fingerprint':'b'*64},{'config_hash':'b'*64},{'as_of':'2026-10-08T10:14:00+05:30'},
])
def test_old_or_wrong_release_cannot_authorize_even_a_fake_transport(tmp_path,change):
    q=OperatorQueue(tmp_path/'operator.sqlite3')
    t=ticket(q)
    q.approve(t['ticket_id'],t['digest'],now=TIME)
    calls=[]
    with pytest.raises(ValueError):
        q.submit_reviewed(t['ticket_id'],t['digest'],now=TIME,release={**release(t),**change},transport=lambda *a:calls.append(a))
    assert calls==[]
    q.close()
