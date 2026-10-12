"""Account-wide fill ledger. Financing estimates never become confirmed debt.

Equity is net cash (cash less borrowing) plus marked securities. A funded buy
reduces net cash by the full consideration regardless of the broker's funding
split. This permits conservative sizing while the funding statement is pending.
"""
from decimal import Decimal
import hashlib

import pandas as pd

from .execution import decimal, encoded
from .live_signals import stamp
from .rupeezy_events import normalized_trades
from .rupeezy_costs import RupeezyCosts


SOURCE = 'broker_fills_net_equity_ledger'


def quantity_map(rows):
    result = {}
    for row in rows:
        key = (row['symbol'], row['product'])
        if (key in result or row['product'] not in {'DELIVERY', 'MTF'}
                or type(row['quantity']) is not int or row['quantity'] < 0):
            raise ValueError('Unique long equity/MTF inventory required')
        result[key] = row['quantity']
    return {key: value for key, value in result.items() if value}


class AccountFillLedger:
    def __init__(self, journal):
        self.journal = journal

    def _validate_anchor(self, anchor):
        if (anchor.get('account') != self.journal.account
                or anchor.get('source_verified') is not True
                or anchor.get('estimated_fees_accepted') is not True
                or anchor.get('cash_balance') is None or anchor.get('loan_principal') is None):
            raise ValueError('Verified opening cash, debt, inventory and accepted fee estimates required')
        stamp(anchor['as_of'])
        if min(decimal(anchor['cash_balance']), decimal(anchor['loan_principal'])) < 0:
            raise ValueError('Opening cash/debt must be nonnegative')
        quantity_map(anchor['positions'])
        for row in anchor['positions']:
            if row['quantity'] and decimal(row['average_price']) <= 0:
                raise ValueError('Opening cost basis required')
        if not anchor.get('source_documents'):
            raise ValueError('Opening broker source documents required')
        from pathlib import Path
        for source in anchor['source_documents']:
            path = Path(source['path'])
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
                raise ValueError('Opening broker source changed')

    def initialize(self, anchor):
        self._validate_anchor(anchor)
        old = self.journal.get('live_meta', 'finance_anchor')
        if old is not None and old != anchor:
            raise ValueError('Opening ledger cannot be rewritten; reconcile an explicit adjustment')
        with self.journal.db:
            self.journal.put('live_meta', 'finance_anchor', anchor)

    def anchor(self):
        return self.journal.get('live_meta', 'finance_active_anchor') or self.journal.get('live_meta', 'finance_anchor')

    def rollover(self, anchor, *, now):
        """Import an independently reconciled opening statement, never infer debt.

        The operator supplies actual cash, principal, cost basis and source hashes.
        Prior events remain immutable; only the accounting epoch advances.
        """
        self._validate_anchor(anchor)
        when, opening = stamp(now), stamp(anchor['as_of'])
        previous = self.anchor()
        if previous is None:
            raise ValueError('Initial account bootstrap required')
        if anchor == previous:
            return previous
        if (opening != opening.normalize() or opening.date() != when.date()
                or opening <= stamp(previous['as_of']) or opening > when):
            raise ValueError('Rollover requires a later current-day opening statement')
        if (anchor.get('statement_scope') != 'settled_cash_and_mtf_principal'
                or anchor.get('opening_inventory_reconciled') is not True
                or anchor.get('prior_session_fills_reconciled') is not True):
            raise ValueError('Cash, debt and overnight inventory reconciliation required')
        if not ({s['sha256'] for s in anchor['source_documents']}
                - {s['sha256'] for s in previous['source_documents']}):
            raise ValueError('New-session source evidence required; old statements cannot be relabelled')
        if any(a['state'] in {'DISPATCHING_UNKNOWN','UNKNOWN_RECONCILE','ACK_AWAITING_RECONCILIATION',
                'REQUIRES_EDIS_RECONCILIATION','PARTIAL','ACCEPTED','NATIVE_CHILD_RECONCILE'}
                for a in self.journal.rows('live_actions')):
            raise ValueError('Unresolved orders cannot cross a financial rollover')
        inventory = quantity_map(anchor['positions'])
        owned = {}
        for position in self.journal.rows('live_positions'):
            if position.get('protection_uncertain'):
                raise ValueError('Unresolved native protection cannot cross a financial rollover')
            key = (position['symbol'], position['product'])
            owned[key] = owned.get(key, 0) + position['quantity']
        if any(inventory.get(k, 0) < q for k, q in owned.items()):
            raise ValueError('Opening inventory omits owned positions')
        key = 'finance-rollover:' + opening.isoformat()
        event = dict(type='finance_rollover', anchor=anchor, previous_anchor=previous,
            recorded_at=when.isoformat())
        with self.journal.db:
            if self.journal.get('live_events', key) is not None:
                raise ValueError('Financial rollover already recorded')
            self.journal.put('live_events', key, event)
            self.journal.put('live_meta', 'finance_active_anchor', anchor)
            self.journal.put('live_meta', 'finance_snapshot', dict(as_of=opening.isoformat(),
                source='opening_statement_awaiting_current_broker_reconciliation'))
        return anchor

    def _fills(self):
        return [r['fill'] for r in self.journal.rows('live_events') if r.get('type') == 'account_fill']

    def reconcile(self, orderbook, tradebook, positionbook, holdingbook, funds, *, now):
        now = stamp(now)
        anchor = self.anchor()
        if anchor is None:
            raise ValueError('Opening broker ledger required')
        opening = stamp(anchor['as_of'])
        if now < opening:
            raise ValueError('Cannot reconcile before the opening anchor')
        observed = normalized_trades(tradebook, orderbook=orderbook)
        if any(stamp(f['timestamp']) > now or stamp(f['timestamp']).date() != now.date() for f in observed):
            raise ValueError('Current trade book must contain current-session actual fills')
        existing = {f['fill_id']: f for f in self._fills()}
        for fill in observed:
            if fill['fill_id'] in existing and existing[fill['fill_id']] != fill:
                raise ValueError('Conflicting account trade replay')
            if stamp(fill['timestamp']) > opening:
                existing[fill['fill_id']] = fill
        today_ids = {f['fill_id'] for f in observed}
        if any(stamp(f['timestamp']).date() == now.date() and f['fill_id'] not in today_ids for f in existing.values()):
            raise ValueError('Current trade book lost a previously observed fill')
        # Reconcile all daily trades, including manual trades, before committing.
        day = positionbook.get('data', {}).get('day')
        net = positionbook.get('data', {}).get('net')
        holdings = holdingbook.get('data')
        if not all(isinstance(rows, list) for rows in (day, net, holdings)):
            raise ValueError('Complete holdings, day and net position books required')
        daily = {}
        for fill in observed:
            key = (fill['symbol'], fill['product'])
            daily[key] = daily.get(key, 0) + fill['quantity'] * (1 if fill['side'] == 'BUY' else -1)
        broker_day = {}
        for row in day:
            key = (row['symbol'], row['product'])
            if key in broker_day or type(row['quantity']) is not int or row.get('exchange') != 'NSE_EQ':
                raise ValueError('Ambiguous daily broker position')
            broker_day[key] = row['quantity']
        if {k:v for k,v in daily.items() if v} != {k:v for k,v in broker_day.items() if v}:
            raise ValueError('Daily position and trade quantities disagree')
        fills = sorted((f for f in existing.values() if stamp(f['timestamp']) > opening),
            key=lambda f: (stamp(f['timestamp']), f['fill_id']))
        projection = self.project(anchor, fills, now=now)
        self._verify_inventory(projection['positions'], net, holdings, daily)
        values = funds.get('data', funds).get('nse', {})
        required = ('net_available', 'collateral', 'funds_transferred', 'funds_withdrawn', 'option_credit_for_sale')
        if any(k not in values for k in required):
            raise ValueError('Complete current broker funds required')
        if any(decimal(values[k]) != 0 for k in ('funds_transferred', 'funds_withdrawn', 'option_credit_for_sale')):
            raise ValueError('External cash flow needs an explicit ledger adjustment')
        # Across unattended dates there may be fills/cash movements absent from today's book.
        last = self.journal.get('live_meta', 'finance_snapshot')
        last_date = stamp(last['as_of']).date() if last else opening.date()
        if now.date() != last_date:
            raise ValueError('New-session opening reconciliation required before account sizing')
        snapshot = dict(source=SOURCE, account=self.journal.account, as_of=now.isoformat(),
            **projection, available_cash_limit=str(max(Decimal(0), decimal(values['net_available'])-decimal(values['collateral']))),
            loan_principal=None, funding_status='unconfirmed_upper_bound_reserved',
            estimated_fees_accepted=True, unreconciled_fees=True,
            unreconciled_fee_reserve_inr=projection['estimated_charges'],
            accounted_fill_ids=sorted(existing),
            broker_evidence_sha256=hashlib.sha256(encoded(dict(orders=orderbook,trades=tradebook,
                positions=positionbook,holdings=holdingbook,funds=funds)).encode()).hexdigest())
        with self.journal.db:
            for fill in fills:
                self.journal.put('live_events', 'account-fill:'+fill['fill_id'], dict(type='account_fill',fill=fill))
            self.journal.put('live_meta', 'finance_snapshot', snapshot)
        return snapshot

    def project(self, anchor, fills, *, now):
        cash = decimal(anchor['cash_balance']) - decimal(anchor['loan_principal'])
        lots = {}
        for p in anchor['positions']:
            if p['quantity']:
                lots[(p['symbol'],p['product'])] = [dict(quantity=p['quantity'],price=decimal(p['average_price']),
                    entered=stamp(p.get('entry_at',stamp(anchor['as_of'])-pd.Timedelta(days=1))))]
        costs = RupeezyCosts({f['symbol'] for f in fills if f['product']=='MTF'}, {}, plan=self.journal.config['broker_plan'])
        charges = decimal(anchor.get('fee_reserve_inr', 500))
        if charges <= 0:
            raise ValueError('Positive conservative charge reserve required')
        accrued = Decimal(0)
        rate = decimal(self.journal.config['annual_interest_before_gst'])*(1+decimal(self.journal.config['financing_gst']))/365
        prior = stamp(anchor['as_of'])
        for fill in fills:
            at = stamp(fill['timestamp'])
            if not prior <= at <= stamp(now):
                raise ValueError('Fills must be ordered and available')
            # Full remaining MTF acquisition cost is a conservative interest base,
            # explicitly not the amount actually funded by the broker.
            base = sum((lot['quantity']*lot['price'] for key,rows in lots.items() if key[1]=='MTF' for lot in rows),Decimal(0))
            accrued += base*rate*max(0,(at.date()-prior.date()).days)
            prior = at
            key = (fill['symbol'],fill['product'])
            if key[1] not in {'DELIVERY','MTF'}:
                raise ValueError('Non-equity account activity requires separate reconciliation')
            quantity, price = fill['quantity'], decimal(fill['price'])
            cash += price*quantity*(1 if fill['side']=='SELL' else -1)
            entry = None
            if fill['side']=='BUY':
                lots.setdefault(key,[]).append(dict(quantity=quantity,price=price,entered=at))
            else:
                rows = lots.get(key,[])
                if sum(lot['quantity'] for lot in rows) < quantity:
                    raise ValueError('Sale exceeds opening inventory and verified purchases')
                entry = dict(entry_time=rows[0]['entered'],cash_funded=key[1]=='DELIVERY')
                left = quantity
                for lot in rows:
                    used = min(left,lot['quantity'])
                    lot['quantity'] -= used
                    left -= used
                lots[key] = [lot for lot in rows if lot['quantity']]
            parts = costs.quote(fill['symbol'],'account',fill['side'].lower(),quantity,float(price),at,
                entry=entry,cash_funded=key[1]=='DELIVERY')
            # Charging per fill deliberately over-reserves a partial-filled order.
            charges += sum((decimal(v) for v in parts.values()),Decimal(0))
        base = sum((lot['quantity']*lot['price'] for key,rows in lots.items() if key[1]=='MTF' for lot in rows),Decimal(0))
        accrued += base*rate*max(0,(stamp(now).date()-prior.date()).days)
        return dict(net_cash_before_charges=str(cash),estimated_charges=str(charges+accrued),
            estimated_interest_upper_bound=str(accrued),funding_upper_bound=str(base),
            positions=[dict(symbol=k[0],product=k[1],quantity=sum(l['quantity'] for l in rows))
                for k,rows in sorted(lots.items()) if rows])

    @staticmethod
    def _verify_inventory(expected, net, holdings, daily):
        wanted = quantity_map(expected)
        if any(r.get('product') not in {'DELIVERY','MTF'} and r.get('quantity') for r in net):
            raise ValueError('Unsupported overnight account exposure requires reconciliation')
        mtf = [r for r in net if r.get('product')=='MTF']
        if quantity_map(mtf) != {k:v for k,v in wanted.items() if k[1]=='MTF'}:
            raise ValueError('MTF net inventory differs from the fill ledger')
        held = {}
        for row in holdings:
            symbol = row.get('nse',{}).get('symbol')
            counts = [row.get(k) for k in ('total_free','dp_free','pool_free','collateral_quantity')]
            if any(type(q) is not int or q<0 for q in counts) or not symbol or symbol in held:
                raise ValueError('Unverified or duplicate holding quantity')
            total,dp,pool,collateral = counts
            if total != dp+pool:
                raise ValueError('Free holdings components do not reconcile')
            held[symbol] = total+collateral
        for symbol in set(held)|{k[0] for k in wanted if k[1]=='DELIVERY'}|{k[0] for k in daily if k[1]=='DELIVERY'}:
            q = wanted.get((symbol,'DELIVERY'),0)
            # Some snapshots decrement sold holdings immediately; others expose
            # opening holdings plus a daily position. Anchor+fills disambiguate.
            if q not in {held.get(symbol,0), held.get(symbol,0)+daily.get((symbol,'DELIVERY'),0)}:
                raise ValueError('Delivery inventory differs from both documented account views')
