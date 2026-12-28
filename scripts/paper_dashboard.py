"""Local paper trading dashboard with Mac and iPhone order alerts. Read-only: it cannot trade."""
import argparse
import fcntl
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.paper_alerts import Alerts
from nifty_strategy.paper_view import PaperView

RUNTIME = ROOT/'runtime/rupeezy'
ASSETS = ROOT/'scripts/paper_dashboard'
PORT = 8768
FILES = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/style.css': ('style.css', 'text/css')}
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def make_server(view, alerts, port=PORT):
    token = secrets.token_urlsafe(32)

    def alert_view():
        return dict(settings=alerts.settings.read(), recent=alerts.recent(), error=alerts.error)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, code, body, kind='application/json'):
            data = body if isinstance(body, bytes) else json.dumps(body, allow_nan=False).encode()
            self.send_response(code)
            for name, value in (('Content-Type', kind+'; charset=utf-8'), ('Content-Length', str(len(data))),
                    ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer'),
                    ('Content-Security-Policy', POLICY)):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def local(self):
            return (self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'
                and self.headers.get('Sec-Fetch-Site') != 'cross-site')

        def do_GET(self):
            url = urlsplit(self.path)
            if not self.local():
                return self.reply(403, dict(error='Open this page on this computer at 127.0.0.1'))
            try:
                if url.path in FILES:
                    name, kind = FILES[url.path]
                    return self.reply(200, (ASSETS/name).read_bytes(), kind)
                if url.path == '/api/status':
                    return self.reply(200, dict(**view.snapshot(), alerts=alert_view(), token=token))
                if url.path == '/api/chart':
                    chart = view.chart(parse_qs(url.query).get('symbol', [''])[0])
                    return self.reply(200, chart) if chart else self.reply(404, dict(error='No prices for this symbol today'))
                self.reply(404, dict(error='Not found'))
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
                self.reply(503, dict(error='The paper trading files could not be read just now'))

        def do_POST(self):
            if (not self.local() or self.headers.get('Origin') != f'http://127.0.0.1:{self.server.server_port}'
                    or not hmac.compare_digest(self.headers.get('X-Dashboard-Token', ''), token)):
                return self.reply(403, dict(error='Not allowed'))
            try:
                size = int(self.headers.get('Content-Length', '0'))
                body = json.loads(self.rfile.read(size)) if 0 < size <= 1024 else None
                if self.path != '/api/alerts' or not isinstance(body, dict):
                    raise ValueError
                if body.get('test') is True:
                    alerts.test()
                else:
                    changes = {k: v for k, v in body.items() if k in {'mac', 'phone'} and isinstance(v, bool)}
                    if not changes or len(changes) != len(body):
                        raise ValueError
                    alerts.settings.change(**changes)
                self.reply(200, alert_view())
            except ValueError:
                self.reply(400, dict(error='Unsupported request'))
            except (OSError, sqlite3.Error):
                self.reply(503, dict(error='The alert settings could not be saved'))

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    return server


def lock(folder):
    """Held while the dashboard runs, so there is one copy and no duplicate alerts."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stream = os.fdopen(os.open(folder/'dashboard.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'r+')
    try:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        owner = stream.read().strip()
        stream.close()
        return None, owner
    return stream, None


def serve(folder, port):
    held, _ = lock(folder)
    if held is None:
        print('The dashboard is already running.')
        return 0
    with held:
        alerts = Alerts(RUNTIME/'paper-live/forward.sqlite3', folder)
        server = make_server(PaperView(RUNTIME), alerts, port)
        held.truncate(0)
        held.write(str(os.getpid()))
        held.flush()
        for name in (signal.SIGINT, signal.SIGTERM):
            signal.signal(name, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
        alerts.start()
        print(f'Dashboard: http://127.0.0.1:{port}/  (Ctrl+C stops it and its alerts)', flush=True)
        try:
            server.serve_forever(poll_interval=.2)
        finally:
            server.server_close()
            alerts.close()
    return 0


def running(folder):
    held, owner = lock(folder)
    if held:
        held.close()
        return None
    return owner


def background(folder, port):
    if running(folder) is None:
        with open(os.open(folder/'dashboard.log', os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), 'w') as log:
            process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--port', str(port)], cwd=ROOT,
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        for _ in range(50):
            time.sleep(.2)
            if process.poll() is not None:
                print(f'The dashboard did not start. Details: {folder/"dashboard.log"}')
                return 1
            # Ask the page, not the lock: testing the lock could briefly take it from the new process.
            with socket.socket() as probe:
                if probe.connect_ex(('127.0.0.1', port)) == 0:
                    break
    print(f'Dashboard and order alerts are on: http://127.0.0.1:{port}/')
    webbrowser.open(f'http://127.0.0.1:{port}/')
    return 0


def stop(folder):
    owner = running(folder)
    if not owner or not owner.isdigit():
        print('The dashboard is not running.')
        return 0
    os.kill(int(owner), signal.SIGTERM)
    print('Dashboard and order alerts stopped. Paper trading is not affected.')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument('--background', action='store_true', help='Keep running after this window closes, and open the page')
    choice.add_argument('--stop', action='store_true', help='Stop the background dashboard')
    parser.add_argument('--port', type=int, default=PORT)
    args = parser.parse_args()
    folder = RUNTIME/'paper-dashboard'
    if args.stop:
        return stop(folder)
    return background(folder, args.port) if args.background else serve(folder, args.port)


if __name__ == '__main__':
    sys.exit(main())
