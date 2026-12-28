import base64

import pandas as pd
import pytest

from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly
from scripts import rupeezy_autologin as auto
from scripts import rupeezy_paper_service as service
from scripts.rupeezy_connect import save_settings

NOW = pd.Timestamp('2026-12-30 08:05', tz='Asia/Kolkata')
KEY = base64.b32encode(b'12345678901234567890').decode()


class Reply:
    def __init__(self, status, body):
        self.status_code, self.body = status, body

    def json(self):
        return self.body


class Broker:
    """Stands in for the network under the real client."""
    def __init__(self, status=200, body=None):
        self.calls, self.reply = [], Reply(status, body or dict(status='success', data=dict(user_id='AQ1411', access_token='token-value')))

    def request(self, method, url, **details):
        self.calls.append((method, url, details['json']))
        return self.reply

    def close(self):
        pass


@pytest.fixture
def folder(tmp_path):
    save_settings(tmp_path/'login.local.json', 'app', 'api-secret', 'http://127.0.0.1:8766/callback?auth=old')
    auto.atomic_json(tmp_path/auto.STATE, dict(on=True))
    return tmp_path


def attempt(folder, broker, now=NOW, clock=lambda: 59):
    return auto.attempt(folder, now, read={auto.PASSWORD: 'pass-value', auto.KEY: KEY}.__getitem__,
        client_type=lambda secret: RupeezyReadOnly(secret, broker), clock=clock, sleep=lambda _: None)


def test_codes_match_the_published_standard():
    for at, code in ((59, '287082'), (1111111109, '081804'), (20000000000, '353130')):
        assert auto.one_time_code(KEY, at) == code
    assert auto.one_time_code(f'otpauth://totp/x?secret={KEY.lower()}&issuer=y', 59) == '287082'
    for bad in ('123456', 'not a key!', ''):
        with pytest.raises(ValueError):
            auto.one_time_code(bad, 59)


def test_one_login_a_day_saves_a_private_session_without_secrets(folder):
    broker = Broker()
    assert attempt(folder, broker) == 'ok' and attempt(folder, broker) == 'used'
    (method, url, body), = broker.calls
    assert (method, url.rsplit('/v2', 1)[1]) == ('POST', '/user/login')
    assert body == dict(client_code='AQ1411', password='pass-value', totp='287082', application_id='app')
    assert (folder/'session.local.json').stat().st_mode & 0o777 == 0o600
    saved = ''.join(p.read_text() for p in folder.iterdir())
    assert 'pass-value' not in saved and KEY not in saved and '287082' not in saved
    assert attempt(folder, broker, NOW+pd.Timedelta(days=1)) == 'ok'


@pytest.mark.parametrize('broker,result,stays_on', [
    (Broker(401, {}), 'rejected', False),
    (Broker(200, dict(status='error', message='invalid password')), 'rejected', False),
    (Broker(200, dict(status='success', data=dict(user_id='OTHER', access_token='x'))), 'rejected', False),
    (Broker(502, {}), 'failed', True)])
def test_a_refused_login_turns_itself_off_and_is_never_repeated(folder, broker, result, stays_on):
    assert attempt(folder, broker) == result
    assert auto.read_state(folder)['on'] is stays_on and not (folder/'session.local.json').exists()
    attempt(folder, broker)
    assert len(broker.calls) == 1


def test_missing_keychain_items_send_nothing(folder):
    def missing(name):
        raise ValueError('missing')
    broker = Broker()
    assert auto.attempt(folder, NOW, read=missing, client_type=lambda s: RupeezyReadOnly(s, broker)) == 'failed'
    assert not broker.calls


@pytest.mark.parametrize('result,waits', [('ok', False), ('off', True), ('used', True), ('failed', True), ('rejected', True)])
def test_service_falls_back_to_the_login_page(folder, monkeypatch, result, waits):
    calls, notes = [], []
    monkeypatch.setattr(service, 'notify', notes.append)
    monkeypatch.setattr(service.rupeezy_autologin, 'attempt', lambda *_: result)
    item = service.Service(None, clock=lambda: NOW, folder=folder)
    monkeypatch.setattr(item, 'login_state', lambda: 'login')
    monkeypatch.setattr(item, 'wait_for_login', lambda: calls.append(1))
    item.trade()
    assert bool(calls) is waits and bool(notes) is (result in ('ok', 'rejected'))
