"""Operator-owned broker order lifecycle. No strategy-to-order daemon is launched."""
from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

import pandas as pd
import requests

from .execution import decimal,encoded
from .live_signals import stamp
from .operator_workflow import regular_payload,swing_protection_preview
from .rupeezy_events import normalized_trades
from .rupeezy_readonly import BASE,BrokerCheckError
from .native_child import delta_candidates,reverse_link

ID=re.compile(r'^[A-Za-z0-9_-]{1,80}$')


def fingerprint(client):
    identity=client._identity or {}
    if identity.get('expected_account') is not True or not client._token:
        raise ValueError('Verified saved account session required')
    return hashlib.sha256((identity['application_id']+'|'+identity['expected_user']).encode()).hexdigest()


class RupeezyMutationTransport:
    """Constructed only by the operator-run CLI, never by dashboard or data clients."""
    def __init__(self,readonly_client,*,operator_enabled=False,clock=None):
        if operator_enabled is not True:
            raise ValueError('Explicit operator-enabled transport required')
        self.client=readonly_client
        self.account=fingerprint(readonly_client)
        self.clock=clock or (lambda:pd.Timestamp.now(tz='Asia/Kolkata'))

    def dispatch(self,method,path,payload,permit):
        allowed=(method=='POST' and path in {'/trading/orders/regular','/trading/orders/gtt'})
        if method=='DELETE':
            match=re.fullmatch(r'/trading/orders/(regular|gtt)/([A-Za-z0-9_-]{1,80})',path)
            allowed=bool(match) and payload is None
        if not allowed:
            raise ValueError('Mutation outside owned-order allowlist')
        digest=hashlib.sha256(encoded(dict(method=method,path=path,payload=payload)).encode()).hexdigest()
        if (permit.get('account')!=self.account or permit.get('request_hash')!=digest
                or permit.get('operator_reviewed') is not True):
            raise ValueError('Reviewed exact-request permit required')
        adapter=self.client._session.get_adapter(BASE) if hasattr(self.client._session,'get_adapter') else None
        if adapter and adapter.max_retries.total not in (0,False):
            raise ValueError('Order HTTP retries must be disabled')
        self.client._pace()
        if not 0<=(stamp(permit['deadline'])-stamp(self.clock())).total_seconds()<=2:
            raise ValueError('Execution evidence expired before dispatch')
        if fingerprint(self.client)!=self.account:
            raise ValueError('Account identity changed')
        try:
            response=self.client._session.request(method,BASE+path,
                headers={'x-api-key':self.client._secret,'Authorization':'Bearer '+self.client._token},
                json=payload,timeout=10,allow_redirects=False)
            if response.status_code!=200:
                raise BrokerCheckError('mutation_http_status_uncertain')
            body=response.json()
        except (requests.RequestException,ValueError):
            raise BrokerCheckError('mutation_transport_uncertain') from None
        if not isinstance(body,dict):
            raise BrokerCheckError('mutation_response_uncertain')
        return body


