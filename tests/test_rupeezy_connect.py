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
