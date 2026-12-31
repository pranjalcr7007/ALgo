"""Read-only market data, source-isolated storage and bounded streaming."""
from collections import deque
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import queue
import re
import shutil
import threading
import time

import numpy as np
import pandas as pd
import certifi

from .rupeezy_readonly import BrokerCheckError

IST = 'Asia/Kolkata'
HISTORY_FIELDS = dict(t='timestamp', o='open', h='high', l='low', c='close', v='volume')
TICK_FIELDS = ('exchange', 'token', 'last_trade_price', 'last_trade_time', 'open_price',
    'high_price', 'low_price', 'close_price', 'volume', 'last_update_time',
    'last_trade_quantity', 'average_trade_price', 'total_buy_quantity',
    'total_sell_quantity', 'open_interest', 'dpr_high', 'dpr_low')


def ensure_space(root, reserve_bytes=1024**3):
    root = Path(root)
    # Never recreate an unmounted /Volumes path on the Mac's internal disk.
    if str(root).startswith('/Volumes/'):
        mount = Path(*root.parts[:3])
        if not mount.is_mount():
            raise BrokerCheckError('external_drive_not_mounted')
    ancestor = root
    while not ancestor.exists():
        ancestor = ancestor.parent
    if shutil.disk_usage(ancestor).free < reserve_bytes:
        raise BrokerCheckError('disk_reserve_reached')
    root.mkdir(parents=True, exist_ok=True)


def write_json(path, data):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.partial')
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False))
    os.replace(temporary, path)


def safe_ticker(ticker):
    if not re.fullmatch(r'[A-Z0-9]+:[A-Z0-9&_.-]+', ticker):
        raise BrokerCheckError('invalid_ticker')
    return ticker.replace(':', '_')


def cash_instruments(master, universe, etf_directory):
    """Current symbol mappings are data identifiers, not historical MTF approval."""
    rows, gaps = [], []
    cash = master.loc[master.exchange.eq('NSE_EQ') & master.instrument_name.eq('EQUITIES')]
    for entry in universe.to_dict('records'):
        symbol = str(entry['symbol'])
        found = cash.loc[cash.symbol.eq(symbol) & cash.series.isin(['EQ', 'BE'])]
        if entry.get('isin') and pd.notna(entry['isin']):
            found = found.loc[found.isin_code.eq(entry['isin'])]
        if len(found) != 1:
            gaps.append(dict(symbol=symbol, reason='missing_or_ambiguous_exact_mapping'))
            continue
        rows.append(dict(found.iloc[0], kind='stock'))
    for directory in sorted(Path(etf_directory).iterdir()):
        if not directory.is_dir():
            continue
        found = cash.loc[cash.symbol.eq(directory.name) & cash.series.eq('EQ')]
        if len(found) != 1:
            gaps.append(dict(symbol=directory.name, reason='etf_mapping_missing_or_ambiguous'))
            continue
        rows.append(dict(found.iloc[0], kind='etf'))
    frame = pd.DataFrame(rows).drop_duplicates('ticker')
    if frame.empty:
        raise BrokerCheckError('cash_universe_empty')
    return frame, gaps


