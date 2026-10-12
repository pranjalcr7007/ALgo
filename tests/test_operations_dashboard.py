from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import threading
from urllib.error import HTTPError
from urllib.request import Request,urlopen

import pytest

from nifty_strategy.operations_dashboard import snapshot
from nifty_strategy.execution import ExecutionLedger
from scripts import operations_dashboard as web

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,10,8,12,15,tzinfo=timezone.utc)


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value))


def fixture(root):
    config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
    write(root/'config/rupeezy-production.json',config)
    write(root/'config/rupeezy-rollout.json',dict(deployment_host='local_mac_supervised',
        daily_loss_limit_fraction_session_start_nav=None,daily_loss_control='baseline_without_added_daily_cutoff'))
    write(root/'runtime/rupeezy/preflight/20261008-174459/summary.json',dict(as_of=NOW.isoformat(),status='read_only_checks_complete',
        checks=dict(authentication=dict(status='ok',access_token='TOP_SECRET',user_id='PRIVATE_ACCOUNT'),
            funds=dict(status='ok',nse=dict(net_available=99531.85)),holdings=dict(status='ok',records=1))))
    write(root/'runtime/rupeezy/release/20261008-121459/readiness.json',dict(as_of=NOW.isoformat(),status='production_release_blocked'))
    write(root/'runtime/rupeezy/release/20261008-121459/account-observations.json',dict(as_of=NOW.isoformat(),checks=dict(
        positions=dict(status='ok',value=[dict(symbol='BERGEPAINT',quantity=1,ownership='UNASSIGNED',account='SECRET')]),
        holdings=dict(status='ok',value=[dict(symbol='BERGEPAINT',total_free=1,dp_free=0,t1_quantity=None,ownership='UNASSIGNED')]),
        trades=dict(status='ok',value=[dict(symbol='BERGEPAINT',quantity=1,price=468.15,fees=None)]))))
    return config


def test_account_and_paper_are_separate_unknown_not_zero_and_secrets_absent(tmp_path):
    cfg=fixture(tmp_path)
    result=snapshot(tmp_path,now=NOW)
    assert result['broker']['available_funds']==99531.85
    assert result['broker']['nav'] is None and result['broker']['debt'] is None and result['broker']['fees'] is None
    assert result['paper']==[] and result['broker']['positions'][0]['ownership']=='UNASSIGNED'
    assert result['broker']['holdings'][0]['total_free']==1
    assert result['broker']['trades'][0]['fees'] is None
    text=json.dumps(result)
    assert 'TOP_SECRET' not in text and 'PRIVATE_ACCOUNT' not in text and 'SECRET' not in text
    assert not result['live_enabled'] and not result['order_transport']
    assert not any(r['id']=='daily_loss' for r in result['blockers'])
    book=ExecutionLedger(tmp_path/'runtime/rupeezy/paper-live/pilot.sqlite3',cfg)
    book.reconcile_paper()
    book.close()
    assert snapshot(tmp_path,now=NOW)['paper'][0]['nav']==100000


def test_latest_failed_read_does_not_inherit_old_successful_balance(tmp_path):
    fixture(tmp_path)
    write(tmp_path/'runtime/rupeezy/preflight/20261008-175001/summary.json',dict(
        as_of=NOW.isoformat(),status='blocked',checks={}))
    result=snapshot(tmp_path,now=NOW)
    assert result['broker']['available_funds'] is None
    assert any(r['id']=='broker_read' for r in result['blockers'])


def test_ledger_and_recorder_are_redacted_estimates_not_actual_nav(tmp_path):
    fixture(tmp_path)
    write(tmp_path/'runtime/rupeezy/live/finance-reconciliation.local.json',
        dict(as_of=NOW.isoformat(),net_cash_before_charges='100001.08',
             estimated_charges='534.80',loan_principal=None,account='SECRET_ACCOUNT',
             accounted_fill_ids=['PRIVATE_FILL'],source_documents=['PRIVATE_PATH']))
    write(tmp_path/'runtime/rupeezy/live-data/status.local.json',
        dict(as_of=NOW.isoformat(),status='live_data_stopped',reason='disk_reserve_reached',access_token='SECRET_TOKEN'))
    result=snapshot(tmp_path,now=NOW)
    assert result['preparation']['finance_ledger']['fresh']
    assert result['preparation']['live_data']['reason']=='disk_reserve_reached'
    assert result['broker']['nav'] is None and result['broker']['debt'] is None
    assert 'SECRET_' not in json.dumps(result) and 'PRIVATE_' not in json.dumps(result)


