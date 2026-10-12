"""Fail-closed checks for operator-reviewed requests; never synthesizes real NAV."""
from decimal import Decimal
import hashlib
import json
from pathlib import Path

import pandas as pd

from .execution import decimal
from .live_signals import stamp


def fee_reserve(finance):
    if finance.get('unreconciled_fees') is False:
        return Decimal(0)
    if finance.get('estimated_fees_accepted') is not True:
        raise ValueError('Actual charges or explicitly accepted conservative fee reserve required')
    if finance.get('unreconciled_fee_reserve_inr') is None:
        raise ValueError('Positive reserve for unitemized charges required')
    reserve=decimal(finance.get('unreconciled_fee_reserve_inr'))
    if reserve<=0:
        raise ValueError('Positive reserve for unitemized charges required')
    return reserve


def load_financial_statement(path,account,*,now):
    path=Path(path)
    if path.is_symlink() or path.stat().st_mode&0o077:
        raise ValueError('Private operator-reviewed broker statement required')
    data=json.loads(path.read_text())
    if data.get('source')!='operator_reviewed_broker_cash_and_loan_statement' or data.get('account')!=account:
        raise ValueError('Broker cash/debt statement with matching account required')
    document=Path(data['source_document'])
    if document.is_symlink() or not document.is_file() or hashlib.sha256(document.read_bytes()).hexdigest()!=data['source_sha256']:
        raise ValueError('Referenced broker source-document digest mismatch')
    when=stamp(data['as_of'])
    current=stamp(now)
    if when.date()!=current.date() or not 0<=(current-when).total_seconds()<=86400:
        raise ValueError('Current-session cash/debt statement required')
    if data.get('cash_balance') is None or data.get('loan_principal') is None:
        raise ValueError('Actual cash and principal required; neither may be inferred from available funds')
    if decimal(data['cash_balance'])<0 or decimal(data['loan_principal'])<0:
        raise ValueError('Nonnegative actual cash and principal required')
    fee_reserve(data)
    if not isinstance(data.get('positions'),list):
        raise ValueError('Full account position quantities must be reconciled')
    return data


def reconciled_finances(journal,context,*,now):
    when=stamp(now)
    finance=context.get('finance')
    if finance and finance.get('source')=='broker_fills_net_equity_ledger':
        return ledger_finances(journal,context,now=when)
    if not finance or finance.get('source')!='operator_reviewed_broker_cash_and_loan_statement':
        raise ValueError('Real finance statement required; available funds are not NAV')
    if finance.get('account')!=journal.account:
        raise ValueError('Financial identity is not reconciled')
    reserve=fee_reserve(finance)
    dated=stamp(finance['as_of'])
    if dated.date()!=when.date() or not 0<=(when-dated).total_seconds()<=86400:
        raise ValueError('Current-session cash/debt statement required')
    if any(stamp(f['timestamp'])>dated for f in journal.rows('live_fills')):
        raise ValueError('Reconcile cash/principal after the latest real fill')
    account_positions=context.get('account_positions')
    if not isinstance(account_positions,list):
        raise ValueError('Full fresh broker position quantities required')
    def quantities(rows):
        result={}
        for p in rows:
            if type(p['quantity']) is not int or p['quantity']<0:
                raise ValueError('No unknown or short account positions allowed')
            key=(p['symbol'],p['product'])
            if key in result:
                raise ValueError('Ambiguous account position identity')
            if p['quantity']:
                result[key]=p['quantity']
        return result
    declared=quantities(finance['positions'])
    if declared!=quantities(account_positions):
        raise ValueError('Statement and broker quantities disagree; do not add holdings twice')
    managed=quantities([p for p in journal.rows('live_positions') if p['quantity']])
    if any(declared.get(k)!=q for k,q in managed.items()):
        raise ValueError('Owned quantities differ from broker positions')
    marks={}
    for p in finance['positions']:
        if not p['quantity']:
            continue
        mark=context['quotes'].get(p['symbol'])
        if not mark or not 0<=(when-stamp(mark['as_of'])).total_seconds()<=2:
            raise ValueError('All account marks must be current for sizing NAV')
        low,bid,ask,high=[decimal(mark[k]) for k in ('band_low','bid','ask','band_high')]
        if not 0<low<=bid<=ask<=high:
            raise ValueError('All account marks need valid current books and bands')
        marks[p['symbol']]=(bid+ask)/2
    if finance.get('cash_balance') is None or finance.get('loan_principal') is None:
        raise ValueError('Actual cash and principal required; neither may be inferred from available funds')
    cash,debt=decimal(finance['cash_balance'])-reserve,decimal(finance['loan_principal'])
    if min(cash,debt)<0:
        raise ValueError('Nonnegative reconciled cash and actual principal required')
    nav=cash+sum((marks[p['symbol']]*p['quantity'] for p in finance['positions'] if p['quantity']),Decimal(0))-debt
    if nav<=0:
        raise ValueError('Reconciled real NAV must be positive')
    return dict(nav=nav,cash=cash,debt=debt,marks=marks,declared=declared,
        fee_reserve=reserve,fees_estimated=reserve>0)