def parse_history(body, start, end):
    """Retain invalid rows separately; never manufacture missing minutes."""
    if body.get('s') == 'no_data':
        return pd.DataFrame(), pd.DataFrame(), {'status': 'no_data', 'rows': 0}
    if body.get('s') != 'ok' or any(not isinstance(body.get(k), list) for k in HISTORY_FIELDS):
        raise BrokerCheckError('history_schema_invalid')
    if len({len(body[k]) for k in HISTORY_FIELDS}) != 1:
        raise BrokerCheckError('history_array_lengths_differ')
    frame = pd.DataFrame({name: body[key] for key, name in HISTORY_FIELDS.items()})
    for name in frame:
        frame[name] = pd.to_numeric(frame[name], errors='coerce')
    reasons = pd.Series('', index=frame.index, dtype='str')
    def flag(mask, reason):
        reasons.loc[mask] += reason + ';'
    flag(~np.isfinite(frame.to_numpy(dtype=float)).all(axis=1), 'nonfinite')
    flag((frame.timestamp < start) | (frame.timestamp > end), 'outside_requested_range')
    flag(frame.timestamp.mod(60).ne(0), 'off_minute_timestamp')
    flag(frame[['open', 'high', 'low', 'close']].le(0).any(axis=1), 'nonpositive_price')
    flag((frame.low > frame.high) | (frame.low > frame[['open', 'close']].min(axis=1))
         | (frame.high < frame[['open', 'close']].max(axis=1)), 'invalid_ohlc')
    flag((frame.volume < 0) | frame.volume.mod(1).ne(0), 'invalid_volume')
    flag(frame.timestamp.duplicated(keep=False), 'duplicate_timestamp')
    bad = frame.loc[reasons.ne('')].copy()
    bad['dq_reason'] = reasons.loc[bad.index]
    clean = frame.loc[reasons.eq('')].sort_values('timestamp').copy()
    clean['timestamp'] = pd.to_datetime(clean.timestamp, unit='s', utc=True).dt.tz_convert(IST)
    counts = clean.groupby(clean.timestamp.dt.date).size()
    internal_gaps = 0
    for _, day in clean.groupby(clean.timestamp.dt.date):
        internal_gaps += int(day.timestamp.diff().dt.total_seconds().sub(60).clip(lower=0).sum() / 60)
    summary = dict(status='ok' if len(clean) else 'empty_or_all_invalid', rows=len(clean),
        invalid_rows=len(bad), first=str(clean.timestamp.min()) if len(clean) else None,
        last=str(clean.timestamp.max()) if len(clean) else None,
        observed_sessions=len(counts), min_observed_minutes=int(counts.min()) if len(counts) else 0,
        gaps_inside_observed_session_bounds=internal_gaps,
        quality_status='needs_review' if len(bad) or internal_gaps else 'structural_pass_calendar_unverified',
        completeness='not_certified_without_exchange_calendar_and_listing_history',
        historical_open_interest_available=False, historical_depth_available=False,
        corporate_action_adjustments='unverified')
    return clean, bad, summary


def month_windows(start, end, months=1):
    left = pd.Timestamp(start, tz=IST).normalize()
    right = pd.Timestamp(end, tz=IST).normalize() + pd.Timedelta(days=1)
    if right <= left:
        raise BrokerCheckError('invalid_date_range')
    while left < right:
        following = min(left + pd.offsets.MonthBegin(months), right)
        yield int(left.timestamp()), int(following.timestamp()) - 1
        left = following


def audit_history(root):
    root = Path(root)
    rows = []
    for path in sorted((root / 'history-1m').glob('*/*.json')):
        record = json.loads(path.read_text())
        data_path = path.with_suffix('.parquet')
        record['parquet_exists'] = data_path.exists()
        record['checksum_matches'] = (hashlib.sha256(data_path.read_bytes()).hexdigest()
            == record.get('sha256')) if data_path.exists() else None
        rows.append(record)
    frame = pd.DataFrame(rows)
    frame.to_csv(root / 'history-quality.csv', index=False)
    stats = dict(chunks=len(rows), symbols_with_any_metadata=int(frame.ticker.nunique()) if rows else 0,
        status_counts=frame.status.value_counts().to_dict() if rows else {},
        valid_rows=int(frame['rows'].fillna(0).sum()) if rows else 0,
        quarantined_rows=int(frame.get('invalid_rows', pd.Series(dtype=float)).fillna(0).sum()),
        internal_missing_minutes=int(frame.get('gaps_inside_observed_session_bounds', pd.Series(dtype=float)).fillna(0).sum()),
        checksum_failures=int(frame.checksum_matches.eq(False).sum()) if rows else 0,
        missing_valid_data_files=int((frame.status.eq('ok') & ~frame.parquet_exists).sum()) if rows else 0,
        completeness='Structural QA only; full exchange-calendar and listing-history reconciliation pending.')
    write_json(root / 'history-quality-summary.json', stats)
    return stats


