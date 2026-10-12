"""Restart-safe protective workflow planning. This module cannot send orders."""
import hashlib
import pandas as pd

from .live_signals import stamp
from .execution import encoded
from .native_child import delta_candidates,reverse_link


TERMINAL={'FILLED','CANCELLED','REJECTED','ABANDONED_PREVIEW','CANCELLED_CONFIRMED','CLOSED_AFTER_TRIGGER'}
UNCERTAIN={'DISPATCHING_UNKNOWN','UNKNOWN_RECONCILE','ACK_AWAITING_RECONCILIATION',
    'REQUIRES_EDIS_RECONCILIATION','NATIVE_CHILD_RECONCILE'}


class ProtectionSupervisor:
    def __init__(self,journal,calendar):
        self.journal,self.calendar=journal,calendar

    def plan(self,*,now):
        when=stamp(now)
        output=[]
        actions=self.journal.rows('live_actions')
        for action in actions:
            if action['state'] in UNCERTAIN:
                output.append(dict(operation='reconcile_without_retry',action_id=action['id'],
                    priority=0,blocks_entries=True))
        for p in self.journal.rows('live_positions'):
            if p['strategy']!='swing' or (not p['quantity'] and not p.get('protection_uncertain')):
                continue
            relevant=[a for a in actions if a['position_id']==p['id']]
            if any(a['state'] in UNCERTAIN for a in relevant):
                continue
            exits=[a for a in relevant if a['kind']=='exit' and a['state'] not in TERMINAL]
            if exits:
                child=exits[0]
                output.append(dict(operation='cancel_remaining_native_exit' if child['state'] in {'ACCEPTED','PARTIAL'}
                    and child['metadata'].get('native_child_binding') else 'reconcile_owned_exit',
                    action_id=child['id'],position_id=p['id'],priority=0,blocks_entries=True))
                continue
            # Freeze filled quantity before installing/replacing its protective group.
            active=[a for a in relevant if a['kind']=='entry' and a['state'] in {'ACCEPTED','PARTIAL'}]
            protection=[a for a in relevant if a['kind']=='protect' and a['state']=='PROTECTED'
                and a['broker_id']==p.get('protection_id')]
            if active:
                output.append(dict(operation='cancel_remaining_entry',action_id=active[0]['id'],
                    position_id=p['id'],quantity=p['quantity'],priority=0,blocks_entries=True))
            elif p.get('protection_uncertain'):
                native=any(a['metadata'].get('native_child_binding',{}).get('group_id')==p.get('protection_id') for a in relevant)
                operation=('reconcile_triggered_group' if native else 'cancel_and_reconcile_owned_protection') if len(protection)==1 else 'operator_native_child_mapping_required'
                output.append(dict(operation=operation,position_id=p['id'],priority=0,blocks_entries=True,
                    action_id=protection[0]['id'] if len(protection)==1 else None))
            elif not p.get('protection_id') and p['quantity']:
                output.append(dict(operation='protect_exact_filled_quantity',position_id=p['id'],
                    quantity=p['quantity'],priority=1,blocks_entries=True))
            elif len(protection)!=1:
                output.append(dict(operation='verify_owned_protection',position_id=p['id'],priority=0,blocks_entries=True))
        return sorted(output,key=lambda s:(s['priority'],s.get('position_id',''),s.get('action_id') or ''))

    def prepare(self,step,*,now,gttbook):
        if not self.calendar.is_open(now):
            raise ValueError('Verified open session required for protection preparation')
        if step not in self.plan(now=now):
            raise ValueError('Protective plan changed; reconcile before preparation')
        operation=step['operation']
        if operation in {'cancel_remaining_entry','cancel_remaining_native_exit','cancel_and_reconcile_owned_protection'}:
            prefix='cancel:'+step['action_id']
            existing=[a for a in self.journal.rows('live_actions') if a['logical_id']==prefix]
            return existing[-1] if existing else self.journal.cancellation(step['action_id'],now=now)
        if operation=='protect_exact_filled_quantity':
            p=self.journal.get('live_positions',step['position_id'])
            prefix='protect:'+p['id']+':'+str(p['quantity'])+':'+str(p['generation'])
            existing=[a for a in self.journal.rows('live_actions') if a['logical_id']==prefix]
            if existing:
                return existing[-1]
            if not isinstance(gttbook.get('data'),list):
                raise ValueError('Fresh complete GTT book required')
            session=stamp(now).tz_localize(None).normalize()
            days=self.calendar.sessions[self.calendar.sessions>=session]
            if len(days)<12:
                raise ValueError('Calendar must cover holding period and protective validity')
            until=days[11].tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15,minutes=30)
            return self.journal.protection(p['id'],now=now,valid_until=until,
                before_ids=[r['id'] for r in gttbook['data']])
        raise ValueError('This safety step requires broker evidence, not another mutation')

    def reconcile(self,orderbook,tradebook,gttbook,*,now):
        results=[]
        self.reconcile_explicit_native_links(orderbook,gttbook,now=now)
        self.reconcile_missing_native_links(orderbook,gttbook,now=now)
        actions=self.journal.rows('live_actions')
        # Import all native fills before deciding whether their OCO group can retire.
        for action in sorted(actions,key=lambda a:a['kind']=='protect'):
            if action['state'] in {'AWAITING_OPERATOR','ABANDONED_PREVIEW','REJECTED','CANCELLED_CONFIRMED','CLOSED_AFTER_TRIGGER'}:
                continue
            try:
                if action['kind'] in {'entry','exit'}:
                    # Day-scoped broker books can omit a prior session's completed
                    # order. Its already imported final fills remain authoritative.
                    absent=not any(o.get('order_id')==action.get('broker_id') for o in orderbook.get('orders',[]))
                    trade_absent=not any(t.get('order_id')==action.get('broker_id') for t in tradebook.get('trades',[]))
                    if (action['state'] in {'FILLED','CANCELLED','REJECTED'} and absent and trade_absent
                            and isinstance(orderbook.get('orders'),list) and isinstance(tradebook.get('trades'),list)):
                        results.append(dict(action_id=action['id'],state=action['state'],verified=True,
                            source='persisted_terminal_fill_reconciliation'))
                        continue
                    result=self.journal.reconcile_regular(action['id'],orderbook,tradebook)
                elif action['kind']=='protect' and action['state']!='CANCELLED':
                    native=any(a['metadata'].get('native_child_binding',{}).get('group_id')==action.get('broker_id') for a in actions)
                    result=(self.journal.reconcile_native_group(action['id'],orderbook,tradebook,gttbook) if native else
                        self.journal.reconcile_protection(action['id'],gttbook,now=now))
                elif action['kind'].startswith('cancel_'):
                    result=self.journal.reconcile_cancel(action['id'],orderbook,gttbook,tradebook)
                else:
                    continue
                results.append(dict(action_id=action['id'],state=result['state'],verified=True))
                if action['kind']=='protect' and result['state']=='PROTECTED':
                    self.save_native_baseline(action,orderbook,gttbook,now=now)
            except (ValueError,KeyError,TypeError):
                results.append(dict(action_id=action['id'],verified=False,
                    state='broker_ownership_or_native_child_evidence_required'))
        return dict(results=results,steps=self.plan(now=now),broker_mutations_sent=0,
            operator_review_required=True,automatic_protection_installation_certified=False)

    def save_native_baseline(self,action,orderbook,gttbook,*,now):
        orders=orderbook.get('orders')
        groups=gttbook.get('data')
        if not isinstance(orders,list) or not isinstance(groups,list):return
        found=[g for g in groups if g.get('id')==action.get('broker_id')]
        if len(found)!=1 or any(str(l.get('status','')).lower()!='active' for l in found[0]['orders']):return
        ids=[o.get('order_id') for o in orders]
        if any(not isinstance(i,str) or not i for i in ids) or len(ids)!=len(set(ids)):return
        with self.journal.db:
            self.journal.put('live_meta','native_baseline:'+action['broker_id'],
                dict(group_id=action['broker_id'],as_of=stamp(now).isoformat(),order_ids=ids))

    def reconcile_missing_native_links(self,orderbook,gttbook,*,now):
        orders,groups=orderbook.get('orders'),gttbook.get('data')
        if not isinstance(orders,list) or not isinstance(groups,list):return
        actions=self.journal.rows('live_actions')
        for action in actions:
            if action['kind']!='protect' or action['state']!='PROTECTED':continue
            found=[g for g in groups if g.get('id')==action.get('broker_id')]
            if len(found)!=1:continue
            position=self.journal.get('live_positions',action['position_id'])
            for leg in found[0].get('orders',[]):
                if str(leg.get('status','')).lower() not in {'triggered','trigerred'} or leg.get('order_id'):
                    continue
                if any(a['metadata'].get('native_child_binding',{}).get('group_id')==action['broker_id']
                        and a['metadata']['native_child_binding']['leg_id']==leg.get('id') for a in actions):
                    continue
                try:
                    candidates=[o for o in orders if reverse_link(o,found[0],leg)]
                    association='explicit_broker_order_gtt_link'
                    if not candidates:
                        snapshot=self.journal.get('live_meta','native_baseline:'+action['broker_id'])
                        candidates=delta_candidates(action,position,leg,orderbook,snapshot,now=now)
                        association='unique_broker_gtt_order_delta'
                    if len(candidates)!=1:continue
                    self.journal.bind_native_child(action['id'],candidates[0]['order_id'],leg['id'],orderbook,gttbook,
                        now=now,association=association,
                        source_sha256=hashlib.sha256(encoded(dict(orders=orderbook,gtt=gttbook)).encode()).hexdigest())
                except (ValueError,TypeError,KeyError):
                    continue

    def reconcile_explicit_native_links(self,orderbook,gttbook,*,now):
        """Use an explicit leg order ID when supplied; never match similar trades.

        The published GTT example omits child IDs. Absence therefore keeps the
        existing operator mapping path; an entry parent ID is never a child ID.
        """
        groups=gttbook.get('data')
        if not isinstance(groups,list):
            return
        actions=self.journal.rows('live_actions')
        for action in actions:
            if action['kind']!='protect' or action['state']!='PROTECTED':
                continue
            found=[g for g in groups if g.get('id')==action.get('broker_id')]
            if len(found)!=1:
                continue
            for leg in found[0].get('orders',[]):
                child=leg.get('order_id')
                if not isinstance(child,str) or not child or str(leg.get('status','')).lower() not in {'triggered','trigerred'}:
                    continue
                existing=[a for a in actions if a['metadata'].get('native_child_binding',{}).get('child_order_id')==child]
                if existing:
                    continue
                try:
                    self.journal.bind_native_child(action['id'],child,leg['id'],orderbook,gttbook,now=now,
                        association='explicit_broker_leg_order_id',
                        source_sha256=hashlib.sha256(encoded(dict(orders=orderbook,gtt=gttbook)).encode()).hexdigest())
                except (ValueError,TypeError,KeyError):
                    # The normal reconciliation result reports unresolved identity.
                    continue