def ledger_finances(journal,context,*,now):
    from .live_finance import quantity_map
    finance=context['finance']
    if (finance!=journal.get('live_meta','finance_snapshot') or finance.get('account')!=journal.account
            or not 0<=(stamp(now)-stamp(finance['as_of'])).total_seconds()<=10):
        raise ValueError('Fresh committed account-fill reconciliation required')
    if any(f['fill_id'] not in finance['accounted_fill_ids'] for f in journal.rows('live_fills')):
        raise ValueError('Account ledger has not reconciled every owned fill')
    declared=quantity_map(finance['positions'])
    if declared!=quantity_map(context['account_positions']):
        raise ValueError('Account inventory changed since reconciliation')
    managed=quantity_map([p for p in journal.rows('live_positions') if p['quantity']])
    if any(declared.get(k)!=q for k,q in managed.items()):
        raise ValueError('Owned and account quantities disagree')
    marks={}
    for symbol,_ in declared:
        quote=context['quotes'].get(symbol)
        if not quote or not 0<=(stamp(now)-stamp(quote['as_of'])).total_seconds()<=2:
            raise ValueError('Fresh marks for every account holding required')
        low,bid,ask,high=[decimal(quote[k]) for k in ('band_low','bid','ask','band_high')]
        if not 0<low<=bid<=ask<=high:
            raise ValueError('Valid executable account marks required')
        marks[symbol]=(bid+ask)/2
    reserve=fee_reserve(finance)
    nav=decimal(finance['net_cash_before_charges'])-reserve+sum(
        (marks[symbol]*q for (symbol,_),q in declared.items()),Decimal(0))
    if nav<=0:
        raise ValueError('Conservative account equity is not positive')
    cash=min(nav,max(Decimal(0),decimal(finance['available_cash_limit'])-reserve))
    return dict(nav=nav,cash=cash,debt=None,marks=marks,declared=declared,
        fee_reserve=reserve,fees_estimated=True,funding_upper_bound=decimal(finance['funding_upper_bound']))


