"""Optional automatic Rupeezy login. The password and code key stay in the Mac's Keychain.

`setup` lets macOS ask for both itself, so they never pass through this script's arguments,
files or logs. While you are logged in to the Mac, other programs you run can also read
them, so anyone with access to your unlocked Mac could log in to your broker account.

At most one login is attempted a day. If Rupeezy refuses it, automatic login turns itself
off, because repeated failures could lock the account. `off` deletes both secrets.
"""
import argparse
import base64
import binascii
import hashlib
import hmac
import json
from pathlib import Path
import struct
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd
from nifty_strategy.live_market_data import atomic_json
from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly, load_settings
from nifty_strategy.strategy import TZ

RUNTIME = ROOT/'runtime/rupeezy'
STATE = 'auto-login.local.json'
PASSWORD, KEY = 'algo-rupeezy-password', 'algo-rupeezy-code-key'
ACCOUNT = 'algo-paper-trading'
SECURITY = '/usr/bin/security'


def one_time_code(key, at):
    """Standard six-digit authenticator code (RFC 6238). Accepts the key or its otpauth:// link."""
    if key.strip().lower().startswith('otpauth://'):
        key = parse_qs(urlsplit(key.strip()).query).get('secret', [''])[0]
    text = ''.join(key.split()).replace('-', '').upper().rstrip('=')
    try:
        secret = base64.b32decode(text+'='*(-len(text) % 8))
    except (binascii.Error, ValueError):
        raise ValueError('The code key is not valid') from None
    if len(secret) < 10:
        raise ValueError('The code key is not valid')
    digest = hmac.new(secret, struct.pack('>Q', int(at)//30), hashlib.sha1).digest()
    start = digest[-1] & 15
    return f'{(struct.unpack(">I", digest[start:start+4])[0] & 0x7fffffff) % 1_000_000:06d}'


def read_secret(name):
    result = subprocess.run([SECURITY, 'find-generic-password', '-a', ACCOUNT, '-s', name, '-w'], capture_output=True, text=True, timeout=30)
    if result.returncode or not result.stdout.strip('\n'):
        raise ValueError('A Keychain item is missing or locked')
    return result.stdout.rstrip('\n')


def read_state(folder):
    path = folder/STATE
    return json.loads(path.read_text()) if path.exists() else dict(on=False)


def attempt(folder, now, *, read=read_secret, client_type=RupeezyReadOnly, clock=time.time, sleep=time.sleep):
    """off, used (already tried today), ok, rejected (now turned off) or failed (try again tomorrow)."""
    state, day = read_state(folder), str(now.date())
    if not state.get('on'):
        return 'off'
    if state.get('last_attempt') == day:
        return 'used'
    client = None
    try:
        app, secret, _ = load_settings(folder/'login.local.json')
        password, key = read(PASSWORD), read(KEY)
        if clock() % 30 > 25:
            sleep(6)  # A code about to change could arrive too late.
        code = one_time_code(key, clock())
        # Saved before sending, so a crash or restart cannot cause a second attempt.
        atomic_json(folder/STATE, dict(state, last_attempt=day, last_result='sent'))
        client = client_type(secret)
        client.authenticate_with_code(app, password, code)
        client.save_session(folder/'session.local.json')
        result = 'ok'
    except BrokerCheckError as exc:
        reason = str(exc)
        unsure = reason.startswith('broker_http_5') or reason in ('broker_http_429', 'network_or_response_error')
        result = 'failed' if unsure else 'rejected'
    except (ValueError, OSError, subprocess.SubprocessError):
        result = 'failed'
    finally:
        if client:
            client.close()
    atomic_json(folder/STATE, dict(on=result != 'rejected', last_attempt=day, last_result=result))
    return result


def store(name, label):
    # With -w last, macOS asks for the value itself, twice, without showing it.
    return subprocess.run([SECURITY, 'add-generic-password', '-a', ACCOUNT, '-s', name, '-l', label, '-U', '-w']).returncode == 0


def delete():
    for name in (PASSWORD, KEY):
        subprocess.run([SECURITY, 'delete-generic-password', '-a', ACCOUNT, '-s', name], capture_output=True)


def setup(folder):
    load_settings(folder/'login.local.json')
    print('macOS will ask for each value twice and will not show what you type or paste.')
    print('\n1 of 2: your Rupeezy password')
    good = store(PASSWORD, 'Rupeezy password (paper trading login)')
    if good:
        print('\n2 of 2: the setup key for your Rupeezy login codes (the long key, not a 6-digit code)')
        good = store(KEY, 'Rupeezy code key (paper trading login)')
    try:
        code = one_time_code(read_secret(KEY), time.time()) if good else None
    except ValueError as exc:
        print(exc)
        code = None
    if code is None or input(f'\nDoes your authenticator app show {code} for Rupeezy now? Type yes or no: ').strip().lower() != 'yes':
        delete()
        atomic_json(folder/STATE, dict(on=False))
        print('Nothing was saved. Automatic login is off.')
        return 2
    atomic_json(folder/STATE, dict(on=True))
    print('Automatic login is on. It has not been tried yet: run the test command after market hours, or wait for the next login.')
    return 0


def test(folder):
    now = pd.Timestamp.now(tz=TZ)
    minutes = now.hour*60+now.minute
    if now.dayofweek < 5 and 8*60 <= minutes < 16*60+30:
        print('Please test after 4:30 PM, so the running session is not disturbed.')
        return 2
    result = attempt(folder, now)
    print(dict(ok='It works. The new session is saved.', off='Automatic login is off. Run setup first.',
        used='A login was already tried today. Please try tomorrow.',
        rejected='Rupeezy refused the login, so automatic login is now off. Check the details, then run setup again.',
        failed='The login did not finish. It stays on, but will not try again today.')[result])
    return 0 if result == 'ok' else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['setup', 'test', 'status', 'off'])
    command = parser.parse_args().command
    if command == 'status':
        state = read_state(RUNTIME)
        print('Automatic login is', 'on.' if state.get('on') else 'off.', 'Last attempt:', state.get('last_attempt', 'none'), state.get('last_result', ''))
        return 0
    if sys.platform != 'darwin':
        parser.error('Automatic login needs the Mac Keychain')
    if command == 'off':
        delete()
        atomic_json(RUNTIME/STATE, dict(on=False))
        print('Automatic login is off, and both secrets are deleted from the Keychain.')
        return 0
    if command == 'setup' and not sys.stdin.isatty():
        parser.error('Run this yourself in Terminal so the secrets stay hidden')
    return dict(setup=setup, test=test)[command](RUNTIME)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (BrokerCheckError, FileNotFoundError):
        print('Run scripts/rupeezy_connect.py once first, to save the API key.')
        raise SystemExit(2) from None
