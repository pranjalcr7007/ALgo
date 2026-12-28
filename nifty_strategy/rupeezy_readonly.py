"""Restricted Rupeezy connectivity client: data reads and margin estimates only."""
import hashlib
import base64
import fcntl
import json
import math
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

import requests

BASE = 'https://vortex-api.rupeezy.in/v2'
GET_PATHS = frozenset({
    '/user/funds', '/user/profile/brokerage', '/trading/portfolio/holdings',
    '/trading/portfolio/positions', '/data/instruments', '/data/quotes', '/data/history',
    '/trading/orders',
    '/trading/trades', '/trading/orders/gtt',
    '/reports/trades/EQUITY', '/reports/trades/MTF', '/reports/mtf_interest',
    '/reports/turnover/summary/EQUITY',
})
POST_PATHS = frozenset({'/margins/order', '/margins/basket'})


class BrokerCheckError(RuntimeError):
    pass


def check_callback_binding(auth, app, expected_user):
    """Decoded claims can reject a mismatch, never authenticate an account."""
    parts=auth.split('.')
    if len(parts)!=3:
        return
    try:
        claims=json.loads(base64.urlsafe_b64decode(parts[1]+'='*(-len(parts[1])%4)))
    except (ValueError,UnicodeDecodeError):
        return
    if not isinstance(claims,dict):
        return
    if 'applicationId' in claims and claims['applicationId']!=app:
        raise BrokerCheckError('callback_application_mismatch')
    if 'sub' in claims and claims['sub']!=expected_user:
        raise BrokerCheckError('callback_account_mismatch')


def load_settings(path):
    path = Path(path)
    if path.stat().st_mode & 0o077:
        raise BrokerCheckError('credentials_file_permissions_not_private')
    try:
        data = json.loads(path.read_text())
        app, secret, callback = [data[k].strip() for k in ('application_id', 'api_secret', 'callback_url')]
        url = urlsplit(callback)
        auth = parse_qs(url.query).get('auth', [])
        if (not app or not secret or url.scheme != 'http' or url.hostname != '127.0.0.1'
                or url.port != 8766 or url.path != '/callback' or len(auth) != 1 or not auth[0]):
            raise ValueError
        applications = parse_qs(url.query).get('applicationId', [])
        if applications and applications != [app]:
            raise ValueError
    except (ValueError, KeyError, AttributeError, TypeError):
        raise BrokerCheckError('credentials_file_invalid') from None
    return app, secret, auth[0]