def download_history(client, instruments, root, start, end, max_requests=20, retry_failed=False, window_months=1):
    root = Path(root)
    ensure_space(root)
    windows = list(month_windows(start, end, window_months))
    stats = dict(requests=0, cached=0, succeeded=0, no_data=0, failed=0, rows=0,
                 planned_chunks=len(instruments) * len(windows), stopped=None)
    records = []
    # Date-major traversal gives a bounded run coverage across multiple symbols.
    for begin, finish in windows:
        for entry in instruments.to_dict('records'):
            ticker = str(entry['ticker'])
            folder = root / 'history-1m' / safe_ticker(ticker)
            label = pd.Timestamp(begin, unit='s', tz='UTC').tz_convert(IST).strftime('%Y%m%d')
            key = f'{label}-{finish}'
            meta = folder / (key + '.json')
            parquet = folder / (key + '.parquet')
            if meta.exists():
                prior = json.loads(meta.read_text())
                if (prior.get('status') == 'ok' and prior.get('source') == 'rupeezy'
                        and prior.get('ticker') == ticker and prior.get('requested_from') == begin
                        and prior.get('requested_to') == finish and parquet.exists()
                        and hashlib.sha256(parquet.read_bytes()).hexdigest() == prior.get('sha256')):
                    stats['cached'] += 1
                    continue
                if not retry_failed and prior.get('status') in ('no_data', 'failed'):
                    stats['cached'] += 1
                    continue
            if stats['requests'] >= max_requests:
                stats['stopped'] = 'request_budget_reached'
                write_json(root / 'history-latest.json', dict(stats, chunks=records))
                return stats
            ensure_space(root)
            folder.mkdir(parents=True, exist_ok=True)
            record = dict(ticker=ticker, source='rupeezy', resolution='1',
                requested_from=begin, requested_to=finish, queried_at_unix=time.time())
            stats['requests'] += 1
            try:
                body = client.request('GET', '/data/history', params={
                    'ticker': ticker, 'from': begin, 'to': finish, 'resolution': '1'})
                clean, bad, quality = parse_history(body, begin, finish)
                record.update(quality)
                if len(clean):
                    temp = parquet.with_suffix('.partial.parquet')
                    clean.to_parquet(temp, index=False, compression='zstd')
                    os.replace(temp, parquet)
                    record['sha256'] = hashlib.sha256(parquet.read_bytes()).hexdigest()
                    stats['succeeded'] += 1
                    stats['rows'] += len(clean)
                if len(bad):
                    bad.to_parquet(folder / (key + '.quarantine.parquet'), index=False)
                if quality['status'] == 'no_data':
                    stats['no_data'] += 1
            except BrokerCheckError as error:
                record.update(status='failed', error=str(error))
                stats['failed'] += 1
                if str(error) in ('broker_http_401', 'broker_http_403', 'auth_code_invalid_or_expired',
                                   'conservative_daily_request_budget_reached', 'session_rate_state_invalid'):
                    write_json(meta, record)
                    raise
            write_json(meta, record)
            records.append(record)
            print(f"History {stats['requests']}: {ticker} {label}: {record['status']} {record.get('rows', 0)} rows", flush=True)
    write_json(root / 'history-latest.json', dict(stats, chunks=records))
    return stats


