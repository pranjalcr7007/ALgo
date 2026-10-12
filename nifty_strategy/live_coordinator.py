"""Causal strategy-to-owned-request planning; deliberately has no order transport."""
from decimal import Decimal,ROUND_FLOOR
import pandas as pd

from .execution import decimal
from .live_pretrade import reconciled_finances
from .live_signals import decision,stamp
from .production import OrderIntent,swing_quantity

CLOSED={'FILLED','CANCELLED','REJECTED','ABANDONED_PREVIEW'}


class LiveStrategyCoordinator:
    def __init__(self,journal,engine,stock_universe,*,allow_partial_data=False):
        self.journal,self.engine=journal,engine
        self.stocks=tuple(stock_universe)
        self.allow_partial_data=allow_partial_data
        self.data_omissions=[]
        if not self.stocks or len(set(self.stocks))!=len(self.stocks):
            raise ValueError('Frozen unique stock universe required')

    def signals(self):
        return [row for row in self.journal.rows('live_events') if row.get('type')=='strategy_signal']

    def queue(self,signal):
        stamp(signal['available_at'])
        if stamp(signal['executable_at'])<stamp(signal['available_at']):
            raise ValueError('Signal execution precedes availability')
        record=dict(id=signal['signal_id'],type='strategy_signal',signal=signal,state='WAITING')
        previous=self.journal.get('live_events',record['id'])
        if previous:
            if previous['signal']!=signal:
                raise ValueError('Conflicting strategy signal replay')
            return previous
        with self.journal.db:
            self.journal.put('live_events',record['id'],record)
        return record

    def scan(self,stock_frames,etf_frames,*,asof,availability):
        if set(stock_frames)-set(self.stocks):
            raise ValueError('Stock outside frozen universe')
        if not self.allow_partial_data and set(stock_frames)!=set(self.stocks):
            raise ValueError('Whole frozen stock universe required; explicit QA exclusions need a separate reviewed universe')
        owned=[p for p in self.journal.rows('live_positions') if p['quantity']]
        pending=[]
        self.data_omissions=[]
        for symbol in self.stocks:
            holdings=[p for p in owned if p['symbol']==symbol and p['strategy']=='swing']
            if symbol not in stock_frames:
                self.data_omissions.append(dict(category='stocks',symbol=symbol,reason='missing_source'))
                if self.allow_partial_data and hasattr(self.engine,'swing_time_exit'):
                    for position in holdings:
                        if self.exit_pending(position['id']):continue
                        signal=self.engine.swing_time_exit(position,asof)
                        if signal:pending.append(signal)
                continue
            try:
                for position in holdings:
                    if self.exit_pending(position['id']):continue
                    signal=self.engine.swing_exit(position,stock_frames[symbol],asof)
                    if signal:
                        pending.append(signal)
                if not holdings and not any(p['symbol']==symbol for p in owned):
                    signal=self.engine.swing(symbol,stock_frames[symbol],asof)
                    if signal:
                        pending.append(signal)
            except (ValueError,KeyError,TypeError,IndexError) as exc:
                if not self.allow_partial_data:raise
                self.data_omissions.append(dict(category='stocks',symbol=symbol,reason=type(exc).__name__))
                if hasattr(self.engine,'swing_time_exit'):
                    for position in holdings:
                        if self.exit_pending(position['id']):continue
                        signal=self.engine.swing_time_exit(position,asof)
                        if signal and signal not in pending:pending.append(signal)
        # Calculate all competitors before committing any new decisions.
        if self.allow_partial_data:
            pending.extend(self.engine.etfs(etf_frames,asof,owned,availability=availability,allow_partial=True))
            self.data_omissions.extend(self.engine.etf_data_omissions)
        else:
            pending.extend(self.engine.etfs(etf_frames,asof,owned,availability=availability))
        with self.journal.db:
            for position in owned:
                if 'next_monthly_peak' in position:
                    position['peak']=str(position.pop('next_monthly_peak'))
                    self.journal.put('live_positions',position['id'],position)
        for signal in pending:
            self.queue(signal)
        return sorted(pending,key=self.priority)

    @staticmethod
    def priority(signal):
        return (signal['side']=='BUY',signal['strategy']=='swing',signal['symbol'],signal['signal_id'])

    def on_quotes(self,quotes,*,asof):
        for position in self.journal.rows('live_positions'):
            if not position['quantity'] or position['strategy']!='swing':
                continue
            quote=quotes.get(position['symbol'])
            if not quote or not 0<=(stamp(asof)-stamp(quote['as_of'])).total_seconds()<=2:
                continue
            bid=decimal(quote['bid'])
            reason='stop' if bid<=decimal(position['stop']) else 'target' if bid>=decimal(position['target']) else None
            if reason and not any(r['state']=='WAITING' and r['signal'].get('position_id')==position['id']
                    for r in self.signals()):
                self.queue(decision('swing',position['symbol'],'SELL',reason,asof,self.engine.calendar,position_id=position['id']))

    def next_signal(self,*,now):
        when=stamp(now)
        eligible=[]
        for row in self.signals():
            if row['state']!='WAITING' or stamp(row['signal']['executable_at'])>when:
                continue
            if row['signal']['side']=='BUY' and when>stamp(row['signal']['executable_at'])+pd.Timedelta(seconds=30):
                with self.journal.db:
                    row['state']='EXPIRED_NO_POSTPONED_ENTRY'
                    self.journal.put('live_events',row['id'],row)
                continue
            eligible.append(row['signal'])
        return min(eligible,key=self.priority) if eligible else None

    def exit_pending(self,position_id):
        for row in self.signals():
            if row['signal'].get('position_id')!=position_id or row['signal']['side']!='SELL':continue
            if row['state']=='WAITING':return True
            if row['state']=='PREPARED_OPERATOR_REQUEST':
                action=self.journal.get('live_actions',row.get('action_id'))
                if action and action['state'] not in CLOSED:return True
        return False

    def on_clock(self,*,asof):
        if not hasattr(self.engine,'swing_time_exit'):return
        for position in self.journal.rows('live_positions'):
            if position['quantity'] and position['strategy']=='swing' and not self.exit_pending(position['id']):
                signal=self.engine.swing_time_exit(position,asof)
                if signal:self.queue(signal)

    def safety_plan(self):
        result=[]
        actions=self.journal.rows('live_actions')
        for action in actions:
            if action['state'] in {'DISPATCHING_UNKNOWN','UNKNOWN_RECONCILE','ACK_AWAITING_RECONCILIATION','REQUIRES_EDIS_RECONCILIATION'}:
                result.append(dict(operation='reconcile_without_retry',action_id=action['id'],blocks_entries=True))
        for position in self.journal.rows('live_positions'):
            if position['strategy']!='swing':
                continue
            if position.get('protection_uncertain'):
                result.append(dict(operation='reconcile_or_cancel_owned_protection',position_id=position['id'],blocks_entries=True))
            elif not position['quantity']:
                continue
            elif not position.get('protection_id'):
                result.append(dict(operation='protect_exact_filled_quantity',position_id=position['id'],
                    quantity=position['quantity'],blocks_entries=True))
        return result

    def prepare_next(self,specs,context,*,now):
        if not self.engine.calendar.is_open(now):
            raise ValueError('Verified ordinary exchange session required for request preparation')
        if (context.get('account')!=self.journal.account
                or not 0<=(stamp(now)-stamp(context['as_of'])).total_seconds()<=2
                or not 0<=(stamp(now)-stamp(context['account_as_of'])).total_seconds()<=10):
            raise ValueError('Current account evidence required for strategy sizing')
        signal=self.next_signal(now=now)
        if signal is None:
            return dict(status='no_executable_strategy_signal',broker_mutations_sent=0)
        previous=[a for a in self.journal.rows('live_actions') if a['logical_id']==signal['signal_id']]
        if previous:
            # A crash after packet creation does not permit another order packet.
            return dict(status='existing_owned_request_reconcile_first',action=previous[-1],broker_mutations_sent=0)
        spec=specs[signal['symbol']]
        quote=context['quotes'][signal['symbol']]
        if not 0<=(stamp(now)-stamp(quote['as_of'])).total_seconds()<=2:
            raise ValueError('Fresh quote required for strategy sizing')
        tick=decimal(spec['tick_inr'])
        if tick<=0:
            raise ValueError('Positive independently reviewed INR tick required')
        if signal['side']=='SELL':
            position=self.journal.get('live_positions',signal['position_id'])
            if not position or not position['quantity']:
                raise ValueError('Strategy exit requires an owned filled position')
            if position.get('protection_id') or position.get('protection_uncertain'):
                return dict(status='owned_protection_cancel_and_reconcile_before_exit',position_id=position['id'],broker_mutations_sent=0)
            quantity=position['quantity']
            product=position['product']
            price=(decimal(quote['bid'])/tick).to_integral_value(rounding=ROUND_FLOOR)*tick
        else:
            if self.safety_plan():
                return dict(status='ownership_or_protection_reconciliation_required',steps=self.safety_plan(),broker_mutations_sent=0)
            balance=reconciled_finances(self.journal,context,now=now)
            fee=decimal(spec['fee_reserve_inr'])
            price=decimal(quote['ask'])
            if price%tick:
                raise ValueError('Executable ask is not on the reviewed tick grid')
            unit_margin=decimal(context['unit_margin'])
            if not 0<unit_margin<=price:
                raise ValueError('Fresh unit margin estimate required for candidate sizing')
            reserved=sum(((decimal(a.get('reservation',{}).get('margin',0))+decimal(a.get('reservation',{}).get('fee',0)))
                *Decimal(a['payload']['quantity']-a.get('filled',0))/a['payload']['quantity']
                for a in self.journal.rows('live_actions') if a['kind']=='entry' and a['state'] in {'ACCEPTED','PARTIAL'}),Decimal(0))
            available=min(balance['cash'],decimal(context['available_funds'])-decimal(context.get('collateral',0)))-reserved
            if signal['strategy']=='swing':
                existing=sum((max(Decimal(0),balance['marks'][p['symbol']]-decimal(p['stop']))*p['quantity']
                    for p in self.journal.rows('live_positions') if p['quantity'] and p['strategy']=='swing'),Decimal(0))
                existing+=sum((decimal(a['payload']['price'])*(a['payload']['quantity']-a.get('filled',0))*Decimal('.06')
                    for a in self.journal.rows('live_actions') if a['kind']=='entry' and a['state'] in {'ACCEPTED','PARTIAL'}
                    and a['metadata']['intent']['strategy']=='swing'),Decimal(0))
                quantity=swing_quantity(nav=float(balance['nav']-fee),available_contribution=float(max(Decimal(0),available)),
                    margin_fraction=float(unit_margin/price),entry_price=float(price),stop_price=float(price*Decimal('.94')),
                    existing_stop_risk=float(existing),virtual_capital=self.journal.config['virtual_capital'],cost_reserve=float(fee))
                product='MTF'
            else:
                cash_only=bool(self.journal.get('live_meta','etf_cash_only_since')) or balance['nav']>=decimal(self.journal.config['etf_cash_only_nav_threshold'])
                product='DELIVERY' if cash_only else 'MTF'
                reference=1 if cash_only else decimal(self.journal.config['etf_allocation_reference'])
                target=balance['nav']*reference/self.journal.config['etf_slots']
                quantity=int(min((target-fee)/price,(available-fee)/(price if cash_only else unit_margin)))
            quantity=min(quantity,int(decimal(signal['median_volume'])*Decimal('.01')),
                quote['ask_quantity']//10,quote['cumulative_volume']//100)
            quantity=quantity//spec['lot_size']*spec['lot_size']
            if quantity<=0:
                return dict(status='no_fundable_executable_quantity',broker_mutations_sent=0)
        intent=OrderIntent(signal['signal_id'],signal['strategy'],signal['symbol'],signal['side'],quantity,float(price),product)
        # Full-quantity margin is independently re-read by the operator's check/execute.
        action=self.journal.regular(intent,spec,now=now,position_id=signal.get('position_id'),
            support=signal.get('support'),signal=signal)
        row=self.journal.get('live_events',signal['signal_id'])
        with self.journal.db:
            row.update(state='PREPARED_OPERATOR_REQUEST',action_id=action['id'])
            self.journal.put('live_events',row['id'],row)
        return dict(status='strategy_request_prepared_not_submitted',action=action,broker_mutations_sent=0)
