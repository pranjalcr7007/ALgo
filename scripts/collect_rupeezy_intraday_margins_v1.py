"""Read-only current short-INTRADAY margin estimates. Never sends trading orders."""
import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.rupeezy_readonly import RupeezyReadOnly,BrokerCheckError,load_settings


def save(path,record):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp')
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w') as f:json.dump(record,f,indent=2,allow_nan=False)
    os.replace(temporary,path)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--candidates',type=Path,default=ROOT/'reports/morning-short-rupeezy-realistic-v1/candidates.csv')
    p.add_argument('--universe',type=Path,help='Collect all first 500 universe symbols while preparation runs')
    p.add_argument('--out',type=Path,default=ROOT/'runtime/rupeezy/research/intraday-margins-20261013.local.json')
    p.add_argument('--resume',action='store_true');p.add_argument('--limit',type=int)
    args=p.parse_args()
    names=sorted(pd.read_csv(args.universe).symbol.tolist()[:500]) if args.universe else sorted(pd.read_csv(args.candidates).symbol.unique())
    if args.limit:names=names[:args.limit]
    specs=json.loads((ROOT/'runtime/rupeezy/live/instruments.local.json').read_text())
    record=json.loads(args.out.read_text()) if args.resume and args.out.exists() else dict(
        as_of=datetime.now(ZoneInfo('Asia/Kolkata')).isoformat(),symbols={},broker_orders_sent=0,
        status='collecting',product='INTRADAY',side='SELL',historical_RMS_verified=False)
    record['status']='collecting';save(args.out,record)
    app,secret,_=load_settings(ROOT/'runtime/rupeezy/login.local.json')
    client=RupeezyReadOnly(secret)
    try:
        client.restore_session(ROOT/'runtime/rupeezy/session.local.json',app)
        waiting=[s for s in names if s not in record['symbols']]
        prices={}
        mapped=[s for s in waiting if s in specs]
        for offset in range(0,len(mapped),50):
            batch=mapped[offset:offset+50]
            body=client.request('GET','/data/quotes',params=[('mode','ltp')]+[
                ('q','NSE_EQ-'+str(specs[s]['token'])) for s in batch])
            data=body.get('data',{})
            for s in batch:
                value=data.get('NSE_EQ-'+str(specs[s]['token']),{}).get('last_trade_price')
                if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>0:
                    prices[s]=float(value)
        for i,s in enumerate(waiting):
            if s not in specs or s not in prices:
                item=dict(status='excluded',reason='current_EQ_identity_or_quote_unavailable')
            else:
                spec=specs[s];price=round(round(prices[s]/spec['tick_inr'])*spec['tick_inr'],4)
                q=max(1,int(100000/price))
                try:
                    body=client.request('POST','/margins/order',payload=dict(token=spec['token'],exchange='NSE_EQ',
                        transaction_type='SELL',product='INTRADAY',variety='RL',quantity=q,price=price,mode='NEW'))
                    data=body.get('data',body);amount=data.get('required_margin')
                    if isinstance(amount,bool) or not isinstance(amount,(int,float)) or not math.isfinite(amount) or amount<=0:
                        item=dict(status='excluded',reason='positive_margin_not_reported')
                    else:
                        ratio=max(.2,float(amount)/(q*price))
                        item=dict(status='accepted',margin_fraction=ratio,effective_leverage=1/ratio,
                            required_margin=float(amount),reference_quantity=q,reference_price=price,
                            token=spec['token'],isin=spec['isin'],as_of=datetime.now(ZoneInfo('Asia/Kolkata')).isoformat())
                except BrokerCheckError as exc:
                    if str(exc) in {'broker_http_401','auth_code_invalid_or_expired'}:raise
                    item=dict(status='excluded',reason='broker_margin_rejected_or_unavailable')
            record['symbols'][s]=item;save(args.out,record)
            if (i+1)%25==0 or i+1==len(waiting):
                print(f'Margin observations {i+1}/{len(waiting)}; accepted '+str(sum(r['status']=='accepted' for r in record['symbols'].values())),flush=True)
        record['status']='complete';save(args.out,record)
        print(json.dumps(dict(snapshot=str(args.out),symbols=len(record['symbols']),
            accepted=sum(r['status']=='accepted' for r in record['symbols'].values()),broker_orders_sent=0)))
    except BrokerCheckError as exc:
        print('Read-only margin collection stopped; saved progress retained. Broker orders sent: 0.')
        raise SystemExit(2) from None
    finally:client.close()


if __name__=='__main__':main()
