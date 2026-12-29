"""All-day paper trading with live Rupeezy prices. Simulated money; never sends orders."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.canonical import QUARTERS, UNIVERSE
from nifty_strategy.etf_rotation import UNIVERSE as ETFS
from nifty_strategy.execution import ExecutionLedger
from nifty_strategy.fundamental_screen import load_quarters, price_scale_starts
from nifty_strategy.live_market_data import LIVE_CACHE_RESERVE_BYTES, LiveMarketCache, atomic_json
from nifty_strategy.live_signals import LiveSignalEngine, SessionCalendar
from nifty_strategy.paper_broker import QuotedPaperBroker
from nifty_strategy.paper_session import (CLOSE, OPEN, SETTLE, PaperMargins, PaperSession, ScannerProcess, SessionLog,
    SwingScanner, daily_report, read_log, record_daily_nav)
from nifty_strategy.rupeezy_events import ReadOnlyMarginEstimator
from nifty_strategy.rupeezy_marketdata import collect_live, ensure_space, month_windows, parse_history
from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly, load_settings
from nifty_strategy.runtime_supervisor import RuntimeLease
from nifty_strategy.strategy import TZ
from nifty_strategy.trading_runtime import TradingRuntime
from scripts.rupeezy_live import private_object
from scripts.rupeezy_live_data import prepare_calendar

RUNTIME = ROOT/'runtime/rupeezy'
CACHE, PAPER = RUNTIME/'paper-cache', RUNTIME/'paper-live'
SPECS = RUNTIME/'live/instruments.local.json'
JOURNAL, STATUS = PAPER/'forward.sqlite3', PAPER/'status.local.json'
BACKFILL = PAPER/'backfill.local.json'
CONFIG = ROOT/'config/rupeezy-production.json'
PAPER_UNIVERSE = ROOT/'config/paper-universe.csv'
LOGIN_ERRORS = {'auth_code_invalid_or_expired', 'broker_http_401', 'broker_http_403', 'session_file_invalid',
    'session_file_not_private', 'credentials_file_invalid', 'credentials_file_permissions_not_private'}
STOP_ERRORS = LOGIN_ERRORS | {'disk_reserve_reached', 'conservative_daily_request_budget_reached', 'session_rate_state_invalid'}
LOGIN_EXIT, RUNNING_EXIT = 3, 4
# ETF entries keep trying from 9:15 to the 15:30 close (docs/etf-momentum-algo-execution-spec.md).
ETF_ENTRY_MINUTES = 375
# The owner's choice since 29 December 2026. Set here because the paper account is tied to the config file's contents.
ETF_STOP_REVIEW = 'daily'
# https://www.nseindia.com/static/products-services/closing-auction-session
AUCTION_START, AUCTION_TIME = pd.Timestamp('2026-08-03', tz=TZ), pd.Timedelta(hours=15, minutes=15)


def now_ist():
    return pd.Timestamp.now(tz=TZ)


def paper_calendar():
    parts = [prepare_calendar(json.loads((ROOT/'config'/name).read_text())) for name in
        ('nse-ordinary-sessions-2025-2026.json', 'nse-ordinary-sessions-2027.provisional.json')]
    return SessionCalendar([d for p in parts for d in p['sessions']], source='; '.join(p['source'] for p in parts))


def production_config():
    config = json.loads(CONFIG.read_text())
    if config.get('mode') != 'paper' or config.get('live_enabled') is not False:
        raise ValueError('Paper configuration required')
    return config


def stock_list():
    """The archive's list, or the committed copy when the price archive is not on this computer."""
    return UNIVERSE if UNIVERSE.exists() else PAPER_UNIVERSE


def quarterly_results():
    """None skips the quarterly veto, as the configured policy does for any missing record."""
    return load_quarters(QUARTERS) if QUARTERS.exists() else None


def universe(config):
    stocks = pd.read_csv(stock_list()).symbol.astype(str).tolist()
    return stocks, [s for s in ETFS if s not in config['etf_excluded_symbols']]


