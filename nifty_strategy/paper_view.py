"""Read-only view of the paper trading files for the local dashboard. No orders, no broker calls.

The login and session files are never opened here.
"""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import threading
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
WORKING = {'PAPER_PENDING', 'PARTIAL', 'UNKNOWN'}
FRESH_SECONDS = 20
EVENT_LIMIT = 300


def read_object(path):
    """A published JSON object, or an empty one when it is missing or unusable."""
    path = Path(path)
    try:
        if path.is_symlink():
            return {}
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def read_book(path):
    """One consistent read of the paper account. None until the first session creates it."""
    path = Path(path)
    if path.is_symlink() or not path.exists():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=1)) as db:
        db.execute('BEGIN')
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'rt_account', 'rt_orders', 'rt_positions', 'rt_fills', 'rt_charges'} <= tables:
            return None
        rows = lambda table: [json.loads(r[0]) for r in db.execute(f'SELECT payload FROM {table} ORDER BY rowid')]
        account = db.execute('SELECT payload FROM rt_account WHERE id=1').fetchone()
        if account is None:
            return None
        nav = (db.execute("SELECT payload FROM paper_model WHERE id='daily_nav'").fetchone()
            if 'paper_model' in tables else None)
        return dict(account=json.loads(account[0]), orders=rows('rt_orders'), positions=rows('rt_positions'),
            fills=rows('rt_fills'), charges=rows('rt_charges'), daily_nav=json.loads(nav[0]) if nav else [])


def fills_by_order(book):
    output = defaultdict(list)
    for fill in book['fills']:
        output[fill['intent_id']].append(fill)
    return output


def average(fills):
    quantity = sum(f['quantity'] for f in fills)
    return sum(f['quantity']*float(f['price']) for f in fills)/quantity if quantity else None


def order_rows(book):
    fills = fills_by_order(book)
    rows = [dict(id=o['intent_id'], symbol=o['symbol'], side=o['side'], strategy=o['strategy'], product=o['product'],
        quantity=o['quantity'], filled=o['filled'], limit_price=float(o['limit_price']), state=o['state'],
        average_price=average(fills[o['intent_id']]), fees=sum(float(f['fees']) for f in fills[o['intent_id']]),
        created_at=o['created_at'], reason=o['reason'], position_id=o['position_id']) for o in book['orders']]
    return sorted(rows, key=lambda r: datetime.fromisoformat(r['created_at']), reverse=True)


def position_rows(book):
    output = []
    for p in book['positions']:
        entry, mark, quantity = float(p['average_price']), float(p['mark']), p['quantity']
        output.append(dict(symbol=p['symbol'], strategy=p['strategy'], product=p['product'], quantity=quantity,
            average_price=entry, price=mark, price_at=p['mark_at'], value=mark*quantity, borrowed=float(p['principal']),
            profit=(mark-entry)*quantity, profit_percent=(mark/entry-1)*100,
            stop=float(p['stop']) if p.get('stop') else None, target=float(p['target']) if p.get('target') else None,
            entry_at=p['entry_at']))
    return sorted(output, key=lambda r: r['symbol'])


def exits(book):
    """Sold quantity per position. Buys always finish before sells, so the entry average is fixed."""
    fills, orders = fills_by_order(book), defaultdict(list)
    for order in book['orders']:
        orders[order['position_id']].append(order)
    output = []
    for group in orders.values():
        bought = [f for o in group if o['side'] == 'BUY' for f in fills[o['intent_id']]]
        sold = [(f, o) for o in group if o['side'] == 'SELL' for f in fills[o['intent_id']]]
        if not bought or not sold:
            continue
        entry, quantity = average(bought), sum(f['quantity'] for f, _ in sold)
        exit_price = average([f for f, _ in sold])
        # A partial exit carries only its share of the entry fees.
        fees = (sum(float(f['fees']) for f, _ in sold)
            +sum(float(f['fees']) for f in bought)*quantity/sum(f['quantity'] for f in bought))
        last, order = max(sold, key=lambda item: datetime.fromisoformat(item[0]['timestamp']))
        gross = (exit_price-entry)*quantity
        output.append(dict(symbol=order['symbol'], strategy=order['strategy'], quantity=quantity, entry_price=entry,
            exit_price=exit_price, gross=gross, fees=fees, net=gross-fees, reason=order['reason'],
            entry_at=min(bought, key=lambda f: datetime.fromisoformat(f['timestamp']))['timestamp'], exit_at=last['timestamp']))
    return sorted(output, key=lambda r: datetime.fromisoformat(r['exit_at']), reverse=True)


