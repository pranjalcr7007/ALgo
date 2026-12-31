import json
import time

import pandas as pd
import pytest

from nifty_strategy.rupeezy_marketdata import (TickSink, download_history, month_windows,
    parse_history, safe_ticker, ensure_space, audit_history, cash_instruments)
from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly
from nifty_strategy.rupeezy_marketdata import feed_failure_category


@pytest.mark.parametrize('reason,category',[
    ('HTTP 403 auth_token=SECRET','feed_authentication_rejected'),
    ('TLS certificate verify failed SECRET','tls_verification_failed'),
    ('HTTP upgrade failed SECRET','websocket_upgrade_rejected'),
    ('connection timed out SECRET','feed_connection_timeout'),
    ('unrecognized private broker text SECRET','feed_connection_failed'),
])
def test_feed_failures_never_expose_broker_reason(reason,category):
    assert feed_failure_category(reason)==category


def test_cache_only_verified_identity_private_and_no_secret(tmp_path):
    path = tmp_path / 'session.json'
    client = RupeezyReadOnly('private-key')
    with pytest.raises(BrokerCheckError, match='verified_session'):
        client.save_session(path)
    client._token = 'private-token'
    client._identity = dict(application_id='app', expected_user='AQ1411', expected_account=True)
    client.save_session(path)
    assert path.stat().st_mode & 0o077 == 0
    assert 'private-key' not in path.read_text()
    restored = RupeezyReadOnly('private-key')
    calls = []
    restored.request = lambda method, endpoint: calls.append((method, endpoint))
    assert restored.restore_session(path, 'app')['session_reused']
    assert restored._token == 'private-token'
    assert calls == [('GET', '/user/funds')]
    with pytest.raises(BrokerCheckError, match='invalid'):
        restored.restore_session(path, 'other')
    path.chmod(0o644)
    with pytest.raises(BrokerCheckError, match='not_private'):
        restored.restore_session(path, 'app')


def test_cache_symlink_and_rejected_session(tmp_path):
    p = tmp_path / 's.json'
    c = RupeezyReadOnly('s')
    c._token = 't'
    c._identity = dict(application_id='app', expected_user='AQ1411', expected_account=True)
    c.save_session(p)
    def reject(*args):
        raise BrokerCheckError('broker_http_401')
    c.request = reject
    with pytest.raises(BrokerCheckError):
        c.restore_session(p, 'app')
    assert c._token is None
    link = tmp_path / 'link'
    link.symlink_to(p)
    with pytest.raises(BrokerCheckError):
        c.restore_session(link, 'app')


def candles(times):
    return dict(s='ok', t=times, o=[100]*len(times), h=[105]*len(times),
        l=[99]*len(times), c=[102]*len(times), v=[10]*len(times))


def test_history_sort_quarantine_no_fill():
    b = candles([180, 60, 120, 120, 240, 301])
    b['h'][4] = 98
    clean, bad, q = parse_history(b, 0, 300)
    assert [int(t.timestamp()) for t in clean.timestamp] == [60, 180]
    assert len(bad) == 4
    assert q['gaps_inside_observed_session_bounds'] == 1
    assert q['historical_open_interest_available'] is False
    assert q['completeness'].startswith('not_certified')


def test_history_no_data_and_invalid_schema():
    assert parse_history(dict(s='no_data'), 0, 60)[2]['status'] == 'no_data'
    body = candles([60])
    body['v'] = []
    with pytest.raises(BrokerCheckError, match='lengths'):
        parse_history(body, 0, 60)
    body = candles([60])
    body['c'] = [float('nan')]
    assert parse_history(body, 0, 60)[2]['rows'] == 0


def test_month_windows_nonoverlap_and_exact_requested_range():
    windows = list(month_windows('2023-05-02', '2023-07-10'))
    assert len(windows) == 3
    assert windows[1][0] == windows[0][1] + 1
    assert windows[-1][1] == int(pd.Timestamp('2023-07-11', tz='Asia/Kolkata').timestamp()) - 1


def test_downloader_resumes_without_cross_source_merge(tmp_path):
    class Client:
        def request(self, *args, params):
            return candles([params['from']])
    instruments = pd.DataFrame([dict(ticker='NSE:TEST', symbol='TEST')])
    a = download_history(Client(), instruments, tmp_path, '2023-05-01', '2023-06-30', 1)
    assert a['requests'] == 1 and a['stopped'] == 'request_budget_reached'
    b = download_history(Client(), instruments, tmp_path, '2023-05-01', '2023-06-30', 1)
    assert b['cached'] == 1 and b['requests'] == 1
    assert len(list(tmp_path.glob('history-1m/*/*.parquet'))) == 2
    assert audit_history(tmp_path)['valid_rows'] == 2
    next(tmp_path.glob('history-1m/*/*.parquet')).unlink()
    assert audit_history(tmp_path)['missing_valid_data_files'] == 1


