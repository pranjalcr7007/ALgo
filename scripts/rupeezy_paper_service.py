"""Keep paper trading running 24/7 on a Mac. Simulated money; never sends orders.

`install` adds a macOS login item that starts by itself, and again after a crash or a
restart. Each trading day it checks the Rupeezy login from 8:05, opens the login page and
shows a notification when a new one is needed, then runs `rupeezy_paper.py run`. It also keeps the
dashboard and its order alerts on. You log in yourself, unless you turn on automatic login
with scripts/rupeezy_autologin.py.
"""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import plistlib
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nifty_strategy.live_market_data import atomic_json
from nifty_strategy.paper_alerts import Alerts
from nifty_strategy.paper_session import CLOSE, OPEN
from nifty_strategy.rupeezy_readonly import BrokerCheckError, load_settings
from nifty_strategy.runtime_supervisor import RuntimeLease
from nifty_strategy.strategy import TZ
from scripts import refresh_quarterly_results, rupeezy_autologin
from scripts.rupeezy_connect import PORT, finish_login, login_url, modified, wait_for_callback
from scripts.rupeezy_paper import JOURNAL, LOGIN_ERRORS, LOGIN_EXIT, RUNNING_EXIT, RUNTIME, connect, now_ist, paper_calendar, python

LABEL = 'com.algo.paper-trading'
PLIST = Path.home()/'Library/LaunchAgents'/(LABEL+'.plist')
STATE, LOG = RUNTIME/'paper-service/service.local.json', RUNTIME/'paper-service/service.log'
# Rupeezy sessions end at about 8:00, so an earlier check would pass and then fail.
START, CATCH_UP = pd.Timedelta(hours=8, minutes=5), CLOSE+pd.Timedelta(minutes=15)


def plan(calendar, now, caught_up):
    """What to do now: trade, catch_up, or wait, with the time the wait ends."""
    days, today = calendar.sessions, now.normalize()
    if today.tz_localize(None) in days:
        if now < today+START:
            return 'wait', today+START
        if now < today+CLOSE:
            return 'trade', None
        if caught_up != str(today.date()):
            return ('catch_up', None) if now >= today+CATCH_UP else ('wait', today+CATCH_UP)
    later = days[days > today.tz_localize(None)]
    return 'wait', later[0].tz_localize(TZ)+START if len(later) else None


def notify(text):
    """Queue an alert; the dashboard sends it to the devices that are turned on there."""
    now = now_ist()
    print(f'{now:%Y-%m-%d %H:%M} {text}', flush=True)
    try:
        Alerts(JOURNAL, RUNTIME/'paper-dashboard').add('service:'+uuid.uuid4().hex, 'Paper trading', text, now)
    except (sqlite3.Error, OSError, ValueError) as exc:
        print(f'The alert could not be queued: {type(exc).__name__}', flush=True)


def open_page(url):
    if sys.platform == 'darwin':
        subprocess.run(['open', url], check=False, timeout=20)


def awake(flag):
    return subprocess.Popen(['caffeinate', flag, '-w', str(os.getpid())]) if sys.platform == 'darwin' else None


