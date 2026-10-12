"""Durable, per-request operator reviews. No automatic signal-to-live-order path."""
from dataclasses import asdict
from decimal import Decimal,ROUND_CEILING
import hashlib
import hmac
import json
from pathlib import Path
import sqlite3

import pandas as pd

from .execution import decimal,encoded
from .live_signals import stamp


def regular_payload(intent,spec):
    intent.validate()
    if (spec.get('verified') is not True or spec.get('exchange')!='NSE_EQ'
            or spec.get('series')!='EQ' or spec.get('instrument_name')!='EQUITIES' or not spec.get('isin')):
        raise ValueError('Reviewed EQ identity required')
    if type(spec.get('token')) is not int or spec['token']<=0:
        raise ValueError('Reviewed instrument token required')
    tick=decimal(spec['tick_inr'])
    if tick<=0 or decimal(intent.limit_price)%tick:
        raise ValueError('Limit price must be an exact reviewed tick multiple')
    lot=spec.get('lot_size')
    if type(lot) is not int or lot<1 or intent.quantity%lot:
        raise ValueError('Quantity must match reviewed lot units')
    return dict(exchange='NSE_EQ',token=spec['token'],transaction_type=intent.side,product=intent.product,
        variety='RL',quantity=intent.quantity,price=intent.limit_price,trigger_price=0,
        disclosed_quantity=0,validity='DAY',is_amo=False,order_identifier=intent.intent_id)


def swing_protection_preview(position,spec):
    quantity=position['quantity']
    if position.get('strategy')!='swing' or type(quantity) is not int or quantity<=0:
        raise ValueError('Filled swing quantity required')
    if position.get('acknowledged_protection'):
        raise ValueError('Prior protection must be cancellation-confirmed before replacement')
    tick=decimal(spec['tick_inr'])
    if (tick<=0 or spec.get('verified') is not True or spec.get('exchange')!='NSE_EQ'
            or spec.get('series')!='EQ' or spec.get('instrument_name')!='EQUITIES' or not spec.get('isin')):
        raise ValueError('Verified EQ identity and INR tick required')
    if type(spec.get('token')) is not int or spec['token']<=0:
        raise ValueError('Reviewed instrument token required')
    lot=spec.get('lot_size')
    if type(lot) is not int or lot<1 or quantity%lot:
        raise ValueError('Filled quantity must match reviewed lot units')
    if position.get('product') not in {'MTF','DELIVERY'}:
        raise ValueError('Reviewed position product required')
    stop=(decimal(position['stop'])/tick).to_integral_value(rounding=ROUND_CEILING)*tick
    target=(decimal(position['target'])/tick).to_integral_value(rounding=ROUND_CEILING)*tick
    if not 0<stop-2*tick<stop<target:
        raise ValueError('Invalid tick-rounded protection')
    return dict(exchange='NSE_EQ',token=spec['token'],transaction_type='SELL',product=position['product'],
        gtt_trigger_type='oco',
        stoploss=dict(quantity=quantity,price=float(stop-2*tick),trigger_price=float(stop),variety='RL'),
        profit=dict(quantity=quantity,price=float(target),trigger_price=float(target),variety='RL'))