def test_rest_shared_pacer_daily_budget_private_file(tmp_path):
    client = RupeezyReadOnly('s')
    client._rate_path = tmp_path / '.session-rate.json'
    client._pace()
    assert client._rate_path.stat().st_mode & 0o077 == 0
    data = json.loads(client._rate_path.read_text())
    assert data['requests'] == 1
    data['requests'] = 45000
    client._rate_path.write_text(json.dumps(data))
    with pytest.raises(BrokerCheckError, match='daily_request_budget'):
        client._pace()


def test_safe_paths_and_unmounted_drive():
    with pytest.raises(BrokerCheckError):
        safe_ticker('../../secret')
    with pytest.raises(BrokerCheckError, match='not_mounted'):
        ensure_space('/Volumes/nonexistent-test-drive/archive')


def test_index_is_never_mapped_as_etf_and_stock_isin_must_match(tmp_path):
    (tmp_path / 'NIFTY500').mkdir()
    (tmp_path / 'NIFTYBEES').mkdir()
    (tmp_path / 'MNC').mkdir()
    master = pd.DataFrame([
        dict(symbol='NIFTY500', ticker='NSE:NIFTY500IDX', exchange='NSE_EQ',
            series='EQ', instrument_name='EQIDX', isin_code=None),
        dict(symbol='NIFTYBEES', ticker='NSE:NIFTYBEES', exchange='NSE_EQ',
            series='EQ', instrument_name='EQUITIES', isin_code='ETFISIN'),
        dict(symbol='STOCK', ticker='NSE:STOCK', exchange='NSE_EQ',
            series='EQ', instrument_name='EQUITIES', isin_code='STOCKISIN'),
        dict(symbol='MNC', ticker='NSE:MNCIDX', exchange='NSE_EQ',
            series='EQ', instrument_name='EQIDX', isin_code=None),
        dict(symbol='MNC', ticker='NSE:MNC', exchange='NSE_EQ',
            series='EQ', instrument_name='EQUITIES', isin_code='MNCISIN')])
    universe = pd.DataFrame([dict(symbol='STOCK', isin='STOCKISIN'), dict(symbol='BAD', isin='OTHER')])
    frame, gaps = cash_instruments(master, universe, tmp_path)
    assert set(frame.ticker) == {'NSE:NIFTYBEES', 'NSE:STOCK', 'NSE:MNC'}
    assert {g['symbol'] for g in gaps} == {'BAD', 'NIFTY500'}


def test_stream_bounded_queue_and_unknown_tick(tmp_path):
    frame = pd.DataFrame([dict(exchange='NSE_EQ', token=1, ticker='NSE:TEST')])
    sink = TickSink(tmp_path, frame, capacity=1)
    sink.receipt_callback(None, b'', True)
    tick = dict(exchange='NSE_EQ', token=1, last_trade_price=100, last_update_time=int(time.time()))
    sink.ticks_callback(None, [tick, tick, dict(exchange='NSE_EQ', token=999)])
    assert sink.counts['dropped'] == 1
    assert sink.counts['unknown_instruments'] == 1
    assert sink.halt.is_set()
    sink.worker.start()
    sink.done.set()
    sink.worker.join(timeout=5)
    assert sink.counts['written'] == 1
    assert sink.summary()['error'] == 'queue_overflow'
    assert pd.read_parquet(next(tmp_path.glob('*.parquet'))).ticker.tolist() == ['NSE:TEST']


def test_the_observer_copy_is_made_before_the_writer_can_change_the_row(tmp_path):
    frame, seen = pd.DataFrame([dict(exchange='NSE_EQ', token=1, ticker='NSE:TEST')]), []
    sink = TickSink(tmp_path, frame, observer=seen.append)
    sink.queue.put_nowait = lambda row: row.clear()  # The fastest possible writer.
    sink.ticks_callback(None, [dict(exchange='NSE_EQ', token=1, last_trade_price=100)])
    assert seen[0]['ticker'] == 'NSE:TEST' and 'enqueue_perf_ns' not in seen[0]


def test_long_windows_cover_the_same_period_without_overlap():
    short = list(month_windows('2021-01-01', '2025-09-30'))
    long = list(month_windows('2021-01-01', '2025-09-30', 12))
    assert len(long) == 5
    assert (long[0][0], long[-1][1]) == (short[0][0], short[-1][1])
    assert all(left[1] + 1 == right[0] for left, right in zip(long, long[1:]))
