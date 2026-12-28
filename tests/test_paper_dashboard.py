from datetime import datetime, timedelta
import json
import threading

import pytest
import requests

from nifty_strategy.execution import ExecutionLedger, Fill
from nifty_strategy.paper_alerts import Alerts, IST
from nifty_strategy.paper_session import SessionLog
from nifty_strategy.paper_view import JsonLines, PaperView, funds, read_book
from nifty_strategy.production import OrderIntent
from pathlib import Path
import scripts.paper_dashboard as page

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT/'config/rupeezy-production.json').read_text())
NOW = datetime(2026, 12, 28, 11, 0, tzinfo=IST)


def when(seconds=0):
    return (NOW+timedelta(seconds=seconds)).isoformat()


class Book:
    def __init__(self, runtime):
        self.path = runtime/'paper-live/forward.sqlite3'
        self.path.parent.mkdir(parents=True)
        self.ledger = ExecutionLedger(self.path, CONFIG)
        self.ledger.reconcile_paper()

    def order(self, key, side='BUY', quantity=10, price=100., seconds=0, **extra):
        intent = OrderIntent(key, 'swing', 'TEST', side, quantity, price, 'MTF')
        self.ledger.reserve(intent, margin_fraction=.25, fee_reserve=50 if side == 'BUY' else 0,
            planned_stop=price*.94 if side == 'BUY' else None, created_at=when(seconds), **extra)

    def fill(self, key, quantity=10, price=100., seconds=1, fees=20.):
        self.ledger.apply_fill(Fill(f'{key}-{seconds}', key, quantity, price, fees, when(seconds)))

    def sell(self, price=106., seconds=60):
        position = self.ledger.positions()[0]
        self.order('sell', 'SELL', position['quantity'], price, seconds, position_id=position['id'], reason='target')
        self.fill('sell', position['quantity'], price, seconds+1, 25.)


@pytest.fixture
def book(tmp_path):
    book = Book(tmp_path)
    yield book
    book.ledger.close()


@pytest.fixture
def alerts(book, tmp_path):
    sent = []
    alerts = Alerts(book.path, tmp_path/'paper-dashboard', mac=lambda *a: sent.append(('mac', *a)),
        phone=lambda topic, *a: sent.append(('phone', topic, *a)))
    alerts.sent = sent
    return alerts


def titles(alerts):
    return [a['title'] for a in alerts.recent()][::-1]


def test_funds_match_the_ledger_with_an_open_order_a_position_and_interest(book):
    book.order('a')
    book.fill('a', 6)
    book.ledger.mark('TEST', 103., when(5))
    book.ledger.charge('i', 4, 'interest')
    expected, actual = book.ledger.snapshot(), funds(read_book(book.path), '2026-12-28')
    for name, key in dict(value='nav', cash='cash', holdings='gross', borrowed='debt', reserved='reserve', available='available_contribution').items():
        assert actual[name] == pytest.approx(expected[key]), name
    assert actual['unrealized'] == pytest.approx(18) and actual['fees'] == pytest.approx(20) and actual['interest'] == pytest.approx(4)
    assert actual['total_profit'] == pytest.approx(actual['realized']+actual['unrealized']-actual['charges'])


def test_day_profit_uses_the_previous_saved_day_not_the_same_day(book):
    data = read_book(book.path)
    data['daily_nav'] = [dict(day='2026-12-24', nav=99_000), dict(day='2026-12-28', nav=5)]
    assert funds(data, '2026-12-28')['day_profit'] == pytest.approx(1000)


def test_closed_trade_profit_includes_both_sides_of_fees(book, tmp_path):
    book.order('a')
    book.fill('a')
    book.sell()
    view = PaperView(tmp_path).snapshot(NOW)
    trade, = view['closed']
    assert (trade['gross'], trade['fees'], trade['net']) == pytest.approx((60, 45, 15))
    assert view['positions'] == [] and [o['state'] for o in view['orders']] == ['FILLED', 'FILLED']


def test_the_book_opens_read_only_after_the_runner_has_closed(tmp_path):
    book = Book(tmp_path)
    book.order('a')
    book.ledger.close()
    assert len(read_book(book.path)['orders']) == 1


def test_following_a_file_waits_for_whole_lines_and_restarts_with_a_new_file(tmp_path):
    path, reader = tmp_path/'x.jsonl', JsonLines()
    path.write_text('{"a":1}\n{"a":')
    assert reader.read(path) == (True, [dict(a=1)])
    with path.open('a') as stream:
        stream.write('2}\nbroken\n')
    assert reader.read(path) == (False, [dict(a=2)])
    assert reader.read(path) == (False, [])
    other = tmp_path/'y.jsonl'
    other.write_text('{"a":3}\n')
    assert reader.read(other) == (True, [dict(a=3)])


def test_state_tells_running_from_stopped_and_stale(tmp_path):
    view, log = PaperView(tmp_path), SessionLog(tmp_path/'paper-live/logs/2026-12-28.jsonl')
    status = lambda seconds: (tmp_path/'paper-live/status.local.json').write_text(json.dumps(dict(as_of=when(seconds), market_open=True)))
    name = lambda: view.snapshot(NOW)['state']['name']
    assert name() == 'not_started'
    log('session_started', NOW, symbols=1)
    status(-3)
    assert name() == 'running'
    status(-60)
    assert name() == 'interrupted'
    log('session_stopped', NOW, reason='stopped_by_user')
    status(-3)
    assert name() == 'stopped'
    log('session_started', NOW, symbols=1)
    assert name() == 'running'
    log('session_ended', NOW, complete=True)
    assert name() == 'finished'
    log.close()