class TickSink:
    """No disk I/O on the websocket thread; explicit backpressure failure."""
    def __init__(self, root, instruments, capacity=4096, observer=None, reserve_bytes=1024**3, persist=True):
        self.persist = persist
        self.root = Path(root)
        self.reserve_bytes = reserve_bytes
        ensure_space(self.root,self.reserve_bytes)
        self.mapping = {(str(r.exchange), int(r.token)): str(r.ticker) for r in instruments.itertuples()}
        self.queue = queue.Queue(maxsize=capacity)
        self.halt = threading.Event()
        self.done = threading.Event()
        self.counts = dict(received=0, written=0, dropped=0, delivered=0, unknown_instruments=0, malformed=0)
        self.parse_ms = deque(maxlen=10000)
        self.queue_ms = deque(maxlen=10000)
        self.source_age_s = deque(maxlen=10000)
        self.seen = set()
        self.error = None
        self.receipt = None
        self.observer = observer
        self.worker = threading.Thread(target=self._write, daemon=True)

    def receipt_callback(self, _feed, _payload, is_binary):
        if is_binary:
            self.receipt = (time.time_ns(), time.perf_counter_ns())

    def ticks_callback(self, _feed, ticks):
        wall, perf = self.receipt or (time.time_ns(), time.perf_counter_ns())
        self.parse_ms.append((time.perf_counter_ns() - perf) / 1e6)
        for tick in ticks:
            self.counts['received'] += 1
            try:
                key = (tick['exchange'], int(tick['token']))
                if key not in self.mapping:
                    self.counts['unknown_instruments'] += 1
                    continue
                row = {k: tick[k] for k in TICK_FIELDS if k in tick}
                row.update(ticker=self.mapping[key], received_unix_ns=wall, enqueue_perf_ns=time.perf_counter_ns())
                # Only market depth; do not record text messages/order postbacks.
                row['depth_json'] = json.dumps(tick.get('depth', {}))
                update = tick.get('last_update_time')
                if isinstance(update, (int, float)) and math.isfinite(update) and update > 0:
                    self.source_age_s.append(wall / 1e9 - update)
                self.seen.add(key)
                # Copy first: the writer thread changes the row as soon as it is queued.
                observed = {k:v for k,v in row.items() if k!='enqueue_perf_ns'}
                self.queue.put_nowait(row)
                if self.observer is not None:
                    self.observer(observed)
            except queue.Full:
                self.counts['dropped'] += 1
                self.error = 'queue_overflow'
                self.halt.set()
            except (KeyError, ValueError, TypeError):
                self.counts['malformed'] += 1

    def _write(self):
        batch, part, flushed = [], 0, time.monotonic()
        try:
            while not self.done.is_set() or not self.queue.empty():
                try:
                    row = self.queue.get(timeout=.2)
                    self.queue_ms.append((time.perf_counter_ns() - row.pop('enqueue_perf_ns')) / 1e6)
                    self.counts['delivered'] += 1
                    if self.persist:
                        batch.append(row)
                except queue.Empty:
                    pass
                if batch and (len(batch) >= 2000 or time.monotonic() - flushed >= 2 or self.done.is_set()):
                    ensure_space(self.root,self.reserve_bytes)
                    pd.DataFrame(batch).to_parquet(self.root / f'ticks-{part:06d}.parquet', index=False, compression='zstd')
                    self.counts['written'] += len(batch)
                    batch, part, flushed = [], part + 1, time.monotonic()
        except Exception:
            self.error = 'tick_storage_failed'
            self.halt.set()

    def summary(self):
        def percentiles(values):
            return {f'p{p}': float(np.percentile(values, p)) for p in (50, 95, 99)} if values else None
        return dict(self.counts, symbols_seen=len(self.seen), error=self.error,
            recent_10000_sdk_decode_callback_ms=percentiles(self.parse_ms),
            recent_10000_queue_wait_ms=percentiles(self.queue_ms),
            recent_10000_broker_update_age_seconds=percentiles(self.source_age_s),
            latency_caveat='Broker timestamps have second resolution; age includes staleness and clock skew, not wire latency.')


def feed_failure_category(reason):
    text=str(reason).lower()
    if 'certificate' in text or 'tls' in text or 'ssl' in text:
        return 'tls_verification_failed'
    if '401' in text or '403' in text or 'unauthorized' in text or 'forbidden' in text:
        return 'feed_authentication_rejected'
    if 'upgrade' in text or 'handshake' in text or 'http' in text:
        return 'websocket_upgrade_rejected'
    if 'timeout' in text or 'timed out' in text:
        return 'feed_connection_timeout'
    return 'feed_connection_failed'