def test_preparation_confirmations_do_not_turn_into_a_production_certificate(tmp_path):
    fixture(tmp_path)
    write(tmp_path/'runtime/rupeezy/go-live-check/20261008-220000/summary.json',dict(as_of=NOW.isoformat(),
        status='production_blocked',local=dict(free_disk_bytes=3*1024**3,blockers=['finance_reviewed_evidence_missing']),
        user_confirmations=dict(source='user_message',mtf_active_reported=True,ddpi_active_reported=True,
            trader_plan_requested=True,private_account='SECRET_VALUE'),broker=dict(checks=dict(funds=dict(status='read_verified')))))
    result=snapshot(tmp_path,now=NOW)
    assert result['preparation']['user_confirmation']['mtf_active_reported'] is True
    assert result['preparation']['free_disk_gib']==3
    assert result['live_enabled'] is False and result['broker']['nav'] is None
    assert 'SECRET_VALUE' not in json.dumps(result)


def test_snapshot_age_is_explicit_and_configuration_cannot_grant_release(tmp_path):
    fixture(tmp_path)
    result=snapshot(tmp_path,now=datetime(2026,10,8,13,tzinfo=timezone.utc))
    assert not result['broker']['fresh'] and any(r['id']=='freshness' for r in result['blockers'])
    assert result['status']=='live_trading_locked'


def test_owner_pilot_authorization_is_distinct_from_readiness_and_cannot_remove_guards(tmp_path):
    fixture(tmp_path)
    config=tmp_path/'config/rupeezy-production.json'
    rollout=json.loads((tmp_path/'config/rupeezy-rollout.json').read_text())
    rollout['owner_approval']=dict(approved=True,scope='user_started_supervised_pilot',
        as_of=NOW.isoformat(),config_sha256=hashlib.sha256(config.read_bytes()).hexdigest(),
        initial_real_capital=100000,virtual_capital=2000000,estimated_fees_accepted=True,
        access_token='PRIVATE_APPROVAL_SECRET',production_certification=True)
    write(tmp_path/'config/rupeezy-rollout.json',rollout)
    result=snapshot(tmp_path,now=NOW)
    assert result['rollout']['owner_approval']['current_config_approved'] is True
    assert result['blockers'] and result['status']=='live_trading_locked'
    assert result['live_enabled'] is False and result['order_transport'] is False
    assert 'PRIVATE_APPROVAL_SECRET' not in json.dumps(result)
    changed=json.loads(config.read_text())
    changed['virtual_capital']=5000000
    write(config,changed)
    assert snapshot(tmp_path,now=NOW)['rollout']['owner_approval']['current_config_approved'] is False


def test_statement_and_service_reports_are_allowlisted_not_trading_authorization(tmp_path):
    fixture(tmp_path)
    write(tmp_path/'runtime/rupeezy/live/statement-intake.local.json',dict(cash_balance='99531.28',
        implied_settlement_charges='0.57',loan_principal=None,sources=[dict(path='PRIVATE_PATH')],
        access_token='PRIVATE_TOKEN',real_trading_authorized=True))
    write(tmp_path/'runtime/rupeezy/service/status.local.json',dict(status='supervised_read_only',
        as_of=NOW.isoformat(),entry_permission=False,broker_mutations_sent=0,
        signals=[dict(private_field='PRIVATE_SIGNAL')],
        execution=dict(status='not_armed',kind='protect',dispatch_attempts_total=0,
            action_id='PRIVATE_ACTION',payload='PRIVATE_PAYLOAD',access_token='PRIVATE_TOKEN')))
    result=snapshot(tmp_path,now=NOW)
    assert result['preparation']['statement_intake']['cash_balance']=='99531.28'
    assert result['preparation']['service']['fresh']
    assert result['preparation']['service']['execution']['status']=='not_armed'
    assert result['preparation']['service']['execution']['dispatch_attempts_total']==0
    assert result['broker']['nav'] is None and result['broker']['debt'] is None
    assert not result['live_enabled']
    assert 'PRIVATE_' not in json.dumps(result)


