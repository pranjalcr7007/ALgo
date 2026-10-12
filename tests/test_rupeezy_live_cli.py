import json
from pathlib import Path
import sys

import pandas as pd
import pytest

from scripts import rupeezy_live as cli
from scripts.rupeezy_live_probe import probe


def test_live_execute_requires_opt_in_and_a_human_tty_before_broker_construction(monkeypatch):
    monkeypatch.setattr(cli,'RupeezyReadOnly',lambda *a,**k:pytest.fail('Broker must not be constructed'))
    for args in [['execute'],['execute','--enable-broker-mutations']]:
        monkeypatch.setattr(sys,'argv',['rupeezy_live.py',*args])
        monkeypatch.setattr(sys.stdin,'isatty',lambda:False)
        with pytest.raises(SystemExit) as stopped:
            cli.main()
        assert stopped.value.code==2


def test_private_templates_are_inert_and_do_not_overwrite_operator_inputs(tmp_path):
    result=cli.inputs_template(tmp_path)
    folder=Path(result['directory'])
    assert result['broker_orders_sent']==0
    for path in folder.iterdir():
        assert path.stat().st_mode&0o077==0
    review=json.loads((folder/'review.local.json').read_text())
    assert review['network_permissions_reviewed'] is False
    assert json.loads((folder/'financial-statement.local.json').read_text())['cash_balance'] is None
    assert json.loads((folder/'calendar.local.json').read_text())['verified'] is False
    path=folder/'intent.local.json'
    path.write_text('{"operator_value":"preserve"}')
    cli.inputs_template(tmp_path)
    assert json.loads(path.read_text())=={'operator_value':'preserve'}


def test_read_only_probe_only_reads_and_never_claims_execution_certification():
    class FakeClient:
        def __init__(self):self.calls=[]
        def request(self,method,path,**kwargs):
            assert method=='GET'
            self.calls.append(path)
            return dict(status='success',data=[])
    client=FakeClient()
    master=pd.DataFrame(columns=['symbol','exchange','series'])
    report=probe(client,master,start='2026-10-01',end='2026-10-08')
    assert report['broker_mutations_sent']==0 and report['production_certified'] is False
    assert len(client.calls)==10
    assert all(row['evidence_for_financial_completeness'] is False for row in report['checks'].values())


def test_websocket_snapshot_binds_account_instrument_units_and_freshness(tmp_path):
    from scripts.rupeezy_quote_bridge import publish
    account='a'*64
    time='2026-10-08T10:15:00+05:30'
    spec=dict(verified=True,token=1,exchange='NSE_EQ',tick_inr=.05,price_band_scale=.01)
    quote=dict(token=1,exchange='NSE_EQ',tick_inr=.05,price_band_scale=.01,as_of=time,
        bid=99.95,ask=100,band_low=80,band_high=120,ask_quantity=10000,cumulative_volume=100000)
    path=tmp_path/'quotes.local.json'
    publish(path,account,dict(TEST=quote),now=time)
    assert path.stat().st_mode&0o077==0
    assert cli.load_live_quotes(path,account,dict(TEST=spec),now=time)['TEST']['ask']==100
    with pytest.raises(ValueError,match='matching-account'):
        cli.load_live_quotes(path,'b'*64,dict(TEST=spec),now=time)
    with pytest.raises(ValueError,match='units disagree'):
        cli.load_live_quotes(path,account,dict(TEST={**spec,'tick_inr':.1}),now=time)
    with pytest.raises(ValueError,match='Fresh'):
        cli.load_live_quotes(path,account,dict(TEST=spec),now='2026-10-08T10:15:03+05:30')