def funds(book, day):
    """The ledger's own balance arithmetic, repeated here because opening the ledger can write."""
    account, positions = book['account'], book['positions']
    holdings = sum(float(p['mark'])*p['quantity'] for p in positions)
    borrowed = sum(float(p['principal']) for p in positions)
    reserved = sum(float(o['margin_fraction'])*float(o['limit_price'])*(o['quantity']-o['filled'])
        +float(o['fee_reserve'])*(o['quantity']-o['filled'])/o['quantity']
        for o in book['orders'] if o['side'] == 'BUY' and o['state'] in WORKING)
    cash, initial = float(account['cash']), float(account['initial'])
    value = cash+holdings-borrowed
    earlier = [r for r in book['daily_nav'] if r['day'] < day]
    previous = float(earlier[-1]['nav']) if earlier else initial
    category = Counter()
    for charge in book['charges']:
        category[charge['category']] += float(charge['amount'])
    interest = category['interest']+category['financing_gst']
    return dict(value=value, initial=initial, cash=cash, available=cash-reserved, reserved=reserved, holdings=holdings,
        borrowed=borrowed, own_money=holdings-borrowed, realized=float(account['realized']),
        unrealized=sum((float(p['mark'])-float(p['average_price']))*p['quantity'] for p in positions),
        charges=float(account['charges']), interest=interest, fees=float(account['charges'])-interest,
        previous=previous, day_profit=value-previous, total_profit=value-initial, entry_halt=account['entry_halt'])


class JsonLines:
    """Reads only what was appended since the last call; an unfinished last line waits."""
    def __init__(self):
        self.path, self.offset, self.inode = None, 0, None

    def read(self, path):
        """Returns (restarted, rows)."""
        path = Path(path)
        try:
            if path.is_symlink():
                raise OSError
            info = path.stat()
        except OSError:
            restarted = self.path is not None
            self.path, self.offset, self.inode = None, 0, None
            return restarted, []
        restarted = path != self.path or info.st_ino != self.inode or info.st_size < self.offset
        if restarted:
            self.path, self.offset, self.inode = path, 0, info.st_ino
        if info.st_size == self.offset:
            return restarted, []
        with path.open('rb') as stream:
            stream.seek(self.offset)
            block = stream.read()
        end = block.rfind(b'\n')+1
        self.offset += end
        rows = []
        for line in block[:end].splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return restarted, rows