def open_cache(calendar, stocks, etfs, root=CACHE, seed=RUNTIME/'market-cache'):
    """A separate cache: hard links to existing history, never edits to the live cache."""
    root, seed = Path(root), Path(seed)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = root/'catalog.local.json'
    source = path if path.exists() else seed/'catalog.local.json'
    items = json.loads(source.read_text()) if source.exists() else dict(stocks={}, etfs={})
    with tempfile.TemporaryDirectory() as scratch:
        binding = LiveMarketCache(scratch, calendar, stocks, etfs).binding
    # Changed calendars are safe here: every later merge revalidates its session dates.
    atomic_json(path, dict(binding=binding, stocks={}, etfs={}) if not path.exists() else dict(items, binding=binding))
    cache = LiveMarketCache(root, calendar, stocks, etfs)
    for category, names in cache.universe.items():
        (root/category).mkdir(exist_ok=True, mode=0o700)
        for symbol in names:
            item = items.get(category, {}).get(symbol)
            if not item:
                continue
            original = Path(item['path'])
            target = root/category/original.name
            if not target.exists() and original.is_file() and not original.is_symlink():
                try:
                    os.link(original, target)
                except OSError:
                    target.write_bytes(original.read_bytes())
                    target.chmod(0o600)
            if target.exists():
                cache.catalog[category][symbol] = dict(item, path=str(target.resolve()))
    atomic_json(path, cache.catalog)
    return cache


def connect():
    try:
        app, secret, _ = load_settings(RUNTIME/'login.local.json')
    except FileNotFoundError:
        raise BrokerCheckError('credentials_file_invalid') from None
    client = RupeezyReadOnly(secret)
    try:
        client.restore_session(RUNTIME/'session.local.json', app)
    except FileNotFoundError:
        client.close()
        raise BrokerCheckError('session_file_invalid') from None
    except BrokerCheckError:
        client.close()
        raise
    return client


def usable_candles(clean, bad, category):
    """Leave out three known provider faults; reject any other. Nothing is ever repaired.

    Older first-of-session candles can open outside their own high-low range. Rupeezy's
    running volume can also dip for a minute, giving a negative volume and then a false
    spike at least as large: both of those minutes are left out. Since NSE's closing
    auction began, volume can also be restated after 15:15: that day's candles from 15:15,
    when ordinary trading in auction stocks has ended, are left out.
    """
    if not len(bad):
        return clean, 0
    total = len(clean)+len(bad)
    when = pd.to_datetime(bad.timestamp, unit='s', utc=True).dt.tz_convert(TZ)
    restated = (bad.dq_reason.eq('invalid_volume;') & (bad.volume < 0) & when.ge(AUCTION_START)
        & when.sub(when.dt.normalize()).ge(AUCTION_TIME))
    if category == 'stocks' and restated.any() and len(clean):
        local = clean.timestamp.dt.tz_convert(TZ)
        days = when[restated].dt.normalize().unique()
        clean = clean.loc[~(local.dt.normalize().isin(days) & local.sub(local.dt.normalize()).ge(AUCTION_TIME))]
        bad = bad.loc[~restated]
    reasons = sorted({r for text in bad.dq_reason for r in text.split(';') if r})
    prices, dips = bad.loc[bad.dq_reason.eq('invalid_ohlc;')], bad.loc[bad.dq_reason.eq('invalid_volume;')]
    known = category == 'stocks' and len(prices)+len(dips) == len(bad)
    if known:
        # Limits are per month, so one long reply cannot hide a badly damaged month.
        month = lambda times: times.dt.tz_convert(TZ).dt.strftime('%Y-%m').value_counts()
        faults = [month(pd.to_datetime(rows.timestamp, unit='s', utc=True)) for rows in (prices, dips)]
        good = month(clean.timestamp) if len(clean) else {}
        known = ((faults[1] <= 3).all()
            and all(count <= max(5, (good.get(name, 0)+count)*.01) for name, count in faults[0].items()))
    spikes = []
    for row in dips.itertuples():
        # The minute straight after a dip can be missing; the spike is then in the next candle.
        at = pd.Timestamp(row.timestamp, unit='s', tz='UTC')
        after = clean.loc[clean.timestamp.gt(at) & clean.timestamp.le(at+pd.Timedelta(minutes=3))].head(1)
        known &= row.volume < 0 and row.volume % 1 == 0 and len(after) == 1 and after.volume.iloc[0]+row.volume >= 0
        spikes += after.index.tolist()
    if not known:
        raise ValueError('invalid_provider_candles: '+', '.join(reasons))
    clean = clean.drop(index=spikes)
    return clean, total-len(clean)


