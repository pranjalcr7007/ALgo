"""Sign in to Rupeezy from Terminal and save a private session. Never sends orders.

Asks for the API secret with hidden input, opens the Rupeezy login page and catches
the redirect on 127.0.0.1:8766. Nothing secret is printed.
"""
import argparse
import getpass
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly, load_settings


def wait_for_callback(server, seconds):
    """Return the callback path carrying the one-time login code, or None on timeout."""
    found = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            good = url.path == '/callback' and len(parse_qs(url.query).get('auth', [])) == 1
            if good:
                found.append(self.path)
            self.send_response(200 if good else 404)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.end_headers()
            self.wfile.write(b'Login received. Go back to Terminal.' if good else b'Not found')

        def log_message(self, *_):
            pass  # The default log would print the login code.

    server.RequestHandlerClass = Handler
    server.timeout = 1
    deadline = time.monotonic() + seconds
    while not found and time.monotonic() < deadline:
        server.handle_request()
    return found[0] if found else None


def save_settings(path, app, secret, callback):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(path.name + '.partial')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as handle:
        os.fchmod(handle.fileno(), 0o600)
        json.dump(dict(application_id=app, api_secret=secret, callback_url=callback), handle)
    os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--application-id', default='dev_Zh8UGNrE')
    parser.add_argument('--folder', type=Path, default=ROOT / 'runtime/rupeezy')
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error('Run this yourself in Terminal so the secret stays hidden')
    secret = getpass.getpass('Rupeezy API secret (hidden as you type): ').strip()
    if not secret:
        parser.error('The API secret is required')
    with HTTPServer(('127.0.0.1', 8766), BaseHTTPRequestHandler) as server:
        login = 'https://flow.rupeezy.in?' + urlencode({'applicationId': args.application_id})
        print(f'Opening {login}\nSign in there. This waits up to 5 minutes.')
        webbrowser.open(login)
        callback = wait_for_callback(server, 300)
    if callback is None:
        print('No login arrived. Check that the app redirect URL is http://127.0.0.1:8766/callback, then try again.')
        return 2
    settings = args.folder / 'login.local.json'
    save_settings(settings, args.application_id, secret, 'http://127.0.0.1:8766' + callback)
    client = None
    try:
        app, secret, auth = load_settings(settings)
        client = RupeezyReadOnly(secret)
        client.authenticate(app, auth)
        client.save_session(args.folder / 'session.local.json')
    except BrokerCheckError as error:
        print(f'Rupeezy login failed: {error}. No orders sent.')
        return 2
    finally:
        if client:
            client.close()
    print('Connected. The session is saved on this Mac only. No orders sent.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