def collect_live(client, instruments, root, duration=60, master_cache=None, consumer=None, heartbeat=None, reserve_bytes=1024**3, persist=True):
    if not 1 <= len(instruments) <= 1000:
        raise BrokerCheckError('live_subscription_count_outside_limits')
    if os.environ.get('VORTEX_FEED_BASE_URL') not in (None, 'wss://wire.rupeezy.in/ws'):
        raise BrokerCheckError('untrusted_feed_endpoint_override')
    # OpenSSL's default CA location can be absent in portable Python on macOS.
    os.environ.setdefault('SSL_CERT_FILE',certifi.where())
    from vortex_api.vortex_feed import VortexFeed
    from vortex_api.instruments import InstrumentManager
    from twisted.internet import reactor
    for name in ('vortex_api', 'vortex_api.vortex_feed', 'vortex_api.__version__', 'autobahn', 'twisted'):
        logger = logging.getLogger(name)
        logger.disabled = True
        logger.propagate = False
        logger.handlers = [logging.NullHandler()]
    manager = InstrumentManager(master_url='https://static.rupeezy.in/master.csv', cache_path=str(master_cache))
    # Populate the official manager before connecting, outside the tick hot path.
    manager.load()
    feed = VortexFeed(access_token=client._token, debug=False, instruments=manager, reconnect_max_tries=3)
    runtime_events = queue.Queue(maxsize=4096)
    sink = TickSink(root, instruments, observer=runtime_events.put_nowait if consumer else None,reserve_bytes=reserve_bytes,persist=persist)
    state = dict(opened=False, reconnects=0, errors=0, subscriptions=0, closing=False, close_code=None,
        failure_category=None)
    def opened(ws):
        if state['opened']:
            return
        state['opened'] = True
        try:
            for ticker in instruments.ticker:
                ws.subscribe(ticker=str(ticker), mode='full')
                state['subscriptions'] += 1
        except Exception:
            state['errors'] += 1
            sink.halt.set()
    def error(_ws, _code, _reason):
        if not state['closing']:
            state['errors'] += 1
            state['failure_category']=feed_failure_category(_reason)
    def reconnect(_ws, _attempt):
        state['reconnects'] += 1
    feed.on_open = opened
    feed.on_error = error
    def closed(_ws, code, _reason):
        state['close_code'] = code
        if state['closing']:
            if reactor.running:
                reactor.callLater(0, reactor.stop)
        else:
            state['errors'] += 1
            if not state['failure_category']:
                state['failure_category']=feed_failure_category(_reason)
            sink.error = 'feed_disconnected_reconciliation_required'
            sink.halt.set()
    feed.on_close = closed
    feed.on_reconnect = reconnect
    feed.on_noreconnect = lambda _ws: sink.halt.set()
    feed.on_message = sink.receipt_callback
    feed.on_price_update = sink.ticks_callback
    sink.worker.start()
    try:
        feed.connect(threaded=True)
        if consumer is None:
            sink.halt.wait(duration)
        else:
            deadline=time.monotonic()+duration
            while time.monotonic()<deadline and not sink.halt.is_set():
                if heartbeat is not None:
                    heartbeat()
                try:
                    row=runtime_events.get(timeout=min(.1,max(.001,deadline-time.monotonic())))
                except queue.Empty:
                    continue
                try:
                    consumer(row)
                except Exception:
                    sink.error='runtime_consumer_failed'
                    sink.halt.set()
    finally:
        state['closing'] = True
        def shutdown():
            try:
                feed.close(code=1000, reason='bounded collection complete')
            finally:
                # Wait for the peer's close frame; a timeout is not a clean shutdown.
                reactor.callLater(10, lambda: reactor.stop() if reactor.running else None)
        if reactor.running:
            reactor.callFromThread(shutdown)
            feed.websocket_thread.join(timeout=12)
        sink.done.set()
        sink.worker.join(timeout=30)
    result = dict(state, **sink.summary(), duration_seconds=duration,
        shutdown_handshake_confirmed=state['close_code'] == 1000,
        prices_changing_latency_certified=False, orders_sent=0,
        status=('captured' if state['close_code'] == 1000 else 'captured_shutdown_unconfirmed')
            if sink.counts['written' if persist else 'delivered'] and not sink.error and not state['errors'] else 'connectivity_only_or_failed')
    write_json(Path(root) / 'summary.json', result)
    return result