def year_windows(start, now):
    """Rupeezy returned complete 12-month minute replies in tests on 28 December 2026."""
    left = start.normalize()
    while left <= now:
        following = left+pd.DateOffset(months=12)
        yield int(left.timestamp()), min(int(following.timestamp())-1, int(now.floor('min').timestamp()))
        left = following


def replies(client, ticker, category, start, now):
    def ask(begin, end):
        return begin, end, client.request('GET', '/data/history', params=dict(ticker=ticker,
            resolution='1' if category == 'stocks' else '1D', **{'from': begin, 'to': end}))
    if category == 'etfs':
        yield ask(int(start.timestamp()), int(now.floor('min').timestamp()))
        return
    for begin, end in year_windows(start, now):
        if begin >= end:
            continue
        try:
            yield ask(begin, end)
        except BrokerCheckError as exc:
            if not str(exc).startswith('broker_http_5'):
                raise
            # A 40-month request once failed with a server error, while single months worked.
            days = [str(pd.Timestamp(v, unit='s', tz='UTC').tz_convert(TZ).date()) for v in (begin, end)]
            for first, last in month_windows(*days):
                if first < min(last, end):
                    yield ask(first, min(last, end))


def fetch(client, ticker, category, start, now, calendar):
    frames, excluded = [], 0
    for begin, end, body in replies(client, ticker, category, start, now):
        clean, bad, _ = parse_history(body, begin, end)
        clean, left_out = usable_candles(clean, bad, category)
        excluded += left_out
        if len(clean):
            frames.append(clean)
    if not frames:
        raise ValueError('no_provider_candles')
    frame = pd.concat(frames).drop_duplicates('timestamp').set_index('timestamp').sort_index()
    if category == 'etfs':
        frame.index = frame.index.tz_localize(None).normalize().rename('date')
        return frame.loc[frame.index.isin(calendar.sessions)]
    # The newest minutes can still be revised by the provider.
    frame = frame.loc[frame.index < now.floor('min')-pd.Timedelta(minutes=2)].between_time('09:15', '15:29')
    frame = frame.loc[frame.index.tz_localize(None).normalize().isin(calendar.sessions)]
    frame.attrs['excluded'] = excluded
    return frame


def update_symbol(client, cache, category, symbol, spec, *, now=None, rebuild_allowed=True):
    """Extend history; if the overlap was adjusted, rebuild that symbol from one source."""
    now = now or now_ist()
    prior = cache.catalog[category].get(symbol)

    def save(frame):
        item = cache.ingest(category, symbol, frame, available_at=now, source='rupeezy_history', now=now)
        return dict(item, excluded=frame.attrs.get('excluded', 0))

    if prior:
        start = pd.Timestamp(prior['last']).tz_localize(None).normalize().tz_localize(TZ)-pd.Timedelta(days=7)
        frame = fetch(client, spec['ticker'], category, start, now, cache.calendar)
        try:
            return save(frame)
        except ValueError as exc:
            if 'overlap' not in str(exc) or not rebuild_allowed:
                raise
    elif not rebuild_allowed:
        raise ValueError('history_missing')
    completed = cache.calendar.sessions[cache.calendar.sessions.tz_localize(TZ)+CLOSE <= now]
    start = completed[-300:][0].tz_localize(TZ)
    frame = fetch(client, spec['ticker'], category, start, now, cache.calendar)
    if prior:
        cache.catalog[category].pop(symbol)
        atomic_json(cache.root/'catalog.local.json', cache.catalog)
        Path(prior['path']).unlink(missing_ok=True)
    return save(frame)


