from concurrent.futures import Future
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd
import pytest

from nifty_strategy.execution import ExecutionLedger
from nifty_strategy.live_market_data import LiveMarketCache
from nifty_strategy.live_signals import LiveSignalEngine, SessionCalendar, decision
from nifty_strategy.paper_broker import QuotedPaperBroker
from nifty_strategy.paper_session import (MinuteBars, PaperMargins, PaperSession, ScannerProcess, SessionLog, SwingScanner,
    bars_frame, daily_report, read_log, record_daily_nav)
from nifty_strategy.rupeezy_readonly import BrokerCheckError
from nifty_strategy.trading_runtime import TradingRuntime
import nifty_strategy.paper_session as module
import scripts.rupeezy_paper as runner

ROOT = Path(__file__).resolve().parents[1]
DAY = pd.Timestamp('2026-10-08', tz='Asia/Kolkata')
CONFIG = json.loads((ROOT/'config/rupeezy-production.json').read_text())
CALENDAR = SessionCalendar([str(d.date()) for d in pd.bdate_range('2026-05-01', '2026-10-30')], source='synthetic')
SPEC = dict(verified=True, exchange='NSE_EQ', series='EQ', instrument_name='EQUITIES', isin='TESTISIN', token=1,
    tick_inr=.05, lot_size=1, fee_reserve_inr=500, price_band_scale=.01, ticker='NSE:TEST')


def at(text):
    return pd.Timestamp(f'2026-10-08 {text}', tz='Asia/Kolkata')


def tick(when, price=100., volume=1_000_000, depth=20_000, **extra):
    return dict(last_trade_price=price, volume=volume, last_trade_time=int(when.timestamp()),
        last_update_time=int(when.timestamp()), received_unix_ns=when.value, dpr_low=0, dpr_high=0,
        depth_json=json.dumps(dict(buy=[dict(price=price-.05, quantity=depth)], sell=[dict(price=price, quantity=depth)])), **extra)


class FakeScanner:
    def __init__(self):
        self.updates, self.scans, self.outbox = [], [], [('ready', dict(issues={}))]
    def bars(self, updates): self.updates.append(updates)
    def scan(self, asof, positions): self.scans.append(asof)
    def poll(self):
        output, self.outbox = self.outbox, []
        return output


class Now:
    def submit(self, function, *arguments):
        job = Future()
        try: job.set_result(function(*arguments))
        except Exception as exc: job.set_exception(exc)
        return job
    def shutdown(self, **_): pass


@pytest.fixture
def clock(monkeypatch):
    holder = dict(now=at('09:00:00'))
    class Clock(pd.Timestamp):
        @classmethod
        def now(cls, tz=None): return holder['now']
    monkeypatch.setattr(module.pd, 'Timestamp', Clock)
    return holder


def build(tmp_path, *, started='09:00:00', estimate=lambda symbol, price: .25, etfs=lambda day: ({}, {}), symbols=('TEST',)):
    ledger = ExecutionLedger(tmp_path/'paper.sqlite3', CONFIG)
    ledger.reconcile_paper()
    engine = LiveSignalEngine(CONFIG, ROOT/CONFIG['signal_config'], CALENDAR)
    margins = PaperMargins(estimate, executor=Now())
    rt = TradingRuntime(ledger, engine, {s: SPEC for s in symbols}, margins, allow_missing_price_bands=True)
    log = SessionLog(tmp_path/'log.jsonl')
    scanner = FakeScanner()
    paper = PaperSession(rt, QuotedPaperBroker(rt), scanner, margins, log, connected_at=at(started), load_etfs=etfs)
    return paper, scanner


def send(paper, clock, when, **changes):
    clock['now'] = when
    paper.on_tick('TEST', tick(when, **changes))
    paper.on_clock(when)


def buy(when):
    return decision('swing', 'TEST', 'BUY', 'test', when, CALENDAR, signal_close=100., median_volume=100000., support=None)


def result(signals, asof):
    return ('scan', dict(asof=asof.isoformat(), checked=1, seconds=1., candidates=[], skipped={}, errors={}, signals=signals))


def events(tmp_path, name):
    return [e for e in read_log(tmp_path/'log.jsonl') if e['event'] == name]


def test_minutes_use_cumulative_volume_and_publish_only_after_the_minute():
    bars = MinuteBars(CALENDAR, connected_at=at('09:00:00'))
    for when, price, volume in [('09:15:01', 100, 50), ('09:15:30', 103, 80), ('09:15:59', 101, 90), ('09:16:02', 102, 95)]:
        bars.tick('TEST', tick(at(when), price, volume))
    assert bars.flush(at('09:16:01')) == {}
    minute = int(at('09:15:00').timestamp())
    assert bars.flush(at('09:16:02')) == {'TEST': [(minute, 100., 103., 100., 101., 90.)]}
    bars.tick('TEST', tick(at('09:15:58'), 999, 96))
    assert bars.counts['late'] == 1
    assert bars.flush(at('09:17:02'))['TEST'][0][1:] == (102., 102., 102., 102., 5.)


