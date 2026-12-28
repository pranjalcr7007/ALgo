"""Prepare current Rupeezy cash-order specs. Public downloads only; no login or orders."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys

import pandas as pd
import requests

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from nifty_strategy.canonical import UNIVERSE
from nifty_strategy.etf_rotation import UNIVERSE as ETFS
from nifty_strategy.live_market_data import atomic_json
from nifty_strategy.rupeezy_instruments import build_specs


def public_csv(url):
    with requests.get(url,timeout=45,stream=True) as response:
        response.raise_for_status()
        parts=[];size=0
        for part in response.iter_content(1024*1024):
            size+=len(part)
            if size>50*1024**2:raise ValueError('Oversized instrument master')
            parts.append(part)
    data=b''.join(parts)
    return data,pd.read_csv(io.BytesIO(data),dtype=str)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--master',type=Path,help='Use an existing Rupeezy master instead of downloading')
    parser.add_argument('--reference',type=Path,help='Use an existing public tick reference')
    parser.add_argument('--out',type=Path,default=ROOT/'runtime/rupeezy/live/instruments.local.json')
    parser.add_argument('--stocks',type=Path,default=UNIVERSE,help='CSV with symbol and isin columns')
    args=parser.parse_args()
    now=pd.Timestamp.now(tz='Asia/Kolkata').isoformat()
    root=ROOT/'runtime/rupeezy/instrument-specs'
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    if args.master:
        raw=args.master.read_bytes();master=pd.read_csv(io.BytesIO(raw),dtype=str)
    else:
        raw,master=public_csv('https://static.rupeezy.in/master.csv')
    if args.reference:
        reference=pd.read_csv(args.reference,dtype=str)
    else:
        _,reference=public_csv('https://api.kite.trade/instruments/NSE')
    config=json.loads((ROOT/'config/rupeezy-production.json').read_text())
    etfs=[s for s in ETFS if s not in config['etf_excluded_symbols']]
    stocks=pd.read_csv(args.stocks,dtype=str)
    specs,omissions=build_specs(master,stocks,etfs,reference,as_of=now,
        master_sha256=hashlib.sha256(raw).hexdigest())
    if not specs:raise ValueError('No usable instrument specifications')
    selected=master.loc[master.exchange.eq('NSE_EQ')&master.instrument_name.eq('EQUITIES')&
        master.series.eq('EQ')&master.symbol.isin(specs)]
    path=root/'master.csv'
    selected.to_csv(path,index=False);path.chmod(0o600)
    atomic_json(args.out,specs)
    report=dict(as_of=now,expected=len(set(stocks.symbol)|set(etfs)),mapped=len(specs),
        stocks_mapped=sum(s in specs for s in stocks.symbol),etfs_mapped=sum(s in specs for s in etfs),
        omissions=omissions,master_file=str(path),instrument_file=str(args.out),broker_mutations_sent=0,
        fee_reserve_inr_per_candidate=500)
    atomic_json(root/'summary.local.json',report)
    print(json.dumps(report,indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())