def stale(cache, now):
    """Symbols without the last finished session, or saved before its prices were final."""
    days = cache.calendar.sessions
    last = days[days.tz_localize(TZ)+CLOSE+SETTLE <= now][-1]
    settled = last.tz_localize(TZ)+CLOSE+SETTLE
    output = []
    for category in ('etfs', 'stocks'):
        for symbol in cache.universe[category]:
            item = cache.catalog[category].get(symbol)
            if (not item or pd.Timestamp(item['last']).tz_localize(None).normalize() < last
                    or pd.Timestamp(item['available_at']) < settled):
                output.append((category, symbol))
    return output


def history(once):
    """Catch up finished sessions, then fill holes in today's candles while trading."""
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    config = production_config()
    calendar, (stocks, etfs) = paper_calendar(), universe(config)
    client = None
    try:
        with RuntimeLease(RUNTIME/'paper-history', 'live-paper'):
            cache = open_cache(calendar, stocks, etfs)
            specs, client = private_object(SPECS), connect()
            attempted, results = {}, {}

            def attempt(category, symbol, rebuild_allowed):
                attempted[category, symbol] = time.monotonic()
                try:
                    ensure_space(cache.root, LIVE_CACHE_RESERVE_BYTES)
                    if symbol not in specs:
                        raise ValueError('instrument_unavailable')
                    item = update_symbol(client, cache, category, symbol, specs[symbol], rebuild_allowed=rebuild_allowed)
                    results[category+':'+symbol] = ('updated' if not item['excluded'] else
                        f'updated; left out {item["excluded"]} invalid candles')
                except BrokerCheckError as exc:
                    if str(exc) in STOP_ERRORS:
                        raise
                    results[category+':'+symbol] = str(exc)
                except (ValueError, OSError, KeyError, TypeError) as exc:
                    results[category+':'+symbol] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__

            due = lambda key: time.monotonic()-attempted.get(key, -1e9) > 900
            while not stop.is_set():
                pending = [key for key in stale(cache, now_ist()) if due(key)]
                for number, key in enumerate(pending, 1):
                    if stop.is_set():
                        break
                    attempt(*key, True)
                    if number % 25 == 0 or number == len(pending):
                        print(f'History {number}/{len(pending)}', flush=True)
                        atomic_json(RUNTIME/'paper-history/status.local.json', dict(as_of=now_ist().isoformat(), results=results))
                if once:
                    left = stale(cache, now_ist())
                    print(f'History is current for {len(stocks)+len(etfs)-len(left)} of {len(stocks)+len(etfs)} symbols.')
                    for category, symbol in left[:20]:
                        print(f'  {symbol}: {results.get(category+":"+symbol, "not attempted")}')
                    return 0
                if calendar.is_open(now_ist()) and BACKFILL.exists():
                    request = private_object(BACKFILL)
                    if now_ist()-pd.Timestamp(request['as_of']) < pd.Timedelta(minutes=20):
                        for symbol in request['symbols'][:100]:
                            if stop.is_set():
                                break
                            if due(('stocks', symbol)):
                                attempt('stocks', symbol, False)
                stop.wait(5)
        return 0
    except BrokerCheckError as exc:
        print(f'History stopped: {exc}', flush=True)
        return LOGIN_EXIT if str(exc) in LOGIN_ERRORS else 2
    finally:
        if client:
            client.close()


def make_scanner(config, sessions, source, cache_root, stocks):
    engine = LiveSignalEngine(config, ROOT/config['signal_config'], SessionCalendar(sessions, source=source), quarterly_results(),
        price_scale_starts=price_scale_starts(ROOT/'config/price-scale-starts.json'))
    return SwingScanner(engine, cache_root, stocks)


def etf_loader(cache_root, etfs):
    def load(day):
        path = Path(cache_root)/'catalog.local.json'
        if not path.exists():
            return {}, {}
        catalog = json.loads(path.read_text())
        frames, availability = {}, {}
        for symbol in etfs:
            item = catalog['etfs'].get(symbol)
            if (item and pd.Timestamp(item['last']) == day
                    and pd.Timestamp(item['available_at']) >= day.tz_localize(TZ)+CLOSE+SETTLE):
                frames[symbol] = pd.read_csv(item['path'])
                availability[symbol] = item['available_at']
        return frames, availability
    return load


