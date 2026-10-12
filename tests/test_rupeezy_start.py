import sys

import pandas as pd
import pytest

from scripts import rupeezy_start
from scripts.rupeezy_refresh_loop import refresh_one
from tests.test_live_market_data import NOW,sources


def test_operator_launcher_rejects_agent_execution_before_starting_any_process(monkeypatch):
    monkeypatch.setattr(sys,'argv',['rupeezy_start.py','--execute'])
    monkeypatch.setattr(sys.stdin,'isatty',lambda:False)
    monkeypatch.setattr(rupeezy_start.subprocess,'run',lambda *a,**k:pytest.fail('No process launches'))
    with pytest.raises(SystemExit) as result:rupeezy_start.main()
    assert result.value.code==2


def test_refresh_uses_broker_ticker_and_only_observed_completed_minutes(monkeypatch):
    import scripts.rupeezy_refresh_loop as module
    frames,_=sources()
    calls=[]
    class Client:
        def request(self,method,path,params):
            calls.append((method,path,params));return {'s':'ok'}
    class Cache:
        catalog={'stocks':{'TEST':{'last':str(frames.index[-1])}}}
        def ingest(self,category,symbol,frame,**kwargs):
            assert category=='stocks' and symbol=='TEST'
            assert frame.equals(frames) and kwargs['source']=='rupeezy_history'
            return {'rows':len(frame)}
    monkeypatch.setattr(module,'history_frame',lambda *args:frames)
    result=refresh_one(Client(),Cache(),'stocks','TEST',{'ticker':'NSE:TEST'},now=NOW)
    assert result['rows']==len(frames)
    assert calls[0][0:2]==('GET','/data/history') and calls[0][2]['ticker']=='NSE:TEST'
    assert calls[0][2]['to']==int(NOW.floor('min').timestamp())
