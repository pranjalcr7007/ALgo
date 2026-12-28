"""Order alerts for paper trading: a Mac notification and an optional iPhone push through ntfy.

Alerts come from the saved paper orders, so none is lost if this process restarts.
"""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

import requests

from .paper_view import IST, WORKING, average, fills_by_order, read_book, read_object

NTFY = 'https://ntfy.sh'
CHANNELS = ('mac', 'phone')
RECENT = timedelta(hours=1)
GIVE_UP = timedelta(minutes=30)
# Easy to type on a phone: no look-alike characters. 14 characters are about 68 bits.
LETTERS = 'abcdefghjkmnpqrstuvwxyz23456789'


def money(value):
    return f'₹{value:,.2f}'


def new_topic():
    return 'algo-'+''.join(secrets.choice(LETTERS) for _ in range(14))


class Settings:
    """Private file. The topic name works like a password: anyone who has it can read the phone alerts."""
    def __init__(self, path):
        self.path, self.lock = Path(path), threading.Lock()

    def read(self):
        saved = read_object(self.path)
        return dict(mac=saved.get('mac') is not False, phone=saved.get('phone') is True, topic=saved.get('topic'))

    def change(self, **values):
        with self.lock:
            value = {**self.read(), **values}
            if value['phone'] and not value['topic']:
                value['topic'] = new_topic()
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, name = tempfile.mkstemp(prefix='.alerts-', dir=self.path.parent)  # Created as 0600.
            try:
                with os.fdopen(fd, 'w') as stream:
                    json.dump(value, stream)
                os.replace(name, self.path)
            finally:
                Path(name).unlink(missing_ok=True)
            return value


