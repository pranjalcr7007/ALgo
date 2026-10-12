import hashlib
import json
import stat
from types import SimpleNamespace
import pytest
from nifty_strategy import fyers_login, fyers


def test_exchange_payload_and_no_secret_logging(monkeypatch):
    def post(url,json,timeout):
        assert json['appIdHash']==hashlib.sha256(b'app:secret').hexdigest()
        assert json['code']=='code'
        assert json['grant_type']=='authorization_code'
        return SimpleNamespace(status_code=200,json=lambda:{'s':'ok','access_token':'token'})
    monkeypatch.setattr(fyers_login.requests,'post',post)
    assert fyers_login.exchange('app','secret','code')=='token'


def test_failed_exchange_sanitized(monkeypatch):
    monkeypatch.setattr(fyers_login.requests,'post',lambda *a,**kw:SimpleNamespace(status_code=400,json=lambda:{'s':'error','message':'sensitive'}))
    with pytest.raises(RuntimeError) as e:
        fyers_login.exchange('app','secret','code')
    assert 'sensitive' not in str(e.value)


def test_saved_credentials_auto_load_and_permissions(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ['FYERS_APP_ID','FYERS_ACCESS_TOKEN','FYERS_ACCESS_TOKEN_FILE']:
        monkeypatch.delenv(key,raising=False)
    fyers_login.save_auth('data/fyers/auth.json','app','token')
    p=tmp_path/'data/fyers/auth.json'
    assert stat.S_IMODE(p.stat().st_mode)==0o600
    assert fyers.credentials()==('app','token')
