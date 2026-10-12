"""Collect current read-only account evidence; never infer opening cash or debt."""
import hashlib
import json
from pathlib import Path
import sys
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.live_market_data import atomic_json,LIVE_CACHE_RESERVE_BYTES
from nifty_strategy.rupeezy_marketdata import ensure_space
from nifty_strategy.rupeezy_readonly import RupeezyReadOnly,load_settings,BrokerCheckError
from scripts.rupeezy_go_live_check import session_failure


def main():
    now=pd.Timestamp.now(tz='Asia/Kolkata')
    root=ROOT/'runtime/rupeezy/account-evidence'/now.strftime('%Y%m%d-%H%M%S-%f')
    root.mkdir(parents=True,mode=0o700)
    ensure_space(root,LIVE_CACHE_RESERVE_BYTES)
    summary=dict(as_of=now.isoformat(),checks={},confirmed_opening_cash=None,confirmed_loan_principal=None,
        broker_mutations_sent=0,status='evidence_only_not_opening_statement')
    client=None
    try:
        app,secret,_=load_settings(ROOT/'runtime/rupeezy/login.local.json')
        client=RupeezyReadOnly(secret)
        client.restore_session(ROOT/'runtime/rupeezy/session.local.json',app)
        routes=[('funds','/user/funds'),('holdings','/trading/portfolio/holdings'),
            ('positions','/trading/portfolio/positions'),('orders','/trading/orders'),('trades','/trading/trades'),
            ('equity_report','/reports/trades/EQUITY'),('mtf_report','/reports/trades/MTF'),
            ('mtf_interest','/reports/mtf_interest')]
        for name,path in routes:
            try:
                params=dict(from_date='2026-10-01',to_date=now.strftime('%Y-%m-%d')) if name in {
                    'equity_report','mtf_report','mtf_interest'} else None
                body=client.request('GET',path,params=params)
                target=root/(name+'.local.json');atomic_json(target,body)
                summary['checks'][name]=dict(status='read_verified',sha256=hashlib.sha256(target.read_bytes()).hexdigest())
                if name=='funds':
                    nse=body.get('data',body).get('nse',{})
                    summary['funds']={k:nse.get(k) for k in ['deposit','net_available','funds_transferred',
                        'funds_withdrawn','collateral','total_utilization','credit_for_sale']}
                elif name in {'equity_report','mtf_report','mtf_interest','holdings'}:
                    summary['checks'][name]['records']=len(body['data']) if isinstance(body.get('data'),list) else None
            except (BrokerCheckError,ValueError,OSError,KeyError,TypeError) as exc:
                summary['checks'][name]=dict(status='unverified',reason=session_failure(exc))
    except (BrokerCheckError,ValueError,OSError,KeyError,TypeError) as exc:
        summary.update(status='authentication_or_input_blocked',reason=session_failure(exc))
    finally:
        if client:client.close()
    atomic_json(root/'summary.json',summary)
    print(json.dumps(dict(**summary,report=str(root/'summary.json')),indent=2))
    return 2 if summary['status']=='authentication_or_input_blocked' else 0


if __name__=='__main__':raise SystemExit(main())
