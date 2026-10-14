"""Verified notifications and read-only reconciliation; never submits orders."""
import hashlib
import hmac
import json
import math

import pandas as pd

from .rupeezy_readonly import BrokerCheckError, margin_payload, numeric_fields
from .trading_runtime import BookQuote


class InstrumentQuoteUnavailable(ValueError):
    """Only this instrument's executable quote is missing or stale."""


def verify_postback(raw_body, signature, secret, expected_client):
    if not isinstance(raw_body, bytes) or len(raw_body)>1024*1024 or not isinstance(signature,str):
        raise BrokerCheckError('invalid_postback_envelope')
    expected = hmac.new(secret.encode(),raw_body,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.lower(),expected):
        raise BrokerCheckError('postback_signature_invalid')
    try:
        body=json.loads(raw_body)
    except (ValueError,UnicodeDecodeError):
        raise BrokerCheckError('postback_json_invalid') from None
    if not isinstance(body,dict):
        raise BrokerCheckError('postback_schema_invalid')
    if body.get('client_code')!=expected_client or body.get('type') not in {'order','trade','sl_trigger','gtt_order','position_conversion'}:
        raise BrokerCheckError('postback_identity_or_type_invalid')
    data = body.get('data')
    if not isinstance(data,dict) or not data.get('order_id'):
        raise BrokerCheckError('postback_schema_invalid')
    # Postbacks can contain cumulative quantities and different price units.
    # They trigger a tradebook refresh, never a fabricated incremental fill.
    return dict(type=body['type'],order_id=data['order_id'],needs_tradebook_reconciliation=True)


def normalized_trades(body, *, orderbook=None):
    rows = body.get('trades')
    if not isinstance(rows,list):
        raise BrokerCheckError('tradebook_schema_invalid')
    output,seen,order_index,joined = [],{},{},{}
    if orderbook is not None:
        orders=orderbook.get('orders')
        if not isinstance(orders,list):
            raise BrokerCheckError('trade_orderbook_schema_invalid')
        for order in orders:
            if not isinstance(order,dict) or not isinstance(order.get('order_id'),str) or not order['order_id']:
                raise BrokerCheckError('trade_orderbook_identity_invalid')
            if order['order_id'] in order_index:
                raise BrokerCheckError('ambiguous_trade_order_identity')
            order_index[order['order_id']]=order
    for row in rows:
        if not isinstance(row,dict) or not all(row.get(k) for k in ('order_id','trade_no','traded_at')):
            raise BrokerCheckError('trade_identity_missing')
        row=row.copy()
        if orderbook is not None:
            order=order_index.get(row['order_id'])
            if order is None:
                raise BrokerCheckError('trade_order_identity_unresolved')
            # The current broker can return only execution fields. Resolve identity
            # by exact unique order ID, never by guessing from a position/symbol.
            for field in ('exchange','symbol','product','transaction_type'):
                if not isinstance(order.get(field),str) or not order[field]:
                    raise BrokerCheckError('trade_order_identity_incomplete')
                if row.get(field) and row[field]!=order[field]:
                    raise BrokerCheckError('trade_order_identity_conflict')
                row[field]=order[field]
            filled=order.get('traded_quantity')
            if type(filled) is not int or filled<0:
                raise BrokerCheckError('trade_order_filled_quantity_unknown')
            joined[row['order_id']]=filled
        if not all(row.get(k) for k in ('exchange','symbol','product')):
            raise BrokerCheckError('trade_identity_missing')
        q,p = row.get('trade_quantity'),row.get('trade_price')
        if type(q) is not int or q<=0 or isinstance(p,bool) or not isinstance(p,(int,float)) or not math.isfinite(p) or p<=0:
            raise BrokerCheckError('trade_quantity_or_price_invalid')
        if row.get('transaction_type') not in {'BUY','SELL'}:
            raise BrokerCheckError('trade_side_invalid')
        try:
            time=pd.Timestamp(row['traded_at'])
            if pd.isna(time):
                raise ValueError
        except (ValueError,TypeError):
            raise BrokerCheckError('trade_time_invalid') from None
        if time.tzinfo is None:
            time = time.tz_localize('Asia/Kolkata')
        key = f'{row["exchange"]}:{time.date()}:{row["trade_no"]}'
        record = dict(fill_id=key,broker_order_id=row['order_id'],symbol=row['symbol'],product=row['product'],
            side=row['transaction_type'],quantity=q,price=p,timestamp=time.isoformat(),
            fees=None,source='BROKER_READ_ONLY_NOT_APPLIED_TO_PAPER_LEDGER')
        if key in seen and seen[key]!=record:
            raise BrokerCheckError('conflicting_duplicate_trade')
        if key not in seen:
            output.append(record)
            seen[key]=record
    for order_id,filled in joined.items():
        if sum(t['quantity'] for t in output if t['broker_order_id']==order_id)>filled:
            raise BrokerCheckError('trade_order_quantities_inconsistent_refresh_required')
    return output