def load_bars(path):
    if not path.exists():
        return []
    output = []
    for line in path.read_text().splitlines():
        try:
            output.append(json.loads(line))
        except ValueError:
            continue
    return output


def session():
    config = production_config()
    calendar, (stocks, etfs) = paper_calendar(), universe(config)
    started = now_ist()
    day = str(started.date())
    finish = started.normalize()+CLOSE+pd.Timedelta(seconds=30)
    client = scanner = margins = ledger = log = bar_log = None
    stopping = []
    try:
        with RuntimeLease(RUNTIME, 'live-paper') as lease:
            specs, client = private_object(SPECS), connect()
            wanted = {s: specs[s] for s in [*stocks, *etfs] if s in specs}
            if not wanted:
                raise ValueError('No prepared instruments')
            instruments = pd.DataFrame(wanted.values()).drop_duplicates('ticker')
            names = dict(zip(instruments.ticker, instruments.symbol))
            PAPER.mkdir(parents=True, exist_ok=True, mode=0o700)
            bar_path = PAPER/'candles'/(day+'.jsonl')
            saved = load_bars(bar_path)
            bar_path.parent.mkdir(exist_ok=True, mode=0o700)
            bar_log = os.fdopen(os.open(bar_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600), 'a')
            log = SessionLog(PAPER/'logs'/(day+'.jsonl'))
            ledger = ExecutionLedger(JOURNAL, config)
            ledger.reconcile_paper()
            engine = LiveSignalEngine(config, ROOT/config['signal_config'], calendar, etf_stop_review=ETF_STOP_REVIEW)
            estimator = ReadOnlyMarginEstimator(client, wanted)
            margins = PaperMargins(lambda symbol, price: estimator(symbol, 'MTF', 10, price, None)['required_margin']/(10*price))
            runtime = TradingRuntime(ledger, engine, wanted, margins, allow_missing_price_bands=True,
                etf_entry_minutes=ETF_ENTRY_MINUTES, mark_age_seconds=60)
            broker = QuotedPaperBroker(runtime)
            for pick in runtime.reopen_etf_entries(started):
                log('entry_reopened', started, signal_id=pick['signal_id'], strategy='etf', symbol=pick['symbol'])
            scanner = ScannerProcess(make_scanner, (config, [str(d.date()) for d in calendar.sessions], calendar.source, CACHE,
                [s for s in stocks if s in wanted]))
            for updates in saved:
                scanner.bars(updates)
            paper = PaperSession(runtime, broker, scanner, margins, log, connected_at=now_ist(),
                load_etfs=etf_loader(CACHE, etfs), bar_log=bar_log, status_path=STATUS, backfill_path=BACKFILL)
            log('session_started', started, symbols=len(wanted), resumed_candle_batches=len(saved),
                quarterly_check=QUARTERS.exists())
            lease.update(status='observing')
            for name in (signal.SIGINT, signal.SIGTERM):
                signal.signal(name, lambda *_: stopping.append(True))
            feed = PAPER/'feed'
            feed.mkdir(exist_ok=True, mode=0o700)
            beat = 0.

            class Stopped(Exception):
                pass

            def heartbeat():
                nonlocal beat
                if stopping:
                    raise Stopped
                paper.on_clock(now_ist())
                if time.monotonic()-beat >= 5:
                    beat = time.monotonic()
                    lease.update(quote_events=paper.counts['used_quotes'], paper_entry_halt=ledger._account()['entry_halt'])

            try:
                result = collect_live(client, instruments, feed, max(1, (finish-now_ist()).total_seconds()), feed/'master.csv',
                    consumer=lambda row: paper.on_tick(names[row['ticker']], row), heartbeat=heartbeat,
                    reserve_bytes=LIVE_CACHE_RESERVE_BYTES, persist=False)
            except Stopped:
                paper.log_equity(now_ist())
                log('session_stopped', now_ist(), reason='stopped_by_user')
                return 0
            complete = now_ist() >= finish
            paper.log_equity(now_ist())
            log('session_ended', now_ist(), complete=complete, feed=result.get('failure_category') or result.get('error'))
            return 0 if complete else 2
    except BrokerCheckError as exc:
        print(f'Paper session stopped: {exc}', flush=True)
        return LOGIN_EXIT if str(exc) in LOGIN_ERRORS else 2
    finally:
        for item in (scanner, margins, ledger, log, bar_log, client):
            if item:
                item.close()