def test_real_owned_evidence_does_not_become_paper_nav_or_expose_private_metadata(tmp_path):
    from nifty_strategy.live_execution import LiveOrderJournal
    cfg=fixture(tmp_path)
    book=LiveOrderJournal(tmp_path/'runtime/rupeezy/live/owned-orders.sqlite3','a'*64,cfg)
    with book.db:
        book.put('live_positions','owned',dict(id='owned',symbol='TEST',strategy='swing',product='MTF',quantity=2,
            average_price='100',stop='94',target='106',protection_id=None,protection_uncertain=True,
            metadata='PRIVATE_LIVE_METADATA'))
        book.put('live_actions','request',dict(id='request',kind='entry',state='PARTIAL',created_at=NOW.isoformat(),
            metadata=dict(secret='PRIVATE_LIVE_METADATA',intent=dict(symbol='TEST',quantity=2))))
    book.close()
    result=snapshot(tmp_path,now=NOW)
    assert result['live_book']['positions'][0]['quantity']==2
    assert result['live_book']['nav'] is None and result['broker']['nav'] is None
    assert result['paper']==[]
    assert 'PRIVATE_LIVE_METADATA' not in json.dumps(result)
    assert result['software']['operator_cli_available'] and not result['order_transport']


def test_action_allowlist_and_paper_journal_path_cannot_escape(tmp_path):
    fixture(tmp_path)
    actions=web.Actions(tmp_path)
    for action,book in [('start_live',None),('shell',None),('halt_paper','../broker-observations.sqlite3'),('halt_paper','missing.sqlite3')]:
        with pytest.raises(ValueError):
            actions.launch(action,book)


def test_optional_overlay_is_explicit_and_persisted_policy_cannot_be_rewritten(tmp_path):
    fixture(tmp_path)
    actions=web.Actions(tmp_path)
    with pytest.raises(ValueError):
        actions.risk_limit(True)
    assert actions.risk_limit(.01)['live_enabled'] is False
    data=json.loads((tmp_path/'config/rupeezy-rollout.json').read_text())
    assert data['daily_loss_control']=='explicit_daily_overlay'
    from nifty_strategy.runtime_safety import PaperSessionRiskGuard
    from nifty_strategy.live_signals import SessionCalendar
    ledger=ExecutionLedger(tmp_path/'runtime/rupeezy/paper-live/pilot.sqlite3',json.loads((ROOT/'config/rupeezy-production.json').read_text()))
    PaperSessionRiskGuard(ledger,SessionCalendar(['2026-10-08'],source='test'),.01)
    ledger.close()
    with pytest.raises(ValueError,match='migration'):
        actions.risk_limit(.02)


def test_http_is_loopback_only_csrf_protected_and_has_no_live_route(tmp_path,monkeypatch):
    fixture(tmp_path)
    monkeypatch.setattr(web.Actions,'launch',lambda self,action,book=None:dict(status='fake_only',action=action) if action=='paper_demo' else (_ for _ in ()).throw(ValueError()))
    server=web.make_server(tmp_path,0)
    worker=threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    url=f'http://127.0.0.1:{server.server_port}'
    try:
        with urlopen(url+'/api/session') as response:
            token=json.load(response)['csrf']
        with urlopen(url+'/api/status') as response:
            assert not json.load(response)['live_enabled']
            assert "frame-ancestors 'none'" in response.headers['Content-Security-Policy']
        with pytest.raises(HTTPError) as denied:
            urlopen(Request(url+'/api/status',headers={'Host':'attacker.example'}))
        assert denied.value.code==403
        body=json.dumps(dict(action='paper_demo',confirmed=True)).encode()
        with pytest.raises(HTTPError) as denied:
            urlopen(Request(url+'/api/action',data=body,headers={'Content-Type':'application/json','Origin':'https://attacker.example','X-Operator-CSRF':token}))
        assert denied.value.code==403
        headers={'Content-Type':'application/json','Origin':url,'X-Operator-CSRF':token}
        with urlopen(Request(url+'/api/action',data=body,headers=headers)) as response:
            assert json.load(response)['status']=='fake_only'
        with pytest.raises(HTTPError) as denied:
            urlopen(Request(url+'/api/action',data=json.dumps(dict(action='start_live',confirmed=True)).encode(),headers=headers))
        assert denied.value.code==409
        with pytest.raises(HTTPError) as denied:
            urlopen(Request(url+'/api/action',data=b'[]',headers=headers))
        assert denied.value.code==409
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)