class RupeezyReadOnly:
    def __init__(self, secret, session=None):
        self._secret = secret
        self._token = None
        self._identity = None
        self._session = session or requests.Session()
        self._next_request = 0.
        self._rate_path = None

    def _pace(self):
        if self._rate_path is None:
            time.sleep(max(0, self._next_request - time.monotonic()))
            self._next_request = time.monotonic() + 1.05
            return
        # Shared session users must also share the REST request budget.
        fd = os.open(self._rate_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'r+') as handle:
            os.fchmod(handle.fileno(), 0o600)
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                state = json.loads(handle.read() or '{}')
            except ValueError:
                raise BrokerCheckError('session_rate_state_invalid') from None
            day = time.strftime('%Y-%m-%d', time.gmtime())
            count = state.get('requests', 0) if state.get('utc_day') == day else 0
            if count >= 45000:
                raise BrokerCheckError('conservative_daily_request_budget_reached')
            time.sleep(max(0, state.get('next_unix', 0) - time.time()))
            handle.seek(0)
            json.dump(dict(utc_day=day, requests=count + 1, next_unix=time.time() + 1.05), handle)
            handle.truncate()
            handle.flush()

    def _send(self, method, path, *, params=None, payload=None):
        self._pace()
        headers = {'x-api-key': self._secret}
        if self._token:
            headers['Authorization'] = 'Bearer ' + self._token
        try:
            response = self._session.request(method, BASE + path, headers=headers,
                params=params, json=payload, timeout=30, allow_redirects=False)
            if response.status_code != 200:
                raise BrokerCheckError(f'broker_http_{response.status_code}')
            result = response.json()
        except (requests.RequestException, ValueError):
            raise BrokerCheckError('network_or_response_error') from None
        if not isinstance(result, dict):
            raise BrokerCheckError('unexpected_response_shape')
        if path == '/data/history' and result.get('s') not in (None, 'ok', 'no_data'):
            message = str(result.get('message', result.get('errmsg', ''))).lower()
            reason = ('auth_code_invalid_or_expired' if 'token' in message
                and ('invalid' in message or 'expired' in message) else 'history_rejected_request')
            raise BrokerCheckError(reason)
        status = result.get('status')
        if isinstance(status, str):
            status = status.casefold()
        if status not in (None, 'success'):
            # Never include broker text: it may contain a credential or account identifier.
            message = str(result.get('message', '')).lower()
            reason = 'auth_code_invalid_or_expired' if 'token' in message and ('invalid' in message or 'expired' in message) else 'broker_rejected_request'
            if (reason == 'broker_rejected_request' and path == '/trading/portfolio/holdings'
                    and any(phrase in message for phrase in (
                        'no holdings', 'no holding', 'holdings not found', 'holding not found'))):
                # An error-shaped empty response is not proof that the account is flat.
                reason = 'holdings_empty_response_unconfirmed'
            elif (reason == 'broker_rejected_request' and path == '/trading/portfolio/holdings'
                    and any(phrase in message for phrase in ('no data found', 'no records found'))):
                reason = 'holdings_no_data_response_unconfirmed'
            raise BrokerCheckError(reason)
        return result

    def authenticate(self, app, auth, expected_user='AQ1411'):
        self._token = None
        self._identity = None
        check_callback_binding(auth,app,expected_user)
        checksum = hashlib.sha256((app + auth + self._secret).encode()).hexdigest()
        response = self._send('POST', '/user/session', payload={
            'applicationId': app, 'token': auth, 'checksum': checksum})
        return self._accept(response, app, expected_user)

    def authenticate_with_code(self, app, password, code, expected_user='AQ1411'):
        """Rupeezy's direct login. One call sends one login attempt; never retry it blindly."""
        self._token = None
        self._identity = None
        response = self._send('POST', '/user/login', payload={'client_code': expected_user,
            'password': password, 'totp': code, 'application_id': app})
        return self._accept(response, app, expected_user)

    def _accept(self, response, app, expected_user):
        account = response.get('data', {})
        if not isinstance(account, dict) or account.get('user_id') != expected_user:
            raise BrokerCheckError('unexpected_account')
        if not isinstance(account.get('access_token'), str) or not account['access_token']:
            raise BrokerCheckError('access_token_missing')
        self._token = account['access_token']
        summary = {'expected_account': True, 'trading_active': account.get('tradingActive'),
                'mtf_reported': 'MTF' in account.get('product_types', []),
                'exchanges': account.get('exchanges', [])}
        self._identity = dict(application_id=app, expected_user=expected_user, **summary)
        return summary

    def save_session(self, path):
        """Persist only an identity-verified session, never the API secret/callback."""
        if not self._token or not self._identity:
            raise BrokerCheckError('verified_session_required')
        path = Path(path)
        if path.is_symlink():
            raise BrokerCheckError('session_symlink_not_allowed')
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temporary = tempfile.mkstemp(prefix='.session-', dir=path.parent)
        try:
            with os.fdopen(fd, 'w') as handle:
                os.fchmod(handle.fileno(), 0o600)
                json.dump(dict(self._identity, access_token=self._token,
                    secret_fingerprint=hashlib.sha256(self._secret.encode()).hexdigest(),
                    saved_at_unix=time.time()), handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
            self._rate_path = path.parent / '.session-rate.json'
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def restore_session(self, path, app, expected_user='AQ1411'):
        self._token = None
        self._identity = None
        path = Path(path)
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise BrokerCheckError('session_file_not_private')
        try:
            data = json.loads(path.read_text())
            if (data['application_id'] != app or data['expected_user'] != expected_user
                    or data.get('expected_account') is not True
                    or data['secret_fingerprint'] != hashlib.sha256(self._secret.encode()).hexdigest()
                    or not isinstance(data['access_token'], str) or not data['access_token']):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise BrokerCheckError('session_file_invalid') from None
        self._token = data['access_token']
        self._rate_path = path.parent / '.session-rate.json'
        self._identity = {k: data[k] for k in ('application_id', 'expected_user', 'expected_account',
            'trading_active', 'mtf_reported', 'exchanges') if k in data}
        try:
            self.request('GET', '/user/funds')
        except BrokerCheckError:
            self._token = None
            self._identity = None
            raise
        return {'session_reused': True, 'expected_account': True,
                'trading_active': self._identity.get('trading_active'),
                'mtf_reported': self._identity.get('mtf_reported'),
                'account_flags_source': 'saved_verified_session_not_fresh_entitlement_check'}

    def request(self, method, path, *, params=None, payload=None):
        if not ((method == 'GET' and path in GET_PATHS) or (method == 'POST' and path in POST_PATHS)):
            raise BrokerCheckError('endpoint_not_read_only_allowlisted')
        if not self._token:
            raise BrokerCheckError('not_authenticated')
        return self._send(method, path, params=params, payload=payload)

    def close(self):
        self._token = None
        self._identity = None
        self._secret = None
        self._session.close()


def margin_payload(token, price, product, tick, quantity=1):
    if (isinstance(token, bool) or not isinstance(token, int) or token <= 0
            or type(quantity) is not int or quantity <= 0 or product not in {'MTF', 'DELIVERY'}
            or not math.isfinite(price) or price <= 0 or not math.isfinite(tick) or tick <= 0):
        raise BrokerCheckError('invalid_margin_estimate_inputs')
    return dict(token=token, exchange='NSE_EQ', transaction_type='BUY', product=product,
                variety='RL', quantity=quantity, price=round(math.ceil(price / tick - 1e-10) * tick, 8), mode='NEW')


def numeric_fields(data, fields):
    if not isinstance(data, dict):
        raise BrokerCheckError('unexpected_response_shape')
    return {k: float(data[k]) for k in fields if k in data and not isinstance(data[k], bool)
            and isinstance(data[k], (int, float)) and math.isfinite(data[k])}
