import json
import base64

import pytest

from nifty_strategy.rupeezy_readonly import BrokerCheckError, RupeezyReadOnly, load_settings, margin_payload


class Response:
    status_code = 200

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


class Session:
    def __init__(self, body):
        self.calls = []
        self.body = body

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return Response(self.body)

    def close(self):
        pass


@pytest.mark.parametrize('method,path', [
    ('POST', '/trading/orders'), ('PUT', '/trading/portfolio/positions'),
    ('DELETE', '/user/session'), ('GET', '/user/profile/banks'),
    ('GET', '/data/quotes?token=secret'), ('POST', '/margins/order/../trading/orders'),
])
def test_non_allowlisted_requests_never_reach_transport(method, path):
    session = Session({})
    client = RupeezyReadOnly('secret', session)
    with pytest.raises(BrokerCheckError, match='not_read_only'):
        client.request(method, path)
    assert session.calls == []


def test_expected_account_is_checked_before_followup_reads():
    session = Session({'status': 'success', 'data': {'user_id': 'OTHER', 'access_token': 'secret-token'}})
    client = RupeezyReadOnly('secret', session)
    with pytest.raises(BrokerCheckError, match='unexpected_account'):
        client.authenticate('app', 'auth')
    with pytest.raises(BrokerCheckError, match='not_authenticated'):
        client.request('GET', '/user/funds')
    assert len(session.calls) == 1
    assert session.calls[0][2]['allow_redirects'] is False


def test_auth_summary_does_not_return_credentials():
    session = Session({'status': 'success', 'data': {'user_id': 'AQ1411', 'access_token': 'private-token',
        'tradingActive': True, 'product_types': ['MTF'], 'exchanges': ['NSE_EQ'], 'email': 'private'}})
    client = RupeezyReadOnly('private-secret', session)
    summary = client.authenticate('app', 'auth')
    assert summary['mtf_reported'] is True
    assert 'private' not in json.dumps(summary)
    client.close()
    assert client._token is None and client._secret is None


def test_broker_error_text_is_not_printed_in_exception():
    client = RupeezyReadOnly('secret', Session({'status': 'error', 'message': 'invalid token private-token'}))
    with pytest.raises(BrokerCheckError) as error:
        client.authenticate('app', 'auth')
    assert str(error.value) == 'auth_code_invalid_or_expired'


@pytest.mark.parametrize('claims,reason', [
    ({'applicationId':'other-app','sub':'AQ1411'},'callback_application_mismatch'),
    ({'applicationId':'app','sub':'OTHER'},'callback_account_mismatch')])
def test_callback_mismatch_fails_before_token_exchange(claims,reason):
    payload=base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
    session=Session({})
    client=RupeezyReadOnly('private-secret',session)
    with pytest.raises(BrokerCheckError,match=reason):
        client.authenticate('app','header.'+payload+'.signature')
    assert not session.calls
    assert client._token is None


def test_matching_decoded_claims_still_need_broker_authentication():
    payload=base64.urlsafe_b64encode(json.dumps({'applicationId':'app','sub':'AQ1411'}).encode()).decode().rstrip('=')
    session=Session({'status':'error','message':'invalid token private-value'})
    client=RupeezyReadOnly('private-secret',session)
    with pytest.raises(BrokerCheckError,match='auth_code_invalid_or_expired'):
        client.authenticate('app','header.'+payload+'.signature')
    assert len(session.calls)==1
    assert client._token is None


@pytest.mark.parametrize('message',['No holdings found','No holding available','Holdings not found'])
def test_error_shaped_empty_holdings_stays_unconfirmed_without_echoing_broker_text(message):
    client = RupeezyReadOnly('secret',Session({'status':'failure','message':message+' private-token'}))
    client._token = 'test-token'
    with pytest.raises(BrokerCheckError) as error:
        client.request('GET','/trading/portfolio/holdings')
    assert str(error.value)=='holdings_empty_response_unconfirmed'
    client.close()


def test_holdings_permission_errors_and_other_endpoint_errors_are_not_empty_holdings():
    client = RupeezyReadOnly('secret',Session({'status':'error','message':'Permission denied'}))
    client._token = 'test-token'
    with pytest.raises(BrokerCheckError,match='broker_rejected_request'):
        client.request('GET','/trading/portfolio/holdings')
    client.close()
    client = RupeezyReadOnly('secret',Session({'status':'failure','message':'No holdings found'}))
    client._token = 'test-token'
    with pytest.raises(BrokerCheckError,match='broker_rejected_request'):
        client.request('GET','/user/funds')
    client.close()


def test_explicit_successful_empty_holdings_remains_valid():
    client = RupeezyReadOnly('secret',Session({'status':'success','data':[]}))
    client._token = 'test-token'
    assert client.request('GET','/trading/portfolio/holdings')['data']==[]
    client.close()


