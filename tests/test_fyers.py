from types import SimpleNamespace
import json
import pandas as pd
import pytest
from nifty_strategy import fyers
from nifty_strategy.data import read_symbol


@pytest.fixture
def auth(monkeypatch):
    monkeypatch.setenv('FYERS_APP_ID','test-app-100')
    monkeypatch.setenv('FYERS_ACCESS_TOKEN','secret-test-token')
    monkeypatch.setattr(fyers.time,'sleep',lambda _:None)


def test_history_wire_format(auth,monkeypatch):
    def fake_get(url,params,headers,timeout):
        assert url.endswith('/data/history')
        assert params['resolution']=='1'
        assert headers['Authorization']=='test-app-100:secret-test-token'
        return SimpleNamespace(status_code=200,json=lambda:{'s':'ok','candles':[]})
    monkeypatch.setattr(fyers.requests,'get',fake_get)
    assert fyers.history({'resolution':'1'})==[]


def test_api_error_never_becomes_empty_success(auth,monkeypatch):
    monkeypatch.setattr(fyers.requests,'get',lambda *a,**k:SimpleNamespace(status_code=200,json=lambda:{'s':'error','code':-300,'message':'secret-test-token'}))
    with pytest.raises(RuntimeError) as error:
        fyers.history({})
    assert 'secret-test-token' not in str(error.value)


def test_rate_limit_retry(auth,monkeypatch):
    replies=iter([SimpleNamespace(status_code=429),SimpleNamespace(status_code=200,json=lambda:{'s':'ok','candles':[]})])
    monkeypatch.setattr(fyers.requests,'get',lambda *a,**k:next(replies))
    assert fyers.history({})==[]


def test_auth_failure_stops(auth,monkeypatch):
    monkeypatch.setattr(fyers.requests,'get',lambda *a,**k:SimpleNamespace(status_code=401))
    with pytest.raises(PermissionError):
        fyers.history({})


def test_download_epoch_conversion_chunks_and_resume(auth,monkeypatch,tmp_path):
    calls=[]
    def fake_history(params):
        calls.append(params)
        stamp=int(pd.Timestamp(params['range_from']+' 09:15',tz='Asia/Kolkata').timestamp())
        return [[stamp,100,101,99,100,1000],[stamp,100,101,99,100,1200]]
    monkeypatch.setattr(fyers,'history',fake_history)
    u=pd.DataFrame({'symbol':['RELIANCE']})
    fyers.download_fyers(tmp_path,u,'2025-01-01','2025-04-10')
    assert len(calls)==2
    assert calls[0]['range_to']=='2025-04-05'
    assert calls[1]['range_from']=='2025-04-06'
    data=read_symbol(tmp_path,'RELIANCE')
    assert len(data)==2 and data.index[0].hour==9 and data.index[0].minute==15
    assert data.volume.iloc[0]==1200
    fyers.download_fyers(tmp_path,u,'2025-01-01','2025-04-10')
    assert len(calls)==2


def test_cache_rejects_provider_mixing(auth,tmp_path):
    (tmp_path/'provider.json').write_text(json.dumps({'provider':'upstox'}))
    with pytest.raises(ValueError,match='another provider'):
        fyers.download_fyers(tmp_path,pd.DataFrame({'symbol':['A']}),'2025-01-01','2025-01-01')


def test_existing_token_file(monkeypatch,tmp_path):
    p=tmp_path/'token.txt'
    p.write_text('example-token\n')
    monkeypatch.setenv('FYERS_APP_ID','app-100')
    monkeypatch.delenv('FYERS_ACCESS_TOKEN',raising=False)
    monkeypatch.setenv('FYERS_ACCESS_TOKEN_FILE',str(p))
    assert fyers.credentials()==('app-100','example-token')


def test_drop_unfinished_candle(auth,monkeypatch,tmp_path):
    now=pd.Timestamp.now(tz='Asia/Kolkata')
    future=now.normalize()+pd.Timedelta(days=1,hours=9,minutes=15)
    monkeypatch.setattr(fyers,'history',lambda p:[[int(future.timestamp()),100,101,99,100,10]])
    fyers.download_fyers(tmp_path,pd.DataFrame({'symbol':['A']}),str(future.date()),str(future.date()))
    assert not list(tmp_path.glob('*/*.parquet'))


def test_universe_archive_method(monkeypatch,tmp_path):
    csv='Symbol,ISIN Code\n'+'\n'.join(f'S{i},INE{i}' for i in range(500))
    monkeypatch.setattr(fyers,'get',lambda url:SimpleNamespace(text=csv))
    result=fyers.fetch_fyers_universe(tmp_path/'universe.csv')
    assert len(result)==500
    assert result.fyers_symbol.iloc[0]=='NSE:S0-EQ'


def test_cli_routes_fyers_default(auth,monkeypatch,tmp_path):
    import sys
    from nifty_strategy import cli
    u=tmp_path/'universe.csv'
    u.write_text('symbol\nRELIANCE\n')
    calls=[]
    monkeypatch.setattr(cli,'download_fyers',lambda *a:calls.append(a))
    monkeypatch.setattr(sys,'argv',['nifty','download','--universe',str(u),'--start','2025-01-01','--end','2025-01-02'])
    cli.main()
    assert len(calls)==1


def test_outside_session_retained_in_audit(auth,monkeypatch,tmp_path):
    def candle(time):
        return [int(pd.Timestamp('2025-01-02 '+time,tz='Asia/Kolkata').timestamp()),100,101,99,100,10]
    monkeypatch.setattr(fyers,'history',lambda p:[candle('09:15'),candle('15:30'),candle('18:00')])
    fyers.download_fyers(tmp_path,pd.DataFrame({'symbol':['A']}),'2025-01-02','2025-01-02')
    assert len(read_symbol(tmp_path,'A'))==1
    assert len(pd.read_parquet(tmp_path/'excluded_candles.parquet'))==2


def test_invalid_regular_candles_retained_in_audit(auth,monkeypatch,tmp_path):
    stamp = lambda time: int(pd.Timestamp('2025-01-02 '+time,tz='Asia/Kolkata').timestamp())
    monkeypatch.setattr(fyers,'history',lambda p:[
        [stamp('09:15'),100,101,99,100,10],
        [stamp('09:16'),100,98,99,100,10],
    ])
    fyers.download_fyers(tmp_path,pd.DataFrame({'symbol':['A']}),'2025-01-02','2025-01-02')
    assert len(read_symbol(tmp_path,'A'))==1
    audit = pd.read_parquet(tmp_path/'excluded_candles.parquet')
    assert len(audit)==1
    assert audit.reason.iloc[0]=="invalid_ohlcv"