def send_mac(title, body):
    if sys.platform != 'darwin':
        raise RuntimeError('This computer is not a Mac')
    # Text is passed as arguments, never as script source.
    script = ('on run argv', 'display notification (item 2 of argv) with title (item 1 of argv) sound name "Glass"', 'end run')
    command = ['osascript', *(part for line in script for part in ('-e', line)), title, body]
    subprocess.run(command, check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def send_phone(topic, title, body, *, server=NTFY):
    response = requests.post(server, json=dict(topic=topic, title=title, message=body, priority=4), timeout=10)
    response.raise_for_status()


def describe(order, fills, entry=None):
    """(title, body) for the order's current state."""
    side, symbol, quantity = order['side'], order['symbol'], order['quantity']
    label = 'ETF' if order['strategy'] == 'etf' else order['strategy'].capitalize()
    reason = order['reason'].replace('_', ' ')
    placed = datetime.fromisoformat(order['created_at']).astimezone(IST).strftime('%H:%M:%S')
    tail = f'{label}, {reason}. Placed {placed} IST.'
    price = average(fills)
    if order['state'] in WORKING:
        return f'Paper {side} placed: {symbol}', f'{quantity} at limit {money(float(order["limit_price"]))}. {tail}'
    if not order['filled']:
        return f'Paper {side} not filled: {symbol}', f'{quantity} at limit {money(float(order["limit_price"]))} was {order["state"].lower()}. {tail}'
    done = f'{quantity}' if order['filled'] == quantity else f'{order["filled"]} of {quantity}'
    result = ''
    if side == 'SELL' and entry is not None:
        profit = (price-entry)*order['filled']
        result = f' {"Profit" if profit >= 0 else "Loss"} {money(abs(profit))} before fees.'
    word = 'filled' if order['filled'] == quantity else 'partly filled'
    return f'Paper {side} {word}: {symbol}', f'{done} at {money(price)}.{result} {tail}'


class Alerts:
    def __init__(self, journal, folder, *, mac=send_mac, phone=send_phone):
        self.journal, self.folder = Path(journal), Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.settings = Settings(self.folder/'alerts.local.json')
        self.senders = dict(mac=mac, phone=lambda title, body: phone(self.settings.read()['topic'], title, body))
        self.path = self.folder/'alerts.sqlite3'
        os.close(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600))
        with self._db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS alerts (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, title TEXT NOT NULL, '
                'body TEXT NOT NULL, mac TEXT NOT NULL, phone TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS seen (id TEXT PRIMARY KEY)')
        db.close()
        self.stopping, self.wake = threading.Event(), {c: threading.Event() for c in CHANNELS}
        self.version = self.error = None
        self.threads = []

    def _db(self):
        return sqlite3.connect(self.path, timeout=10)

    def add(self, key, title, body, now, *, send=True):
        chosen = self.settings.read()
        states = [('waiting' if chosen[c] else 'off') if send else 'skipped' for c in CHANNELS]
        db = self._db()
        try:
            with db:
                added = db.execute('INSERT OR IGNORE INTO alerts VALUES (?,?,?,?,?,?)', (key, now.isoformat(), title, body, *states)).rowcount
        finally:
            db.close()
        if added and send:
            for event in self.wake.values():
                event.set()
        return bool(added)

    def _file_version(self):
        output = []
        for path in (self.journal, Path(str(self.journal)+'-wal')):
            try:
                info = path.stat()
                output.append((info.st_ino, info.st_mtime_ns, info.st_size))
            except OSError:
                output.append(None)
        return output

    def check(self, now=None):
        """Turn every new order, and every order that has finished, into one alert."""
        version = self._file_version()
        if version == self.version:
            return
        now = now or datetime.now(IST)
        book = read_book(self.journal)
        db = self._db()
        try:
            seen = {r[0] for r in db.execute('SELECT id FROM seen')}
            first_run = 'started' not in seen
            fills = fills_by_order(book) if book else {}
            entries = {}
            for order in book['orders'] if book else []:
                if order['side'] == 'BUY':
                    entries.setdefault(order['position_id'], []).extend(fills.get(order['intent_id'], []))
            marks = ['started'] if first_run else []
            for order in book['orders'] if book else []:
                placed, finished = 'placed:'+order['intent_id'], 'finished:'+order['intent_id']
                working = order['state'] in WORKING
                key = placed if working else finished
                if key in seen:
                    continue
                recent = now-datetime.fromisoformat(order['created_at']) <= RECENT
                # Orders from before the first start, or from a long gap, are listed but not pushed.
                if not first_run or recent:
                    title, body = describe(order, fills.get(order['intent_id'], []), average(entries.get(order['position_id'], [])))
                    self.add(key, title, body, now, send=recent)
                marks.append(key)
                if not working and placed not in seen:
                    marks.append(placed)  # It finished between two checks; one alert is enough.
            with db:
                db.executemany('INSERT OR IGNORE INTO seen VALUES (?)', [(m,) for m in marks])
        finally:
            db.close()
        self.version = version

    def deliver(self, channel, now=None):
        """Send what is waiting. Returns False when something still needs another try."""
        now = now or datetime.now(IST)
        db, complete = self._db(), True
        try:
            for key, created, title, body in db.execute(
                    f"SELECT id,created_at,title,body FROM alerts WHERE {channel}='waiting' ORDER BY rowid").fetchall():
                if not self.settings.read()[channel]:
                    state = 'off'
                else:
                    try:
                        self.senders[channel](title, body)
                        state = 'sent'
                    except (OSError, RuntimeError, subprocess.SubprocessError, requests.RequestException):
                        if now-datetime.fromisoformat(created) < GIVE_UP:
                            complete = False
                            break  # Keep the order of alerts; try again shortly.
                        state = 'failed'
                with db:
                    db.execute(f'UPDATE alerts SET {channel}=? WHERE id=?', (state, key))
        finally:
            db.close()
        return complete

    def test(self):
        now = datetime.now(IST)
        key = 'test:'+secrets.token_hex(8)
        self.add(key, 'Paper trading test alert', f'Sent at {now:%H:%M:%S} IST. Order alerts will look like this.', now)
        return key

    def recent(self, count=100):
        db = self._db()
        try:
            return [dict(zip(('id', 'created_at', 'title', 'body', *CHANNELS), row)) for row in db.execute(
                'SELECT id,created_at,title,body,mac,phone FROM alerts ORDER BY rowid DESC LIMIT ?', (count,))]
        finally:
            db.close()

    def start(self, interval=1.):
        def watch():
            while not self.stopping.wait(interval):
                try:
                    self.check()
                    self.error = None
                except (sqlite3.Error, ValueError, KeyError, TypeError) as exc:
                    self.error = type(exc).__name__  # Shown on the page; the next check tries again.

        def send(channel):
            pause = 0
            while not self.stopping.is_set():
                self.wake[channel].wait(pause or 60)
                self.wake[channel].clear()
                try:
                    done = self.deliver(channel)
                except sqlite3.Error:
                    done = False
                pause = 0 if done else min(60, pause*2 or 3)
                if pause:
                    self.stopping.wait(pause)

        self.threads = [threading.Thread(target=watch, daemon=True),
            *(threading.Thread(target=send, args=(c,), daemon=True) for c in CHANNELS)]
        for event in self.wake.values():
            event.set()  # Send anything left from an earlier run.
        for thread in self.threads:
            thread.start()

    def close(self):
        self.stopping.set()
        for event in self.wake.values():
            event.set()
        for thread in self.threads:
            thread.join(timeout=12)
