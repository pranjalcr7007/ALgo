"""Recover native exits from explicit links or a bounded broker-origin order delta."""
import re

import pandas as pd

from .execution import decimal
from .live_signals import stamp


def trigger_time(leg):
    return stamp(leg.get('triggered_at',leg.get('trigerred_at')))


def broker_created_at(order):
    value=pd.Timestamp(order['order_created_at'])
    return value.tz_localize('Asia/Kolkata') if value.tzinfo is None else stamp(value)


def reverse_link(order,group,leg):
    group_ids=[order.get(k) for k in ('gtt_group_id','parent_gtt_id') if order.get(k) is not None]
    leg_ids=[order.get(k) for k in ('gtt_leg_id',) if order.get(k) is not None]
    return bool(group_ids or leg_ids) and all(v==group['id'] for v in group_ids) and all(v==leg['id'] for v in leg_ids)


def delta_candidates(protection,position,leg,orderbook,snapshot,*,now):
    """A matching manual order is insufficient: broker GTT/GTD origin is required.

    An unavailable origin, stale baseline or multiple candidates remains unresolved.
    """
    if not snapshot or snapshot.get('group_id')!=protection['broker_id']:
        return []
    trigger=trigger_time(leg)
    if not stamp(snapshot['as_of'])<=trigger<=stamp(now):return []
    if (trigger-stamp(snapshot['as_of'])).total_seconds()>30:return []
    request=protection['payload']
    candidates=[]
    for order in orderbook['orders']:
        if (order.get('order_id') in snapshot['order_ids'] or order.get('order_identifier') not in (None,'','-1')
                or any(order.get(k)!=request[k] for k in ('exchange','token','product','transaction_type'))
                or order.get('symbol')!=position['symbol'] or order.get('variety')!=leg['variety']
                or order.get('total_quantity')!=leg['quantity']):
            continue
        # This checks a broker-reported source, never a client-side guess from prices.
        if not re.search(r'(^|[^A-Z])(GTT|GTD|GTC|OCO)([^A-Z]|$)',str(order.get('initiated_by','')).upper()):
            continue
        try:
            created=broker_created_at(order)
            if not trigger-pd.Timedelta(seconds=1)<=created<=min(stamp(now),trigger+pd.Timedelta(seconds=30)):
                continue
            if decimal(order['order_price'])!=decimal(leg['price']):continue
        except (ValueError,TypeError,KeyError):
            continue
        candidates.append(order)
    return candidates