class Service:
    def __init__(self, calendar, *, clock=now_ist, folder=RUNTIME, port=PORT):
        self.calendar, self.clock, self.folder, self.port = calendar, clock, folder, port
        self.stop, self.child, self.caught_up, self.failures = threading.Event(), None, None, 0

    def state(self, name, detail=''):
        STATE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic_json(STATE, dict(as_of=self.clock().isoformat(), pid=os.getpid(), state=name, detail=detail))

    def login_state(self):
        """ready, login (a new sign-in is needed), key (no usable API key) or offline (try again)."""
        try:
            load_settings(self.folder/'login.local.json')
        except (BrokerCheckError, OSError):
            return 'key'
        try:
            connect().close()
        except BrokerCheckError as exc:
            return 'login' if str(exc) in LOGIN_ERRORS else 'offline'
        return 'ready'

    def next_reminder(self, now):
        return now+pd.Timedelta(minutes=10 if now < now.normalize()+OPEN+pd.Timedelta(minutes=15) else 60)

    def wait_for_login(self):
        """Listen for the browser redirect until a login works or the market closes."""
        app, secret, _ = load_settings(self.folder/'login.local.json')
        session = self.folder/'session.local.json'
        before, day = modified(session), self.clock().normalize()
        self.state('waiting_for_login')
        try:
            server = HTTPServer(('127.0.0.1', self.port), BaseHTTPRequestHandler)
        except OSError:
            # rupeezy_connect.py is open in Terminal; its login is picked up here too.
            self.stop.wait(5)
            return
        with server:
            open_page(login_url(app))
            remind = self.clock()
            while not self.stop.is_set() and self.clock() < day+CLOSE:
                if self.clock() >= remind:
                    notify('Please log in to Rupeezy in the browser on your Mac. Paper trading starts after that.')
                    remind = self.next_reminder(self.clock())
                callback = wait_for_callback(server, 5)
                if callback:
                    try:
                        finish_login(self.folder, app, secret, callback)
                        notify('Rupeezy login received.')
                        return
                    except BrokerCheckError as exc:
                        notify(f'Rupeezy login failed ({exc}). Please try again.')
                        open_page(login_url(app))
                if modified(session) != before:
                    return

    def launch(self, *arguments):
        self.child = subprocess.Popen(python('rupeezy_paper.py', *arguments), cwd=ROOT)
        try:
            while self.child.poll() is None:
                if self.stop.is_set():
                    self.child.terminate()
                    try:
                        self.child.wait(timeout=130)
                    except subprocess.TimeoutExpired:
                        self.child.kill()
                        self.child.wait()
                self.stop.wait(1)
            return self.child.returncode
        finally:
            self.child = None

    def trade(self):
        ready = self.login_state()
        if ready == 'key':
            self.state('api_key_needed')
            notify('The Rupeezy API key is missing. Run scripts/rupeezy_connect.py in Terminal.')
            self.stop.wait(600)
        elif ready == 'offline':
            self.state('offline')
            self.stop.wait(60)
        elif ready == 'login':
            result = rupeezy_autologin.attempt(self.folder, self.clock())
            if result == 'ok':
                notify('Logged in to Rupeezy automatically.')
                return
            if result == 'rejected':
                notify('Rupeezy refused the automatic login, so it is now off.')
            self.wait_for_login()
        else:
            self.state('trading')
            day = str(self.clock().date())
            code = self.launch('run')
            if code == 0:
                self.failures = 0
                if self.clock() >= pd.Timestamp(day, tz=TZ)+CATCH_UP:
                    self.caught_up = day
            elif code not in (LOGIN_EXIT, RUNNING_EXIT) and not self.stop.is_set():
                self.failures += 1
                if self.failures in (3, 20):
                    notify('Paper trading keeps stopping. It will keep trying; please check the log.')
            if not self.stop.is_set():
                self.stop.wait(5 if code in (0, LOGIN_EXIT) else 60)

    def step(self):
        action, until = plan(self.calendar, self.clock(), self.caught_up)
        if action == 'trade':
            keep = awake('-i')
            try:
                self.trade()
            finally:
                if keep:
                    keep.terminate()
                    keep.wait()
        elif action == 'catch_up':
            # Only after a day that `run` did not finish. The next morning's run also catches up.
            self.state('saving_prices')
            self.caught_up = str(self.clock().date())
            if self.login_state() == 'ready':
                self.launch('history', '--once')
        else:
            self.state('waiting', 'No later trading day in the calendar' if until is None else f'Next start {until:%a %d %b %H:%M}')
            self.stop.wait(30)  # Short waits, because a sleeping Mac pauses longer ones.

    def dashboard(self):
        """Run the dashboard whenever no other copy is running."""
        process = None
        while not self.stop.is_set():
            if process is None or process.poll() is not None:
                process = subprocess.Popen([sys.executable, str(ROOT/'scripts/paper_dashboard.py')], cwd=ROOT,
                    stdout=subprocess.DEVNULL)
            self.stop.wait(300)
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=20)

    def results(self):
        """Add new quarterly results once a day from 8:05, before the session reads them."""
        done, tries = None, 0
        while not self.stop.is_set():
            now = self.clock()
            day = str(now.date())
            if day != done and now >= now.normalize()+START and refresh_quarterly_results.ready():
                tries += 1
                ok = self.refresh()
                if ok or tries == 3:
                    done, tries = day, 0
                    last = refresh_quarterly_results.last_success()
                    if not ok and not self.stop.is_set() and (last is None or (now.tz_localize(None)-last).days >= 3):
                        notify('The quarterly results have not refreshed for 3 days. Trading continues with the older file.')
                else:
                    self.stop.wait(1800)
            self.stop.wait(60)

    def refresh(self, limit=2400):
        process = subprocess.Popen(['nice', '-n', '15', sys.executable, str(ROOT/'scripts/refresh_quarterly_results.py')],
            cwd=ROOT, start_new_session=True)
        end = time.monotonic()+limit
        while process.poll() is None and not self.stop.is_set() and time.monotonic() < end:
            self.stop.wait(1)
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=20)
        return process.returncode == 0

    def serve(self):
        for name in (signal.SIGINT, signal.SIGTERM):
            signal.signal(name, lambda *_: self.stop.set())
        awake('-s')  # Applies only on mains power.
        threads = [threading.Thread(target=self.dashboard), threading.Thread(target=self.results)]
        for thread in threads:
            thread.start()
        try:
            while not self.stop.is_set():
                self.step()
        finally:
            self.stop.set()
            for thread in threads:
                thread.join(timeout=30)
        self.state('stopped')
        return 0