def redo_etf_review():
    """Withdraw the last review's unused ETF picks so the next session makes them again."""
    if not JOURNAL.exists():
        print('No paper trading journal yet.')
        return 2
    calendar, now = paper_calendar(), now_ist()
    with RuntimeLease(RUNTIME, 'live-paper'), closing(ExecutionLedger(JOURNAL, production_config())) as ledger:
        day = (ledger._get('paper_model', 'etf_review') or {}).get('day')
        if not day:
            print('There is no ETF review to redo.')
            return 2
        close = pd.Timestamp(day, tz=TZ)+CLOSE
        if now >= calendar.next_execution(close):
            print('That review has already reached its trading session, so it cannot be redone.')
            return 2
        picks = [(key, json.loads(payload), state) for key, payload, state in
            ledger.db.execute('SELECT id,payload,state FROM rt_signals')]
        picks = [p for p in picks if p[1]['strategy'] == 'etf' and pd.Timestamp(p[1]['available_at']) == close]
        if any(state != 'WAITING' for _, _, state in picks):
            raise ValueError('An ETF pick from that review has already been used')
        folder = PAPER/'backups'
        folder.mkdir(exist_ok=True, mode=0o700)
        copy = folder/f'forward-{now:%Y%m%d-%H%M%S}.sqlite3'
        with closing(sqlite3.connect(copy)) as target:
            ledger.db.backup(target)
        copy.chmod(0o600)
        with ledger.db:
            ledger.db.executemany('DELETE FROM rt_signals WHERE id=?', [(key,) for key, _, _ in picks])
            ledger.db.execute("DELETE FROM paper_model WHERE id='etf_review'")
        names = sorted(p['symbol'] for _, p, _ in picks)
        with closing(SessionLog(PAPER/'logs'/(str(now.date())+'.jsonl'))) as log:
            log('etf_review_reset', now, session=day, withdrawn=names)
    print(f'Withdrew {len(names)} waiting ETF picks from {day}: {", ".join(names) or "none"}.')
    print('The next session will pick again just before it opens.')
    print(f'Account backup: {copy}')
    return 0


def report(day):
    if not JOURNAL.exists():
        print('No paper trading journal yet.')
        return 2
    events = read_log(PAPER/'logs'/(day+'.jsonl'))
    if not events:
        print(f'No paper session was recorded on {day}.')
        return 2
    with closing(ExecutionLedger(JOURNAL, production_config())) as ledger:
        summary, text = daily_report(ledger, events, day)
        if any(e['event'] == 'session_ended' and e['complete'] for e in events):
            record_daily_nav(ledger, summary)
    folder = PAPER/'reports'
    atomic_json(folder/(day+'.json'), summary)
    path = folder/(day+'.md')
    path.write_text(text)
    path.chmod(0o600)
    print(text)
    print(f'Saved: {path}')
    return 0


def python(*arguments):
    return [sys.executable, str(ROOT/'scripts'/arguments[0]), *arguments[1:]]


def prepare_instruments():
    code = subprocess.run(python('rupeezy_prepare_instruments.py', '--stocks', str(stock_list())), cwd=ROOT, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL).returncode
    if code and not SPECS.exists():
        print('Could not download the instrument list, and there is no earlier copy to use.')
        return False
    if code:
        print('Using the earlier instrument list; today\'s download failed.')
    return True


def login_message():
    print('Rupeezy login is missing or has expired. Run scripts/rupeezy_connect.py, then start again.')


