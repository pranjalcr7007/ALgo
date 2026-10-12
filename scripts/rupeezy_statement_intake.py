"""Reconcile user-supplied broker exports without creating trading permission."""
import argparse
import json
from pathlib import Path
import sys

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.broker_statements import reconcile_exports
from nifty_strategy.live_market_data import atomic_json
from scripts.rupeezy_preflight import private_json
from scripts.rupeezy_live import private_object


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ledger',type=Path,required=True)
    p.add_argument('--trades',type=Path,required=True)
    p.add_argument('--preflight',type=Path,required=True)
    p.add_argument('--out',type=Path,default=ROOT/'runtime/rupeezy/live/statement-intake.local.json')
    args=p.parse_args()
    session=private_object(ROOT/'runtime/rupeezy/session.local.json')
    evidence=private_object(args.preflight)
    available=evidence.get('checks',{}).get('funds',{}).get('nse',{}).get('net_available')
    result=reconcile_exports(args.ledger,args.trades,session['expected_user'],broker_available=available)
    result['reconciled_at']=pd.Timestamp.now(tz='Asia/Kolkata').isoformat()
    result['broker_snapshot_as_of']=evidence.get('as_of')
    history=args.out.parent/'statement-intakes'
    history.mkdir(parents=True,exist_ok=True,mode=0o700)
    private_json(history/(pd.Timestamp.now(tz='Asia/Kolkata').strftime('%Y%m%d-%H%M%S-%f')+'.json'),result)
    atomic_json(args.out,result)
    print(json.dumps({k:v for k,v in result.items() if k!='sources'},indent=2))
    return 0 if result['broker_available_matches_export'] is True else 2


if __name__=='__main__':raise SystemExit(main())