def check_request(action,journal,context,*,calendar,now):
    when=stamp(now)
    reservation={}
    if not calendar.is_open(when):
        raise ValueError('Ordinary verified exchange session required')
    if (context.get('account')!=journal.account or context.get('network_permissions_reviewed') is not True
            or not 0<=(when-stamp(context['as_of'])).total_seconds()<=2):
        raise ValueError('Current matching account and reviewed network permissions required')
    if not 0<=(when-stamp(context['account_as_of'])).total_seconds()<=10:
        raise ValueError('Cash and position evidence exceeded the account snapshot window')
    request=action['payload']
    signal=action['metadata'].get('signal')
    if signal is not None:
        intent=action['metadata']['intent']
        if any(signal[k]!=intent[k] for k in ('symbol','strategy','side')):
            raise ValueError('Strategy signal differs from the reviewed intent')
        if not stamp(signal['available_at'])<=stamp(signal['executable_at'])<=when:
            raise ValueError('Strategy signal not yet executable')
        if intent['side']=='BUY' and when>stamp(signal['executable_at'])+pd.Timedelta(seconds=30):
            raise ValueError('Strategy entry signal expired; no postponed entry')
        if intent['side']=='BUY':
            if (decimal(context['quotes'][intent['symbol']]['ask'])>decimal(signal['signal_close'])*Decimal('1.02')
                    or request['quantity']>int(decimal(signal['median_volume'])*Decimal('.01'))):
                raise ValueError('Strategy signal gap or median-volume entry cap exceeded')
    positions=journal.rows('live_positions')
    dispatched=[a for a in journal.rows('live_actions') if a['state'] in
        {'DISPATCHING_UNKNOWN','UNKNOWN_RECONCILE','REQUIRES_EDIS_RECONCILIATION','ACK_AWAITING_RECONCILIATION'}]
    if action['kind']=='entry' and dispatched:
        raise ValueError('Uncertain order/protection must reconcile before a new entry')
    if signal is not None and signal['side']=='BUY':
        waiting=[r['signal'] for r in journal.rows('live_events') if r.get('type')=='strategy_signal'
            and r.get('state')=='WAITING' and stamp(r['signal']['executable_at'])<=when
            and (r['signal']['side']=='SELL' or when<=stamp(r['signal']['executable_at'])+pd.Timedelta(seconds=30))]
        if any(s['side']=='SELL' for s in waiting):
            raise ValueError('Queued strategy exits have priority over entries')
        if signal['strategy']=='swing' and (any(s['strategy']=='etf' and s['side']=='BUY' for s in waiting)
                or any(a['kind']=='entry' and a['state']=='AWAITING_OPERATOR'
                    and a['metadata']['intent']['strategy']=='etf' for a in journal.rows('live_actions'))):
            raise ValueError('ETF requests have priority over swing entries')
    if action['kind'] in {'cancel_entry','cancel_exit','cancel_protection'}:
        return dict(account=journal.account,as_of=context['as_of'],safe_to_dispatch=True,
            reason='explicit_owned_order_cancellation_not_an_entry')
    symbol=(action['metadata'].get('intent') or {}).get('symbol')
    owned=journal.get('live_positions',action['position_id'])
    if action['kind']=='protect':
        symbol=owned['symbol'] if owned else None
    quote=context['quotes'].get(symbol)
    if not quote or not 0<=(when-stamp(quote['as_of'])).total_seconds()<=2:
        raise ValueError('Fresh executable quote required')
    bid,ask=decimal(quote['bid']),decimal(quote['ask'])
    if not 0<decimal(quote['band_low'])<=bid<=ask<=decimal(quote['band_high']):
        raise ValueError('Reviewed current book and price bands required')
    if action['kind']=='protect':
        if not owned or request['stoploss']['quantity']!=owned['quantity']:
            raise ValueError('Protection quantity differs from owned real fills')
        if not decimal(request['stoploss']['trigger_price'])<bid<=ask<decimal(request['profit']['trigger_price']):
            raise ValueError('Price already crossed a protection trigger; operator exit review required')
        pending=[a for a in journal.rows('live_actions') if a['position_id']==owned['id'] and a['kind']=='exit'
            and a['state'] not in {'FILLED','CANCELLED','REJECTED','ABANDONED_PREVIEW'}]
        if pending:
            raise ValueError('Competing exit exists')
    elif action['kind']=='exit':
        journal.exit_quantity(action['position_id'],request['quantity'],action_id=action['id'])
    else:
        if not 0<=(when-stamp(context['protection_as_of'])).total_seconds()<=10:
            raise ValueError('Fresh broker protection evidence required')
        for p in positions:
            if p['quantity'] and p['strategy']=='swing' and (not p.get('protection_id') or p.get('protection_uncertain')
                    or p['id'] not in context.get('verified_protected_positions',[])):
                raise ValueError('Real filled swing quantity is not protected')
        price=decimal(request['price'])
        if not decimal(quote['band_low'])<=price<=decimal(quote['band_high']):
            raise ValueError('Order limit outside current price bands')
        spread=(ask-bid)/((ask+bid)/2)
        depth=quote.get('ask_quantity')
        volume=quote.get('cumulative_volume')
        if (spread>Decimal('.003') or type(depth) is not int or type(volume) is not int
                or request['quantity']>depth//10 or request['quantity']>volume//100):
            raise ValueError('Entry exceeds spread, displayed-depth or observed-volume safeguards')
        balances=reconciled_finances(journal,context,now=when)
        nav,cash,marks,declared=[balances[k] for k in ('nav','cash','marks','declared')]
        if any(k[0]==symbol for k in declared):
            raise ValueError('Already holding this symbol, including manual holdings')
        margin=decimal(context['required_margin'])
        fee=decimal(action['metadata']['spec']['fee_reserve_inr'])
        pending=sum((decimal(a.get('reservation',{}).get('margin',0))+
            decimal(a.get('reservation',{}).get('fee',0)))*(a['payload']['quantity']-a.get('filled',0))/a['payload']['quantity']
            for a in journal.rows('live_actions') if a['kind']=='entry' and a['state'] in {'ACCEPTED','PARTIAL'})
        if not 0<margin<=decimal(request['price'])*request['quantity'] or fee<=0:
            raise ValueError('Fresh full-quantity margin and explicit fee reserve required')
        available=decimal(context['available_funds'])-decimal(context.get('collateral',0))
        if margin+fee>min(cash,available)-pending:
            raise ValueError('Full request exceeds unreserved actual cash/margin contribution')
        if any(a['kind']=='exit' and a['state'] not in {'FILLED','CANCELLED','REJECTED','ABANDONED_PREVIEW'} for a in journal.rows('live_actions')):
            raise ValueError('Owned exits must complete before new entries')
        if action['metadata']['intent']['strategy']=='swing':
            virtual=decimal(journal.config['virtual_capital'])
            notional=decimal(request['price'])*request['quantity']
            risk=notional*Decimal('.06')
            existing=sum((max(Decimal(0),marks[p['symbol']]-decimal(p['stop']))*p['quantity']
                for p in positions if p['quantity'] and p['strategy']=='swing'),Decimal(0))
            reserved=sum(decimal(a['payload']['price'])*(a['payload']['quantity']-a.get('filled',0))*Decimal('.06')
                for a in journal.rows('live_actions') if a['kind']=='entry' and a['state'] in {'ACCEPTED','PARTIAL'}
                and a['metadata']['intent']['strategy']=='swing')
            if (risk>virtual*decimal(journal.config['swing_risk_fraction_virtual'])
                    or notional>virtual*decimal(journal.config['swing_position_fraction_virtual'])
                    or existing+reserved+risk>(nav-fee)*decimal(journal.config['swing_aggregate_stop_risk_fraction_nav'])):
                raise ValueError('Backtested virtual or shared real-NAV risk ceiling exceeded')
        else:
            latch=journal.get('live_meta','etf_cash_only_since')
            cash_only=bool(latch) or nav>=decimal(journal.config['etf_cash_only_nav_threshold'])
            expected='DELIVERY' if cash_only else 'MTF'
            reference=1 if cash_only else decimal(journal.config['etf_allocation_reference'])
            if request['product']!=expected or decimal(request['price'])*request['quantity']+fee>nav*reference/journal.config['etf_slots']:
                raise ValueError('ETF funding latch or target size violated')
            if cash_only and not latch:
                with journal.db:
                    journal.put('live_meta','etf_cash_only_since',dict(as_of=when.isoformat()))
        if request['product']=='MTF' and context.get('mtf_terms_reviewed') is not True:
            raise ValueError('Account-specific MTF terms/DDPI need operator review')
        strategy=action['metadata']['intent']['strategy']
        slots={p['id'] for p in positions if p['quantity'] and p['strategy']==strategy}
        slots.update(a['position_id'] for a in journal.rows('live_actions') if a['kind']=='entry'
            and a['metadata']['intent']['strategy']==strategy and a['state'] in {'ACCEPTED','PARTIAL'})
        if len(slots)>= (journal.config['etf_slots'] if strategy=='etf' else 10):
            raise ValueError('Strategy position slot limit exceeded')
        reservation=dict(margin=str(margin),fee=str(fee))
    return dict(account=journal.account,as_of=context['as_of'],safe_to_dispatch=True,
        reservation=reservation,
        finance_source='broker_statement_not_paper_nav' if action['kind']=='entry' else None,
        fees_estimated=balances['fees_estimated'] if action['kind']=='entry' else False)
