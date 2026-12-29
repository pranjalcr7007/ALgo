"""All-day paper session: live quotes in, simulated fills out. No order transport.

Today's candles are built from the streamed feed because broker history arrives
at about one symbol per second, too slow for a 30-second entry window. They are
sampled quotes, not an exchange trade tape, so results are an approximation.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import math
import multiprocessing
import os
from pathlib import Path
import queue
import time

import pandas as pd

from .execution import ACTIVE
from .live_market_data import atomic_json
from .live_signals import decision, stamp
from .rupeezy_events import quote_from_tick
from .rupeezy_readonly import BrokerCheckError
from .strategy import OHLCV, TZ, resample_closed

MINUTE = 60
OPEN, CLOSE = pd.Timedelta(hours=9, minutes=15), pd.Timedelta(hours=15, minutes=30)
# Prices saved sooner than this after the close may still change.
SETTLE = pd.Timedelta(minutes=10)
ENTRY_WINDOW = pd.Timedelta(seconds=30)
FLUSH_GRACE = pd.Timedelta(seconds=1.5)
SCAN_GRACE = pd.Timedelta(seconds=2)
QUOTE_LIMIT_SECONDS = 2


def bars_frame(rows):
    """rows: (minute epoch seconds, open, high, low, close, volume)."""
    frame = pd.DataFrame(rows, columns=['timestamp', *OHLCV])
    frame['timestamp'] = pd.to_datetime(frame.timestamp, unit='s', utc=True).dt.tz_convert(TZ)
    return frame.set_index('timestamp').astype(float)


class SessionLog:
    """Append-only private JSON lines, readable while the session runs."""
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        self.stream = os.fdopen(fd, 'a')

    def __call__(self, event, now, **details):
        self.stream.write(json.dumps(dict(event=event, at=stamp(now).isoformat(), **details), allow_nan=False)+'\n')
        self.stream.flush()

    def close(self):
        self.stream.close()


def read_log(path):
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue  # A crash can truncate only the final line.
    return rows


class MinuteBars:
    """Streamed trades grouped by minute. Unseen or partly seen minutes are omitted."""
    def __init__(self, calendar, *, connected_at):
        self.calendar = calendar
        self.connected = stamp(connected_at)
        self.previous, self.pending = {}, {}
        self.flushed = 0
        self.counts = Counter()

    def tick(self, symbol, row):
        price, volume = row.get('last_trade_price'), row.get('volume')
        traded, received = row.get('last_trade_time'), row['received_unix_ns']/1e9
        if (isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0
                or type(volume) is not int or volume < 0 or not isinstance(traded, (int, float))
                or not math.isfinite(traded) or traded > received+QUOTE_LIMIT_SECONDS):
            self.counts['invalid'] += 1
            return
        when = pd.Timestamp(traded, unit='s', tz='UTC').tz_convert(TZ)
        day = when.normalize()
        last = self.previous.get(symbol)
        if last and last[0] != day:
            last = None
        if last and volume < last[1]:
            self.counts['volume_moved_backwards'] += 1
            return
        self.previous[symbol] = (day, volume)
        if last and volume == last[1] or not self.calendar.is_open(when):
            return
        minute = int(traded)//MINUTE*MINUTE
        if minute <= self.flushed:
            self.counts['late'] += 1
            return
        # Volume since the open is known only if this feed was already connected then.
        known = last is not None or self.connected <= day+OPEN
        added = volume-(last[1] if last else 0) if known else 0
        bar = self.pending.get((symbol, minute))
        if bar is None:
            partial = not known or minute < math.ceil(self.connected.timestamp())
            self.pending[symbol, minute] = [price, price, price, price, added, partial]
        else:
            bar[1], bar[2], bar[3] = max(bar[1], price), min(bar[2], price), price
            bar[4] += added

    def flush(self, now):
        """Completed minutes as {symbol: [(epoch, o, h, l, c, v)]}."""
        limit = int((stamp(now)-FLUSH_GRACE).timestamp())//MINUTE*MINUTE-MINUTE
        if limit <= self.flushed:
            return {}
        self.flushed, output = limit, {}
        for key in sorted(k for k in self.pending if k[1] <= limit):
            *values, partial = self.pending.pop(key)
            if partial:
                self.counts['partial_minutes_omitted'] += 1
                continue
            output.setdefault(key[0], []).append((key[1], *map(float, values)))
        return output


class SwingScanner:
    """Swing signals for the whole universe, using the unchanged strategy engine.

    Turnover is a mandatory entry rule and cheap to check, so the full historical
    calculation runs only for symbols that already meet it.
    """
    def __init__(self, engine, cache_root, stocks):
        self.engine, self.root, self.stocks = engine, Path(cache_root), tuple(stocks)
        self.calendar = engine.calendar
        self.today, self.tails, self.versions, self.issues = {}, {}, {}, {}

    def sessions_before(self, now, count):
        days = self.calendar.sessions
        return days[days.tz_localize(TZ)+CLOSE <= stamp(now)][-count:]

    def history(self, symbol):
        path = self.root/'stocks'/(symbol+'.parquet')
        if path.is_symlink() or not path.exists():
            raise ValueError('history_missing')
        return pd.read_parquet(path)

    def reload(self, now):
        """Pick up only the files changed by the separate history process."""
        required = self.sessions_before(now, 60)
        settled = required[-1].tz_localize(TZ)+CLOSE+SETTLE
        catalog = self.root/'catalog.local.json'
        saved = json.loads(catalog.read_text())['stocks'] if catalog.exists() else {}
        for symbol in self.stocks:
            path = self.root/'stocks'/(symbol+'.parquet')
            try:
                info = path.stat()
                available = saved.get(symbol, {}).get('available_at')
                version = (info.st_mtime_ns, info.st_size, str(required[-1]), available)
                if self.versions.get(symbol) == version:
                    continue
                frame = self.history(symbol)
                observed = frame.index.tz_localize(None).normalize().unique()
                self.issues.pop(symbol, None)
                if required[-1] not in observed:
                    self.issues[symbol] = 'previous_session_missing'
                elif len(required.difference(observed)):
                    self.issues[symbol] = 'recent_sessions_missing'
                elif available and stamp(available) < settled:
                    self.issues[symbol] = 'previous_session_incomplete'
                self.tails[symbol] = frame.loc[frame.index >= required[-2].tz_localize(TZ), OHLCV]
                self.versions[symbol] = version
            except (OSError, ValueError, IndexError, KeyError):
                self.issues[symbol] = 'history_missing'

    def bars(self, updates):
        for symbol, rows in updates.items():
            known = self.today.setdefault(symbol, {})
            for row in rows:
                known.setdefault(row[0], row)

    def merge(self, history, symbol, now):
        start = int(stamp(now).normalize().timestamp())
        rows = [row for epoch, row in sorted(self.today.get(symbol, {}).items()) if epoch >= start]
        if not rows:
            return history
        live = bars_frame(rows)
        # Official candles win wherever they exist.
        return pd.concat([history, live.loc[~live.index.isin(history.index)]]).sort_index()

    def turnover_ok(self, symbol, asof):
        hours = resample_closed(self.merge(self.tails[symbol], symbol, asof), self.engine.config.trend_minutes, asof)
        if hours.empty:
            return False
        last = hours.iloc[-1]
        return bool(last.close*last.volume > self.engine.config.min_turnover)

    def scan(self, asof, positions):
        started, now = time.monotonic(), stamp(asof)
        self.reload(now)
        held = {p['symbol'] for p in positions}
        report = dict(asof=now.isoformat(), signals=[], candidates=[], skipped=dict(self.issues),
            errors={}, checked=0)
        for position in positions:
            if position['strategy'] != 'swing':
                continue
            symbol = position['symbol']
            try:
                signal = self.engine.swing_exit(position, self.merge(self.history(symbol), symbol, now), now)
                if signal and signal['reason'] == 'support_break':
                    report['signals'].append(signal)
            except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
                report['errors'][symbol] = 'exit_check_'+type(exc).__name__
        self.engine.last_checks.clear()
        for symbol in self.stocks:
            if symbol in self.issues or symbol in held:
                continue
            report['checked'] += 1
            try:
                if not self.turnover_ok(symbol, now):
                    continue
                signal = self.engine.swing(symbol, self.merge(self.history(symbol), symbol, now), now)
                report['candidates'].append(dict(symbol=symbol, **self.engine.last_checks.get(symbol, {})))
                if signal:
                    report['signals'].append(signal)
            except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
                report['errors'][symbol] = type(exc).__name__
        report['seconds'] = round(time.monotonic()-started, 3)
        return report

    def incomplete(self, now):
        """Symbols with holes today, busiest first, for official-history backfill."""
        now = stamp(now)
        start = int((now.normalize()+OPEN).timestamp())
        end = int((now-FLUSH_GRACE).timestamp())//MINUTE*MINUTE
        output = []
        for symbol in self.stocks:
            tail = self.tails.get(symbol)
            if tail is None:
                continue
            official = tail.index[tail.index >= now.normalize()].as_unit('s').asi8
            rows = {k: v for k, v in self.today.get(symbol, {}).items() if start <= k < end}
            if len(set(rows) | set(official)) < (end-start)//MINUTE:
                output.append((-sum(r[4]*r[5] for r in rows.values()), symbol))
        return [symbol for _, symbol in sorted(output)]


def _scan_worker(factory, arguments, inbox, outbox):
    try:
        scanner = factory(*arguments)
        scanner.reload(pd.Timestamp.now(tz=TZ))
        outbox.put(('ready', dict(issues=dict(scanner.issues))))
        while True:
            kind, value = inbox.get()
            if kind == 'stop':
                return
            if kind == 'bars':
                scanner.bars(value)
            elif kind == 'scan':
                outbox.put(('scan', scanner.scan(*value)))
                outbox.put(('incomplete', scanner.incomplete(value[0])))
    except Exception as exc:  # Reported to the parent, which stops the session.
        outbox.put(('failed', type(exc).__name__))


class ScannerProcess:
    """Keeps slow scans off the feed thread; a blocked feed would drop quotes."""
    def __init__(self, factory, arguments):
        context = multiprocessing.get_context('spawn')
        self.inbox, self.outbox = context.Queue(), context.Queue()
        self.process = context.Process(target=_scan_worker, args=(factory, arguments, self.inbox, self.outbox), daemon=True)
        self.process.start()

    def bars(self, updates):
        self.inbox.put(('bars', updates))

    def scan(self, asof, positions):
        self.inbox.put(('scan', (asof, positions)))

    def poll(self):
        output = []
        while True:
            try:
                output.append(self.outbox.get_nowait())
            except queue.Empty:
                break
        if any(kind == 'failed' for kind, _ in output) or not self.process.is_alive():
            raise RuntimeError('Signal scanner stopped')
        return output

    def close(self):
        self.inbox.put(('stop', None))
        self.process.join(timeout=5)
        if self.process.is_alive():
            self.process.terminate()


class PaperMargins:
    """Actual broker margin percentages, fetched off the feed thread.

    The broker's read-only calculator is asked once per symbol and the percentage
    is reused for up to 30 minutes; no guess is made when it has no answer.
    """
    def __init__(self, estimate, *, executor=None, max_age=1800, retry=5):
        self.estimate, self.max_age, self.retry = estimate, max_age, retry
        self.executor = executor or ThreadPoolExecutor(max_workers=1)
        self.known, self.jobs, self.failed = {}, {}, {}

    def prefetch(self, symbol, price):
        now = time.monotonic()
        if symbol in self.jobs or symbol in self.known and now-self.known[symbol][1] < self.max_age/2:
            return
        if symbol in self.failed and now-self.failed[symbol][1] < self.retry:
            return
        self.jobs[symbol] = (self.executor.submit(self.estimate, symbol, price), now)

    def collect(self):
        for symbol, (job, _) in list(self.jobs.items()):
            if not job.done():
                continue
            del self.jobs[symbol]
            try:
                fraction = float(job.result())
                if not math.isfinite(fraction) or fraction <= 0:
                    raise ValueError
                self.known[symbol] = (min(1., fraction), time.monotonic())
                self.failed.pop(symbol, None)
            except (BrokerCheckError, ValueError, KeyError, TypeError):
                self.failed[symbol] = ('broker_margin_unavailable', time.monotonic())

    def __call__(self, symbol, product, quantity, price, observed_at):
        if product == 'DELIVERY':
            return dict(verified=True, as_of=observed_at, required_margin=quantity*price)
        known = self.known.get(symbol)
        if known is None or time.monotonic()-known[1] > self.max_age:
            raise ValueError('Broker margin unavailable' if symbol in self.failed else 'Broker margin not received yet')
        return dict(verified=True, as_of=observed_at, required_margin=quantity*price*known[0])

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)


class PaperSession:
    """Single-threaded coordinator. Every quote and clock event must arrive in order."""
    def __init__(self, runtime, broker, scanner, margins, log, *, connected_at, load_etfs,
                 bar_log=None, status_path=None, backfill_path=None):
        self.runtime, self.broker, self.scanner, self.margins, self.log = runtime, broker, scanner, margins, log
        self.ledger, self.engine = runtime.ledger, runtime.engine
        self.calendar = runtime.engine.calendar
        self.builder = MinuteBars(self.calendar, connected_at=connected_at)
        self.load_etfs, self.bar_log = load_etfs, bar_log
        self.status_path, self.backfill_path = status_path, backfill_path
        self.started = stamp(connected_at)
        self.counts, self.reasons, self.marks = Counter(), {}, {}
        self.scanner_ready, self.last_scan = False, None
        self.clock_at = self.equity_at = self.status_at = self.etf_at = None
        # A restart inside an entry window must repeat that scan, never an older one.
        self.scanned = self._boundary(self.started-ENTRY_WINDOW)
        self._refresh()

    def _boundary(self, when):
        opening = when.normalize()+OPEN
        if when < opening:
            return None
        return opening+pd.Timedelta(minutes=(when-opening)//pd.Timedelta(minutes=15)*15)

    def _refresh(self):
        self.waiting = [s for s in self.runtime.pending_signals() if s['state'] == 'WAITING']
        self.active = [o for o in self.ledger.orders() if o['state'] in ACTIVE]
        self.positions = self.ledger.positions()
        self.interesting = {r['symbol'] for rows in (self.waiting, self.active, self.positions) for r in rows}

    def queue(self, signal, now):
        known = {s['signal_id'] for s in self.runtime.pending_signals()}
        self.runtime.queue(signal)
        if signal['signal_id'] not in known:
            self.log('signal', now, **{k: signal[k] for k in ('signal_id', 'strategy', 'symbol', 'side', 'reason', 'executable_at')})
            self._refresh()

    def on_tick(self, symbol, row):
        self.counts['ticks'] += 1
        self.builder.tick(symbol, row)
        if isinstance(row.get('last_trade_price'), (int, float)):
            self.marks[symbol] = row['last_trade_price']
        if symbol not in self.interesting:
            return
        try:
            book = quote_from_tick(row, symbol,
                price_band_scale=self.runtime.instruments.get(symbol, {}).get('price_band_scale'),
                allow_missing_price_bands=self.runtime.allow_missing_price_bands)
            book.validate(allow_missing_price_bands=self.runtime.allow_missing_price_bands)
            age = (pd.Timestamp.now(tz=TZ)-stamp(book.observed_at)).total_seconds()
            if age > QUOTE_LIMIT_SECONDS:
                raise ValueError('Queued quote too old')
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            self.counts['rejected_quotes'] += 1
            self.reasons[symbol] = str(exc)
            return
        self.on_quote(book)

    def on_quote(self, book):
        self.counts['used_quotes'] += 1
        self._expire(stamp(book.observed_at))  # Record the reason before the runtime drops it.
        try:
            result = self.broker.on_quote(book)
        except ValueError as exc:
            self.counts['rejected_quotes'] += 1
            self.reasons[book.symbol] = str(exc)
            return
        for error in self.runtime.errors:
            self.reasons[error['signal_id']] = error['reason']
        self.runtime.errors.clear()
        orders = {o['intent_id']: o for o in self.ledger.orders()} if result['fills'] or result['intents'] else {}
        for order in result['intents']:
            self.log('order', book.observed_at, **{k: order[k] for k in ('intent_id', 'strategy', 'symbol', 'side',
                'product', 'quantity', 'limit_price', 'reason', 'margin_fraction')})
        for fill in result['fills']:
            order = orders[fill['intent_id']]
            self.log('fill', book.observed_at, **fill, **{k: order[k] for k in ('strategy', 'symbol', 'side', 'reason', 'position_id')})
        self._unfinished(book.observed_at)
        self._refresh()

    def on_clock(self, now):
        now = stamp(now)
        if self.clock_at is not None and (now-self.clock_at).total_seconds() < .25:
            return
        self.clock_at = now
        updates = self.builder.flush(now)
        if updates:
            self.scanner.bars(updates)
            if self.bar_log:
                self.bar_log.write(json.dumps(updates)+'\n')
                self.bar_log.flush()
        self._collect(now)
        self.margins.collect()
        if self.calendar.is_open(now):
            self._schedule_scan(now)
            self._continue_exits(now)
        self._review_etfs(now)
        self._refresh()
        self._expire(now)
        for signal in self.waiting:
            if signal['side'] == 'BUY' and signal['symbol'] in self.marks and stamp(signal['executable_at'])-now < pd.Timedelta(minutes=10):
                self.margins.prefetch(signal['symbol'], self.marks[signal['symbol']])
        if self.equity_at is None or (now-self.equity_at).total_seconds() >= 60:
            self.equity_at = now
            self.log_equity(now)
        if self.status_path and (self.status_at is None or (now-self.status_at).total_seconds() >= 5):
            self.status_at = now
            atomic_json(self.status_path, self.status(now))

    def log_equity(self, now):
        snapshot = self.ledger.snapshot()
        self.log('equity', now, **{k: snapshot[k] for k in ('nav', 'cash', 'gross', 'debt')})

    def _schedule_scan(self, now):
        boundary = self._boundary(now)
        if not self.scanner_ready or boundary is None or boundary == self.scanned:
            return
        # The opening scan uses only yesterday's finished candles, so it need not wait.
        if boundary != now.normalize()+OPEN and now < boundary+SCAN_GRACE:
            return
        self.scanned = boundary
        self.scanner.scan(now, self.positions)

    def _collect(self, now):
        for kind, value in self.scanner.poll():
            if kind == 'ready':
                self.scanner_ready = True
                self.log('scanner_ready', now, history_problems=Counter(value['issues'].values()))
            elif kind == 'incomplete' and self.backfill_path:
                atomic_json(self.backfill_path, dict(as_of=now.isoformat(), symbols=value))
            elif kind == 'scan':
                self.last_scan = {k: value[k] for k in ('asof', 'checked', 'seconds')}
                self.last_scan.update(candidates=len(value['candidates']), signals=len(value['signals']),
                    skipped=dict(Counter(value['skipped'].values())), errors=len(value['errors']))
                self.log('scan', now, **self.last_scan, passed_turnover=[
                    {k: c.get(k) for k in ('symbol', 'technical_buy', 'fundamental_ok', 'stretch')} for c in value['candidates']],
                    error_symbols=value['errors'])
                for signal in value['signals']:
                    self.queue(signal, now)

    def _exit_working(self, position):
        return (any(s.get('position_id') == position['id'] and s['side'] == 'SELL' for s in self.waiting)
            or any(o['position_id'] == position['id'] and o['side'] == 'SELL' for o in self.active))

    def _continue_exits(self, now):
        """Holding-period exits, plus the remainder of any partly completed exit."""
        self._refresh()
        for position in self.positions:
            if self._exit_working(position):
                continue
            signal = self.engine.swing_time_exit(position, now) if position['strategy'] == 'swing' else None
            if signal is None:
                exits = [o for o in self.ledger.orders() if o['position_id'] == position['id'] and o['side'] == 'SELL'
                    and o['reason'] not in {'stop', 'target'}]
                if exits:
                    reason = max(exits, key=lambda o: o['created_at'])['reason']
                    signal = decision(position['strategy'], position['symbol'], 'SELL', reason, now, self.calendar,
                        position_id=position['id'])
            if signal:
                self.queue(signal, now)

    def _unfinished(self, now):
        for before in self.active:
            if before['side'] != 'BUY' or before['strategy'] != 'etf':
                continue
            order = self.ledger._get('rt_orders', before['intent_id'])
            if order['state'] == 'CANCELLED':
                self.log('entry_unfinished', now, intent_id=order['intent_id'], strategy='etf',
                    symbol=order['symbol'], filled=order['filled'], quantity=order['quantity'])

    def _expire(self, now):
        expired = False
        for order in self.active:
            # At the close no further quote may arrive to end the order and free its cash.
            if (order['side'] == 'BUY' and order['strategy'] == 'etf' and order['state'] in {'PAPER_PENDING', 'PARTIAL'}
                    and self.runtime.etf_entry_window is not None and self.broker._expired(order, now)):
                self.ledger.set_order_state(order['intent_id'], 'CANCELLED', confirmed_filled=order['filled'])
                expired = True
        if expired:
            self._unfinished(now)
        for signal in self.waiting:
            if signal['side'] != 'BUY' or now <= self.runtime.entry_deadline(signal):
                continue
            self.runtime._state(signal['signal_id'], 'EXPIRED_NO_POSTPONED_ENTRY')
            reason = self.reasons.get(signal['signal_id']) or self.reasons.get(signal['symbol']) or 'No usable quote inside the entry window'
            self.counts['missed_entries'] += 1
            self.log('missed_entry', now, signal_id=signal['signal_id'], strategy=signal['strategy'], symbol=signal['symbol'], reason=reason)
            expired = True
        if expired:
            self._refresh()

    def _review_etfs(self, now):
        """Once per completed session: when every fund is ready, or just before the next open with those that are."""
        if self.etf_at is not None and (now-self.etf_at).total_seconds() < 10:
            return
        self.etf_at = now
        days = self.calendar.sessions
        finished = days[days.tz_localize(TZ)+CLOSE <= now]
        if not len(finished):
            return
        day = str(finished[-1].date())
        if (self.ledger._get('paper_model', 'etf_review') or {}).get('day') == day:
            return
        frames, availability = self.load_etfs(finished[-1])
        universe = set(self.engine.etf_universe)
        following = days[days > finished[-1]]
        overdue = (len(following) and now >= following[0].tz_localize(TZ)+OPEN-pd.Timedelta(minutes=1)
            and (now-self.started).total_seconds() >= 120)
        if set(frames) != universe and not (overdue and len(frames) >= len(universe)/2):
            return
        if stamp(min(availability.values())) > now:
            return
        before = {s['signal_id'] for s in self.runtime.pending_signals()}
        self.runtime.on_daily(frames, now, availability, allow_partial=True)
        with self.ledger.db:
            self.ledger._put('paper_model', 'etf_review', dict(day=day))
        added = [s for s in self.runtime.pending_signals() if s['signal_id'] not in before]
        self.log('etf_review', now, session=day, usable=len(frames), missing=sorted(universe-set(frames)),
            omissions=len(self.engine.etf_data_omissions), signals=len(added))
        for signal in added:
            self.log('signal', now, **{k: signal[k] for k in ('signal_id', 'strategy', 'symbol', 'side', 'reason', 'executable_at')})

    def status(self, now):
        snapshot = self.ledger.snapshot()
        return dict(as_of=stamp(now).isoformat(), status='paper_session_running', market_open=self.calendar.is_open(now),
            scanner_ready=self.scanner_ready, nav=snapshot['nav'], cash=snapshot['cash'], debt=snapshot['debt'],
            open_positions=len(self.positions), active_orders=len(self.active), waiting_signals=len(self.waiting),
            entry_halt=snapshot['account']['entry_halt'], last_scan=self.last_scan, counts=dict(self.counts),
            candle_counts=dict(self.builder.counts), broker_orders_sent=0)


def rupees(value):
    return f'₹{value:,.2f}' if value >= 0 else f'-₹{-value:,.2f}'


def daily_report(ledger, events, day):
    """Summarise one session from its log and the paper ledger."""
    fills = [e for e in events if e['event'] == 'fill']
    equity = [e for e in events if e['event'] == 'equity']
    scans = [e for e in events if e['event'] == 'scan']
    # A pick put back in the queue counts as missed only if it was missed again afterwards.
    reopened = {e['signal_id']: e['at'] for e in events if e['event'] == 'entry_reopened'}
    missed = [e for e in events if e['event'] == 'missed_entry' and e['at'] > reopened.get(e.get('signal_id'), '')]
    unfinished = [e for e in events if e['event'] == 'entry_unfinished']
    signals = [e for e in events if e['event'] == 'signal']
    snapshot = ledger.snapshot()
    closing = equity[-1]['nav'] if equity else snapshot['nav']
    earlier = [r for r in (ledger._get('paper_model', 'daily_nav') or []) if r['day'] < day]
    previous = earlier[-1]['nav'] if earlier else float(snapshot['account']['initial'])
    summary = dict(day=day, nav=closing, previous_nav=previous, day_profit=closing-previous,
        total_profit=closing-float(snapshot['account']['initial']), debt=snapshot['debt'],
        charges_to_date=float(snapshot['account']['charges']), fills=len(fills), signals=len(signals),
        missed_entries=len(missed), scans=len(scans), slowest_scan_seconds=max((s['seconds'] for s in scans), default=None),
        latest_scan={k: scans[-1][k] for k in ('checked', 'candidates', 'skipped', 'errors')} if scans else None,
        accounting_error=snapshot['reconciliation_error'], broker_orders_sent=0)
    lines = [f'# Paper trading report: {day}', '', 'Simulated money only. No broker orders were sent.', '',
        f'- Account value: {rupees(closing)}', f'- Day: {rupees(summary["day_profit"])}',
        f'- Since start: {rupees(summary["total_profit"])}', f'- Borrowed: {rupees(snapshot["debt"])}',
        f'- Fees and interest so far: {rupees(summary["charges_to_date"])}', '', '## Trades', '']
    lines += (['| Time | Side | Symbol | Strategy | Quantity | Price | Fees | Reason |', '|---|---|---|---|---:|---:|---:|---|']
        +[f'| {f["at"][11:19]} | {f["side"]} | {f["symbol"]} | {f["strategy"]} | {f["quantity"]} | {rupees(f["price"])} | {rupees(f["fees"])} | {f["reason"]} |'
            for f in fills] if fills else ['None.'])
    lines += ['', '## Open positions', '']
    lines += (['| Symbol | Strategy | Quantity | Entry | Last | Profit before exit costs |', '|---|---|---:|---:|---:|---:|']
        +[f'| {p["symbol"]} | {p["strategy"]} | {p["quantity"]} | {rupees(float(p["average_price"]))} | {rupees(float(p["mark"]))} | {rupees((float(p["mark"])-float(p["average_price"]))*p["quantity"])} |'
            for p in snapshot['positions']] if snapshot['positions'] else ['None.'])
    lines += ['', '## Missed entries', '']
    lines += [f'- {m["at"][11:19]} {m["symbol"]} ({m["strategy"]}): {m["reason"]}' for m in missed] or ([] if unfinished else ['None.'])
    lines += [f'- {e["at"][11:19]} {e["symbol"]} ({e["strategy"]}): bought {e["filled"]:,} of {e["quantity"]:,}; too little was offered at the limit price in time' for e in unfinished]
    lines += ['', '## Data health', '', f'- Scans completed: {len(scans)} of 25 in a full session']
    if scans:
        latest = scans[-1]
        lines += [f'- Stocks checked in the last scan: {latest["checked"]}',
            f'- Skipped for missing history: {sum(latest["skipped"].values())}',
            f'- Slowest scan: {summary["slowest_scan_seconds"]:.1f} seconds']
    starts = [e for e in events if e['event'] == 'session_started']
    if starts and starts[-1].get('quarterly_check') is False:
        lines += ['- Quarterly results check: off, because the results file is missing. Stocks it would block can be bought.']
    lines += ['', "Today's candles come from sampled live quotes, so some signals can differ from official candles.", '']
    return summary, '\n'.join(lines)


def record_daily_nav(ledger, summary):
    rows = [r for r in (ledger._get('paper_model', 'daily_nav') or []) if r['day'] != summary['day']]
    rows = sorted([*rows, dict(day=summary['day'], nav=summary['nav'])], key=lambda r: r['day'])
    with ledger.db:
        ledger._put('paper_model', 'daily_nav', rows)
