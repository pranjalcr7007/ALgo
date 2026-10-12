"""Consolidated read-only night-before/morning check; cannot enable trading."""
import argparse
from datetime import datetime
import json
import hashlib
from pathlib import Path
import re
import shutil
import sys
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.broker_observations import positions
from nifty_strategy.live_market_data import LIVE_CACHE_RESERVE_BYTES
from nifty_strategy.live_pretrade import fee_reserve
from nifty_strategy.execution import decimal
from nifty_strategy.rupeezy_readonly import BrokerCheckError,RupeezyReadOnly,load_settings,numeric_fields
from scripts.rupeezy_live import private_object
from scripts.rupeezy_preflight import private_json


def session_failure(exc):
    """Only internal diagnostic codes may leave the private session boundary."""
    reason=str(exc)
    safe={'auth_code_invalid_or_expired','session_file_not_private','session_file_invalid',
        'credentials_file_permissions_not_private','credentials_file_invalid',
        'network_or_response_error','unexpected_account','broker_rejected_request',
        'callback_application_mismatch','callback_account_mismatch',
        'conservative_daily_request_budget_reached'}
    if reason in safe or re.fullmatch(r'broker_http_[1-5][0-9]{2}',reason):
        return reason
    return 'session_or_schema_unverified'


def inspect_local(root):
    root=Path(root)
    review_path=root/'runtime/rupeezy/live/review.local.json'
    result=dict(free_disk_bytes=shutil.disk_usage(root).free,
        minimum_free_disk_bytes=LIVE_CACHE_RESERVE_BYTES,checks={},blockers=[])
    if result['free_disk_bytes']<LIVE_CACHE_RESERVE_BYTES:
        result['blockers'].append(f'whole_universe_cache_disk_headroom_below_{LIVE_CACHE_RESERVE_BYTES//1024**3}gib')
    try:
        review=private_object(review_path)
    except (OSError,ValueError):
        review={}
    for name,key in [('calendar','calendar_file'),('instruments','instrument_file'),('finance','financial_statement_file')]:
        try:
            if name=='finance' and review.get('finance_anchor_file'):
                key='finance_anchor_file'
            data=private_object(review[key])
            valid=bool(data)
            if name=='calendar':valid=data.get('verified') is True and bool(data.get('sessions'))
            if name=='instruments':valid=bool(data) and all(s.get('verified') is True for s in data.values())
            if name=='finance':valid=(data.get('source')=='operator_reviewed_broker_cash_and_loan_statement'
                and data.get('cash_balance') is not None and data.get('loan_principal') is not None
                and fee_reserve(data)>=0)
            if name=='finance' and key=='finance_anchor_file':
                valid=(data.get('source_verified') is True and data.get('estimated_fees_accepted') is True
                    and data.get('cash_balance') is not None and data.get('loan_principal') is not None
                    and min(decimal(data['cash_balance']),decimal(data['loan_principal']))>=0
                    and bool(data.get('source_documents')))
                if valid:
                    valid=all(not Path(s['path']).is_symlink()
                        and hashlib.sha256(Path(s['path']).read_bytes()).hexdigest()==s['sha256']
                        for s in data['source_documents'])
        except (OSError,ValueError,KeyError,TypeError):
            valid=False
        result['checks'][name]=dict(reviewed_input_present=valid,independently_certified=False)
        if not valid:result['blockers'].append(name+'_reviewed_evidence_missing')
    result['blockers'].extend(['continuous_whole_universe_scheduler_not_certified',
        'automatic_partial_fill_and_triggered_exit_lifecycle_not_certified',
        'market_hours_forward_acceptance_not_completed'])
    result['software']=dict(user_armed_signal_execution_loop=True,partial_fill_cancel_then_protect=True,
        owned_protection_cancel_before_exit=True,unknown_submission_never_retried=True,
        verified_bar_store_publisher=True,explicit_opening_statement_rollover=True,
        offline_tests_are_not_broker_acceptance=True)
    return result


def collect(client):
    result=dict(checks={},broker_mutations_sent=0,real_nav=None,loan_principal=None)
    for name,path in [('funds','/user/funds'),('positions','/trading/portfolio/positions'),
            ('holdings','/trading/portfolio/holdings'),('orders','/trading/orders'),('gtt','/trading/orders/gtt')]:
        try:
            body=client.request('GET',path)
            if name=='funds':
                data=body.get('data',body)
                result['checks'][name]=dict(status='read_verified',**numeric_fields(data['nse'],
                    ['net_available','deposit','funds_transferred','collateral','total_utilization']))
            elif name=='positions':
                result['checks'][name]=dict(status='read_verified',records=positions(body))
            else:
                rows=body.get('orders' if name=='orders' else 'data')
                if not isinstance(rows,list):raise BrokerCheckError('account_list_schema_unverified')
                result['checks'][name]=dict(status='read_verified',records=len(rows),
                    execution_or_protection_certified=False)
        except (BrokerCheckError,ValueError,KeyError,TypeError):
            result['checks'][name]=dict(status='not_verified')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline',action='store_true',help='Inspect local inputs only')
    args=parser.parse_args()
    now=datetime.now(ZoneInfo('Asia/Kolkata'))
    root=ROOT/'runtime/rupeezy/go-live-check'/now.strftime('%Y%m%d-%H%M%S-%f')
    root.mkdir(parents=True,mode=0o700)
    report=dict(as_of=now.isoformat(),status='production_blocked',autonomous_live_ready=False,
        broker_mutations_sent=0,local=inspect_local(ROOT),
        published_trader_tariff=dict(annual_interest_before_gst=.1499,financing_gst=.18,mtf_brokerage_per_order=20,
            source='https://rupeezy.in/pricing',account_application_independently_verified=False),
        user_confirmations=dict(source='user_message_2026-10-08',available_funds_reported=99531.85,
            manual_delivery_holding=dict(symbol='BERGEPAINT',quantity=1),trader_plan_requested=True,
            mtf_active_reported=True,ddpi_active_reported=True,
            not_a_cash_debt_statement_or_native_protection_certificate=True))
    client=None
    if not args.offline:
        try:
            app,secret,_=load_settings(ROOT/'runtime/rupeezy/login.local.json')
            client=RupeezyReadOnly(secret)
            client.restore_session(ROOT/'runtime/rupeezy/session.local.json',app)
            report['broker']=collect(client)
        except (BrokerCheckError,OSError,ValueError,KeyError,TypeError) as exc:
            report['broker']=dict(status='session_or_schema_unverified',broker_mutations_sent=0,
                blocking_reason=session_failure(exc))
        finally:
            if client:client.close()
    private_json(root/'summary.json',report)
    print(json.dumps(dict(status=report['status'],broker_mutations_sent=0,report=str(root/'summary.json'),
        free_disk_gib=round(report['local']['free_disk_bytes']/1024**3,2),blockers=report['local']['blockers'],
        broker_blocking_reason=report.get('broker',{}).get('blocking_reason'),
        broker_reads={k:v['status'] for k,v in report.get('broker',{}).get('checks',{}).items()}),indent=2))
    return 2


if __name__=='__main__':raise SystemExit(main())
