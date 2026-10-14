import json
from contextlib import nullcontext

import pytest

from nifty_strategy.rupeezy_readonly import BrokerCheckError
from scripts.rupeezy_refresh_session import refresh_session


def credentials(tmp_path):
    path = tmp_path / 'login.local.json'
    path.write_text(json.dumps(dict(application_id='app', api_secret='secret',
        callback_url='http://127.0.0.1:8766/callback?auth=fresh-code')))
    path.chmod(0o600)
    return path


class Client:
    def __init__(self, secret):
        self.calls = []
        self.closed = False

    def authenticate(self, app, auth):
        self.calls.append(('authenticate', app, auth))
        return {'expected_account': True}

    def request(self, method, path):
        self.calls.append((method, path))
        return {'status': 'success'}

    def save_session(self, path):
        self.calls.append(('save_session', path))

    def close(self):
        self.closed = True


def test_refresh_only_authenticates_reads_funds_and_saves(tmp_path):
    client = Client('secret')
    output = refresh_session(credentials(tmp_path), tmp_path / 'session.local.json',
        client_factory=lambda _: client, lease_factory=lambda *_: nullcontext())
    assert [c[0] for c in client.calls] == ['authenticate', 'GET', 'save_session']
    assert client.calls[1] == ('GET', '/user/funds')
    assert client.closed
    assert output['broker_orders_sent'] == 0
    assert 'secret' not in json.dumps(output)
    assert 'fresh-code' not in json.dumps(output)


def test_rejected_session_does_not_replace_saved_file(tmp_path):
    client = Client('secret')
    def reject(*_):
        raise BrokerCheckError('auth_code_invalid_or_expired')
    client.authenticate = reject
    saved = tmp_path / 'session.local.json'
    saved.write_text('existing-session')
    with pytest.raises(BrokerCheckError):
        refresh_session(credentials(tmp_path), saved,
            client_factory=lambda _: client, lease_factory=lambda *_: nullcontext())
    assert client.closed
    assert saved.read_text() == 'existing-session'
    assert not client.calls
