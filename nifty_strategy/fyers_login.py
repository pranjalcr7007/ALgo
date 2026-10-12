"""Interactive FYERS login for the user's localhost callback; no secrets in logs."""
import getpass
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import time
from urllib.parse import urlencode, urlsplit, parse_qs
import requests

REDIRECT = 'http://127.0.0.1:8000/callback'
AUTH_FILE = Path('data/fyers/auth.json')


def exchange(app_id, secret, code):
    digest = hashlib.sha256(f'{app_id}:{secret}'.encode()).hexdigest()
    try:
        r = requests.post('https://api-t1.fyers.in/api/v3/validate-authcode',
                          json={'grant_type':'authorization_code','appIdHash':digest,'code':code}, timeout=30)
        data = r.json()
    except (requests.RequestException, ValueError):
        raise RuntimeError('Token exchange failed. Check connectivity and restart login.') from None
    if r.status_code != 200 or data.get('s') != 'ok' or not data.get('access_token'):
        raise RuntimeError('FYERS rejected the token exchange. Verify App ID/Secret ID and restart login.')
    return data['access_token']


def save_auth(path, app_id, token):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        os.chmod(temporary, 0o600)
        json.dump({'app_id':app_id,'access_token':token}, f)
    temporary.replace(path)


def main():
    print('Use the Trade non-trading app. Its redirect URL must be exactly: '+REDIRECT)
    app_id = input('Paste App ID: ').strip()
    secret = getpass.getpass('Paste Secret ID (hidden): ').strip()
    if not app_id or not secret:
        raise ValueError('App ID and Secret ID are required')
    state = secrets.token_urlsafe(32)
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # The request URL contains a sensitive authorization code.

        def do_GET(self):
            url = urlsplit(self.path)
            q = parse_qs(url.query)
            if url.path != '/callback':
                self.send_error(404)
                return
            if not secrets.compare_digest(q.get('state',[''])[0], state):
                self.send_error(400, 'Invalid login state; retry the original login link')
                return
            code = q.get('auth_code',[''])[0]
            if not code:
                result['error'] = True
                self.send_error(400, 'FYERS did not return an authorization code')
                return
            result['code'] = code
            body = b'Login callback received. Return to Terminal to check connection status. You can close this tab.'
            self.send_response(200)
            self.send_header('Content-Type','text/plain; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.end_headers()
            self.wfile.write(body)

    try:
        server = HTTPServer(('127.0.0.1',8000), Handler)
    except OSError:
        raise RuntimeError('Port 8000 is already in use. Stop your previous local callback server, then retry.') from None
    with server:
        server.timeout = 1
        query = urlencode({'client_id':app_id,'redirect_uri':REDIRECT,'response_type':'code','state':state})
        print('\nOpen this link in your browser, then sign in to FYERS:\n')
        print('https://api-t1.fyers.in/api/v3/generate-authcode?'+query, flush=True)
        print('\nWaiting up to 5 minutes for your browser callback...', flush=True)
        deadline = time.monotonic()+300
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if 'code' not in result:
        raise RuntimeError('Login was not completed. Run the command again to retry.')
    token = exchange(app_id,secret,result['code'])
    save_auth(AUTH_FILE, app_id, token)
    print('Access token obtained and saved locally to data/fyers/auth.json (owner-only permissions).')
    print('The downloader will use this file automatically when FYERS environment variables are unset.')
    print('Next: run the small historical download to verify data access.')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nLogin cancelled.')
    except Exception as exc:
        raise SystemExit(str(exc)) from None
