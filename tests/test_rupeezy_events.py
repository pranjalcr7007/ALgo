import hashlib
import hmac
import json

import pytest

from nifty_strategy.rupeezy_events import audit_broker, normalized_trades, verify_postback
from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly


def signed(body):
    raw=json.dumps(body).encode()
    return raw,hmac.new(b'secret',raw,hashlib.sha256).hexdigest()


def test_postback_is_authenticated_reconciliation_hint_not_incremental_fill():
    raw,signature=signed(dict(type='trade',client_code='EXPECTED',data=dict(order_id='o1',traded_quantity=500,traded_price=40020)))
    result=verify_postback(raw,signature.upper(),'secret','EXPECTED')
    assert result==dict(type='trade',order_id='o1',needs_tradebook_reconciliation=True)
    with pytest.raises(BrokerCheckError,match='signature'):
        verify_postback(raw+b' ',signature,'secret','EXPECTED')
    with pytest.raises(BrokerCheckError,match='identity'):
        verify_postback(raw,signature,'secret','OTHER')


def trade(**changes):
    return dict(order_id='o1',trade_no='t1',exchange='NSE_EQ',symbol='TEST',product='MTF',
        traded_at='2026-10-07 10:15:00',trade_quantity=10,trade_price=100,transaction_type='BUY',**changes)


def test_tradebook_ids_are_deduplicated_and_fees_not_invented():
    row=trade()
    result=normalized_trades(dict(trades=[row,row]))
    assert len(result)==1 and result[0]['quantity']==10
    assert result[0]['fees'] is None
    assert result[0]['fill_id']=='NSE_EQ:2026-10-07:t1'
    with pytest.raises(BrokerCheckError,match='conflicting'):
        normalized_trades(dict(trades=[row,{**row,'trade_price':101}]))


def compact_tradebook():
    row=trade()
    return dict(trades=[{k:row[k] for k in ('order_id','trade_no','traded_at','trade_quantity','trade_price')}])


def matching_orderbook(**changes):
    order=dict(order_id='o1',exchange='NSE_EQ',symbol='TEST',product='MTF',
        transaction_type='BUY',traded_quantity=10)
    return dict(orders=[{**order,**changes}])


def test_compact_execution_joins_only_unique_order_identity_without_inventing_fees():
    result=normalized_trades(compact_tradebook(),orderbook=matching_orderbook())
    assert result==normalized_trades(dict(trades=[trade()]))
    assert result[0]['fees'] is None
    with pytest.raises(BrokerCheckError,match='identity_missing'):
        normalized_trades(compact_tradebook())


def test_order_identity_conflicts_and_ambiguous_joins_are_rejected():
    with pytest.raises(BrokerCheckError,match='identity_conflict'):
        normalized_trades(dict(trades=[trade()]),orderbook=matching_orderbook(symbol='OTHER'))
    book=matching_orderbook()
    book['orders']*=2
    with pytest.raises(BrokerCheckError,match='ambiguous'):
        normalized_trades(compact_tradebook(),orderbook=book)
    with pytest.raises(BrokerCheckError,match='unresolved'):
        normalized_trades(compact_tradebook(),orderbook={'orders':[]})


def test_lagging_orderbook_requires_refresh_not_assumed_fill_confirmation():
    with pytest.raises(BrokerCheckError,match='refresh_required'):
        normalized_trades(compact_tradebook(),orderbook=matching_orderbook(traded_quantity=0))


def test_error_on_holdings_is_not_converted_to_empty_account():
    class Client:
        def request(self,method,path):
            if path.endswith('holdings'):
                raise BrokerCheckError('broker_rejected_request')
            return {'data':{}}
    audit=audit_broker(Client())
    assert audit['checks']['holdings']['status']=='failed'
    assert 'records' not in audit['checks']['holdings']
    assert audit['orders_sent']==0


@pytest.mark.parametrize('method,path',[
    ('POST','/trading/orders/regular'),('POST','/trading/orders/gtt'),
    ('DELETE','/trading/orders/gtt/test'),('PUT','/trading/orders/regular/test'),
])
def test_new_readonly_event_endpoints_do_not_enable_order_mutations(method,path):
    client=RupeezyReadOnly('secret')
    with pytest.raises(BrokerCheckError,match='not_read_only'):
        client.request(method,path)
    client.close()
