"""Quoted paper execution only: no broker client, HTTP, or real-account adoption."""
from decimal import Decimal
import hashlib
import json
import math

import pandas as pd

from .execution import ACTIVE, Fill, decimal, encoded
from .live_signals import decision, stamp
from .rupeezy_costs import RupeezyCosts


class QuotedPaperBroker:
    """Conservative next-quote model, not evidence of exchange fills or protection."""
    def __init__(self,runtime,*,order_ttl_seconds=30,depth_fraction=.1):
        if type(order_ttl_seconds) is not int or not 1<=order_ttl_seconds<=300 or not 0<depth_fraction<=.1:
            raise ValueError('Invalid paper execution budget')
        self.runtime,self.ledger=runtime,runtime.ledger
        self.ttl,self.depth_fraction=order_ttl_seconds,depth_fraction
        self.costs=RupeezyCosts(set(runtime.instruments),{s:1. for s in runtime.instruments},
            plan=self.ledger.config['broker_plan'])
        policy=dict(version=1,ttl=self.ttl,depth_fraction=depth_fraction,
            costs='dated_RupeezyCosts_without_provisional_refunds_not_contract_note',
            annual_rate=self.ledger.config['annual_interest_before_gst'],
            financing_gst=self.ledger.config['financing_gst'])
        window=getattr(runtime,'etf_entry_window',None)
        # Earlier models this one may replace: one 30-second order, then a window until 10:00.
        older=[dict(policy),dict(policy,version=2,etf_entry_minutes=45.)]
        if window is not None:
            policy.update(version=3,etf_entry_minutes=window.total_seconds()/60)
        self.ledger.db.execute('CREATE TABLE IF NOT EXISTS paper_model (id TEXT PRIMARY KEY,payload TEXT NOT NULL)')
        self.ledger.db.execute('CREATE TABLE IF NOT EXISTS paper_book_use (id TEXT PRIMARY KEY,quantity INTEGER NOT NULL)')
        self.ledger.db.execute('CREATE TABLE IF NOT EXISTS paper_fee_use (id TEXT PRIMARY KEY,amount TEXT NOT NULL)')
        self.ledger.db.commit()
        with self.ledger.db:
            self.ledger.db.execute('BEGIN IMMEDIATE')
            previous=self.ledger._get('paper_model','policy')
            if window is not None and previous in older:
                self.ledger._event('PAPER_MODEL_CHANGED',previous=previous,current=policy)
                previous=policy
            if previous is not None and previous!=policy:
                raise ValueError('Paper model changed; explicit journal migration required')
            self.ledger._put('paper_model','policy',policy)

    def _expired(self,order,when):
        window=self.runtime.etf_entry_window
        if window is not None and order['strategy']=='etf' and order['side']=='BUY':
            opening=stamp(order['created_at']).normalize()+pd.Timedelta(hours=9,minutes=15)
            return when>opening+window
        return (when-stamp(order['created_at'])).total_seconds()>self.ttl

    def _clock(self,when):
        previous=self.ledger._get('paper_model','clock')
        if previous:
            before=stamp(previous['at'])
            if when<before:
                raise ValueError('Paper event clock moved backwards')
            # Disclosed approximation: accrue on the last observed closing principal
            # for every elapsed calendar date, including weekends; not broker billing.
            for day in pd.date_range(before.normalize(),when.normalize()-pd.Timedelta(days=1),freq='D'):
                interest=decimal(previous['debt'])*decimal(self.ledger.config['annual_interest_before_gst'])/365
                self.ledger.charge(f'paper-interest:{day.date()}',interest,'interest')
                self.ledger.charge(f'paper-financing-gst:{day.date()}',interest*decimal(self.ledger.config['financing_gst']),'financing_gst')

    def _save_clock(self,when):
        with self.ledger.db:
            self.ledger._put('paper_model','clock',dict(at=when.isoformat(),debt=str(self.ledger._balance()['debt'])))

    def _fees(self,order,quantity,price,when):
        position=self.ledger._get('rt_positions',order['position_id'])
        entry=dict(entry_time=position['entry_at'],entry_price=float(position['average_price']),
            cash_funded=order['product']=='DELIVERY') if position and order['side']=='SELL' else None
        parts=self.costs.quote(order['symbol'],order['strategy'],order['side'].lower(),quantity,float(price),when,
            entry=entry,cash_funded=order['product']=='DELIVERY')
        # A hypothetical same-day tax refund is not a confirmed broker credit.
        parts['provisional_buy_tax_refund']=0.
        once={}
        for field in ('pledge','dp'):
            key=f'{field}:{order["symbol"]}:{order["side"]}:{when.date()}'
            if parts[field]:
                row=self.ledger.db.execute('SELECT amount FROM paper_fee_use WHERE id=?',(key,)).fetchone()
                if row:
                    parts[field]=0.
                else:
                    once[key]=str(parts[field])
        broker_key=f'brokerage:{order["intent_id"]}'
        row=self.ledger.db.execute('SELECT amount FROM paper_fee_use WHERE id=?',(broker_key,)).fetchone()
        charged=decimal(row[0]) if row else Decimal(0)
        if order['product']=='MTF' and self.costs.plan=='trader':
            parts['brokerage']=float(max(Decimal(0),Decimal(20)-charged))
        elif entry and stamp(entry['entry_time']).date()==when.date():
            parts['brokerage']=float(min(decimal(parts['brokerage']),max(Decimal(0),Decimal(20)-charged)))
        once[broker_key]=str(charged+decimal(parts['brokerage']))
        parts['gst']=.18*sum(parts[k] for k in ('brokerage','exchange','sebi','dp','pledge','ipft'))
        return sum((decimal(v) for v in parts.values()),Decimal(0)),once,parts

    def _cover(self):
        exits={o['position_id'] for o in self.ledger.orders() if o['side']=='SELL' and o['state'] in ACTIVE}
        exits.update(s['position_id'] for s in self.runtime.pending_signals() if s['side']=='SELL' and s['state']=='WAITING')
        for command in self.ledger.protection_commands():
            if command['position_id'] in exits:
                continue
            if command['cancel_before_replace']:
                self.ledger.confirm_protection_cancelled(command['position_id'],command['cancel_before_replace'])
            self.ledger.acknowledge_protection(command['position_id'],command['generation'],
                f'paper:auto:{command["position_id"]}:{command["generation"]}')

    def _exit_preparation(self,quote):
        waiting={s.get('position_id') for s in self.runtime.pending_signals() if s['side']=='SELL' and s['state']=='WAITING'}
        for p in self.ledger.positions():
            trigger=p['id'] in waiting or (p['symbol']==quote.symbol and p['strategy']=='swing'
                and (quote.bid<=float(p['stop']) or quote.bid>=float(p['target'])))
            if not trigger:
                continue
            if p['id'] not in waiting and p['strategy']=='swing' and p['symbol']==quote.symbol:
                reason='stop' if quote.bid<=float(p['stop']) else 'target'
                self.runtime.queue(decision('swing',p['symbol'],'SELL',reason,quote.observed_at,
                    self.runtime.engine.calendar,position_id=p['id']))
                waiting.add(p['id'])
            for o in self.ledger.orders():
                if o['position_id']==p['id'] and o['side']=='BUY' and o['state'] in {'PAPER_PENDING','PARTIAL'}:
                    self.ledger.set_order_state(o['intent_id'],'CANCELLED',confirmed_filled=o['filled'])
            if p.get('acknowledged_protection'):
                self.ledger.confirm_protection_cancelled(p['id'],p['acknowledged_protection'])

    def on_quote(self,quote):
        quote.validate(allow_missing_price_bands=self.runtime.allow_missing_price_bands)
        when=stamp(quote.observed_at)
        if quote.symbol in self.runtime.quotes and stamp(quote.updated_at)<stamp(self.runtime.quotes[quote.symbol].updated_at):
            raise ValueError('Out-of-order paper quote')
        self._clock(when)
        self._save_clock(when)
        if not self.runtime.engine.calendar.is_open(when):
            return dict(intents=[],fills=[])
        if self.runtime.risk_guard:
            self.ledger.mark(quote.symbol,(quote.bid+quote.ask)/2,quote.observed_at)
            self.runtime.risk_guard.observe(when)
        if self.ledger.snapshot()['account']['entry_halt']:
            for o in self.ledger.orders():
                if o['side']=='BUY' and o['state'] in {'PAPER_PENDING','PARTIAL'}:
                    self.ledger.set_order_state(o['intent_id'],'CANCELLED',confirmed_filled=o['filled'])
        self._exit_preparation(quote)
        before=self.ledger.orders()
        fills=[]
        revision=hashlib.sha256(encoded(dict(symbol=quote.symbol,at=quote.updated_at,bid=quote.bid,ask=quote.ask,
            bid_quantity=quote.bid_quantity,ask_quantity=quote.ask_quantity,volume=quote.cumulative_volume)).encode()).hexdigest()
        for order in sorted(before,key=lambda o:(o['side']=='BUY',o['created_at'],o['intent_id'])):
            if order['state'] not in {'PAPER_PENDING','PARTIAL'} or order['symbol']!=quote.symbol:
                continue
            if order['side']=='BUY' and self.ledger._account()['entry_halt']:
                self.ledger.set_order_state(order['intent_id'],'CANCELLED',confirmed_filled=order['filled'])
                continue
            age=(when-stamp(order['created_at'])).total_seconds()
            if self._expired(order,when):
                self.ledger.set_order_state(order['intent_id'],'CANCELLED',confirmed_filled=order['filled'])
                if order['side']=='SELL' and self.ledger._get('rt_positions',order['position_id']):
                    self.runtime.queue(decision(order['strategy'],order['symbol'],'SELL',order['reason'],when,
                        self.runtime.engine.calendar,position_id=order['position_id']))
                continue
            if age<=0 or stamp(quote.updated_at)<=stamp(order['created_at']):
                continue
            price=decimal(quote.ask if order['side']=='BUY' else quote.bid)
            if order['side']=='BUY' and price>decimal(order['limit_price']) or order['side']=='SELL' and price<decimal(order['limit_price']):
                continue
            worked=order['strategy']=='etf' and order['side']=='BUY' and self.runtime.etf_entry_window is not None
            if (quote.ask-quote.bid)/((quote.ask+quote.bid)/2)>(.0025 if worked else .003):
                continue
            lot=self.runtime.instruments[quote.symbol]['lot_size']
            key=f'{revision}:{order["side"]}'
            row=self.ledger.db.execute('SELECT quantity FROM paper_book_use WHERE id=?',(key,)).fetchone()
            used=row[0] if row else 0
            displayed=quote.ask_quantity if order['side']=='BUY' else quote.bid_quantity
            quantity=min(order['quantity']-order['filled'],max(0,math.floor(displayed*self.depth_fraction)-used))
            day_key=f'entry_volume:{quote.symbol}:{when.date()}'
            row=self.ledger.db.execute('SELECT quantity FROM paper_book_use WHERE id=?',(day_key,)).fetchone()
            day_used=row[0] if row else 0
            if order['side']=='BUY':
                quantity=min(quantity,max(0,math.floor(quote.cumulative_volume*.01)-day_used))
            quantity=quantity//lot*lot
            if not quantity:
                continue
            fee,fee_keys,parts=self._fees(order,quantity,price,when)
            if order['side']=='BUY':
                balance=self.ledger._balance()
                released=decimal(order['margin_fraction'])*decimal(order['limit_price'])*quantity
                released+=decimal(order['fee_reserve'])*quantity/order['quantity']
                contribution=decimal(order['margin_fraction'])*price*quantity+fee
                risk_cap=(balance['nav']-fee)*decimal(self.ledger.config['swing_aggregate_stop_risk_fraction_nav'])
                if (balance['cash']-contribution<balance['reserve']-released
                        or order['strategy']=='swing' and balance['planned_swing_risk']>risk_cap):
                    if worked:
                        continue  # Too small a part to cover its fixed fees; keep working the order.
                    self.ledger.halt_entries('paper_modeled_fill_cost_exceeds_reserved_cash_or_risk')
                    self.ledger.set_order_state(order['intent_id'],'CANCELLED',confirmed_filled=order['filled'])
                    continue
            fill_id=f'paper-quote:{order["intent_id"]}:{revision[:20]}:{order["filled"]}'
            fill=Fill(fill_id,order['intent_id'],quantity,float(price),float(fee),when.isoformat())
            def checkpoint(db):
                db.execute('INSERT INTO paper_book_use VALUES (?,?) ON CONFLICT(id) DO UPDATE SET quantity=excluded.quantity',(key,used+quantity))
                if order['side']=='BUY':
                    db.execute('INSERT INTO paper_book_use VALUES (?,?) ON CONFLICT(id) DO UPDATE SET quantity=excluded.quantity',(day_key,day_used+quantity))
                for fee_key,amount in fee_keys.items():
                    db.execute('INSERT INTO paper_fee_use VALUES (?,?) ON CONFLICT(id) DO UPDATE SET amount=excluded.amount',(fee_key,amount))
                self.ledger._event('MODELED_QUOTE_FILL',fill_id=fill_id,fee_parts=parts,
                    note='Simulated displayed-liquidity fill; not exchange or queue-position evidence')
            self.ledger.apply_fill(fill,after_fill=checkpoint)
            fills.append(dict(fill_id=fill_id,intent_id=order['intent_id'],quantity=quantity,price=float(price),fees=float(fee)))
            if self.runtime.risk_guard:
                self.runtime.risk_guard.observe(when)
        self._cover()
        intents=self.runtime.on_quote(quote)
        self._cover()
        self._save_clock(when)
        return dict(intents=intents,fills=fills)