class OperatorQueue:
    """A reviewed packet is not authorization inferred from a strategy signal."""
    def __init__(self,path):
        path=Path(path)
        if path.is_symlink():
            raise ValueError('Operator journal symlink refused')
        path.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
        self.db=sqlite3.connect(path)
        path.chmod(0o600)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS operator_tickets (id TEXT PRIMARY KEY,payload TEXT NOT NULL,state TEXT NOT NULL,broker_id TEXT)')
        self.db.commit()

    def prepare(self,intent,spec,*,now,config,account_fingerprint,sizing_basis='paper_hypothesis'):
        when=stamp(now)
        if sizing_basis not in {'paper_hypothesis','reconciled_broker_ledger'}:
            raise ValueError('Explicit sizing basis required')
        if len(account_fingerprint)!=64 or any(c not in '0123456789abcdef' for c in account_fingerprint):
            raise ValueError('Verified account fingerprint required')
        packet=dict(intent=asdict(intent),request=regular_payload(intent,spec),
            instrument=dict(isin=spec['isin'],tick_inr=spec['tick_inr'],lot_size=spec['lot_size']),
            config_hash=hashlib.sha256(encoded(config).encode()).hexdigest(),account_fingerprint=account_fingerprint,
            sizing_basis=sizing_basis,created_at=when.isoformat(),
            expires_at=(when+pd.Timedelta(seconds=30 if intent.side=='BUY' else 300)).isoformat(),
            warning='Preview only; no broker order or installed protective order exists.')
        digest=hashlib.sha256(encoded(packet).encode()).hexdigest()
        ticket=dict(ticket_id=digest[:40],digest=digest,**packet)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            for previous in self.list():
                if previous['intent']['intent_id']==intent.intent_id and previous['ticket_id']!=ticket['ticket_id']:
                    refreshable=(previous['state'] in {'AWAITING_REVIEW','APPROVED_ONCE'}
                        and stamp(previous['expires_at'])<when)
                    if not refreshable:
                        raise ValueError('This intent already has an active or attempted ticket; reconcile it first')
            self.db.execute('INSERT OR IGNORE INTO operator_tickets VALUES (?,?,?,NULL)',
                (ticket['ticket_id'],encoded(ticket),'AWAITING_REVIEW'))
        return self.get(ticket['ticket_id'])

    def get(self,ticket_id):
        row=self.db.execute('SELECT payload,state,broker_id FROM operator_tickets WHERE id=?',(ticket_id,)).fetchone()
        if not row:
            raise ValueError('Unknown operator ticket')
        packet=json.loads(row[0])
        signed={k:v for k,v in packet.items() if k not in {'ticket_id','digest'}}
        digest=hashlib.sha256(encoded(signed).encode()).hexdigest()
        if packet.get('digest')!=digest or packet.get('ticket_id')!=digest[:40] or packet['ticket_id']!=ticket_id:
            raise ValueError('Operator packet digest failed integrity validation')
        return dict(packet,state=row[1],broker_order_id=row[2])

    def list(self):
        return [self.get(r[0]) for r in self.db.execute('SELECT id FROM operator_tickets ORDER BY id')]

    def _validate(self,ticket,digest,now):
        if not isinstance(digest,str) or not hmac.compare_digest(ticket['digest'],digest):
            raise ValueError('Operator digest does not match the exact reviewed packet')
        if not stamp(ticket['created_at'])<=stamp(now)<=stamp(ticket['expires_at']):
            raise ValueError('Review expired or future-dated; prepare a fresh packet')

    def approve(self,ticket_id,digest,*,now):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            ticket=self.get(ticket_id)
            self._validate(ticket,digest,now)
            if ticket['state']!='AWAITING_REVIEW':
                raise ValueError('Ticket has already been reviewed or attempted')
            self.db.execute('UPDATE operator_tickets SET state=? WHERE id=?',('APPROVED_ONCE',ticket_id))
        return self.get(ticket_id)

    def submit_reviewed(self,ticket_id,digest,*,now,release,transport):
        """Transport is explicitly injected by the operator, never by the signal engine.

        The current release checker cannot issue a ready certificate. This boundary
        is tested with fake transports; no live transport is provided to the CLI.
        """
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            ticket=self.get(ticket_id)
            self._validate(ticket,digest,now)
            if ticket['state']!='APPROVED_ONCE':
                raise ValueError('No unused per-packet operator approval; do not retry uncertain sends')
            if (release.get('status')!='production_release_ready' or release.get('entry_permission') is not True
                    or release.get('blockers')!=[] or not 0<=(stamp(now)-stamp(release['as_of'])).total_seconds()<=30):
                raise ValueError('Fresh verified production release is required')
            if (ticket['sizing_basis']!='reconciled_broker_ledger' or release.get('account_fingerprint')!=ticket['account_fingerprint']
                    or release.get('config_hash')!=ticket['config_hash']):
                raise ValueError('Paper sizing or mismatched account/config cannot authorize a real order')
            self.db.execute('UPDATE operator_tickets SET state=? WHERE id=?',('DISPATCHING_RECONCILE_BEFORE_RETRY',ticket_id))
        try:
            body=transport('POST','/trading/orders/regular',ticket['request'])
        except Exception:
            with self.db:
                self.db.execute('UPDATE operator_tickets SET state=? WHERE id=?',('UNKNOWN_RECONCILE',ticket_id))
            return self.get(ticket_id)
        success=isinstance(body,dict) and str(body.get('status','')).casefold()=='success'
        broker_id=body.get('data',{}).get('order_id') if success and isinstance(body.get('data'),dict) else None
        # A redirect/E-DIS requirement or incomplete response is not a confirmed order.
        if not isinstance(broker_id,str) or not broker_id or body.get('url'):
            state='UNKNOWN_RECONCILE'
            broker_id=None
        else:
            state='ACCEPTED_NOT_A_FILL'
        with self.db:
            self.db.execute('UPDATE operator_tickets SET state=?,broker_id=? WHERE id=?',(state,broker_id,ticket_id))
        return self.get(ticket_id)

    def reconcile_regular(self,ticket_id,orderbook):
        ticket=self.get(ticket_id)
        if ticket['state'] not in {'DISPATCHING_RECONCILE_BEFORE_RETRY','UNKNOWN_RECONCILE','ACCEPTED_NOT_A_FILL'}:
            raise ValueError('Ticket does not require broker-order reconciliation')
        rows=orderbook.get('orders')
        if not isinstance(rows,list):
            raise ValueError('Verified broker order book required')
        matches=[r for r in rows if r.get('order_identifier')==ticket['intent']['intent_id']]
        if len(matches)!=1:
            if len(matches)>1:
                with self.db:
                    self.db.execute('UPDATE operator_tickets SET state=? WHERE id=?',('CONFLICT_REQUIRES_OPERATOR',ticket_id))
            return self.get(ticket_id)
        order=matches[0]
        expected=ticket['request']
        if any(order.get(k)!=expected[k] for k in ('exchange','token','transaction_type','product')) or order.get('total_quantity')!=expected['quantity']:
            raise ValueError('Observed broker order differs from the reviewed packet')
        if not isinstance(order.get('order_id'),str) or not order['order_id']:
            raise ValueError('Broker order ID required')
        if ticket['broker_order_id'] is not None and ticket['broker_order_id']!=order['order_id']:
            raise ValueError('Broker order ID changed; ownership conflict requires operator review')
        with self.db:
            self.db.execute('UPDATE operator_tickets SET state=?,broker_id=? WHERE id=?',
                ('ACCEPTED_NOT_A_FILL',order['order_id'],ticket_id))
        return self.get(ticket_id)

    def close(self):
        self.db.close()
