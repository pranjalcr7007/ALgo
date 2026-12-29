"""Single-threaded signal -> reservation -> explicit paper fill -> protection workflow."""
from dataclasses import dataclass
import hashlib
import json
import math

import pandas as pd

from .execution import decimal
from .etf_rotation import Quote, entry_ceiling, execution_child
from .live_signals import stamp
from .production import OrderIntent, swing_quantity


@dataclass(frozen=True)
class BookQuote:
    symbol: str
    bid: float
    ask: float
    bid_quantity: int
    ask_quantity: int
    cumulative_volume: int
    updated_at: str
    observed_at: str
    band_low: float | None
    band_high: float | None

    def validate(self,*,allow_missing_price_bands=False):
        age = (stamp(self.observed_at)-stamp(self.updated_at)).total_seconds()
        if not 0 <= age <= 2:
            raise ValueError('Stale or future quote')
        if any(not math.isfinite(v) for v in (self.bid,self.ask)):
            raise ValueError('Nonfinite book')
        if not 0<self.bid<=self.ask:
            raise ValueError('Invalid executable book')
        if self.band_low is None and self.band_high is None:
            if not allow_missing_price_bands:
                raise ValueError('Price bands required unless explicitly broker-enforced')
        elif (self.band_low is None or self.band_high is None
                or any(not math.isfinite(v) for v in (self.band_low,self.band_high))
                or not 0<self.band_low<=self.bid<=self.ask<=self.band_high):
            raise ValueError('Invalid book or price bands')
        if any(type(v) is not int or v < 0 for v in (self.bid_quantity,self.ask_quantity,self.cumulative_volume)):
            raise ValueError('Invalid depth/volume')
        return age