def test_a_late_connection_omits_the_partly_seen_minute():
    bars = MinuteBars(CALENDAR, connected_at=at('10:00:20'))
    bars.tick('TEST', tick(at('10:00:25'), 100, 5000))
    bars.tick('TEST', tick(at('10:00:40'), 101, 5100))
    bars.tick('TEST', tick(at('10:01:05'), 102, 5250))
    assert bars.flush(at('10:01:02')) == {}
    assert bars.flush(at('10:02:02'))['TEST'][0][-1] == 150


def test_live_signal_buys_then_target_exit_without_broker_price_bands(tmp_path, clock):
    paper, scanner = build(tmp_path, started='10:10:00')
    send(paper, clock, at('10:14:58'))
    paper.on_clock(at('10:15:01'))
    assert scanner.scans == []
    send(paper, clock, at('10:15:02'))
    assert scanner.scans == [at('10:15:02')]
    scanner.outbox.append(result([buy(at('10:15:00'))], at('10:15:02')))
    send(paper, clock, at('10:15:04'))
    for second in (5, 6, 7):
        send(paper, clock, at(f'10:15:0{second}'))
    position = paper.ledger.positions()[0]
    assert position['quantity'] > 0 and position['protection_state'] == 'ACKNOWLEDGED'
    for second in range(0, 30, 2):
        send(paper, clock, at(f'11:00:{second:02d}'), price=106.5, volume=5_000_000+second)
    assert paper.ledger.positions() == []
    snapshot = paper.ledger.snapshot()
    assert snapshot['live_orders_sent'] == 0 and snapshot['nav'] > 100000
    assert snapshot['reconciliation_error'] == pytest.approx(0, abs=1e-7)
    assert {f['side'] for f in events(tmp_path, 'fill')} == {'BUY', 'SELL'}


def test_unavailable_margin_misses_the_entry_and_records_why(tmp_path, clock):
    def unavailable(symbol, price): raise BrokerCheckError('broker_rejected_request')
    paper, scanner = build(tmp_path, estimate=unavailable)
    scanner.outbox.append(result([buy(at('10:15:00'))], at('10:15:02')))
    for second in range(2, 34):
        send(paper, clock, at('10:15:00')+pd.Timedelta(seconds=second))
    assert paper.ledger.orders() == []
    missed = events(tmp_path, 'missed_entry')
    assert len(missed) == 1 and missed[0]['reason'] == 'Broker margin unavailable'