def launchctl(*arguments):
    return subprocess.run(['launchctl', *arguments], capture_output=True, text=True)


def definition(executable=sys.executable):
    return dict(Label=LABEL, ProgramArguments=[executable, str(Path(__file__).resolve()), 'serve'], WorkingDirectory=str(ROOT),
        RunAtLoad=True, KeepAlive=True, ThrottleInterval=30, ExitTimeOut=150, ProcessType='Interactive',
        StandardOutPath=str(LOG), StandardErrorPath=str(LOG))


def uninstall():
    domain = f'gui/{os.getuid()}'
    launchctl('bootout', f'{domain}/{LABEL}')
    for _ in range(160):  # A running session is given time to close its records.
        if launchctl('print', f'{domain}/{LABEL}').returncode:
            break
        time.sleep(1)
    else:
        print('The service has not stopped yet.')
        return 2
    PLIST.unlink(missing_ok=True)
    return 0


def install():
    load_settings(RUNTIME/'login.local.json')
    if uninstall():
        return 2
    LOG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps(definition()))
    result = launchctl('bootstrap', f'gui/{os.getuid()}', str(PLIST))
    if result.returncode:
        PLIST.unlink(missing_ok=True)
        print('macOS did not start the service:', result.stderr.strip())
        return 2
    print('Installed. It starts by itself, and again after a crash or when you log in to this Mac.')
    return 0


def status():
    loaded = sys.platform == 'darwin' and not launchctl('print', f'gui/{os.getuid()}/{LABEL}').returncode
    print('Service installed and loaded.' if loaded else 'Service is not loaded.')
    if STATE.exists():
        print(json.dumps(json.loads(STATE.read_text()), indent=2))
    return 0 if loaded else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['install', 'uninstall', 'status', 'serve'])
    command = parser.parse_args().command
    if command in ('install', 'uninstall') and sys.platform != 'darwin':
        parser.error('The service needs macOS')
    if command == 'serve':
        try:
            lease = RuntimeLease(RUNTIME/'paper-service', 'live-paper').__enter__()
        except ValueError:
            print('The service is already running.')
            return RUNNING_EXIT
        try:
            return Service(paper_calendar()).serve()
        finally:
            lease.__exit__(None, None, None)
    code = dict(install=install, uninstall=uninstall, status=status)[command]()
    if command == 'uninstall' and not code:
        print('Removed. Paper trading no longer starts by itself.')
    return code


if __name__ == '__main__':
    raise SystemExit(main())