def prepare():
    if not prepare_instruments():
        return 2
    code = subprocess.run(python('rupeezy_paper.py', 'history', '--once'), cwd=ROOT).returncode
    if code == LOGIN_EXIT:
        login_message()
    return code


def run():
    try:
        lease = RuntimeLease(RUNTIME/'paper-run', 'live-paper').__enter__()
    except ValueError:
        print('Paper trading is already running on this computer.')
        return RUNNING_EXIT
    try:
        return trade_day()
    finally:
        lease.__exit__(None, None, None)


def trade_day():
    calendar, start = paper_calendar(), now_ist()
    day = start.normalize()
    if day.tz_localize(None) not in calendar.sessions:
        print(f'{start.date()} is not a trading day in the paper calendar.')
        return 0
    if start >= day+CLOSE:
        print('The market has closed for today.')
        return 0
    if not prepare_instruments():
        return 2
    if sys.platform == 'darwin':
        subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())])
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    launch = lambda *arguments: subprocess.Popen(python('rupeezy_paper.py', *arguments), cwd=ROOT, start_new_session=True)
    keeper = launch('history')
    worker, failures, code = None, 0, 0
    print('Paper trading only: simulated money, no broker orders. Press Ctrl+C to stop.', flush=True)
    try:
        while not stop.is_set() and now_ist() < day+CLOSE:
            if keeper.poll() == LOGIN_EXIT:
                login_message()
                code = LOGIN_EXIT
                break
            if keeper.poll() is not None:
                stop.wait(30)
                keeper = launch('history')
            if now_ist() < day+OPEN-pd.Timedelta(minutes=20):
                stop.wait(5)
                continue
            if worker is None:
                worker = launch('session')
            if worker.poll() is None:
                stop.wait(1)
                continue
            if worker.returncode == LOGIN_EXIT:
                login_message()
                code = LOGIN_EXIT
                break
            if worker.returncode == 0:
                break
            failures += 1
            print(f'Session interrupted; reconnecting (attempt {failures}).', flush=True)
            stop.wait(min(60, 5*failures))
            worker = None
        if worker and worker.poll() is None and not stop.is_set() and not code:
            worker.wait(timeout=120)
    finally:
        for process in (worker, keeper):
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
    if (PAPER/'logs'/(str(day.date())+'.jsonl')).exists():
        report(str(day.date()))
    if not stop.is_set() and not code:
        print("Saving today's official candles for tomorrow. This can take about 10 minutes.", flush=True)
        stop.wait(max(0, (day+CLOSE+pd.Timedelta(minutes=15)-now_ist()).total_seconds()))
        if not stop.is_set():
            subprocess.run(python('rupeezy_paper.py', 'history', '--once'), cwd=ROOT)
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('prepare', help='Download missing price history; run once before the first session')
    commands.add_parser('run', help='Paper trade until the market closes, then write a report')
    commands.add_parser('status', help='Show the running session')
    item = commands.add_parser('report', help='Rebuild a daily report')
    item.add_argument('--date', default=str(now_ist().date()))
    item = commands.add_parser('history', help='Used by run and prepare')
    item.add_argument('--once', action='store_true')
    commands.add_parser('redo-etf-review', help='Withdraw unused ETF picks so the next session picks again')
    commands.add_parser('session', help='Used by run')
    args = parser.parse_args()
    if args.command == 'status':
        print(json.dumps(private_object(STATUS), indent=2) if STATUS.exists() else 'Paper trading has not started yet.')
        return 0
    if args.command == 'report':
        return report(args.date)
    if args.command == 'history':
        return history(args.once)
    return {'prepare': prepare, 'run': run, 'session': session, 'redo-etf-review': redo_etf_review}[args.command]()


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (BrokerCheckError, RuntimeError, ValueError, OSError, KeyError, TypeError) as error:
        # Private paths and broker text stay out of the terminal.
        detail = str(error) if isinstance(error, (BrokerCheckError, ValueError)) else type(error).__name__
        print(f'Paper trading stopped: {detail}. No broker orders were sent.')
        sys.exit(2)