def test_partial_time_exit_continues_until_the_position_is_closed(tmp_path, clock):
    paper, scanner = build(tmp_path)
    scanner.outbox.append(result([buy(at('10:15:00'))], at('10:15:02')))
    for second in range(2, 9):
        send(paper, clock, at(f'10:15:0{second}'))
    held = paper.ledger.positions()[0]['quantity']
    later = pd.Timestamp('2026-10-22 09:15:00', tz='Asia/Kolkata')
    for second in range(0, 120):
        send(paper, clock, later+pd.Timedelta(seconds=second), volume=10_000_000+second, depth=max(20, held*10//4))
        if not paper.ledger.positions():
            break
    assert paper.ledger.positions() == []
    exits = [o for o in paper.ledger.orders() if o['side'] == 'SELL']
    assert len(exits) >= 4 and {o['reason'] for o in exits} == {'max_holding'}
    assert sum(o['filled'] for o in exits) == held


def test_restart_keeps_positions_and_does_not_repeat_an_old_scan(tmp_path, clock):
    paper, scanner = build(tmp_path)
    scanner.outbox.append(result([buy(at('10:15:00'))], at('10:15:02')))
    for second in range(2, 9):
        send(paper, clock, at(f'10:15:0{second}'))
    held = paper.ledger.positions()
    paper.ledger.close()
    paper, scanner = build(tmp_path, started='10:20:00')
    send(paper, clock, at('10:20:01'))
    assert paper.ledger.positions()[0]['quantity'] == held[0]['quantity'] and scanner.scans == []
    send(paper, clock, at('10:30:02'))
    assert len(scanner.scans) == 1


def test_opening_scan_runs_at_once_and_not_before_the_market_opens(tmp_path, clock):
    paper, scanner = build(tmp_path)
    paper.on_clock(at('09:14:59'))
    assert scanner.scans == []
    paper.on_clock(at('09:15:00'))
    assert scanner.scans == [at('09:15:00')]


def test_etf_review_waits_for_every_fund_and_runs_once(tmp_path, clock):
    names = LiveSignalEngine(CONFIG, ROOT/CONFIG['signal_config'], CALENDAR).etf_universe
    days = pd.bdate_range(end='2026-10-07', periods=300)
    frames = {}
    for n, name in enumerate(names):
        close = 100*np.exp(np.arange(300)*(.0002+n*.00001))
        frames[name] = pd.DataFrame(dict(date=days, open=close, high=close*1.001, low=close*.999, close=close, volume=1e7))
    ready = {}
    calls = []
    def load(day):
        calls.append(day)
        return ready, {s: '2026-10-08T08:30:00+05:30' for s in ready}
    paper, _ = build(tmp_path, etfs=load)
    paper.engine.calendar.sessions = pd.DatetimeIndex(days.union(CALENDAR.sessions))
    paper.on_clock(at('09:00:00'))
    assert events(tmp_path, 'etf_review') == []
    ready.update(frames)
    paper.on_clock(at('09:00:15'))
    paper.on_clock(at('09:00:30'))
    assert len(events(tmp_path, 'etf_review')) == 1 and len(calls) == 2


def test_partial_etf_review_waits_for_the_next_open(tmp_path, clock):
    names = LiveSignalEngine(CONFIG, ROOT/CONFIG['signal_config'], CALENDAR).etf_universe
    days = pd.bdate_range(end='2026-10-08', periods=300)
    close = 100*np.exp(np.arange(300)*.0003)
    frame = pd.DataFrame(dict(date=days, open=close, high=close*1.001, low=close*.999, close=close, volume=1e7))
    ready = {name: frame for name in names[:-2]}
    paper, _ = build(tmp_path, etfs=lambda day: (ready, {s: '2026-10-08T15:45:00+05:30' for s in ready}))
    paper.engine.calendar.sessions = pd.DatetimeIndex(days.union(CALENDAR.sessions))
    paper.ledger._put('paper_model', 'etf_review', dict(day='2026-10-07'))
    paper.ledger.db.commit()
    for when in ('2026-10-08 15:46:00', '2026-10-09 09:13:30'):
        paper._review_etfs(pd.Timestamp(when, tz='Asia/Kolkata'))
    assert events(tmp_path, 'etf_review') == []
    paper._review_etfs(pd.Timestamp('2026-10-09 09:14:00', tz='Asia/Kolkata'))
    assert [e['usable'] for e in events(tmp_path, 'etf_review')] == [len(names)-2]


def test_prices_saved_before_the_close_settles_are_fetched_again(tmp_path):
    full = history(30)
    cache = runner.open_cache(CALENDAR, ['TEST'], ['FUND'], tmp_path/'paper', tmp_path/'none')
    day = CALENDAR.sessions[CALENDAR.sessions < DAY.tz_localize(None)][-1]
    noon, evening = day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=12), day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15, minutes=45)
    client = HistoryClient(full)
    runner.update_symbol(client, cache, 'stocks', 'TEST', dict(ticker='NSE:TEST'), now=noon)
    assert ('stocks', 'TEST') in runner.stale(cache, evening)
    scanner = make_test_scanner(cache.root, ['TEST'])
    scanner.reload(at('09:00:00'))
    assert scanner.issues == dict(TEST='recent_sessions_missing')  # Only 30 sessions exist here.
    runner.update_symbol(client, cache, 'stocks', 'TEST', dict(ticker='NSE:TEST'), now=evening)
    assert ('stocks', 'TEST') not in runner.stale(cache, evening)
    assert pd.read_parquet(cache.catalog['stocks']['TEST']['path']).index[-1] == full.index[-1]
    daily = pd.DataFrame(dict(open=1., high=1., low=1., close=1., volume=1.), index=pd.DatetimeIndex([day], name='date'))
    for minutes, expected in ((1, set()), (15, {'FUND'})):
        now = day.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=15, minutes=30+minutes)
        cache.catalog['etfs'].clear()
        runner.atomic_json(cache.root/'catalog.local.json', cache.catalog)
        cache.ingest('etfs', 'FUND', daily, available_at=now, source='rupeezy_history', now=now)
        assert set(runner.etf_loader(cache.root, ['FUND'])(day)[0]) == expected