def audit_broker(client):
    result = dict(orders_sent=0,live_enabled=False,checks={})
    orderbook=None
    for name,path in [('funds','/user/funds'),('holdings','/trading/portfolio/holdings'),
            ('positions','/trading/portfolio/positions'),('orders','/trading/orders'),
            ('trades','/trading/trades'),('gtt','/trading/orders/gtt')]:
        try:
            body = client.request('GET',path)
            data = body.get('data',body)
            if name=='funds':
                result['checks'][name]=dict(status='ok',**numeric_fields(data.get('nse',{}),['net_available','total_utilization']))
            elif name=='trades':
                result['checks'][name]=dict(status='ok',records=len(normalized_trades(body,orderbook=orderbook)),financial_fills_imported=False)
            elif name=='orders':
                if not isinstance(body.get('orders'),list):
                    raise BrokerCheckError('orderbook_schema_invalid')
                orderbook=body
                result['checks'][name]=dict(status='ok',records=len(body['orders']))
            elif name=='positions':
                if not isinstance(data,dict) or not isinstance(data.get('net'),list):
                    raise BrokerCheckError('positions_schema_invalid')
                result['checks'][name]=dict(status='ok',records=len(data['net']))
            else:
                if not isinstance(data,list):
                    raise BrokerCheckError('holdings_or_gtt_schema_invalid')
                result['checks'][name]=dict(status='ok',records=len(data))
        except BrokerCheckError as exc:
            result['checks'][name]=dict(status='failed',reason=str(exc))
        except (ValueError,TypeError,KeyError,AttributeError):
            result['checks'][name]=dict(status='failed',reason='broker_schema_invalid')
    result['status']='read_only_audit_with_gaps' if any(v['status']!='ok' for v in result['checks'].values()) else 'read_only_audit_complete'
    return result


def quote_from_tick(row,symbol,*,price_band_scale=None,allow_missing_price_bands=False):
    if price_band_scale is None or not math.isfinite(price_band_scale) or price_band_scale<=0:
        raise ValueError('Price-band encoding must be independently verified')
    depth = json.loads(row['depth_json'])
    bid,ask = depth['buy'][0],depth['sell'][0]
    raw_low,raw_high=row.get('dpr_low'),row.get('dpr_high')
    if raw_low in (None,0) and raw_high in (None,0):
        if not allow_missing_price_bands or isinstance(raw_low,bool) or isinstance(raw_high,bool):
            raise ValueError('Broker circuit limits unavailable')
        low=high=None
    else:
        if raw_low is None or raw_high is None or isinstance(raw_low,bool) or isinstance(raw_high,bool):
            raise ValueError('Partial or malformed broker circuit limits')
        low,high=raw_low*price_band_scale,raw_high*price_band_scale
        if not all(math.isfinite(v) for v in (low,high,bid['price'],ask['price'])) or not 0<low<=bid['price']<=ask['price']<=high:
            raise ValueError('Broker price-band units disagree with the executable book')
    observed = pd.Timestamp(row['received_unix_ns'],unit='ns',tz='UTC').tz_convert('Asia/Kolkata')
    updated = pd.Timestamp(row['last_update_time'],unit='s',tz='UTC').tz_convert('Asia/Kolkata')
    return BookQuote(symbol,bid['price'],ask['price'],bid['quantity'],ask['quantity'],row['volume'],
        updated.isoformat(),observed.isoformat(),low,high)


class ReadOnlyMarginEstimator:
    def __init__(self,client,instruments):
        self.client,self.instruments=client,instruments

    def __call__(self,symbol,product,quantity,price,_observed_at):
        spec=self.instruments[symbol]
        if spec.get('verified') is not True:
            raise ValueError('Current instrument/tick verification required')
        body=self.client.request('POST','/margins/order',payload=margin_payload(
            spec['token'],price,product,spec['tick_inr'],quantity))
        values=numeric_fields(body.get('data',body),['required_margin'])
        if values.get('required_margin',0)<=0:
            raise ValueError('Broker returned no positive margin estimate')
        return dict(verified=True,as_of=pd.Timestamp.now(tz='Asia/Kolkata').isoformat(),**values,
            principal_is_paper_estimate_not_broker_loan_confirmation=True)
