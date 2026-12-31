"""Sign in to Rupeezy from Terminal and save a private session. Never sends orders.

The first run asks for the application ID and the API secret (hidden), and keeps them in
runtime/rupeezy/login.local.json: readable only by this user and ignored by git. Later
runs reuse them; --new-key replaces them. It then opens the Rupeezy login page and
catches the redirect on 127.0.0.1:8766. Nothing secret is printed.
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
PORT = 8766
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
            self.wfile.write(b'Login received. You can close this page.' if good else b'Not found')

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


def key_details(settings, new_key=False, application_id=None):
    """Return the saved application ID and secret, or ask for them."""
    if not new_key:
        try:
            app, secret, _ = load_settings(settings)
            if application_id in (None, app):
                print(f'Using the saved API key for {app}. To change it, add --new-key.')
                return app, secret
        except FileNotFoundError:
            pass
        except BrokerCheckError as error:
            print(f'The saved API key cannot be used ({error}), so please enter it again.')
    app = application_id or input('Rupeezy application ID: ').strip()
    secret = getpass.getpass('Rupeezy API secret (hidden as you type): ').strip()
    return app, secret


def login_url(app):
    return 'https://flow.rupeezy.in?' + urlencode({'applicationId': app})


def finish_login(folder, app, secret, callback):
    """Exchange the one-time code for a session and save it. Raises BrokerCheckError if refused."""
    settings = folder / 'login.local.json'
    save_settings(settings, app, secret, f'http://127.0.0.1:{PORT}' + callback)
    app, secret, auth = load_settings(settings)
    client = RupeezyReadOnly(secret)
    try:
        client.authenticate(app, auth)
        client.save_session(folder / 'session.local.json')
    finally:
        client.close()


def modified(path):
    return path.stat().st_mtime_ns if path.exists() else None


def wait_for_service(folder, app, seconds=300):
    """The 24/7 service already listens for the login: open the page and let it finish."""
    session = folder / 'session.local.json'
    before, deadline = modified(session), time.monotonic() + seconds
    print('The paper trading service is already waiting for this login. Opening the Rupeezy page.')
    webbrowser.open(login_url(app))
    while time.monotonic() < deadline:
        if modified(session) != before:
            print('Connected. The service saved the session on this Mac.')
            return 0
        time.sleep(1)
    print('No login arrived within 5 minutes. Please try again.')
    return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--new-key', action='store_true', help='Replace the saved application ID and API secret')
    parser.add_argument('--application-id', help='Application ID, if you prefer not to type it when asked')
    parser.add_argument('--folder', type=Path, default=ROOT / 'runtime/rupeezy')
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error('Run this yourself in Terminal so the secret stays hidden')
    settings = args.folder / 'login.local.json'
    app, secret = key_details(settings, args.new_key, args.application_id)
    if not app or not secret:
        parser.error('The application ID and API secret are required')
    try:
        server = HTTPServer(('127.0.0.1', PORT), BaseHTTPRequestHandler)
    except OSError:
        if args.new_key:
            print('The paper trading service is using the login port. Stop it first: '
                'scripts/rupeezy_paper_service.py uninstall')
            return 2
        return wait_for_service(args.folder, app)
    with server:
        login = login_url(app)
        print(f'Opening {login}\nSign in there. This waits up to 5 minutes.')
        webbrowser.open(login)
        callback = wait_for_callback(server, 300)
    if callback is None:
        print('No login arrived. Check that the app redirect URL is http://127.0.0.1:8766/callback, then try again.')
        return 2
    try:
        finish_login(args.folder, app, secret, callback)
    except BrokerCheckError as error:
        print(f'Rupeezy login failed: {error}. No orders sent.')
        print('If the application ID or secret is wrong, run this again with --new-key.')
        return 2
    print('Connected. The session is saved on this Mac only. No orders sent.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
