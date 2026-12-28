from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
import urllib.error
import urllib.request

import pytest

from nifty_strategy.rupeezy_readonly import load_settings
from scripts.rupeezy_connect import save_settings, wait_for_callback


def test_only_a_real_callback_is_accepted_and_code_is_not_logged(capsys):
    with HTTPServer(('127.0.0.1', 0), BaseHTTPRequestHandler) as server:
        base = f'http://127.0.0.1:{server.server_port}'
        result = []
        thread = threading.Thread(target=lambda: result.append(wait_for_callback(server, 5)))
        thread.start()
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + '/favicon.ico')
        urllib.request.urlopen(base + '/callback?auth=onetime')
        thread.join()
    assert result == ['/callback?auth=onetime']
    assert 'onetime' not in ''.join(capsys.readouterr())


def test_saved_settings_are_private_and_readable_by_the_collector(tmp_path):
    path = tmp_path / 'login.local.json'
    save_settings(path, 'app', 'secret', 'http://127.0.0.1:8766/callback?auth=onetime')
    assert path.stat().st_mode & 0o777 == 0o600
    assert load_settings(path) == ('app', 'secret', 'onetime')


def test_saved_key_is_private_and_reused_without_asking(tmp_path, monkeypatch, capsys):
    from scripts import rupeezy_connect
    path = tmp_path/'login.local.json'
    answers = iter(['first', 'second'])
    monkeypatch.setattr('builtins.input', lambda _: 'app-'+next(answers))
    monkeypatch.setattr(rupeezy_connect.getpass, 'getpass', lambda _: 'hidden-value')
    assert rupeezy_connect.key_details(path) == ('app-first', 'hidden-value')
    rupeezy_connect.save_settings(path, 'app-first', 'hidden-value', 'http://127.0.0.1:8766/callback?auth=x')
    assert path.stat().st_mode & 0o777 == 0o600
    assert rupeezy_connect.key_details(path) == ('app-first', 'hidden-value')
    assert rupeezy_connect.key_details(path, new_key=True)[0] == 'app-second'
    assert rupeezy_connect.key_details(path, application_id='app-other') == ('app-other', 'hidden-value')
    assert 'hidden-value' not in capsys.readouterr().out