class PaperView:
    """Everything the page shows, from files the runner already writes."""
    def __init__(self, runtime):
        self.runtime = Path(runtime)
        self.paper = self.runtime/'paper-live'
        self.lock = threading.Lock()
        self.log, self.candles = JsonLines(), JsonLines()
        self.events, self.equity, self.scan = [], [], None
        self.bars = {}
        self.history_key, self.history = None, dict(ready=0)

    def day(self, now):
        """Today once it has a session, otherwise the most recent session."""
        today = str(now.date())
        days = sorted(p.stem for p in (self.paper/'logs').glob('????-??-??.jsonl'))
        return today if today in days or not days else days[-1]

    def _follow(self, day):
        restarted, rows = self.log.read(self.paper/'logs'/(day+'.jsonl'))
        if restarted:
            self.events, self.equity, self.scan = [], [], None
        for row in rows:
            if row.get('event') == 'equity':
                self.equity.append((row['at'], row['nav']))
            else:
                if row.get('event') == 'scan':
                    self.scan = row
                self.events.append(row)
        restarted, rows = self.candles.read(self.paper/'candles'/(day+'.jsonl'))
        if restarted:
            self.bars = {}
        for update in rows:
            for symbol, bars in update.items():
                known = self.bars.setdefault(symbol, {})
                for bar in bars:
                    known[bar[0]] = bar[1:]

    def _history(self):
        """How much price history the separate history process has saved."""
        path = self.runtime/'paper-cache/catalog.local.json'
        try:
            key = path.stat().st_mtime_ns
        except OSError:
            return dict(ready=0)
        if key != self.history_key:
            catalog = read_object(path)
            self.history = dict(ready=sum(len(catalog.get(k) or {}) for k in ('stocks', 'etfs')))
            self.history_key = key
        return self.history

    def _state(self, status, day, now):
        today = str(now.date())
        try:
            age = (now-datetime.fromisoformat(status['as_of'])).total_seconds()
        except (KeyError, TypeError, ValueError):
            age = None
        sessions = [e for e in self.events if str(e.get('event', '')).startswith('session_')] if day == today else []
        last = sessions[-1] if sessions else None
        if age is not None and age <= FRESH_SECONDS and not (last and last['event'] in {'session_ended', 'session_stopped'}):
            name = 'running' if status.get('market_open') else 'waiting'
        elif last and last['event'] == 'session_ended' and last.get('complete'):
            name = 'finished'
        elif last and last['event'] == 'session_stopped':
            name = 'stopped'
        elif last:
            name = 'interrupted'
        else:
            name = 'not_started'
        return dict(name=name, updated_at=status.get('as_of'), age_seconds=age)

    def snapshot(self, now=None):
        now = now or datetime.now(IST)
        with self.lock:
            day = self.day(now)
            self._follow(day)
            status = read_object(self.paper/'status.local.json')
            book = read_book(self.paper/'forward.sqlite3')
            quotes = {}
            for symbol, bars in self.bars.items():
                first, last = min(bars), max(bars)
                quotes[symbol] = dict(price=bars[last][3], change=(bars[last][3]/bars[first][0]-1)*100, minute=last)
            scan = self.scan and {k: self.scan.get(k) for k in ('at', 'checked', 'candidates', 'signals', 'skipped', 'errors', 'seconds')}
            # Bulky details stay out of the activity feed; the scan summary above is enough.
            events = [{k: v for k, v in e.items() if k not in {'error_symbols', 'passed_turnover'}} for e in self.events[-EVENT_LIMIT:]]
            return dict(now=now.isoformat(), day=day, is_today=day == str(now.date()), state=self._state(status, day, now),
                counts={k: (status.get('counts') or {}).get(k, 0) for k in ('ticks', 'used_quotes', 'rejected_quotes')},
                scanner_ready=status.get('scanner_ready'), waiting_signals=status.get('waiting_signals'),
                scan=scan, candidates=(self.scan or {}).get('passed_turnover') or [], history=self._history(),
                events=events[::-1], equity=list(self.equity), quotes=quotes,
                funds=funds(book, day) if book else None, orders=order_rows(book) if book else [],
                positions=position_rows(book) if book else [], closed=exits(book) if book else [],
                daily_nav=book['daily_nav'] if book else [])

    def chart(self, symbol, minutes=5):
        """Today's candles for one known symbol, grouped from the exchange open at 9:15."""
        with self.lock:
            bars = sorted(self.bars.get(symbol, {}).items())
        if not bars:
            return None
        step, output = minutes*60, {}
        opening = datetime.fromtimestamp(bars[0][0], IST).replace(hour=9, minute=15, second=0, microsecond=0).timestamp()
        for start, (o, h, l, c, v) in bars:
            key = int(opening+(start-opening)//step*step)
            known = output.get(key)
            output[key] = [key, o, h, l, c, v] if known is None else [key, known[1], max(known[2], h), min(known[3], l), c, known[5]+v]
        return dict(symbol=symbol, minutes=minutes, candles=list(output.values()))