def test_candles_group_from_the_open(tmp_path):
    folder = tmp_path/'paper-live/candles'
    folder.mkdir(parents=True)
    start = int(NOW.replace(hour=9, minute=15).timestamp())
    rows = [[start, 10, 12, 9, 11, 5], [start+240, 11, 15, 11, 14, 5], [start+300, 14, 14, 8, 9, 1]]
    (folder/'2026-12-28.jsonl').write_text(json.dumps(dict(TEST=rows))+'\n')
    view = PaperView(tmp_path)
    assert view.snapshot(NOW)['quotes']['TEST'] == dict(price=9, change=pytest.approx(-10), minute=start+300)
    assert view.chart('TEST')['candles'] == [[start, 10, 15, 9, 14, 10], [start+300, 14, 14, 8, 9, 1]]
    assert view.chart('OTHER') is None


def test_each_order_alerts_when_placed_and_when_finished_only_once(book, alerts):
    alerts.check(NOW)
    book.order('a')
    alerts.check(NOW)
    alerts.check(NOW)
    book.fill('a', 4, seconds=1)
    alerts.check(NOW)
    book.fill('a', 6, seconds=2)
    alerts.check(NOW)
    assert titles(alerts) == ['Paper BUY placed: TEST', 'Paper BUY filled: TEST']
    book.sell()
    alerts.check(NOW)
    assert titles(alerts)[2:] == ['Paper SELL filled: TEST']
    assert 'Profit ₹60.00 before fees' in alerts.recent()[0]['body']


def test_cancelled_orders_say_how_much_filled(book, alerts):
    alerts.check(NOW)
    book.order('a')
    book.fill('a', 4)
    book.ledger.set_order_state('a', 'CANCELLED', confirmed_filled=4)
    alerts.check(NOW)
    assert titles(alerts) == ['Paper BUY partly filled: TEST'] and '4 of 10 at ₹100.00' in alerts.recent()[0]['body']


def test_first_start_ignores_old_orders_and_a_restart_repeats_nothing(book, alerts, tmp_path):
    book.order('a')
    book.fill('a')
    alerts.check(NOW+timedelta(days=1))
    assert titles(alerts) == []
    book.sell()
    again = Alerts(book.path, tmp_path/'paper-dashboard', mac=alerts.senders['mac'], phone=None)
    again.check(NOW)
    again.check(NOW)
    assert titles(again) == ['Paper SELL filled: TEST']


def test_phone_is_off_until_chosen_then_uses_a_private_topic(book, alerts):
    alerts.test()
    assert alerts.deliver('mac') and alerts.deliver('phone')
    assert [s[0] for s in alerts.sent] == ['mac'] and alerts.settings.read()['topic'] is None
    topic = alerts.settings.change(phone=True)['topic']
    assert len(topic) == 19 and alerts.settings.change(phone=True)['topic'] == topic
    assert alerts.settings.path.stat().st_mode & 0o777 == 0o600
    alerts.test()
    alerts.deliver('phone')
    assert alerts.sent[-1][:2] == ('phone', topic)


def test_failed_sends_wait_in_order_then_give_up(book, alerts):
    def broken(*_): raise requests.ConnectionError
    working, alerts.senders['mac'] = alerts.senders['mac'], broken
    alerts.add('1', 'first', '', NOW)
    alerts.add('2', 'second', '', NOW)
    assert not alerts.deliver('mac', NOW)
    alerts.senders['mac'] = working
    assert alerts.deliver('mac', NOW)
    assert [s[1] for s in alerts.sent] == ['first', 'second']
    alerts.senders['mac'] = broken
    alerts.add('3', 'third', '', NOW)
    assert alerts.deliver('mac', NOW+timedelta(hours=1)) and alerts.recent()[0]['mac'] == 'failed'


def test_page_is_local_read_only_and_never_serves_logins(book, alerts, tmp_path):
    (tmp_path/'login.local.json').write_text('{"secret":"DO-NOT-SERVE"}')
    server = page.make_server(PaperView(tmp_path), alerts, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        web = requests.Session()
        web.trust_env = False
        status = web.get(base+'/api/status').json()
        assert status['funds']['value'] == 100_000 and 'DO-NOT-SERVE' not in json.dumps(status)
        assert web.get(base+'/').status_code == web.get(base+'/app.js').status_code == 200
        assert web.get(base+'/login.local.json').status_code == web.get(base+'/../login.local.json').status_code == 404
        assert web.get(base+'/api/status', headers=dict(Host='evil.example')).status_code == 403
        post = lambda body, **headers: web.post(base+'/api/alerts', json=body, headers=headers)
        good = {'Origin': base, 'X-Dashboard-Token': status['token']}
        assert post(dict(mac=False)).status_code == 403
        assert post(dict(mac=False), **{**good, 'Origin': 'http://evil.example'}).status_code == 403
        assert post(dict(topic='mine'), **good).status_code == 400
        assert post(dict(mac=False), **good).json()['settings']['mac'] is False
    finally:
        server.shutdown()
        server.server_close()