def test_scanner_skips_a_stock_saved_before_the_last_close(tmp_path):
    save(tmp_path, 'TEST', history())
    scanner = make_test_scanner(tmp_path, ['TEST'])
    for saved, issues in (('2026-10-07T13:00:00+05:30', dict(TEST='previous_session_incomplete')), ('2026-10-07T15:45:00+05:30', {})):
        (tmp_path/'catalog.local.json').write_text(json.dumps(dict(stocks=dict(TEST=dict(available_at=saved)))))
        scanner.reload(at('09:00:00'))
        assert scanner.issues == issues


def test_redo_etf_review_withdraws_only_unused_picks(tmp_path, monkeypatch, capsys):
    paper, _ = build(tmp_path)
    ledger, now = paper.ledger, at('16:10:00')
    monkeypatch.setattr(runner, 'RUNTIME', tmp_path/'runtime')
    monkeypatch.setattr(runner, 'PAPER', tmp_path)
    monkeypatch.setattr(runner, 'JOURNAL', tmp_path/'paper.sqlite3')
    monkeypatch.setattr(runner, 'paper_calendar', lambda: CALENDAR)
    monkeypatch.setattr(runner, 'now_ist', lambda: now)
    pick = decision('etf', 'BANKBEES', 'BUY', 'weekly_rotation', at('15:30:00'), CALENDAR)
    other = decision('swing', 'TEST', 'BUY', 'x', at('15:30:00'), CALENDAR)
    for signal in (pick, other):
        paper.runtime.queue(signal)
    ledger._put('paper_model', 'etf_review', dict(day='2026-10-08'))
    ledger.db.commit()
    assert runner.redo_etf_review() == 0 and 'BANKBEES' in capsys.readouterr().out
    assert [s['symbol'] for s in paper.runtime.pending_signals()] == ['TEST']
    assert ledger._get('paper_model', 'etf_review') is None and len(list((tmp_path/'backups').glob('*.sqlite3'))) == 1
    paper.runtime.queue(dict(pick, score=2.))  # The same fund can be picked again with new details.
    ledger._put('paper_model', 'etf_review', dict(day='2026-10-08'))
    ledger.db.commit()
    paper.runtime._state(pick['signal_id'], 'RESERVED_PAPER_INTENT')
    with pytest.raises(ValueError, match='already been used'):
        runner.redo_etf_review()
    now = pd.Timestamp('2026-10-09 09:15:00', tz='Asia/Kolkata')
    assert runner.redo_etf_review() == 2


def history(sessions=85, volume=400_000, seed=4):
    days = CALENDAR.sessions[CALENDAR.sessions < DAY.tz_localize(None)][-sessions:]
    index = pd.DatetimeIndex([t for d in days for t in pd.date_range(d.tz_localize('Asia/Kolkata')+pd.Timedelta(hours=9, minutes=15), periods=375, freq='min')], name='timestamp')
    rng = np.random.default_rng(seed)
    close = 1000*np.exp(np.cumsum(.00003*np.sin(np.arange(len(index))/210)+rng.normal(0, .0005, len(index))))
    opening = np.r_[close[0], close[:-1]]
    return pd.DataFrame(dict(open=opening, high=np.maximum(opening, close)+.05, low=np.minimum(opening, close)-.05,
        close=close, volume=float(volume)), index=index)


def save(root, symbol, frame):
    (root/'stocks').mkdir(parents=True, exist_ok=True)
    frame.to_parquet(root/'stocks'/(symbol+'.parquet'))


def make_test_scanner(root, stocks):
    return SwingScanner(LiveSignalEngine(CONFIG, ROOT/CONFIG['signal_config'], CALENDAR), root, stocks)