class TradingRuntime:
    def __init__(self, ledger, engine, instruments, margin_estimator, risk_guard=None, *,
                 allow_missing_price_bands=False, etf_entry_minutes=None, mark_age_seconds=2):
        self.ledger, self.engine, self.instruments, self.margin_estimator = ledger,engine,instruments,margin_estimator
        self.quotes = {}
        # Paper only: keep each ETF entry working after the open, as one order for its full target.
        self.etf_entry_window = None if etf_entry_minutes is None else pd.Timedelta(minutes=etf_entry_minutes)
        self.mark_age_seconds = mark_age_seconds
        self.errors = []
        self.risk_guard = risk_guard
        # Paper only: without broker circuit limits, orders must stay inside the bid/ask.
        self.allow_missing_price_bands = allow_missing_price_bands
        self.ledger.db.execute('CREATE TABLE IF NOT EXISTS rt_signals (id TEXT PRIMARY KEY,payload TEXT NOT NULL,state TEXT NOT NULL)')
        self.ledger.db.commit()

    def entry_deadline(self, signal):
        window = self.etf_entry_window if signal['strategy']=='etf' else None
        return stamp(signal['executable_at'])+(window or pd.Timedelta(seconds=30))

    def reopen_etf_entries(self, now):
        """Put back picks an earlier, shorter entry window dropped while today's is still open."""
        if self.etf_entry_window is None:
            return []
        held = {p['symbol'] for p in self.ledger.positions()}
        output = [s for s in self.pending_signals() if s['strategy']=='etf' and s['side']=='BUY'
            and s['state']=='EXPIRED_NO_POSTPONED_ENTRY' and stamp(now)<=self.entry_deadline(s)
            and s['symbol'] not in held and self.ledger._get('rt_orders',s['signal_id']) is None]
        for signal in output:
            self._state(signal['signal_id'],'WAITING')
        return output

    def queue(self, signal):
        payload = json.dumps(signal,sort_keys=True,allow_nan=False)
        with self.ledger.db:
            self.ledger.db.execute('BEGIN IMMEDIATE')
            row = self.ledger.db.execute('SELECT payload FROM rt_signals WHERE id=?',(signal['signal_id'],)).fetchone()
            if row:
                if row[0] != payload:
                    raise ValueError('Conflicting signal replay')
                return
            self.ledger.db.execute('INSERT INTO rt_signals VALUES (?,?,?)',(signal['signal_id'],payload,'WAITING'))

    def on_minutes(self, symbol, frame, asof):
        positions = [p for p in self.ledger.positions() if p['symbol']==symbol and p['strategy']=='swing']
        for position in positions:
            signal = self.engine.swing_exit(position,frame,asof)
            if signal:
                self.queue(signal)
        if not positions:
            signal = self.engine.swing(symbol,frame,asof)
            if signal:
                self.queue(signal)

    def on_daily(self, frames, asof, availability, *, allow_partial=False):
        positions = self.ledger.positions()
        for signal in self.engine.etfs(frames,asof,positions,availability=availability,allow_partial=allow_partial):
            self.queue(signal)
        with self.ledger.db:
            self.ledger.db.execute('BEGIN IMMEDIATE')
            for position in positions:
                if 'next_monthly_peak' in position:
                    position['peak'] = str(position.pop('next_monthly_peak'))
                    self.ledger._put('rt_positions',position['id'],position)

    def pending_signals(self):
        return [dict(json.loads(r[0]),state=r[1]) for r in self.ledger.db.execute('SELECT payload,state FROM rt_signals ORDER BY id')]

    def _state(self, signal_id, state):
        with self.ledger.db:
            self.ledger.db.execute('UPDATE rt_signals SET state=? WHERE id=?',(state,signal_id))

    def on_quote(self, quote):
        quote.validate(allow_missing_price_bands=self.allow_missing_price_bands)
        if quote.symbol in self.quotes and stamp(quote.updated_at)<stamp(self.quotes[quote.symbol].updated_at):
            raise ValueError('Out-of-order quote')
        self.quotes[quote.symbol] = quote
        self.ledger.mark(quote.symbol,(quote.bid+quote.ask)/2,quote.observed_at)
        if not self.engine.calendar.is_open(quote.observed_at):
            return []
        if self.risk_guard:
            self.risk_guard.observe(quote.observed_at)
        for p in self.ledger.positions():
            if p['symbol']==quote.symbol and p['strategy']=='swing':
                reason = 'stop' if quote.bid<=float(p['stop']) else 'target' if quote.bid>=float(p['target']) else None
                if reason:
                    from .live_signals import decision
                    existing = [s for s in self.pending_signals() if s['side']=='SELL' and s.get('position_id')==p['id'] and s['state']=='WAITING']
                    if not existing:
                        self.queue(decision('swing',p['symbol'],'SELL',reason,quote.observed_at,self.engine.calendar,position_id=p['id']))
        eligible = [s for s in self.pending_signals() if s['state']=='WAITING' and stamp(s['executable_at'])<=stamp(quote.observed_at)]
        created = []
        for signal in sorted(eligible,key=lambda s:(s['side']=='BUY',s['strategy']=='swing',s.get('rank',0),s['symbol'])):
            candidate_quote = self.quotes.get(signal['symbol'])
            if candidate_quote is None:
                continue
            try:
                candidate_quote.validate(allow_missing_price_bands=self.allow_missing_price_bands)
                if (stamp(quote.observed_at)-stamp(candidate_quote.updated_at)).total_seconds()>2:
                    continue
                intent = self._route(signal,candidate_quote)
                if intent:
                    created.append(intent)
            except ValueError as error:
                self.errors.append(dict(signal_id=signal['signal_id'],reason=str(error)))
        return created

    def _route(self, signal, quote):
        previous=self.ledger._get('rt_orders',signal['signal_id'])
        if previous is not None:
            self._state(signal['signal_id'],'RESERVED_PAPER_INTENT' if previous['state']!='UNKNOWN' else 'ORDER_UNKNOWN_RECONCILE')
            return None
        now = stamp(quote.observed_at)
        if signal['side']=='BUY' and now>self.entry_deadline(signal):
            self._state(signal['signal_id'],'EXPIRED_NO_POSTPONED_ENTRY')
            return None
        position = next((p for p in self.ledger.positions() if p['id']==signal.get('position_id')),None)
        if signal['side']=='SELL':
            if position is None:
                self._state(signal['signal_id'],'POSITION_ALREADY_CLOSED')
                return None
            buys = [o for o in self.ledger.orders() if o['position_id']==position['id'] and o['side']=='BUY' and o['state'] in {'PAPER_PENDING','PARTIAL','UNKNOWN'}]
            if buys:
                raise ValueError('Cancel/reconcile remaining entry quantity before a discretionary exit')
            if position.get('acknowledged_protection'):
                raise ValueError('Protection cancellation acknowledgment required before competing exit')
            if any(o['position_id']==position['id'] and o['side']=='SELL' and o['state'] in {'PAPER_PENDING','PARTIAL','UNKNOWN'} for o in self.ledger.orders()):
                return None
        spec = self.instruments.get(signal['symbol'])
        if not spec or spec.get('verified') is not True or spec.get('exchange')!='NSE_EQ' or spec.get('series')!='EQ':
            raise ValueError('Verified EQ identity, tick and lot specification required')
        if spec.get('instrument_name')!='EQUITIES' or not spec.get('isin'):
            raise ValueError('Index/ambiguous instrument cannot be traded as an equity or ETF')
        snapshot = self.ledger.snapshot()
        if signal['side']=='BUY' and (any(s['side']=='SELL' and s['state']=='WAITING' for s in self.pending_signals())
                or any(o['side']=='SELL' and o['state'] in {'PAPER_PENDING','PARTIAL','UNKNOWN'} for o in self.ledger.orders())):
            raise ValueError('Scheduled/pending exits have priority over new entries')
        # All held marks must be current before NAV can fund an additional entry.
        if signal['side']=='BUY' and any(not 0 <= (now-stamp(p['mark_at'])).total_seconds() <= self.mark_age_seconds for p in self.ledger.positions()):
            raise ValueError('Held-position marks not current for entry NAV')
        mid = (quote.bid+quote.ask)/2
        stop = quote.ask*.94 if signal['strategy']=='swing' else None
        fee_reserve = float(spec.get('fee_reserve_inr',0))
        if fee_reserve<=0:
            raise ValueError('Explicit transaction-cost reserve required')
        worked = signal['side']=='BUY' and signal['strategy']=='etf' and self.etf_entry_window is not None
        buy_price = quote.ask
        if worked:
            buy_price = float(entry_ceiling(Quote(quote.bid,quote.ask,quote.validate(allow_missing_price_bands=self.allow_missing_price_bands),
                quote.ask_quantity,quote.cumulative_volume),signal['signal_close'],spec['tick_inr']))
            if quote.band_high is not None:
                buy_price = min(buy_price,quote.band_high)
        margin_fraction, product = 1., position['product'] if position else 'MTF'
        if signal['side']=='BUY':
            if signal['strategy']=='etf':
                funding = self.ledger.funding(quote.observed_at)
                product = funding['product']
            estimate = self.margin_estimator(signal['symbol'],product,1,quote.ask,quote.observed_at)
            if estimate.get('verified') is not True or not 0 <= (now-stamp(estimate['as_of'])).total_seconds()<=2:
                raise ValueError('Fresh verified broker-margin estimate required')
            margin_fraction = estimate['required_margin']/quote.ask
            if not 0 < margin_fraction<=1:
                raise ValueError('Invalid margin fraction; do not infer borrowing from trading power')
            if product=='DELIVERY':
                margin_fraction = 1.
            if signal['strategy']=='swing':
                quantity = swing_quantity(nav=snapshot['nav']-fee_reserve,available_contribution=max(0,snapshot['available_contribution']),
                    margin_fraction=margin_fraction,entry_price=quote.ask,stop_price=stop,
                    existing_stop_risk=snapshot['planned_swing_risk'],virtual_capital=self.ledger.config['virtual_capital'],cost_reserve=fee_reserve)
            else:
                # A worked order fills in parts, so one more reserve covers fees charged on the first part.
                kept = fee_reserve*(2 if worked else 1)
                quantity = math.floor(min(float(funding['target_notional'])-fee_reserve,
                    max(0,snapshot['available_contribution']-kept)/margin_fraction)/buy_price)
            quantity = min(quantity,math.floor(signal['median_volume']*.01))
        else:
            quantity = position['quantity']
        if quantity<1:
            raise ValueError('No executable quantity after shared-risk/funding/liquidity limits')
        age = quote.validate(allow_missing_price_bands=self.allow_missing_price_bands)
        low, high = (quote.bid,quote.ask) if quote.band_low is None else (quote.band_low,quote.band_high)
        book = Quote(quote.bid,quote.ask,age,quote.ask_quantity if signal['side']=='BUY' else quote.bid_quantity,
            quote.cumulative_volume)
        if worked:
            price,quantity = buy_price,quantity//spec['lot_size']*spec['lot_size']
            if quantity<1:
                raise ValueError('No executable quantity after shared-risk/funding/liquidity limits')
        else:
            price,quantity = execution_child(signal['side'].lower(),book,mid,signal.get('signal_close',mid),
                spec['tick_inr'],spec['lot_size'],quantity,entry_volume_cap=quantity if signal['side']=='BUY' else None,
                band_low=low,band_high=high)
        if signal['side']=='BUY':
            exact = self.margin_estimator(signal['symbol'],product,quantity,float(price),quote.observed_at)
            if exact.get('verified') is not True or not 0 <= (now-stamp(exact['as_of'])).total_seconds()<=2:
                raise ValueError('Full-quantity margin estimate not current')
            if exact['required_margin']+fee_reserve>snapshot['available_contribution']:
                raise ValueError('Full-order broker margin exceeds unreserved funds')
            margin_fraction = max(margin_fraction,exact['required_margin']/(float(price)*quantity))
        intent = OrderIntent(signal['signal_id'],signal['strategy'],signal['symbol'],signal['side'],quantity,float(price),product)
        self.ledger.reserve(intent,margin_fraction=margin_fraction,fee_reserve=fee_reserve,planned_stop=stop,
            support=signal.get('support'),created_at=quote.observed_at,position_id=signal.get('position_id'),reason=signal['reason'])
        self._state(signal['signal_id'],'RESERVED_PAPER_INTENT')
        return self.ledger._get('rt_orders',intent.intent_id)
