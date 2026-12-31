import json
import socket
import threading
import time
import urllib.request

import pandas as pd
import pytest

from nifty_strategy.live_signals import SessionCalendar
from nifty_strategy.rupeezy_readonly import BrokerCheckError
from scripts import rupeezy_connect, rupeezy_paper
from scripts import rupeezy_paper_service as service

CALENDAR = SessionCalendar(['2026-12-28', '2026-12-29', '2027-01-01'], source='test')


def at(text):
    return pd.Timestamp(text, tz='Asia/Kolkata')


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ('RUNTIME', 'STATE', 'LOG'):
        monkeypatch.setattr(service, name, tmp_path/dict(RUNTIME='', STATE='state.json', LOG='log')[name])
    messages, pages = [], []
    monkeypatch.setattr(service, 'notify', messages.append)
    monkeypatch.setattr(service, 'open_page', pages.append)
    monkeypatch.setattr(service, 'awake', lambda flag: None)
    rupeezy_connect.save_settings(tmp_path/'login.local.json', 'app', 'secret', 'http://127.0.0.1:8766/callback?auth=old')
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    now = [at('2026-12-29 08:10')]
    item = service.Service(CALENDAR, clock=lambda: now[0], folder=tmp_path, port=port)
    return item, now, messages, pages


def test_plan_covers_the_whole_day_and_skips_closed_days():
    plan = lambda when, done=None: service.plan(CALENDAR, at(when), done)
    assert plan('2026-12-29 07:59') == ('wait', at('2026-12-29 08:05'))
    assert plan('2026-12-29 08:05') == plan('2026-12-29 15:29') == ('trade', None)
    assert plan('2026-12-29 15:35') == ('wait', at('2026-12-29 15:45'))
    assert plan('2026-12-29 15:45') == ('catch_up', None)
    assert plan('2026-12-29 16:30', '2026-12-29') == plan('2026-12-30 11:00') == ('wait', at('2027-01-01 08:05'))
    assert plan('2027-01-02 11:00') == ('wait', None)


def test_login_in_the_browser_ends_the_wait(world, monkeypatch, tmp_path):
    item, now, messages, pages = world
    codes = []

    def finish(folder, app, secret, callback):
        codes.append(callback)
        if 'bad' in callback:
            raise BrokerCheckError('auth_code_invalid_or_expired')
    monkeypatch.setattr(service, 'finish_login', finish)
    thread = threading.Thread(target=item.wait_for_login)
    thread.start()
    for code in ('bad', 'good'):
        for _ in range(50):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{item.port}/callback?auth={code}', timeout=5)
                break
            except OSError:
                time.sleep(.1)
    thread.join(timeout=20)
    assert not thread.is_alive() and codes == ['/callback?auth=bad', '/callback?auth=good']
    assert len(pages) == 2 and messages[-1] == 'Rupeezy login received.'
    assert 'secret' not in str(messages)


def test_manual_login_and_market_close_also_end_the_wait(world, tmp_path, monkeypatch):
    item, now, messages, pages = world
    monkeypatch.setattr(service, 'wait_for_callback', lambda server, seconds: (tmp_path/'session.local.json').write_text('x') and None)
    item.wait_for_login()
    assert len(messages) == 1
    def late(server, seconds):
        now[0] = at('2026-12-29 15:30')
    monkeypatch.setattr(service, 'wait_for_callback', late)
    item.wait_for_login()


def test_trading_follows_login_and_records_the_catch_up(world, monkeypatch):
    item, now, messages, pages = world
    calls = []
    monkeypatch.setattr(item.stop, 'wait', lambda seconds: calls.append(seconds))
    monkeypatch.setattr(item, 'wait_for_login', lambda: calls.append('login'))

    def launch(*arguments):
        calls.append(arguments)
        now[0] = at('2026-12-29 15:58')
        return 0
    monkeypatch.setattr(item, 'launch', launch)
    for ready, expected in (('login', ['login']), ('offline', [60]), ('ready', [('run',), 5])):
        calls.clear()
        monkeypatch.setattr(item, 'login_state', lambda ready=ready: ready)
        item.step()
        assert calls == expected
    assert item.caught_up == '2026-12-29'
    calls.clear()
    item.step()
    assert calls == [30] and json.loads(service.STATE.read_text())['state'] == 'waiting'


def test_login_state_separates_login_from_network_trouble(world, monkeypatch, tmp_path):
    item, *_ = world
    def fail(reason):
        def connect():
            raise BrokerCheckError(reason)
        return connect
    for reason, expected in (('broker_http_401', 'login'), ('network_or_response_error', 'offline'), ('broker_http_502', 'offline')):
        monkeypatch.setattr(service, 'connect', fail(reason))
        assert item.login_state() == expected
    (tmp_path/'login.local.json').unlink()
    assert item.login_state() == 'key'


def test_second_run_does_not_start(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(rupeezy_paper, 'RUNTIME', tmp_path)
    monkeypatch.setattr(rupeezy_paper, 'trade_day', lambda: rupeezy_paper.run())
    assert rupeezy_paper.run() == rupeezy_paper.RUNNING_EXIT
    assert 'already running' in capsys.readouterr().out


def test_definition_restarts_and_never_carries_secrets():
    item = service.definition('/x/.venv/bin/python')
    assert item['KeepAlive'] and item['RunAtLoad'] and item['ProgramArguments'][0] == '/x/.venv/bin/python'
    assert 'EnvironmentVariables' not in item