@pytest.mark.parametrize('seed', [3, 7, 18, 26])
def test_scanner_matches_the_strategy_engine_on_streamed_candles(tmp_path, seed):
    """The turnover shortcut and streamed candles must not change any decision."""
    engine = LiveSignalEngine(CONFIG, ROOT/CONFIG['signal_config'], CALENDAR)
    full = history(86, seed=seed)
    today = full.index[-1].normalize()
    full['volume'] = np.where(np.arange(len(full))//375 % 2, 2e6, 1000.) if seed % 2 else 2e6
    save(tmp_path, 'AAA', full.loc[full.index < today])
    scanner = make_test_scanner(tmp_path, ['AAA'])
    live = full.loc[full.index >= today]
    scanner.bars({'AAA': [(int(t.timestamp()), *map(float, row)) for t, row in zip(live.index, live.to_numpy())]})
    found = 0
    for k in range(1, 25):
        when = today+pd.Timedelta(hours=9, minutes=15+15*k, seconds=2)
        expected = engine.swing('AAA', full, when)
        actual = scanner.scan(when, [])
        assert actual['errors'] == {} and actual['skipped'] == {}
        assert actual['signals'] == ([expected] if expected else [])
        found += bool(expected)
    assert found or seed == 3


def test_scanner_reports_missing_history_and_holes(tmp_path):
    good = history()
    save(tmp_path, 'GOOD', good)
    save(tmp_path, 'OLD', good.loc[good.index < DAY-pd.Timedelta(days=3)])
    scanner = make_test_scanner(tmp_path, ['GOOD', 'OLD', 'NONE'])
    report = scanner.scan(at('09:30:02'), [])
    assert report['skipped'] == dict(OLD='previous_session_missing', NONE='history_missing') and report['checked'] == 1
    minutes = [int(at('09:15:00').timestamp())+60*k for k in range(15)]
    scanner.bars({'GOOD': [(m, 1., 1., 1., 1., 1.) for m in minutes if m != minutes[4]]})
    assert 'GOOD' in scanner.incomplete(at('09:30:02'))
    scanner.bars({'GOOD': [(minutes[4], 1., 1., 1., 1., 1.)]})
    assert 'GOOD' not in scanner.incomplete(at('09:30:02'))


def test_scanner_runs_in_its_own_process(tmp_path):
    save(tmp_path, 'GOOD', history())
    scanner = ScannerProcess(make_test_scanner, (tmp_path, ['GOOD']))
    try:
        scanner.scan(at('09:30:02'), [])
        kinds, deadline = {}, time.monotonic()+30
        while 'incomplete' not in kinds and time.monotonic() < deadline:
            kinds.update(scanner.poll())
            time.sleep(.05)
        assert kinds['scan']['checked'] == 1 and kinds['incomplete'] == ['GOOD']
    finally:
        scanner.close()


def test_daily_report_compares_with_the_previous_session(tmp_path, clock):
    paper, scanner = build(tmp_path)
    record_daily_nav(paper.ledger, dict(day='2026-10-07', nav=99000.))
    scanner.outbox.append(result([buy(at('10:15:00'))], at('10:15:02')))
    for second in range(2, 9):
        send(paper, clock, at(f'10:15:0{second}'))
    paper.on_clock(at('10:17:00'))
    summary, text = daily_report(paper.ledger, read_log(tmp_path/'log.jsonl'), '2026-10-08')
    assert summary['day_profit'] == pytest.approx(summary['nav']-99000)
    assert summary['broker_orders_sent'] == 0 and '| BUY | TEST |' in text and 'Simulated money only' in text


class HistoryClient:
    def __init__(self, frame): self.frame, self.calls = frame, 0
    def request(self, method, path, params):
        assert (method, path) == ('GET', '/data/history')
        self.calls += 1
        seconds = self.frame.index.as_unit('s').asi8
        part = self.frame.loc[(seconds >= params['from']) & (seconds <= params['to'])]
        return dict(s='ok', t=part.index.as_unit('s').asi8.tolist(), **{k[0]: part[k].tolist() for k in part}) if len(part) else dict(s='no_data')


def test_history_extends_and_rebuilds_after_a_price_adjustment(tmp_path):
    full = history(30)
    cut = full.index[-1].normalize()-pd.Timedelta(days=2)
    cache = runner.open_cache(CALENDAR, ['TEST'], ['FUND'], tmp_path/'paper', tmp_path/'none')
    now = at('08:00:00')
    cache.ingest('stocks', 'TEST', full.loc[full.index < cut], available_at=now, source='canonical_seed', now=now)
    assert ('stocks', 'TEST') in runner.stale(cache, now)
    runner.update_symbol(HistoryClient(full), cache, 'stocks', 'TEST', dict(ticker='NSE:TEST'), now=now)
    assert ('stocks', 'TEST') not in runner.stale(cache, now)
    halved = full.copy()
    halved[['open', 'high', 'low', 'close']] /= 2
    with pytest.raises(ValueError, match='overlap'):
        runner.update_symbol(HistoryClient(halved), cache, 'stocks', 'TEST', dict(ticker='NSE:TEST'), now=now, rebuild_allowed=False)
    runner.update_symbol(HistoryClient(halved), cache, 'stocks', 'TEST', dict(ticker='NSE:TEST'), now=now)
    saved = pd.read_parquet(cache.catalog['stocks']['TEST']['path'])
    assert saved.close.iloc[-1] == pytest.approx(halved.close.iloc[-1]) and saved.close.iloc[0] == pytest.approx(halved.close.iloc[0])


def test_history_leaves_out_contradictory_opening_candles_only(tmp_path):
    full = history(30)
    cache = runner.open_cache(CALENDAR, ['TEST'], ['FUND'], tmp_path/'paper', tmp_path/'none')
    opening = full.index[full.index.strftime('%H:%M') == '09:15'][:3]
    damaged = full.copy()
    damaged.loc[opening, 'open'] = damaged.loc[opening, 'high']+1
    item = runner.update_symbol(HistoryClient(damaged), cache, 'stocks', 'TEST', dict(ticker='NSE:TEST'), now=at('08:00:00'))
    saved = pd.read_parquet(item['path'])
    assert item['excluded'] == 3 and not saved.index.isin(opening).any()
    kept = full.loc[saved.index]
    assert np.allclose(saved.close, kept.close) and np.allclose(saved.open, kept.open)
    negative, many = damaged.copy(), full.copy()
    negative.loc[opening, 'volume'] = -1
    many['open'] = many.high+1
    for frame, reason in ((negative, 'invalid_volume'), (many, 'invalid_ohlc')):
        with pytest.raises(ValueError, match=reason):
            runner.fetch(HistoryClient(frame), 'NSE:TEST', 'stocks', full.index[0], at('08:00:00'), CALENDAR)


def test_history_leaves_out_a_volume_dip_and_its_spike(tmp_path):
    full = history(30)
    when = full.index[full.index.strftime('%H:%M') == '11:05'][-1]
    after = when+pd.Timedelta(minutes=1)
    dip = full.copy()
    dip.loc[when, 'volume'], dip.loc[after, 'volume'] = -16325, 16418
    fetched = runner.fetch(HistoryClient(dip), 'NSE:TEST', 'stocks', full.index[0], at('08:00:00'), CALENDAR)
    whole = runner.fetch(HistoryClient(full), 'NSE:TEST', 'stocks', full.index[0], at('08:00:00'), CALENDAR)
    assert fetched.attrs['excluded'] == 2 and set(whole.index)-set(fetched.index) == {when, after}
    dip.loc[after, 'volume'] = 100  # No matching recovery, so this is a different fault.
    with pytest.raises(ValueError, match='invalid_volume'):
        runner.fetch(HistoryClient(dip), 'NSE:TEST', 'stocks', full.index[0], at('08:00:00'), CALENDAR)


def test_history_asks_for_a_year_at_once_and_falls_back_to_months():
    full, now = history(100), at('08:00:00')
    class NoLongRequests(HistoryClient):
        def request(self, method, path, params):
            if params['to']-params['from'] > 32*86400:
                self.calls += 1
                raise BrokerCheckError('broker_http_500')
            return super().request(method, path, params)
    whole, months = HistoryClient(full), NoLongRequests(full)
    first = runner.fetch(whole, 'NSE:TEST', 'stocks', full.index[0], now, CALENDAR)
    second = runner.fetch(months, 'NSE:TEST', 'stocks', full.index[0], now, CALENDAR)
    assert whole.calls == 1 and months.calls > 4
    pd.testing.assert_frame_equal(first, second)
    windows = list(runner.year_windows(now-pd.DateOffset(months=15), now))
    assert len(windows) == 2 and windows[0][1]+1 == windows[1][0] and windows[1][1] == int(now.timestamp())
    class Expired(HistoryClient):
        def request(self, *_, **__): raise BrokerCheckError('broker_http_401')
    with pytest.raises(BrokerCheckError, match='401'):
        runner.fetch(Expired(full), 'NSE:TEST', 'stocks', full.index[0], now, CALENDAR)


def test_one_badly_damaged_month_is_rejected_within_a_long_reply():
    full = history(100)
    month = full.index[full.index.strftime('%Y-%m') == full.index[-1].strftime('%Y-%m')]
    damaged = full.copy()
    hit = month[:max(6, int(len(month)*.02))]
    damaged.loc[hit, 'open'] = damaged.loc[hit, 'high']+1
    assert len(hit) < len(full)*.01
    with pytest.raises(ValueError, match='invalid_ohlc'):
        runner.fetch(HistoryClient(damaged), 'NSE:TEST', 'stocks', full.index[0], at('08:00:00'), CALENDAR)


def test_history_handles_closing_auction_volume_and_a_missing_minute_after_a_dip():
    full = history(30)
    clock_time, now = full.index.strftime('%H:%M'), at('08:00:00')
    fetched = lambda frame: runner.fetch(HistoryClient(frame), 'NSE:TEST', 'stocks', full.index[0], now, CALENDAR)
    whole, day = fetched(full), full.index[-1].normalize()
    auction = full.copy()
    closing = full.index[(clock_time >= '15:15') & (full.index.normalize() == day)]
    auction.loc[closing[5:10], 'volume'] = -94_203_464  # More dips than the ordinary monthly limit.
    result = fetched(auction)
    assert set(whole.index)-set(result.index) == set(closing) and result.attrs['excluded'] == len(closing)
    minute = pd.Timedelta(minutes=1)
    dip = full.index[clock_time == '10:24'][-1]
    gap = full.drop(index=dip+minute)
    gap.loc[dip, 'volume'], gap.loc[dip+2*minute, 'volume'] = -16298, 16487
    assert set(whole.index)-set(fetched(gap).index) == {dip, dip+minute, dip+2*minute}
    far = gap.drop(index=[dip+2*minute, dip+3*minute])
    with pytest.raises(ValueError, match='invalid_volume'):
        fetched(far)


def test_paper_cache_never_changes_the_live_cache(tmp_path):
    full, now = history(30), at('08:00:00')
    live = LiveMarketCache(tmp_path/'live', CALENDAR, ['TEST'], ['FUND'], reserve_bytes=0)
    live.ingest('stocks', 'TEST', full.iloc[:-375], available_at=now, source='canonical_seed', now=now)
    original = Path(live.catalog['stocks']['TEST']['path'])
    before = original.read_bytes(), (tmp_path/'live/catalog.local.json').read_bytes()
    longer = SessionCalendar([str(d.date()) for d in pd.bdate_range('2026-05-01', '2027-10-30')], source='longer')
    paper = runner.open_cache(longer, ['TEST'], ['FUND'], tmp_path/'paper', tmp_path/'live')
    runner.update_symbol(HistoryClient(full), paper, 'stocks', 'TEST', dict(ticker='NSE:TEST'), now=now)
    assert len(pd.read_parquet(paper.catalog['stocks']['TEST']['path'])) == len(full)
    assert (original.read_bytes(), (tmp_path/'live/catalog.local.json').read_bytes()) == before
    assert runner.open_cache(CALENDAR, ['TEST'], ['FUND'], tmp_path/'paper', tmp_path/'live').catalog['stocks']


def test_calendar_continues_into_2027_and_no_order_transport_is_imported():
    calendar = runner.paper_calendar()
    assert calendar.is_open(pd.Timestamp('2027-01-04 10:00', tz='Asia/Kolkata'))
    assert not calendar.is_open(pd.Timestamp('2027-01-26 10:00', tz='Asia/Kolkata'))
    for path in ('scripts/rupeezy_paper.py', 'nifty_strategy/paper_session.py'):
        text = (ROOT/path).read_text()
        assert 'MutationTransport' not in text and '/trading/orders' not in text


def test_runs_without_the_price_archive_files(tmp_path, monkeypatch):
    from scripts import rupeezy_paper
    monkeypatch.setattr(rupeezy_paper, 'UNIVERSE', tmp_path/'universe.csv')
    monkeypatch.setattr(rupeezy_paper, 'QUARTERS', tmp_path/'quarters.csv')
    stocks, etfs = rupeezy_paper.universe(rupeezy_paper.production_config())
    listed = pd.read_csv(rupeezy_paper.stock_list())
    assert len(stocks) == 500 and len(etfs) == 43 and 'DUMMYHEG' not in stocks
    assert listed.symbol.is_unique and listed['isin'].str.fullmatch('INE[A-Z0-9]{9}').all()
    assert rupeezy_paper.quarterly_results() is None


def test_daily_report_says_when_the_quarterly_check_is_off(tmp_path):
    paper, _ = build(tmp_path)
    line = 'Quarterly results check: off'
    started = dict(event='session_started', at='2026-10-08T09:00:00+05:30')
    assert line in daily_report(paper.ledger, [dict(started, quarterly_check=False)], '2026-10-08')[1]
    assert line not in daily_report(paper.ledger, [dict(started, quarterly_check=True)], '2026-10-08')[1]


def etf_pick(rank=1, symbol='TEST', close=100.):
    return decision('etf', symbol, 'BUY', 'weekly_rotation', pd.Timestamp('2026-10-07 15:30', tz='Asia/Kolkata'), CALENDAR,
        rank=rank, signal_close=close, median_volume=1e6, support=None)


def etf_session(tmp_path, symbols=('TEST',)):
    paper, _ = build(tmp_path, symbols=symbols)
    paper.runtime.etf_entry_window, paper.runtime.mark_age_seconds = pd.Timedelta(minutes=375), 60
    paper.ledger._put('paper_model', 'etf_review', dict(day='2026-10-07'))
    paper.broker = QuotedPaperBroker(paper.runtime)
    return paper


def test_etf_entry_fills_in_parts_up_to_its_full_target(tmp_path, clock):
    paper = etf_session(tmp_path)
    paper.queue(etf_pick(), at('09:10:00'))
    for second in range(0, 50):
        send(paper, clock, at('09:15:01')+pd.Timedelta(seconds=2*second), volume=50_000+2_000*second, depth=500)
    order = [o for o in paper.ledger.orders()][0]
    position = paper.ledger.positions()[0]
    assert order['state'] == 'FILLED' and len(events(tmp_path, 'fill')) > 5
    assert 64_000 < position['quantity']*float(position['average_price']) <= 4*100_000/6
    assert paper.ledger.snapshot()['account']['entry_halt'] is None
    assert events(tmp_path, 'missed_entry') == [] and events(tmp_path, 'entry_unfinished') == []


def test_etf_entry_waits_out_a_wide_spread_then_stops_at_the_close(tmp_path, clock):
    paper = etf_session(tmp_path)
    paper.queue(etf_pick(close=95.), at('09:10:00'))
    send(paper, clock, at('09:15:02'))
    assert paper.ledger.orders() == []  # 5% above the review close.
    for when in ('09:40:00', '09:40:02', '09:40:04'):
        send(paper, clock, at(when), price=95.5, depth=500)
    assert paper.ledger.positions()[0]['quantity'] == 50
    send(paper, clock, at('13:41:00'), price=97.5, depth=500)  # Above the order's limit.
    assert paper.ledger.positions()[0]['quantity'] == 50
    paper.on_clock(at('15:29:59'))
    assert paper.ledger.orders()[0]['state'] == 'PARTIAL'
    paper.on_clock(at('15:30:01'))  # No quote needed.
    assert paper.ledger.orders()[0]['state'] == 'CANCELLED' and paper.ledger.positions()[0]['quantity'] == 50
    assert events(tmp_path, 'entry_unfinished')[0]['filled'] == 50
    assert 'bought 50 of' in daily_report(paper.ledger, read_log(tmp_path/'log.jsonl'), '2026-10-08')[1]


def test_etf_pick_never_affordable_is_missed_at_the_close(tmp_path, clock):
    paper = etf_session(tmp_path)
    paper.queue(etf_pick(close=90.), at('09:10:00'))
    send(paper, clock, at('15:29:58'))
    assert events(tmp_path, 'missed_entry') == []
    paper.on_clock(at('15:30:01'))
    assert 'review close' in events(tmp_path, 'missed_entry')[0]['reason']


def test_the_stored_fill_model_upgrades_through_each_window_and_never_back(tmp_path):
    paper, _ = build(tmp_path)
    first = paper.ledger._get('paper_model', 'policy')
    for previous in (first, dict(first, version=2, etf_entry_minutes=45.)):
        with paper.ledger.db:
            paper.ledger._put('paper_model', 'policy', previous)
        paper.runtime.etf_entry_window = pd.Timedelta(minutes=375)
        QuotedPaperBroker(paper.runtime)
        QuotedPaperBroker(paper.runtime)
        assert paper.ledger._get('paper_model', 'policy')['etf_entry_minutes'] == 375
    paper.runtime.etf_entry_window = None
    with pytest.raises(ValueError, match='Paper model changed'):
        QuotedPaperBroker(paper.runtime)


def test_a_pick_dropped_by_the_short_window_is_reopened_the_same_day_only(tmp_path, clock):
    paper = etf_session(tmp_path)
    pick = etf_pick()
    paper.queue(pick, at('09:10:00'))
    paper.runtime._state(pick['signal_id'], 'EXPIRED_NO_POSTPONED_ENTRY')
    assert paper.runtime.reopen_etf_entries(at('15:30:01')) == []
    assert [s['symbol'] for s in paper.runtime.reopen_etf_entries(at('14:50:00'))] == ['TEST']
    for second in (0, 2, 4, 6):
        send(paper, clock, at('14:50:00')+pd.Timedelta(seconds=second))
    assert paper.ledger.positions()[0]['quantity'] > 0
    paper.runtime._state(pick['signal_id'], 'EXPIRED_NO_POSTPONED_ENTRY')
    assert paper.runtime.reopen_etf_entries(at('14:55:00')) == []  # Already ordered.


def test_the_report_uses_the_day_s_last_state(tmp_path):
    paper, _ = build(tmp_path)
    paper.log('session_started', at('09:00:00'), quarterly_check=False)
    for name in ('BACK', 'GONE'):
        paper.log('missed_entry', at('09:15:30'), signal_id=name, strategy='etf', symbol=name, reason='x')
    paper.log('session_started', at('14:43:00'), quarterly_check=True)
    paper.log('entry_reopened', at('14:43:00'), signal_id='BACK', strategy='etf', symbol='BACK')
    summary, text = daily_report(paper.ledger, read_log(tmp_path/'log.jsonl'), '2026-10-08')
    assert summary['missed_entries'] == 1 and 'GONE' in text and 'BACK' not in text and 'check: off' not in text
