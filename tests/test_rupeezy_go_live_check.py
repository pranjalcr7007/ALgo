from collections import namedtuple
from pathlib import Path
import hashlib
import json

from scripts import rupeezy_go_live_check as gate
from scripts.rupeezy_live import inputs_template


def test_missing_inputs_and_disk_space_cannot_be_certified_by_user_confirmation(tmp_path,monkeypatch):
    usage=namedtuple('Usage','total used free')
    monkeypatch.setattr(gate.shutil,'disk_usage',lambda p:usage(20*1024**3,19*1024**3,1*1024**3))
    inputs_template(tmp_path)
    result=gate.inspect_local(tmp_path)
    assert 'whole_universe_cache_disk_headroom_below_2gib' in result['blockers']
    assert 'finance_reviewed_evidence_missing' in result['blockers']
    assert all(row['independently_certified'] is False for row in result['checks'].values())


def test_two_gib_meets_the_user_selected_floor_but_does_not_certify_other_inputs(tmp_path,monkeypatch):
    usage=namedtuple('Usage','total used free')
    monkeypatch.setattr(gate.shutil,'disk_usage',lambda p:usage(20*1024**3,18*1024**3,2*1024**3))
    inputs_template(tmp_path)
    result=gate.inspect_local(tmp_path)
    assert result['minimum_free_disk_bytes']==2*1024**3
    assert not any('disk_headroom' in b for b in result['blockers'])
    assert 'finance_reviewed_evidence_missing' in result['blockers']


def test_broker_readable_funds_do_not_become_nav_or_zero_principal():
    class Client:
        calls=[]
        def request(self,method,path):
            assert method=='GET'
            self.calls.append(path)
            if path=='/user/funds':return dict(nse=dict(net_available=99531.85))
            if path=='/trading/portfolio/positions':return dict(data=dict(net=[dict(symbol='BERGEPAINT',exchange='NSE_EQ',
                product='DELIVERY',quantity=1,token=1)]))
            return dict(orders=[]) if path=='/trading/orders' else dict(data=[])
    client=Client()
    result=gate.collect(client)
    assert result['real_nav'] is None and result['loan_principal'] is None
    assert result['checks']['funds']['net_available']==99531.85
    assert result['checks']['positions']['records'][0]['ownership']=='UNASSIGNED'
    assert result['broker_mutations_sent']==0 and len(client.calls)==5


def test_session_failure_reports_http_code_but_never_raw_credentials():
    assert gate.session_failure(ValueError('broker_http_401'))=='broker_http_401'
    assert gate.session_failure(ValueError('auth_code_invalid_or_expired'))=='auth_code_invalid_or_expired'
    assert gate.session_failure(ValueError('Bearer secret-example callback?auth=private'))=='session_or_schema_unverified'
    assert gate.session_failure(ValueError('secretstring'))=='session_or_schema_unverified'


def test_source_bound_finance_anchor_counts_as_input_not_live_certification(tmp_path):
    inputs_template(tmp_path)
    review_path=tmp_path/'runtime/rupeezy/live/review.local.json'
    review=json.loads(review_path.read_text())
    source=tmp_path/'broker.csv';source.write_text('synthetic source')
    anchor=tmp_path/'opening.json'
    anchor.write_text(json.dumps(dict(source_verified=True,estimated_fees_accepted=True,
        cash_balance=100000,loan_principal=0,source_documents=[dict(path=str(source),
            sha256=hashlib.sha256(source.read_bytes()).hexdigest())])))
    anchor.chmod(0o600)
    review['finance_anchor_file']=str(anchor)
    review_path.write_text(json.dumps(review))
    result=gate.inspect_local(tmp_path)
    assert result['checks']['finance']['reviewed_input_present']
    assert not result['checks']['finance']['independently_certified']
    source.write_text('changed')
    assert not gate.inspect_local(tmp_path)['checks']['finance']['reviewed_input_present']