@pytest.mark.parametrize('marker',['Success','SUCCESS'])
def test_success_marker_case_variants_do_not_reject_valid_holdings(marker):
    body={'status':marker,'data':[{'isin':'TESTISIN'}]}
    client = RupeezyReadOnly('secret',Session(body))
    client._token = 'test-token'
    assert client.request('GET','/trading/portfolio/holdings')==body
    client.close()


@pytest.mark.parametrize('marker',['Error','ERROR','Failure'])
def test_case_tolerance_never_promotes_an_error_response(marker):
    client = RupeezyReadOnly('secret',Session({'status':marker,'data':[]}))
    client._token = 'test-token'
    with pytest.raises(BrokerCheckError,match='broker_rejected_request'):
        client.request('GET','/trading/portfolio/holdings')
    client.close()


@pytest.mark.parametrize('message',['No Data Found','No records found'])
def test_no_data_error_does_not_certify_an_empty_account(message):
    client = RupeezyReadOnly('secret',Session({'status':'failure','message':message}))
    client._token = 'test-token'
    with pytest.raises(BrokerCheckError,match='holdings_no_data_response_unconfirmed'):
        client.request('GET','/trading/portfolio/holdings')
    client.close()


def test_private_file_permissions_and_callback_application(tmp_path):
    path = tmp_path / 'login.json'
    path.write_text(json.dumps(dict(application_id='app', api_secret='secret',
        callback_url='http://127.0.0.1:8766/callback?auth=abc&applicationId=app')))
    path.chmod(0o644)
    with pytest.raises(BrokerCheckError, match='permissions'):
        load_settings(path)
    path.chmod(0o600)
    assert load_settings(path) == ('app', 'secret', 'abc')
    data = json.loads(path.read_text())
    data['callback_url'] += '&applicationId=other'
    path.write_text(json.dumps(data))
    with pytest.raises(BrokerCheckError, match='invalid'):
        load_settings(path)


def test_margin_estimate_is_tick_rounded_and_contains_no_order_submission():
    payload = margin_payload(22, 1122.351, 'MTF', .05)
    assert payload['price'] == pytest.approx(1122.40)
    assert payload['quantity'] == 1 and payload['mode'] == 'NEW'
    with pytest.raises(BrokerCheckError):
        margin_payload(22, 0., 'MTF', .05)


def test_preflight_offline_mapping_and_private_report(tmp_path, monkeypatch, capsys):
    from scripts import rupeezy_preflight as runner

    monkeypatch.chdir(tmp_path)
    (tmp_path / 'data/canonical/reference').mkdir(parents=True)
    (tmp_path / 'data/canonical/reference/universe.csv').write_text('symbol,isin\nRELIANCE,ISINTEST\n')
    csv = ('exchange,token,symbol,tick,lot_size,series,eligibility,isin_code,instrument_name\n'
           'NSE_EQ,2885,RELIANCE,10,1,EQ,1,ISINTEST,EQUITIES\n')

    class MasterResponse:
        text = csv
        content = csv.encode()

        def raise_for_status(self):
            pass

    class Client:
        def __init__(self, secret):
            pass

        def authenticate(self, app, auth):
            return {'expected_account': True, 'trading_active': True, 'mtf_reported': True}

        def request(self, method, path, **kwargs):
            bodies = {
                '/user/funds': {'nse': {'deposit': 5000, 'net_available': 5000}},
                '/trading/portfolio/holdings': {'data': []},
                '/trading/portfolio/positions': {'data': {'net': []}},
                '/user/profile/brokerage': {'data': {}},
                '/data/quotes': {'data': {'NSE_EQ-2885': {'last_trade_price': 1206.5}}},
                '/margins/order': {'required_margin': 242},
                '/trading/orders': {'orders': []},
            }
            return bodies[path]

        def close(self):
            pass

    monkeypatch.setattr(runner.requests, 'get', lambda *a, **k: MasterResponse())
    monkeypatch.setattr(runner, 'RupeezyReadOnly', Client)
    monkeypatch.setattr(runner, 'load_settings', lambda p: ('app', 'private-secret', 'private-auth'))
    monkeypatch.setattr(runner.sys, 'argv', ['preflight', '--symbols', 'RELIANCE'])
    assert runner.main() == 0
    path = next((tmp_path / 'runtime/rupeezy/preflight').glob('*/summary.json'))
    report = json.loads(path.read_text())
    assert report['checks']['stock_mapping']['verified_isin_matches'] == 1
    assert report['orders_sent'] == 0 and report['access_token_persisted'] is False
    assert not path.stat().st_mode & 0o077
    assert 'private-secret' not in capsys.readouterr().out