class LiveOrderJournal:
    """Real trade evidence and order ownership, NOT a synthetic real-cash ledger."""
    def __init__(self,path,account,config):
        path=Path(path)
        if path.is_symlink() or not re.fullmatch('[0-9a-f]{64}',account):
            raise ValueError('Private journal and account fingerprint required')
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.db=sqlite3.connect(path,timeout=10)
        path.chmod(0o600)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        for table in ('live_meta','live_actions','live_positions','live_fills','live_charges','live_events'):
            self.db.execute(f'CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        self.db.commit()
        self.account,self.config=account,config.copy()
        binding=dict(account=account,config_hash=hashlib.sha256(encoded(config).encode()).hexdigest())
        try:
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                previous=self.get('live_meta','binding')
                if previous is not None and previous!=binding:
                    raise ValueError('Live journal account/config changed; explicit migration required')
                self.put('live_meta','binding',binding)
        except Exception:
            self.db.close()
            raise

    def get(self,table,key):
        row=self.db.execute(f'SELECT payload FROM {table} WHERE id=?',(key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self,table,key,value):
        self.db.execute(f'INSERT INTO {table} VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',(key,encoded(value)))

    def rows(self,table):
        return [json.loads(r[0]) for r in self.db.execute(f'SELECT payload FROM {table} ORDER BY id')]

    def prepare(self,logical_id,kind,method,path,payload,*,now,position_id=None,metadata=None):
        if kind not in {'entry','exit','protect','cancel_entry','cancel_exit','cancel_protection'}:
            raise ValueError('Unknown owned-order operation')
        expected={'entry':('POST','/trading/orders/regular'),'exit':('POST','/trading/orders/regular'),
            'protect':('POST','/trading/orders/gtt')}
        if kind in expected and (method,path)!=expected[kind]:
            raise ValueError('Operation and broker endpoint disagree')
        if kind.startswith('cancel_'):
            segment='gtt' if kind=='cancel_protection' else 'regular'
            if method!='DELETE' or payload is not None or not re.fullmatch(r'/trading/orders/'+segment+r'/[A-Za-z0-9_-]{1,80}',path):
                raise ValueError('Owned cancellation endpoint required')
        if not logical_id or len(logical_id)>160:
            raise ValueError('Logical action ID required')
        when=stamp(now)
        packet=dict(logical_id=logical_id,kind=kind,method=method,path=path,payload=payload,
            position_id=position_id,metadata=metadata or {},created_at=when.isoformat(),
            expires_at=(when+pd.Timedelta(minutes=5)).isoformat(),binding=self.get('live_meta','binding'))
        digest=hashlib.sha256(encoded(packet).encode()).hexdigest()
        action={**packet,'id':digest,'digest':digest,'state':'AWAITING_OPERATOR','broker_id':None}
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            for previous in self.rows('live_actions'):
                if previous['logical_id']==logical_id:
                    if previous['id']==digest:
                        return previous
                    if previous['state']!='AWAITING_OPERATOR' or stamp(previous['expires_at'])>=when:
                        raise ValueError('Existing action must be reconciled, not recreated')
            self.put('live_actions',digest,action)
        return action

    def regular(self,intent,spec,*,now,position_id=None,support=None,signal=None):
        request=regular_payload(intent,spec)
        if intent.side=='BUY':
            if position_id is not None:
                raise ValueError('New entries cannot adopt an existing position')
            position_id=intent.intent_id
            if any(p['symbol']==intent.symbol and p['quantity'] for p in self.rows('live_positions')):
                raise ValueError('Already own this symbol')
        else:
            self.exit_quantity(position_id,intent.quantity)
            position=self.get('live_positions',position_id)
            if (position['symbol'],position['strategy'],position['product'])!=(intent.symbol,intent.strategy,intent.product):
                raise ValueError('Exit identity differs from owned holding')
        metadata=dict(intent=asdict(intent),spec=spec,support=support)
        if signal is not None:
            metadata['signal']=signal
        return self.prepare(intent.intent_id,'entry' if intent.side=='BUY' else 'exit','POST','/trading/orders/regular',
            request,now=now,position_id=position_id,metadata=metadata)

    def exit_quantity(self,position_id,quantity,*,action_id=None):
        position=self.get('live_positions',position_id)
        if not position or type(quantity) is not int or not 0<quantity<=position['quantity']:
            raise ValueError('Exit requires an owned filled quantity')
        if position.get('protection_id') or position.get('protection_uncertain'):
            raise ValueError('Protection must be cancellation-confirmed before an exit')
        if any(a['id']!=action_id and a['position_id']==position_id and a['kind'] in {'entry','exit'} and a['state'] not in
               {'FILLED','CANCELLED','REJECTED','ABANDONED_PREVIEW'} for a in self.rows('live_actions')):
            raise ValueError('Reconcile/cancel remaining regular order before exit')
        return quantity

    def protection(self,position_id,*,now,valid_until,before_ids=None):
        position=self.get('live_positions',position_id)
        if not position or not position['quantity'] or position['strategy']!='swing':
            raise ValueError('Owned filled swing position required')
        if position.get('protection_id') or position.get('protection_uncertain'):
            raise ValueError('Prior protection must be reconciled/cancelled')
        if any(a['position_id']==position_id and a['kind']=='exit' and a['state'] not in
               {'FILLED','CANCELLED','REJECTED','ABANDONED_PREVIEW'} for a in self.rows('live_actions')):
            raise ValueError('Competing owned exit requires reconciliation')
        if stamp(valid_until)<=stamp(now):
            raise ValueError('Future protection validity required')
        request=swing_protection_preview({**position,'acknowledged_protection':None},position['spec'])
        return self.prepare('protect:'+position_id+':'+str(position['quantity'])+':'+str(position['generation']),
            'protect','POST','/trading/orders/gtt',request,now=now,position_id=position_id,
            metadata=dict(valid_until=stamp(valid_until).isoformat(),before_ids=list(before_ids or []),
                before_ids_observed=before_ids is not None))

    def cancellation(self,action_id,*,now):
        previous=self.get('live_actions',action_id)
        if not previous or not previous.get('broker_id') or not ID.fullmatch(previous['broker_id']):
            raise ValueError('Owned known broker order/group required')
        if previous['kind'] in {'entry','exit'} and previous['state'] not in {'ACCEPTED','PARTIAL'}:
            raise ValueError('Only a reconciled active regular order can be cancelled')
        if previous['kind']=='protect' and previous['state']!='PROTECTED':
            raise ValueError('Only verified owned protection can be cancelled')
        if previous['kind'] not in {'entry','exit','protect'}:
            raise ValueError('Unsupported cancellation')
        segment='gtt' if previous['kind']=='protect' else 'regular'
        return self.prepare('cancel:'+previous['id'],'cancel_'+previous['kind'] if segment=='regular' else 'cancel_protection',
            'DELETE','/trading/orders/'+segment+'/'+previous['broker_id'],None,now=now,
            position_id=previous['position_id'],metadata=dict(original_action_id=previous['id']))

    def execute(self,action_id,digest,*,now,validate,transport):
        action=self.get('live_actions',action_id)
        if not action or digest!=action['digest'] or action['state']!='AWAITING_OPERATOR':
            raise ValueError('Unused exact operator review required; uncertain sends cannot be retried')
        signed={k:v for k,v in action.items() if k not in {'id','digest','state','broker_id'}}
        if hashlib.sha256(encoded(signed).encode()).hexdigest()!=digest:
            raise ValueError('Live request integrity mismatch')
        when=stamp(now)
        if not stamp(action['created_at'])<=when<=stamp(action['expires_at']):
            raise ValueError('Operator request expired')
        evidence=validate(action)
        if evidence.get('account')!=self.account or not evidence.get('safe_to_dispatch'):
            raise ValueError('Fresh independent execution checks failed')
        deadline=stamp(evidence['as_of'])+pd.Timedelta(seconds=2)
        if not 0<=(when-stamp(evidence['as_of'])).total_seconds()<=2:
            raise ValueError('Execution checks are stale or future-dated')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            current=self.get('live_actions',action_id)
            if current['state']!='AWAITING_OPERATOR':
                raise ValueError('Another process consumed this action')
            action['state']='DISPATCHING_UNKNOWN'
            action['submitted_at']=when.isoformat()
            action['evidence_hash']=hashlib.sha256(encoded(evidence).encode()).hexdigest()
            action['reservation']=evidence.get('reservation',{})
            self.put('live_actions',action_id,action)
            if action['kind']=='protect':
                p=self.get('live_positions',action['position_id'])
                p['protection_uncertain']=True
                self.put('live_positions',p['id'],p)
        request_hash=hashlib.sha256(encoded(dict(method=action['method'],path=action['path'],payload=action['payload'])).encode()).hexdigest()
        permit=dict(account=self.account,request_hash=request_hash,operator_reviewed=True,deadline=deadline.isoformat())
        try:
            body=transport.dispatch(action['method'],action['path'],action['payload'],permit)
        except Exception:
            body={}
        code=str(body.get('status','')).casefold() if isinstance(body,dict) else ''
        candidate=body.get('data',{}).get('order_id') if isinstance(body,dict) and isinstance(body.get('data'),dict) else None
        action['state']=('REQUIRES_EDIS_RECONCILIATION' if isinstance(body,dict) and body.get('url') else
            'REJECTED' if code in {'error','failure'} else 'ACK_AWAITING_RECONCILIATION' if code=='success' else 'UNKNOWN_RECONCILE')
        if isinstance(candidate,str) and ID.fullmatch(candidate) and code=='success':
            action['broker_id']=candidate
        with self.db:
            self.put('live_actions',action_id,action)
        return action

    def reconcile_regular(self,action_id,orderbook,tradebook):
        action=self.get('live_actions',action_id)
        if not action or action['kind'] not in {'entry','exit'} or action['state']=='AWAITING_OPERATOR':
            raise ValueError('Dispatched owned regular action required')
        rows=orderbook.get('orders')
        if not isinstance(rows,list):
            raise ValueError('Complete order book required')
        request=action['payload']
        native=action['metadata'].get('native_child_binding')
        matches=([r for r in rows if r.get('order_id')==native['child_order_id']] if native else
            [r for r in rows if r.get('order_identifier')==request['order_identifier']])
        if len(matches)!=1:
            raise ValueError('Order identity absent or ambiguous; no retry')
        order=matches[0]
        if (any(order.get(k)!=request[k] for k in ('exchange','token','transaction_type','product'))
                or order.get('total_quantity')!=request['quantity'] or decimal(order.get('order_price'))!=decimal(request['price'])):
            raise ValueError('Broker order differs from reviewed request')
        broker_id=order.get('order_id')
        if not isinstance(broker_id,str) or not ID.fullmatch(broker_id) or action.get('broker_id') not in (None,broker_id):
            raise ValueError('Broker ID mismatch')
        normalized=normalized_trades(tradebook,orderbook=orderbook)
        fills=[f for f in normalized if f['broker_order_id']==broker_id]
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            for fill in fills:
                fill={**fill,'position_id':action['position_id'],'strategy':action['metadata']['intent']['strategy'],
                    'source':'BROKER_TRADEBOOK','fees':None}
                previous=self.get('live_fills',fill['fill_id'])
                if previous:
                    comparable={k:v for k,v in previous.items() if k not in {'fees','fee_source'}}
                    if comparable!={k:v for k,v in fill.items() if k!='fees'}:
                        raise ValueError('Conflicting real trade ID')
                    continue
                if stamp(fill['timestamp'])<stamp(action['submitted_at'])-pd.Timedelta(seconds=1):
                    raise ValueError('Trade predates owned submission')
                owned=self.get('live_positions',action['position_id'])
                if fill['side']=='BUY':
                    if owned is None:
                        owned=dict(id=action['position_id'],symbol=fill['symbol'],strategy=fill['strategy'],product=fill['product'],
                            quantity=0,average_price='0',peak=str(fill['price']),entry_at=fill['timestamp'],spec=action['metadata']['spec'],
                            support=action['metadata'].get('support'),protection_id=None,protection_uncertain=False,generation=0)
                    if (owned['symbol'],owned['product'])!=(fill['symbol'],fill['product']):
                        raise ValueError('Fill identity conflicts with owned position')
                    total=owned['quantity']+fill['quantity']
                    average=(decimal(owned['average_price'])*owned['quantity']+decimal(fill['price'])*fill['quantity'])/total
                    owned.update(quantity=total,average_price=str(average),stop=str(average*Decimal('.94')),
                        target=str(average*Decimal('1.06')),generation=owned['generation']+1)
                    if owned.get('protection_id'):
                        owned['protection_uncertain']=True
                else:
                    if owned is None or fill['quantity']>owned['quantity'] or (owned.get('protection_id') and not native):
                        raise ValueError('Exit overfill or competing native protection')
                    if native and owned.get('protection_id') not in (None,native['group_id']):
                        raise ValueError('Native fill conflicts with replacement protection')
                    owned['quantity']-=fill['quantity']
                    if native:
                        # A partial triggered limit does not protect the remaining holding.
                        owned['protection_uncertain']=True
                self.put('live_positions',owned['id'],owned)
                self.put('live_fills',fill['fill_id'],fill)
            total=sum(f['quantity'] for f in self.rows('live_fills') if f['broker_order_id']==broker_id)
            reported=order.get('traded_quantity')
            if type(reported) is not int or not 0<=total<=request['quantity'] or reported!=total:
                raise ValueError('Cumulative order and incremental trade book disagree')
            status=str(order.get('status','')).upper()
            terminal=status in {'COMPLETE','COMPLETED','EXECUTED','CANCELLED','CANCELED','REJECTED'}
            if status in {'COMPLETE','COMPLETED','EXECUTED'} and total!=request['quantity']:
                raise ValueError('Terminal order without all trade records')
            action.update(broker_id=broker_id,filled=total,state='FILLED' if total==request['quantity'] else
                'CANCELLED' if terminal and status in {'CANCELLED','CANCELED'} else 'REJECTED' if terminal else 'PARTIAL' if total else 'ACCEPTED')
            self.put('live_actions',action_id,action)
        return action

    def bind_native_child(self,protection_id,child_id,leg_id,orderbook,gttbook,*,now,source_sha256,
            association='operator_reviewed_broker_gtt_child_mapping'):
        """Validate broker ownership before importing any protective fill."""
        if (not isinstance(child_id,str) or not ID.fullmatch(child_id)
                or type(leg_id) is not int or leg_id<=0 or not re.fullmatch('[0-9a-f]{64}',source_sha256)):
            raise ValueError('Exact child/leg identity and reviewed broker mapping source required')
        protection=self.get('live_actions',protection_id)
        if not protection or protection['kind']!='protect' or protection['state']!='PROTECTED':
            raise ValueError('Previously reconciled owned protection required')
        position=self.get('live_positions',protection['position_id'])
        if not position or position.get('protection_id')!=protection['broker_id']:
            raise ValueError('Mapping must refer to the current owned protection')
        orders,groups=orderbook.get('orders'),gttbook.get('data')
        if not isinstance(orders,list) or not isinstance(groups,list):
            raise ValueError('Complete fresh order and GTT books required')
        found=[g for g in groups if g.get('id')==protection['broker_id']]
        matches=[o for o in orders if o.get('order_id')==child_id]
        if len(found)!=1 or len(matches)!=1:
            raise ValueError('Exact native group/child absent or ambiguous')
        group,order=found[0],matches[0]
        legs=group.get('orders',[])
        wanted=[l for l in legs if l.get('id')==leg_id]
        if len(legs)!=2 or len(wanted)!=1 or group.get('trigger_type')!='oco':
            raise ValueError('Exact OCO leg identity required')
        leg=wanted[0]
        if association not in {'operator_reviewed_broker_gtt_child_mapping','explicit_broker_leg_order_id',
                'explicit_broker_order_gtt_link','unique_broker_gtt_order_delta'}:
            raise ValueError('Unknown native association provenance')
        if association=='explicit_broker_leg_order_id' and leg.get('order_id')!=child_id:
            raise ValueError('Explicit broker child link required')
        if association=='explicit_broker_order_gtt_link' and not reverse_link(order,group,leg):
            raise ValueError('Explicit broker order-to-GTT link required')
        if association=='unique_broker_gtt_order_delta':
            snapshot=self.get('live_meta','native_baseline:'+protection['broker_id'])
            candidates=delta_candidates(protection,position,leg,orderbook,snapshot,now=now)
            if len(candidates)!=1 or candidates[0]['order_id']!=child_id:
                raise ValueError('Unique new broker-origin GTT child required')
        if str(leg.get('status','')).casefold() not in {'triggered','trigerred'}:
            raise ValueError('Native leg has not been broker-confirmed triggered')
        triggered=stamp(leg.get('triggered_at',leg.get('trigerred_at')))
        if not stamp(protection['submitted_at'])<=triggered<=stamp(now):
            raise ValueError('Native trigger timestamp is unverified')
        request=protection['payload']
        if (any(group.get(k)!=request[k] or order.get(k)!=request[k]
                for k in ('exchange','token','transaction_type','product'))
                or order.get('symbol')!=position['symbol'] or order.get('variety')!=leg.get('variety')
                or order.get('total_quantity')!=leg.get('quantity')
                or decimal(order.get('order_price'))!=decimal(leg.get('price'))):
            raise ValueError('Native child differs from the reviewed group leg')
        plans=[request[k] for k in ('stoploss','profit')]
        if sum(all(leg.get(k)==p[k] for k in ('quantity','variety'))
                and all(decimal(leg.get(k))==decimal(p[k]) for k in ('price','trigger_price')) for p in plans)!=1:
            raise ValueError('Triggered leg no longer matches owned protection')
        if any(a.get('broker_id')==child_id and not a['metadata'].get('native_child_binding')
                for a in self.rows('live_actions')):
            raise ValueError('Child already belongs to another action')
        binding=dict(group_id=group['id'],leg_id=leg_id,child_order_id=child_id,
            source_sha256=source_sha256,association=association)
        identifier=hashlib.sha256(encoded(binding).encode()).hexdigest()
        existing=self.get('live_actions',identifier)
        if existing:
            return existing
        if any(a['metadata'].get('native_child_binding',{}).get('child_order_id')==child_id
                for a in self.rows('live_actions')):
            raise ValueError('Native mapping revision requires explicit reconciliation')
        payload=dict(exchange=request['exchange'],token=request['token'],transaction_type='SELL',
            product=request['product'],quantity=order['total_quantity'],price=order['order_price'])
        action=dict(id=identifier,digest=identifier,logical_id='native:'+child_id,kind='exit',
            method=None,path=None,payload=payload,position_id=position['id'],
            metadata=dict(native_child_binding=binding,spec=position['spec'],intent=dict(
                symbol=position['symbol'],strategy=position['strategy'],side='SELL',product=position['product'])),
            submitted_at=triggered.isoformat(),created_at=stamp(now).isoformat(),
            state='NATIVE_CHILD_RECONCILE',broker_id=child_id)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            position=self.get('live_positions',position['id'])
            current=self.get('live_actions',protection_id)
            if current['state']!='PROTECTED' or position.get('protection_id')!=binding['group_id']:
                raise ValueError('Protection changed during native-child association')
            if self.get('live_actions',identifier):
                return self.get('live_actions',identifier)
            if any(a.get('broker_id')==child_id for a in self.rows('live_actions')):
                raise ValueError('Child already belongs to another action')
            position['protection_uncertain']=True
            self.put('live_positions',position['id'],position)
            self.put('live_actions',identifier,action)
        return action

    def reconcile_native_group(self,action_id,orderbook,tradebook,gttbook):
        """Retire only a known triggered group after every possible child is terminal."""
        action=self.get('live_actions',action_id)
        if not action or action['kind']!='protect' or action['state'] not in {'PROTECTED','CLOSED_AFTER_TRIGGER'}:
            raise ValueError('Known owned protective group required')
        if not isinstance(gttbook.get('data'),list) or not isinstance(orderbook.get('orders'),list):
            raise ValueError('Complete broker books required')
        groups=[g for g in gttbook['data'] if g.get('id')==action['broker_id']]
        if len(groups)!=1 or len(groups[0].get('orders',[]))!=2:
            raise ValueError('A missing group is not evidence that its children are terminal')
        group=groups[0]
        request=action['payload']
        if group.get('trigger_type')!='oco' or any(group.get(k)!=request[k]
                for k in ('exchange','token','transaction_type','product')):
            raise ValueError('Owned group identity changed')
        plans=[request[k] for k in ('stoploss','profit')]
        if not all(sum(all(leg.get(k)==p[k] for k in ('quantity','variety'))
                and all(decimal(leg.get(k))==decimal(p[k]) for k in ('price','trigger_price'))
                for leg in group['orders'])==1 for p in plans):
            raise ValueError('Owned protective legs changed')
        children=[a for a in self.rows('live_actions')
            if a['metadata'].get('native_child_binding',{}).get('group_id')==action['broker_id']]
        triggered=False
        for leg in group['orders']:
            status=str(leg.get('status','')).casefold()
            if status in {'triggered','trigerred'}:
                triggered=True
                matched=[a for a in children if a['metadata']['native_child_binding']['leg_id']==leg.get('id')]
                if len(matched)!=1:
                    raise ValueError('Every triggered leg needs an explicitly bound owned child')
                reconciled=self.reconcile_regular(matched[0]['id'],orderbook,tradebook)
                if reconciled['state'] not in {'FILLED','CANCELLED','REJECTED'}:
                    raise ValueError('Triggered child still has executable remaining quantity')
            elif status not in {'cancelled','canceled','expired','rejected'}:
                raise ValueError('Protective sibling is still active or unverified')
        if not triggered:
            raise ValueError('Group closure requires a confirmed trigger')
        child_ids={a['broker_id'] for a in children}
        relevant=[o for o in orderbook['orders'] if all(o.get(k)==request[k]
            for k in ('exchange','token','product','transaction_type'))]
        if any(o.get('order_id') not in child_ids for o in relevant):
            raise ValueError('Unowned sell prevents protective-group retirement')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            position=self.get('live_positions',action['position_id'])
            if position.get('protection_id') not in (None,action['broker_id']):
                raise ValueError('Replacement group cannot be retired by an old trigger')
            action['state']='CLOSED_AFTER_TRIGGER'
            self.put('live_actions',action_id,action)
            position.update(protection_id=None,protection_uncertain=False)
            self.put('live_positions',position['id'],position)
        return action

    def reconcile_protection(self,action_id,gttbook,*,now,confirmed_group_id=None):
        action=self.get('live_actions',action_id)
        if not action or action['kind']!='protect' or action['state']=='AWAITING_OPERATOR':
            raise ValueError('Dispatched protection action required')
        rows=gttbook.get('data')
        if not isinstance(rows,list):
            raise ValueError('Verified GTT book required')
        request=action['payload']
        exact_id_exists=any(r.get('id') in {action.get('broker_id'),confirmed_group_id} for r in rows)
        recover=(not exact_id_exists and confirmed_group_id is None
            and action['state']=='ACK_AWAITING_RECONCILIATION' and bool(action.get('broker_id'))
            and action['metadata'].get('before_ids_observed') is True)
        wanted=[]
        for row in rows:
            if row.get('id') not in {action.get('broker_id'),confirmed_group_id}:
                if not recover or row.get('id') in action['metadata']['before_ids']:
                    continue
                if row.get('parent_middleware_id') not in (None,''):continue
                try:
                    if any(not stamp(action['submitted_at'])-pd.Timedelta(seconds=1)<=stamp(l['created_at'])
                            <=min(stamp(now),stamp(action['submitted_at'])+pd.Timedelta(seconds=30))
                            for l in row.get('orders',[])):
                        continue
                except (ValueError,KeyError,TypeError):continue
            if any(row.get(k)!=request[k] for k in ('exchange','token','transaction_type','product')) or row.get('trigger_type')!='oco':
                continue
            legs=row.get('orders',[])
            if len(legs)!=2:
                continue
            desired=list(request[k] for k in ('stoploss','profit'))
            if all(sum(all(leg.get(k)==plan[k] for k in ('quantity','variety'))
                    and decimal(leg.get('price'))==decimal(plan['price']) and decimal(leg.get('trigger_price'))==decimal(plan['trigger_price'])
                    for leg in legs)==1 for plan in desired):
                wanted.append(row)
        if len(wanted)!=1:
            if not wanted and confirmed_group_id is None and not any(r.get('id')==action.get('broker_id') for r in rows):
                raise ValueError('Broker response did not identify this GTT group; explicit operator association required')
            raise ValueError('Protection absent or ambiguous; keep entry halt')
        group=wanted[0]
        if group['id']!=action.get('broker_id') and group['id']!=confirmed_group_id and not recover:
            raise ValueError('Broker response did not identify this GTT group; explicit operator association required')
        if (not isinstance(group.get('id'),str) or group['id'] in action['metadata'].get('before_ids',[])
                or not ID.fullmatch(group['id'])):
            raise ValueError('Cannot adopt pre-existing/manual protection')
        for leg in group['orders']:
            if (str(leg.get('status','')).casefold()!='active'
                    or stamp(leg['created_at'])<stamp(action['submitted_at'])-pd.Timedelta(seconds=1)
                    or stamp(leg['expires_at'])<=stamp(action['metadata']['valid_until'])
                    or stamp(leg['expires_at'])<=stamp(now)):
                raise ValueError('Protection is inactive, expired or too short-lived')
        position=self.get('live_positions',action['position_id'])
        if position['quantity']!=request['stoploss']['quantity']:
            raise ValueError('Additional fills require protection replacement')
        with self.db:
            if recover:
                action['metadata']['group_binding']=dict(association='unique_new_exact_group_after_ack',
                    acknowledged_id=action['broker_id'],group_id=group['id'],
                    source_sha256=hashlib.sha256(encoded(gttbook).encode()).hexdigest())
            action.update(state='PROTECTED',broker_id=group['id'])
            position.update(protection_id=group['id'],protection_uncertain=False)
            self.put('live_actions',action_id,action)
            self.put('live_positions',position['id'],position)
        return action

    def reconcile_cancel(self,action_id,orderbook,gttbook,tradebook):
        action=self.get('live_actions',action_id)
        if not action or action['kind'] not in {'cancel_entry','cancel_exit','cancel_protection'} or action['state']=='AWAITING_OPERATOR':
            raise ValueError('Dispatched owned cancellation required')
        previous=self.get('live_actions',action['metadata']['original_action_id'])
        if action['kind'] in {'cancel_entry','cancel_exit'}:
            self.reconcile_regular(previous['id'],orderbook,tradebook)
            if self.get('live_actions',previous['id'])['state'] not in {'FILLED','CANCELLED','REJECTED'}:
                raise ValueError('Cancellation not yet terminal in order book')
        else:
            if not isinstance(gttbook.get('data'),list) or not isinstance(orderbook.get('orders'),list):
                raise ValueError('Fresh order and GTT books required')
            groups=[g for g in gttbook['data'] if g.get('id')==previous['broker_id']]
            if groups and any(not g.get('orders') or any(str(leg.get('status','')).casefold() not in {'cancelled','canceled'}
                    for leg in g['orders']) for g in groups):
                raise ValueError('Native protection cancellation not confirmed')
            position=self.get('live_positions',action['position_id'])
            relevant=[o for o in orderbook['orders'] if o.get('token')==position['spec']['token'] and o.get('product')==position['product'] and o.get('transaction_type')=='SELL']
            owned_ids={a.get('broker_id') for a in self.rows('live_actions') if a['kind']=='exit'}
            if any(o.get('order_id') not in owned_ids for o in relevant):
                raise ValueError('Potential triggered/manual sell requires ownership reconciliation')
            if any(str(o.get('status','')).upper() not in {'COMPLETE','COMPLETED','EXECUTED','CANCELLED','CANCELED','REJECTED'} for o in relevant):
                raise ValueError('Competing active exit remains')
            with self.db:
                position.update(protection_id=None,protection_uncertain=False)
                self.put('live_positions',position['id'],position)
                previous['state']='CANCELLED'
                self.put('live_actions',previous['id'],previous)
        with self.db:
            action['state']='CANCELLED_CONFIRMED'
            self.put('live_actions',action_id,action)
        return action

    def import_actual_fees(self,fill_id,amount,source_sha256):
        amount=decimal(amount)
        if amount<0 or not re.fullmatch('[0-9a-f]{64}',source_sha256):
            raise ValueError('Actual charge and source-document hash required')
        fill=self.get('live_fills',fill_id)
        if not fill:
            raise ValueError('Known real fill required')
        if fill.get('fees') is not None and (decimal(fill['fees'])!=amount or fill.get('fee_source')!=source_sha256):
            raise ValueError('Fee revision requires explicit reconciliation')
        with self.db:
            fill.update(fees=str(amount),fee_source=source_sha256)
            self.put('live_fills',fill_id,fill)

    def status(self):
        return dict(mode='operator_controlled_real_evidence',account_fingerprint=self.account,nav=None,loan_principal=None,
            actions=self.rows('live_actions'),positions=self.rows('live_positions'),fills=self.rows('live_fills'),
            charges=self.rows('live_charges'),fees_complete=all(f.get('fees') is not None for f in self.rows('live_fills')),
            actual_finance_requires_broker_statement=True)

    def abandon_preview(self,action_id):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            action=self.get('live_actions',action_id)
            if not action or action['state']!='AWAITING_OPERATOR' or action.get('broker_id'):
                raise ValueError('Only an unsubmitted preview can be abandoned locally')
            action['state']='ABANDONED_PREVIEW'
            self.put('live_actions',action_id,action)
        return action

    def import_actual_charge(self,charge_id,amount,category,source_sha256):
        amount=decimal(amount)
        if (not charge_id or amount<0 or category not in {'interest','financing_gst','dp','pledge','other'}
                or not re.fullmatch('[0-9a-f]{64}',source_sha256)):
            raise ValueError('Actual charge category, ID and broker source required')
        record=dict(id=charge_id,amount=str(amount),category=category,source_sha256=source_sha256)
        with self.db:
            previous=self.get('live_charges',charge_id)
            if previous is not None and previous!=record:
                raise ValueError('Conflicting actual charge revision')
            self.put('live_charges',charge_id,record)

    def close(self):
        self.db.close()
