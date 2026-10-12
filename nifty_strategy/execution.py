"""Transactional paper execution ledger. No network or live-order transport."""
from dataclasses import asdict, dataclass
from decimal import Decimal
import hashlib
import json
import math

from .production import OrderIntent, PaperOrderJournal


ACTIVE = {'PAPER_PENDING', 'PARTIAL', 'UNKNOWN'}


def decimal(value):
    if isinstance(value, bool):
        raise ValueError('Boolean is not a monetary amount')
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('Nonfinite amount')
    return result


def encoded(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


@dataclass(frozen=True)
class Fill:
    fill_id: str
    intent_id: str
    quantity: int
    price: float
    fees: float
    timestamp: str
    source: str = 'PAPER'


class ExecutionLedger:
    """Separate explicitly simulated capital from the broker's real account."""
    def __init__(self, path, config):
        if config.get('mode') != 'paper' or config.get('live_enabled') is not False:
            raise ValueError('Live order routing is unavailable')
        self.config = config.copy()
        self.journal = PaperOrderJournal(path)
        self.db = self.journal.db
        self.db.execute('CREATE TABLE IF NOT EXISTS rt_account (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS rt_orders (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS rt_positions (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS rt_fills (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS rt_charges (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS rt_events (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
        self.db.commit()
        identity = hashlib.sha256(encoded(config).encode()).hexdigest()
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            account = self._account()
            if account is None:
                initial = decimal(config['initial_real_capital'])
                if initial <= 0:
                    raise ValueError('Initial paper capital must be positive')
                self._save_account(dict(config_hash=identity, cash=str(initial), initial=str(initial),
                    realized='0', charges='0', entry_halt=None, reconciled=False, reconciliation_time=None))
            elif account['config_hash'] != identity:
                raise ValueError('Runtime configuration changed; explicit state migration required')

    def _account(self):
        row = self.db.execute('SELECT payload FROM rt_account WHERE id=1').fetchone()
        return json.loads(row[0]) if row else None

    def _save_account(self, account):
        self.db.execute('INSERT INTO rt_account VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
            (encoded(account),))

    def _get(self, table, key):
        row = self.db.execute(f'SELECT payload FROM {table} WHERE id=?', (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def _put(self, table, key, value):
        self.db.execute(f'INSERT INTO {table} VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
            (key, encoded(value)))

    def _all(self, table):
        return [json.loads(r[0]) for r in self.db.execute(f'SELECT payload FROM {table} ORDER BY id')]

    def _event(self, event, **details):
        self.db.execute('INSERT INTO rt_events(payload) VALUES (?)', (encoded(dict(event=event, **details)),))

    def positions(self):
        return self._all('rt_positions')

    def orders(self):
        return self._all('rt_orders')

    def _balance(self):
        account = self._account()
        positions, orders = self.positions(), self.orders()
        gross = sum((decimal(p['mark'])*p['quantity'] for p in positions), Decimal(0))
        debt = sum((decimal(p['principal']) for p in positions), Decimal(0))
        unrealized = sum(((decimal(p['mark'])-decimal(p['average_price']))*p['quantity'] for p in positions), Decimal(0))
        reserve = sum((decimal(o['margin_fraction'])*decimal(o['limit_price'])*(o['quantity']-o['filled'])
            + decimal(o['fee_reserve'])*(o['quantity']-o['filled'])/o['quantity']
            for o in orders if o['side']=='BUY' and o['state'] in ACTIVE), Decimal(0))
        swing_risk = sum((max(Decimal(0), decimal(p['mark'])-decimal(p['stop']))*p['quantity']
            for p in positions if p['strategy']=='swing'), Decimal(0))
        swing_risk += sum(((decimal(o['limit_price'])-decimal(o['planned_stop']))*(o['quantity']-o['filled'])
            for o in orders if o['strategy']=='swing' and o['side']=='BUY' and o['state'] in ACTIVE), Decimal(0))
        nav = decimal(account['cash'])+gross-debt
        error = nav-(decimal(account['initial'])+decimal(account['realized'])+unrealized-decimal(account['charges']))
        return dict(cash=decimal(account['cash']), gross=gross, debt=debt, nav=nav, reserve=reserve,
            available_contribution=decimal(account['cash'])-reserve, planned_swing_risk=swing_risk,
            reconciliation_error=error)

    def snapshot(self):
        return dict(mode='paper', live_orders_sent=0, **{k:float(v) for k,v in self._balance().items()},
            account=self._account(), positions=self.positions(), orders=self.orders(),
            protection_commands=self.protection_commands())

    def reconcile_paper(self):
        """Only reconcile the deterministic paper book; never asserts broker holdings are empty."""
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if abs(self._balance()['reconciliation_error']) > Decimal('0.00000001'):
                raise ValueError('Paper accounting does not reconcile')
            if any(o['state']=='UNKNOWN' for o in self.orders()):
                raise ValueError('Uncertain orders require terminal/cumulative-fill reconciliation')
            account = self._account()
            account['reconciled'] = True
            if account['entry_halt']=='uncertain_submission_reconcile_before_retry':
                account['entry_halt'] = None
            self._save_account(account)

    def halt_entries(self, reason):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            account = self._account()
            account['entry_halt'] = reason
            self._save_account(account)
            self._event('ENTRY_HALT', reason=reason)

    def reserve(self, intent, *, margin_fraction=1., fee_reserve=0., planned_stop=None,
                support=None, created_at, position_id=None, reason='entry'):
        intent.validate()
        from datetime import datetime
        timestamp = datetime.fromisoformat(created_at)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError('Intent timestamp requires a timezone')
        margin, fee = decimal(margin_fraction), decimal(fee_reserve)
        if not 0 < margin <= 1 or fee < 0:
            raise ValueError('Invalid margin or fee reservation')
        if intent.product == 'DELIVERY' and margin != 1:
            raise ValueError('Delivery must reserve the full cash contribution')
        payload = asdict(intent)
        payload.update(state='PAPER_PENDING', filled=0, margin_fraction=str(margin), fee_reserve=str(fee),
            planned_stop=str(decimal(planned_stop)) if planned_stop is not None else None,
            support=support, created_at=created_at, position_id=position_id or intent.intent_id,
            reason=reason)
        identity = encoded({k:v for k,v in payload.items() if k not in ('state','filled')})
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            existing = self._get('rt_orders', intent.intent_id)
            if existing:
                if encoded({k:v for k,v in existing.items() if k not in ('state','filled')}) != identity:
                    raise ValueError('Conflicting order-intent replay')
                return existing
            account = self._account()
            if intent.side == 'BUY':
                if account['entry_halt'] or not account['reconciled']:
                    raise ValueError('Entries halted or paper ledger unreconciled')
                if any(p['strategy']=='swing' and p['protection_state'] != 'ACKNOWLEDGED'
                       for p in self.positions()):
                    raise ValueError('Filled swing quantity is not acknowledged as protected')
                if any(p['symbol']==intent.symbol for p in self.positions()) or any(
                        o['symbol']==intent.symbol and o['side']=='BUY' and o['state'] in ACTIVE for o in self.orders()):
                    raise ValueError('Already holding or reserving this symbol')
                balance = self._balance()
                required = margin*decimal(intent.limit_price)*intent.quantity+fee
                if required > balance['available_contribution']:
                    raise ValueError('Insufficient unreserved real contribution')
                if intent.strategy == 'swing':
                    stop = decimal(planned_stop)
                    if not 0 < stop < decimal(intent.limit_price):
                        raise ValueError('Invalid planned swing stop')
                    risk = (decimal(intent.limit_price)-stop)*intent.quantity
                    virtual = decimal(self.config['virtual_capital'])
                    if risk > virtual*decimal(self.config['swing_risk_fraction_virtual']):
                        raise ValueError('Virtual swing risk ceiling')
                    if decimal(intent.limit_price)*intent.quantity > virtual*decimal(self.config['swing_position_fraction_virtual']):
                        raise ValueError('Virtual swing position ceiling')
                    if risk+balance['planned_swing_risk'] > (balance['nav']-fee)*decimal(self.config['swing_aggregate_stop_risk_fraction_nav']):
                        raise ValueError('Shared real-NAV swing risk ceiling')
                else:
                    funding = self.journal_funding_in_transaction(balance['nav'], created_at)
                    if intent.product != funding['product']:
                        raise ValueError('ETF product does not match the persistent funding policy')
                    if decimal(intent.limit_price)*intent.quantity+fee > decimal(funding['target_notional']):
                        raise ValueError('ETF per-position target exceeded')
                limit = 6 if intent.strategy=='etf' else 10
                occupied = sum(p['strategy']==intent.strategy for p in self.positions())+sum(
                    o['strategy']==intent.strategy and o['side']=='BUY' and o['state'] in ACTIVE and o['filled']==0 for o in self.orders())
                if occupied >= limit:
                    raise ValueError('Strategy position-slot limit')
            else:
                position = self._get('rt_positions', payload['position_id'])
                if not position or (position['symbol'],position['strategy'],position['product']) != (intent.symbol,intent.strategy,intent.product):
                    raise ValueError('Exit lacks a matching owned position')
                pending = sum(o['quantity']-o['filled'] for o in self.orders()
                    if o['side']=='SELL' and o['position_id']==payload['position_id'] and o['state'] in ACTIVE)
                if intent.quantity+pending > position['quantity']:
                    raise ValueError('Exit would oversell reserved holdings')
                if position.get('acknowledged_protection'):
                    raise ValueError('Cancel acknowledged protection before creating a competing exit')
            self._put('rt_orders', intent.intent_id, payload)
            self._event('INTENT_RESERVED', intent_id=intent.intent_id, side=intent.side)
            return payload

    def journal_funding_in_transaction(self, nav, observed_at):
        # The paper journal's latch shares this transaction, so do not start a nested BEGIN.
        from datetime import datetime, timezone
        stamp = datetime.fromisoformat(observed_at)
        if stamp.tzinfo is None:
            raise ValueError('Funding observation requires a timezone')
        cfg = self.config
        policy = encoded(dict(threshold=cfg['etf_cash_only_nav_threshold'], reference=cfg['etf_allocation_reference'],
            slots=cfg['etf_slots'], transition=cfg['etf_cash_only_transition']))
        row = self.db.execute('SELECT config,cash_only_since FROM strategy_state WHERE id=?', (cfg['strategy_id'],)).fetchone()
        if row and row[0] != policy:
            raise ValueError('Persistent funding policy changed')
        since = row[1] if row else None
        if since is None and nav >= decimal(cfg['etf_cash_only_nav_threshold']):
            since = stamp.astimezone(timezone.utc).isoformat()
        self.db.execute('INSERT INTO strategy_state VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET cash_only_since=excluded.cash_only_since',
            (cfg['strategy_id'], policy, since))
        return dict(product='DELIVERY' if since else 'MTF',
            target_notional=str(nav*(Decimal(1) if since else decimal(cfg['etf_allocation_reference']))/cfg['etf_slots']))

    def funding(self, observed_at):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            return self.journal_funding_in_transaction(self._balance()['nav'], observed_at)

    def set_order_state(self, intent_id, state, *, confirmed_filled=None):
        if state not in {'UNKNOWN','CANCELLED','REJECTED'}:
            raise ValueError('Invalid external order-state transition')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            order = self._get('rt_orders', intent_id)
            if not order or order['state'] not in ACTIVE:
                raise ValueError('Order is not pending')
            if state in {'CANCELLED','REJECTED'} and (type(confirmed_filled) is not int or confirmed_filled!=order['filled']):
                raise ValueError('Terminal status must reconcile cumulative fills before releasing reserves')
            order['state'] = state
            self._put('rt_orders', intent_id, order)
            if state=='UNKNOWN':
                account = self._account()
                account['entry_halt'] = 'uncertain_submission_reconcile_before_retry'
                self._save_account(account)
            self._event('ORDER_STATE', intent_id=intent_id, state=state)

    def _protection(self, position):
        position['protection_generation'] += 1
        position['protection_state'] = ('REPLACE_REQUIRED' if position.get('acknowledged_protection') else 'REQUIRED') if position['strategy']=='swing' else 'LOCAL_EXIT_MONITOR'
        return position

    def apply_fill(self, fill, *, after_fill=None):
        if (fill.source != 'PAPER' or not fill.fill_id or type(fill.quantity) is not int or fill.quantity<=0
                or decimal(fill.price)<=0 or decimal(fill.fees)<0):
            raise ValueError('Only explicit valid paper fills may enter this simulated ledger')
        from datetime import datetime
        stamp = datetime.fromisoformat(fill.timestamp)
        if stamp.tzinfo is None:
            raise ValueError('Fill timestamp requires a timezone')
        payload = encoded(asdict(fill))
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            previous = self._get('rt_fills', fill.fill_id)
            if previous is not None:
                if encoded(previous) != payload:
                    raise ValueError('Conflicting duplicate trade ID')
                return 'DUPLICATE'
            order = self._get('rt_orders', fill.intent_id)
            if not order or order['state'] not in ACTIVE or fill.quantity > order['quantity']-order['filled']:
                raise ValueError('Unknown, terminal or overfilled order; reconcile first')
            if datetime.fromisoformat(order['created_at']) > stamp:
                raise ValueError('Fill predates its intent')
            price, fee, quantity = decimal(fill.price), decimal(fill.fees), fill.quantity
            if order['side']=='BUY' and price>decimal(order['limit_price']) or order['side']=='SELL' and price<decimal(order['limit_price']):
                raise ValueError('Paper fill violates the authorized limit price')
            account = self._account()
            position = self._get('rt_positions', order['position_id'])
            if order['side']=='BUY':
                debt = quantity*price*(1-decimal(order['margin_fraction']))
                account['cash'] = str(decimal(account['cash'])-quantity*price+debt-fee)
                if position is None:
                    position = dict(id=order['position_id'], symbol=order['symbol'], strategy=order['strategy'], product=order['product'],
                        quantity=0, average_price='0', mark=str(price), mark_at=fill.timestamp, principal='0',
                        support=order['support'], entry_at=fill.timestamp, peak=str(price),
                        protection_generation=0, acknowledged_protection=None, acknowledged_generation=None)
                total = position['quantity']+quantity
                average = (decimal(position['average_price'])*position['quantity']+price*quantity)/total
                position.update(quantity=total, average_price=str(average), principal=str(decimal(position['principal'])+debt))
                if order['strategy']=='swing':
                    position.update(stop=str(average*Decimal('.94')), target=str(average*Decimal('1.06')))
                self._put('rt_positions', position['id'], self._protection(position))
            else:
                if position is None or quantity>position['quantity']:
                    raise ValueError('Fill would create a short holding')
                repayment = decimal(position['principal'])*quantity/position['quantity']
                account['cash'] = str(decimal(account['cash'])+quantity*price-fee-repayment)
                account['realized'] = str(decimal(account['realized'])+(price-decimal(position['average_price']))*quantity)
                position['principal'] = str(decimal(position['principal'])-repayment)
                position['quantity'] -= quantity
                if position['quantity']:
                    self._put('rt_positions', position['id'], self._protection(position))
                else:
                    self.db.execute('DELETE FROM rt_positions WHERE id=?', (position['id'],))
            account['charges'] = str(decimal(account['charges'])+fee)
            order['filled'] += quantity
            order['state'] = 'FILLED' if order['filled']==order['quantity'] else 'PARTIAL'
            self._put('rt_orders', fill.intent_id, order)
            self._put('rt_fills', fill.fill_id, asdict(fill))
            self._save_account(account)
            self._event('PAPER_FILL', fill_id=fill.fill_id, intent_id=fill.intent_id, quantity=quantity)
            if after_fill is not None:
                # Simulator liquidity/fee checkpoints must commit with the fill.
                after_fill(self.db)
            if abs(self._balance()['reconciliation_error']) > Decimal('0.00000001'):
                raise ValueError('Fill accounting does not reconcile')
            return order['state']

    def charge(self, charge_id, amount, category):
        value = decimal(amount)
        if value<0 or category not in {'interest','financing_gst','broker_adjustment'}:
            raise ValueError('Invalid explicit debit')
        record = dict(amount=str(value), category=category)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            previous = self._get('rt_charges', charge_id)
            if previous:
                if previous != record:
                    raise ValueError('Conflicting duplicate charge')
                return
            account = self._account()
            account['cash'] = str(decimal(account['cash'])-value)
            account['charges'] = str(decimal(account['charges'])+value)
            self._save_account(account)
            self._put('rt_charges', charge_id, record)

    def mark(self, symbol, price, timestamp):
        from datetime import datetime
        value = decimal(price)
        stamp = datetime.fromisoformat(timestamp)
        if value<=0 or stamp.tzinfo is None:
            raise ValueError('Invalid mark')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            for p in self.positions():
                if p['symbol']==symbol:
                    if stamp < datetime.fromisoformat(p['mark_at']):
                        raise ValueError('Out-of-order mark')
                    p.update(mark=str(value), mark_at=timestamp)
                    self._put('rt_positions', p['id'], p)
            self.journal_funding_in_transaction(self._balance()['nav'], timestamp)

    def protection_commands(self):
        output = []
        for p in self.positions():
            reserved = sum(o['quantity']-o['filled'] for o in self.orders()
                if o['side']=='SELL' and o['position_id']==p['id'] and o['state'] in ACTIVE)
            free = p['quantity']-reserved
            if p['strategy']=='swing' and p['protection_state'] != 'ACKNOWLEDGED' and free>0:
                output.append(dict(position_id=p['id'], generation=p['protection_generation'],
                    action=p['protection_state'],quantity=free,stop=p.get('stop'),target=p.get('target'),
                    cancel_before_replace=p.get('acknowledged_protection'),partial_fill_supported=True,
                    transport='paper_logical_oco_not_broker_installed'))
        return output

    def acknowledge_protection(self, position_id, generation, group_id):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            position = self._get('rt_positions', position_id)
            if not position or position['strategy'] != 'swing' or generation != position['protection_generation']:
                raise ValueError('Stale protection acknowledgment')
            if position.get('acknowledged_protection'):
                raise ValueError('Old protection must be cancellation-confirmed before replacement')
            if not any(c['position_id']==position_id for c in self.protection_commands()):
                raise ValueError('No unreserved quantity to protect')
            if not group_id or not group_id.startswith('paper:'):
                raise ValueError('Only explicit paper protection acknowledgments are supported')
            position.update(acknowledged_protection=group_id, acknowledged_generation=generation, protection_state='ACKNOWLEDGED')
            self._put('rt_positions', position_id, position)

    def confirm_protection_cancelled(self, position_id, group_id):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            position = self._get('rt_positions', position_id)
            if not position or not group_id or position.get('acknowledged_protection') != group_id:
                raise ValueError('Protection cancellation identity mismatch')
            position.update(acknowledged_protection=None, acknowledged_generation=None, protection_state='REQUIRED')
            self._put('rt_positions', position_id, position)

    def close(self):
        self.journal.close()
